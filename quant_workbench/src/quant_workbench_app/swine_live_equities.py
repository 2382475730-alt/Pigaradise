"""Local, non-commercial quote snapshots from the Shanghai and Shenzhen exchanges.

The feed has its own clock and archive. It is never a valuation or backtest input.
Exchange timestamps describe a published snapshot, not a guaranteed last trade.
"""
import asyncio
import json
import re
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from threading import Lock

import httpx

from .paths import RUNTIME

EQUITY_ROOT = RUNTIME / 'research/swine_live_equities'
INTERVAL_MS = 60_000
SHANGHAI = timezone(timedelta(hours=8))
SOURCE = '沪深交易所'
NAMES = {
    '002714.SZ': '牧原股份', '603477.SH': '巨星农牧', '605296.SH': '神农集团',
    '001201.SZ': '东瑞股份', '600975.SH': '新五丰', '002124.SZ': '天邦食品',
}
EXCHANGES = {'SH': '上交所', 'SZ': '深交所'}
CALENDAR = 'https://www.szse.cn/api/report/exchange/onepersistenthour/monthList?month='
_LOCK = Lock()
_calendar = {}
_retry = {}


def _url(code):
    if code.endswith('.SH'):
        return f'https://yunhq.sse.com.cn:32042/v1/sh1/snap/{code[:6]}?select=code,name,prev_close,last,change,chg_rate'
    return f'https://www.szse.cn/api/market/ssjjhq/getTimeData?marketId=1&code={code[:6]}'


def _number(value):
    if not re.fullmatch(r'[+-]?\d{1,8}(?:\.\d{1,6})?', str(value)):
        raise ValueError('报价非有效数字')
    return Decimal(str(value))


def _quote(code, symbol, name, stamp, previous, last, change, percent):
    if symbol != code[:6] or name != NAMES[code]:
        raise ValueError('证券代码或简称不匹配')
    previous, last, change, percent = map(_number, (previous, last, change, percent))
    if previous <= 0 or last <= 0 or last - previous != change:
        raise ValueError('股价与前收、涨跌额不符')
    if abs(change * 100 / previous - percent) > Decimal('0.0051'):
        raise ValueError('涨跌幅不符')
    return {
        'code': code, 'name': name, 'exchange': EXCHANGES[code[-2:]], 'url': _url(code),
        'as_of': stamp, 'price': float(last), 'prev_close': float(previous),
        'change': float(change), 'change_pct': float(percent),
    }


def _parse_quote(code, data):
    if code.endswith('.SH'):
        if data['code'] != code[:6]:
            raise ValueError('上交所代码不匹配')
        stamp = datetime.strptime(f"{data['date']}{int(data['time']):06d}", '%Y%m%d%H%M%S')
        symbol, name, previous, last, change, percent = data['snap']
        return _quote(code, symbol, name, stamp.isoformat(' '), previous, last, change, percent)
    if data['code'] != '0':
        raise ValueError('深交所未返回成功状态')
    row = data['data']
    return _quote(code, row['code'], row['name'], row['marketTime'], row['close'], row['now'],
                  row['delta'], row['deltaPercent'])


def _validate(snapshot, now):
    quotes = snapshot['quotes']
    fetched = datetime.fromisoformat(snapshot['fetched_at'])
    if (not isinstance(quotes, dict) or set(quotes) != set(NAMES) or snapshot['source'] != SOURCE or
            fetched.tzinfo != SHANGHAI or fetched > now):
        raise ValueError('非完整的沪深报价')
    for code, row in quotes.items():
        expected = _quote(code, code[:6], row['name'], row['as_of'], row['prev_close'],
                          row['price'], row['change'], row['change_pct'])
        stamp = datetime.strptime(row['as_of'], '%Y-%m-%d %H:%M:%S').replace(tzinfo=SHANGHAI)
        if (row != expected or stamp > fetched or stamp.weekday() >= 5 or
                stamp.date().isoformat() != snapshot['date'] or stamp.strftime('%Y-%m-%d %H:%M:%S') != row['as_of']):
            raise ValueError('报价日期、时间或来源不符')
    return fetched


def _save(snapshot):
    """Append only. An interrupted write cannot pass the reader's filename hash check."""
    data = json.dumps(snapshot, ensure_ascii=False, allow_nan=False, indent=2).encode()
    fetched = datetime.fromisoformat(snapshot['fetched_at'])
    folder = EQUITY_ROOT / fetched.date().isoformat()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f'{fetched:%H%M%S}-{sha256(data).hexdigest()}.json'
    try:
        with path.open('xb') as stream:
            stream.write(data)
    except FileExistsError:
        if path.read_bytes() != data:
            raise


def load_equities(*, now=None):
    """Read the newest intact batch, falling back across corrupt or partial files."""
    now = now or datetime.now(SHANGHAI)
    for folder in sorted(EQUITY_ROOT.glob('????-??-??'), reverse=True):
        for path in sorted(folder.glob('??????-*.json'), reverse=True):
            try:
                if path.stat().st_size > 65536:
                    continue
                data = path.read_bytes()
                snapshot = json.loads(data)
                fetched = _validate(snapshot, now)
                if (folder.name == fetched.date().isoformat() and
                        path.name == f'{fetched:%H%M%S}-{sha256(data).hexdigest()}.json'):
                    return snapshot
            except (OSError, KeyError, TypeError, ValueError, OverflowError):
                continue
    return None


async def _query(client, url):
    async with client.stream('GET', url) as response:
        response.raise_for_status()
        body = bytearray()
        async for chunk in response.aiter_bytes():
            body.extend(chunk)
            if len(body) > 256 * 1024:
                raise ValueError('交易所响应过大')
    return json.loads(body)


async def _download(now, active, cached, transport):
    # One in-flight request per exchange, no ambient proxy credentials or redirects.
    async with asyncio.timeout(15), httpx.AsyncClient(
        timeout=httpx.Timeout(5, connect=3), trust_env=False, follow_redirects=False, transport=transport,
    ) as client:
        today = now.date().isoformat()
        if active and today not in _calendar:
            try:
                data = await _query(client, CALENDAR + today[:7])
                flag, = [r['jybz'] for r in data['data'] if r['jyrq'] == today]
                if flag in ('0', '1'):
                    _calendar[today] = flag == '1'
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                # A missing calendar must not turn a weekday into a claimed trading day.
                _calendar[today] = None
        if active and cached and _calendar.get(today) is False:
            return None

        async def exchange(suffix):
            return {code: _parse_quote(code, await _query(client, _url(code)))
                    for code in NAMES if code.endswith(suffix)}

        sh, sz = await asyncio.gather(exchange('.SH'), exchange('.SZ'))
        return {code: (sh if code.endswith('.SH') else sz)[code] for code in NAMES}


def _polling_window(now):
    # Wait for opening prices. Include the first minute following each close.
    return now.weekday() < 5 and (time(9, 25) <= now.time() < time(11, 31)
                                  or time(13) <= now.time() < time(15, 1))


def _status(snapshot, now, active):
    if not active or _calendar.get(now.date().isoformat()) is False:
        return '非交易时段 · 交易所快照'
    oldest = min(row['as_of'] for row in snapshot['quotes'].values())
    if oldest < (now - timedelta(minutes=3)).strftime('%Y-%m-%d %H:%M:%S'):
        return '报价可能滞后'
    return '交易所快照 · 可能延迟'


def _recent(snapshot, now, active):
    fetched = datetime.fromisoformat(snapshot['fetched_at'])
    if active:
        return now - fetched < timedelta(seconds=INTERVAL_MS / 1000)
    # Do not hold a pre-close cache for hours across the lunch or closing boundary.
    if now.weekday() < 5:
        for end in (time(15), time(11, 30)):
            if fetched < datetime.combine(now.date(), end, SHANGHAI) <= now:
                return False
    return now - fetched < timedelta(hours=6)


def refresh_equities(*, force=False, now=None, transport=None):
    """Call on a worker. Return (verified snapshot or None, display status).

    Prices and changes are CNY/share. change_pct is a percentage number, e.g. -0.47
    means -0.47%. All as_of timestamps are exchange times in Beijing time.
    """
    start = now or datetime.now(SHANGHAI)
    current = load_equities(now=start)
    if not _LOCK.acquire(blocking=False):
        return current, '正在检查报价'
    try:
        active = _polling_window(start)
        if not force:
            until, message = _retry.get(EQUITY_ROOT, (start, ''))
            if start < until:
                return current, message
            if current and _recent(current, start, active):
                return current, _status(current, start, active)
        try:
            quotes = asyncio.run(_download(start, active, current and not force, transport))
            if quotes is None:
                return current, '休市 · 沿用缓存'
            fetched = now or datetime.now(SHANGHAI)
            batch = {'source': SOURCE, 'fetched_at': fetched.isoformat(timespec='seconds'),
                     'date': next(iter(quotes.values()))['as_of'][:10], 'quotes': quotes}
            _validate(batch, fetched)
            if current and any(q['as_of'] < current['quotes'][c]['as_of'] for c, q in quotes.items()):
                raise ValueError('报价早于本地缓存')
            _save(batch)
        except (httpx.TimeoutException, TimeoutError):
            reason = '报价请求超时'
        except httpx.HTTPError:
            reason = '交易所访问失败'
        except (ValueError, KeyError, TypeError, OverflowError):
            reason = '六家公司报价未通过校验'
        except OSError:
            reason = '报价保存失败'
        else:
            _retry.pop(EQUITY_ROOT, None)
            return batch, _status(batch, fetched, active)
        message = reason + (' · 沿用缓存' if current else ' · 暂无缓存')
        _retry[EQUITY_ROOT] = (start + timedelta(minutes=2 if active else 15), message)
        return current, message
    finally:
        _LOCK.release()
