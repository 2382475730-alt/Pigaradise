"""Read-through caches for *new* observations. Never write to a research snapshot."""
import json
import math
import os
import re
from datetime import date, datetime, timedelta
from urllib.parse import urljoin

import httpx
from dotenv import dotenv_values

from .paths import PROJECT, RUNTIME, read_json
from .swine_market_quotes import SHANGHAI, ArticleLinks, atomic_write

ROOT = RUNTIME / 'research/swine_updates'
ORGS = {'002714.SZ': '9900022995', '603477.SH': '9900035087', '605296.SH': '9900033227',
        '001201.SZ': '9900036405', '600975.SH': 'gssh0600975', '002124.SZ': '9900002441'}
NAMES = {'002714.SZ': '牧原股份', '603477.SH': '巨星农牧', '605296.SH': '神农集团',
         '001201.SZ': '东瑞股份', '600975.SH': '新五丰', '002124.SZ': '天邦食品'}
WEEKLY = 'https://xmsyj.moa.gov.cn/jcyj/'
FILINGS = 'https://www.cninfo.com.cn/new/hisAnnouncement/query'
DOC = 'https://static.cninfo.com.cn/'
WEEK_ITEMS = ('生猪', '仔猪', '猪肉', '玉米', '豆粕', '育肥猪配合饲料')
BASIC = ('ts_code', 'trade_date', 'close', 'pb', 'pe_ttm', 'total_mv')
# First day after the frozen price sample.
START = '20261024'


class SourceError(ValueError):
    pass


def weekly_data(html, url, today):
    text = re.sub(r'\s+', '', re.sub(r'<[^>]+>', '', html))
    published = re.search(r'日期[：:](\d{4}-\d\d-\d\d)', text)
    field = re.search(r'采集日(?:期)?为?(\d+)月(\d+)日', text)
    if not published or not field or '全国500个县' not in text:
        raise SourceError('周报样本或日期待核实')
    issued = date.fromisoformat(published[1])
    month, day = map(int, field.groups())
    observed = date(issued.year - int(month > issued.month), month, day)
    if not observed <= issued <= today or (issued - observed).days > 21:
        raise SourceError('周报日期异常')
    rows = {}
    for name in WEEK_ITEMS:
        prefix = '' if name == WEEK_ITEMS[-1] else '全国'
        match = re.search(prefix + name + r'平均价格(\d+(?:\.\d+)?)元/公斤[，,](?:与前一周持平|比前一周(上涨|下跌)(\d+(?:\.\d+)?)%)', text)
        if not match or not 0 < float(match[1]) < 1000:
            raise SourceError(name + '周报价待核实')
        diff = (float(match[3]) * (1 if match[2] == '上涨' else -1)) if match[2] else 0.
        rows[name] = {'value': float(match[1]), 'change_pct': diff}
    return {'date': issued.isoformat(), 'observed': observed.isoformat(), 'items': rows, 'url': url}


def get_industry(client, today, previous):
    index = ArticleLinks()
    index.feed(client.get(WEEKLY).raise_for_status().content.decode('utf-8'))
    candidates = []
    for href, label in index.links:
        if not href or '畜产品和饲料集贸市场价格情况' not in label:
            continue
        url = urljoin(WEEKLY, href)
        if re.fullmatch(re.escape(WEEKLY) + r'\d{6}/t\d{8}_\d+\.htm', url):
            candidates.append(url)
    if not candidates:
        raise SourceError('未找到集贸市场周报')
    url = max(candidates)
    def article(link):
        return weekly_data(client.get(link).raise_for_status().content.decode('utf-8'), link, today)

    latest = article(url)
    history = dict((previous or {}).get('history', {}))
    period = latest['observed'][:7]
    history[period] = latest.copy()
    prior = (date.fromisoformat(period + '-01') - timedelta(days=1)).isoformat()[:7]
    if prior > '2026-10' and prior not in history:
        for candidate in sorted(set(candidates) - {url}, reverse=True)[:6]:
            try:
                month = article(candidate)
            except (httpx.HTTPError, ValueError):
                continue
            if month['observed'][:7] == prior:
                history[prior] = month
                break
    latest['history'] = history
    return latest


def get_filings(client, today, previous):
    ids = {code[:6]: code for code in ORGS}
    since = today - timedelta(days=75)
    params = {'pageSize': 30, 'tabName': 'fulltext', 'column': 'szse',
              'stock': ';'.join(f'{code[:6]},{org}' for code, org in ORGS.items()),
              'searchkey': '', 'seDate': f'{since}~{today}', 'sortName': 'time',
              'sortType': 'desc', 'isHLtitle': 'false'}
    docs = {}
    for page in range(1, 13):
        content = client.post(FILINGS, data={**params, 'pageNum': page}).raise_for_status().json()
        for item in content.get('announcements') or ():
            code = ids.get(item.get('secCode'))
            path = item.get('adjunctUrl') or ''
            link = re.fullmatch(r'finalpage/(\d{4}-\d\d-\d\d)/(\d+)\.pdf', path, re.IGNORECASE)
            if not code or not link or not since <= date.fromisoformat(link[1]) <= today:
                continue
            title = re.sub(r'<[^>]*>', '', item.get('announcementTitle') or '').strip()
            if title:
                docs[(code, path)] = {'code': code, 'date': link[1], 'title': title, 'url': DOC + path}
        if page * 30 >= int(content['totalAnnouncement']):
            break
    else:
        raise SourceError('近期公告超过查询上限')
    if not docs:
        raise SourceError('未取得六家公司的公告')
    rows = sorted(docs.values(), key=lambda x: (x['date'], x['url']), reverse=True)
    return {'date': rows[0]['date'], 'since': since.isoformat(), 'items': rows}


def basic_token():
    for path in (None, PROJECT.parent / '.env', PROJECT / '.env'):
        values = os.environ if path is None else dotenv_values(path)
        for key in ('TUSHARE_TOKEN', 'TS_TOKEN', 'TUSHARE_API_TOKEN'):
            if values.get(key):
                return values[key]
    raise SourceError('本机未配置 Tushare')


def get_valuation(client, today, previous):
    token = basic_token()
    end = today.strftime('%Y%m%d')
    start = previous['date'].replace('-', '') if previous else START
    items = {}
    for code in ORGS:
        response = client.post('https://api.tushare.pro', json={
            'api_name': 'daily_basic', 'token': token, 'fields': ','.join(BASIC),
            'params': {'ts_code': code, 'start_date': start, 'end_date': end}}).raise_for_status().json()
        data = response.get('data')
        if response.get('code') != 0 or not data or set(data.get('fields', ())) != set(BASIC):
            raise SourceError('日终指标暂不可用')
        rows = {p['trade_date']: p for p in previous['items'][code]} if previous else {}
        if not data.get('items'):
            raise SourceError(NAMES[code] + '暂无日终指标')
        for values in data['items']:
            record = dict(zip(data['fields'], values, strict=True))
            stamp = record['trade_date']
            if record['ts_code'] != code or not start <= stamp <= end:
                raise SourceError('代码或交易日异常')
            rows[stamp] = record
        items[code] = [rows[k] for k in sorted(rows)]
    dates = {rows[-1]['trade_date'] for rows in items.values()}
    if len(dates) != 1:
        raise SourceError('六家公司日终数据尚未齐全')
    return {'date': date.fromisoformat(dates.pop()).isoformat(), 'items': items}


GETTERS = {'filings': get_filings, 'industry': get_industry, 'valuation': get_valuation}


def valid(key, data, today):
    def positive(n):
        return isinstance(n, (int, float)) and math.isfinite(n) and n > 0
    try:
        checked = datetime.fromisoformat(data['checked_at'])
        if not date.fromisoformat(data['date']) <= checked.date() <= today:
            return False
        items = data['items']
        if key == 'filings':
            return bool(items) and items[0]['date'] == data['date'] and all(
                row['code'] in ORGS and isinstance(row['title'], str) and
                date.fromisoformat(data['since']) <= date.fromisoformat(row['date']) <= date.fromisoformat(data['date'])
                and re.fullmatch(re.escape(DOC + 'finalpage/' + row['date']) + r'/\d+\.pdf', row['url'], re.IGNORECASE)
                for row in items)
        if key == 'industry':
            for month, record in data.get('history', {}).items():
                if 'history' in record or record['observed'][:7] != month or not valid(
                        key, dict(record, checked_at=data['checked_at']), today):
                    return False
            return bool(re.fullmatch(re.escape(WEEKLY) + r'\d{6}/t\d{8}_\d+\.htm', data['url'])) and (
                date.fromisoformat(data['observed']) <= date.fromisoformat(data['date']) and
                set(items) == set(WEEK_ITEMS) and all(positive(r['value']) and math.isfinite(r['change_pct'])
                                                     for r in items.values()))
        if key == 'valuation' and set(items) == set(ORGS):
            for code, series in items.items():
                if not series or date.fromisoformat(series[-1]['trade_date']).isoformat() != data['date']:
                    return False
                last = '20261023'
                for row in series:
                    stamp = row['trade_date']
                    if not (row['ts_code'] == code and len(stamp) == 8 and stamp > last
                            and date.fromisoformat(stamp) <= today and positive(row['close']) and positive(row['total_mv'])
                            and all(row[f] is None or math.isfinite(row[f]) for f in ('pe_ttm', 'pb'))):
                        return False
                    last = stamp
            return True
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, OverflowError):
        return False
    return False


def load_update(key):
    data = read_json(ROOT / (key + '.json'))
    if data and valid(key, data, datetime.now(SHANGHAI).date()):
        return data
    return None


def refresh_update(key):
    previous = load_update(key)
    try:
        now = datetime.now(SHANGHAI)
        with httpx.Client(timeout=10, follow_redirects=False) as client:
            fresh = GETTERS[key](client, now.date(), previous)
        fresh['checked_at'] = datetime.now(SHANGHAI).isoformat(timespec='seconds')
        if not valid(key, fresh, now.date()) or (previous and fresh['date'] < previous['date']):
            raise SourceError('数据不完整或日期回退')
        atomic_write(ROOT / (key + '.json'), json.dumps(fresh, ensure_ascii=False, allow_nan=False).encode())
        return fresh, '已核对'
    except SourceError as exc:
        return None, str(exc)
    except (httpx.HTTPError, OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, OverflowError):
        return None, '取数或校验失败'
