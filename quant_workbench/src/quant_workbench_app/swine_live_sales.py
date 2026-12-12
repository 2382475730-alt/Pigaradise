"""Extract the monthly columns of six issuers' CNInfo sales bulletins.

The original PDF and its parsed observation are append-only. Different product
definitions stay attached to each company; no historical model data is used.
"""
import json
import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
from io import BytesIO

import httpx
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from .swine_market_quotes import SHANGHAI, atomic_write
from .swine_updates import DOC, NAMES, ROOT

SALES_ROOT = ROOT / 'sales'
FIRST_MONTH = '2026-10'
PARSER_VERSION = 2
TITLE = re.compile(
    r'(\d{4})年(0?[1-9]|1[0-2])月份?'
    r'(?:(?:商品猪|生猪|养殖业务)?销售(?:情况)?简报|(?:生猪|养殖)业务主要经营数据公告)'
    r'(?:\((?:更正后|修订稿|更新后)\))?$')
HEADERS = {
    '002714.SZ': '商品猪销量商品猪销售收入商品猪价格(万头)(亿元)(元/公斤)',
    '603477.SH': '商品肥猪销售量商品肥猪销售收入商品肥猪销价(万头)(亿元)(元/公斤)',
    '605296.SH': '商品猪销量(万头)商品猪销售收入(亿元)商品猪销售均价(元/公斤)',
    '001201.SZ': '生猪销售数量生猪销售收入商品猪价格(万头)(亿元)(元/公斤)',
    '600975.SH': '生猪销量(万头)商品猪销量(万头)商品猪销价(元/公斤)',
    '002124.SZ': '销售数量(万头)销售收入(万元)商品肥猪均价(元/公斤)',
}
MAX_SIZE = 4 * 1024 * 1024
MISSING = '月表格式待核，见原文'


def _flat(text):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', text))


def _document(row):
    """Reject untrusted hosts, unexpected issuers, future dates and cumulative titles."""
    if row['code'] not in NAMES:
        return None
    title = TITLE.search(_flat(row['title']))
    if not title:
        return None
    period = f'{title[1]}-{int(title[2]):02d}'
    day = date.fromisoformat(row['date'])
    if (day.isoformat() != row['date'] or not FIRST_MONTH <= period <= row['date'][:7]
            or day > datetime.now(SHANGHAI).date()):
        return None
    url = re.fullmatch(re.escape(DOC + 'finalpage/' + row['date'] + '/') + r'(\d{6,20})\.(?:pdf|PDF)', row['url'])
    return (period, row['date'], url[1]) if url else None


def _columns(code, year, month, text):
    # Two issuers print the year in the title rather than in every table row.
    prefix = (rf'0?{month}' if code == '002124.SZ' else rf'0?{month}\s*月' if code == '600975.SH'
              else rf'{year}\s*年\s*0?{month}\s*月')
    values = []
    for line in text.splitlines():
        match = re.fullmatch(prefix + r'\s+(.+)', line.strip())
        if not match:
            continue
        cells = match[1].split()
        if len(cells) == 5 and all(re.fullmatch(r'(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?|[-—/]+', s) for s in cells):
            values.append([Decimal(s.replace(',', '')) if s[0].isdigit() else None for s in cells])
    if len(values) > 1:
        raise ValueError('当月行不唯一')
    return values[0] if values else None


def _scope(code, flat):
    if code == '603477.SH':
        return '仅商品肥猪'
    if code == '002124.SZ':
        units = '控股子公司' if '仅包括公司控股子公司' in flat else '商品猪'
        return units + ('含仔猪' if '其中仔猪销售' in flat else '') + '，价为商品肥猪'
    if code in ('600975.SH', '001201.SZ'):
        internal = '含内部销售' if re.search(r'其中向(?:控股|全资)子公司', flat) else ''
        return '生猪总量' + internal + '，价为商品猪'
    return '商品猪，含内部屠宰销售' if '向集团内部屠宰企业销售商品猪' in flat else '商品猪'


def _monthly_row(code, period, text):
    text = unicodedata.normalize('NFKC', text)
    flat = _flat(text)
    year, month = map(int, period.split('-'))
    if (f'证券代码:{code[:6]}' not in flat[:220] or f'证券简称:{NAMES[code]}' not in flat[:220]
            or not re.search(rf'{year}年0?{month}月份?(?:养殖业务|生猪|商品猪|销售)', flat[:220])):
        raise ValueError('公告代码、简称或期间不符')
    marker = '当期累计当期累计当期' + str(year) if code == '002124.SZ' else '当月累计当月累计'
    if code not in ('002124.SZ', '600975.SH'):
        marker += '当月'
    columns = _columns(code, year, month, text)
    if HEADERS[code] + marker not in flat or columns is None:
        return {'volume': None, 'price': None, 'revenue': None, 'scope': MISSING}
    volume, total, other, other_total, price = columns
    if any(v is not None and t is not None and v > t for v, t in ((volume, total), (other, other_total))):
        raise ValueError('当月值超过累计值')
    if code == '600975.SH':
        # The middle pair of columns counts market hogs, not revenue.
        if other is not None and volume is not None and other > volume:
            raise ValueError('商品猪销量超过生猪总量')
        revenue = None
    elif code == '002124.SZ':
        revenue = None if other is None else other / 10000
    else:
        revenue = other
    # Compare independent headline values where quoted. Exclude year-to-date rows.
    summary = flat.split(HEADERS[code])[0]
    checks = [(rf'{year}年0?{month}月份?,?(?:公司)?(?:共)?销售(?:生猪|商品猪)(?:数量)?([\d.,]+)万头', volume)]
    if code != '600975.SH':
        checks.extend([(r'(?:商品猪销售均价|商品肥猪均价为)([\d.]+)元/公斤', price),
                       (r'销售收入([\d.,]+)(?:亿元|万元)', other)])
    for pattern, value in checks:
        match = re.search(pattern, summary)
        if match and value is not None and Decimal(match[1].replace(',', '')) != value:
            raise ValueError('当月表格与正文不一致')
    if ((price is not None and not 0 < price < 1000) or
            any(v is not None and not 0 <= v < 10000 for v in (volume, revenue))):
        raise ValueError('月报数值超出核验范围')
    return {'volume': float(volume) if volume is not None else None,
            'price': float(price) if price is not None else None,
            'revenue': float(revenue) if revenue is not None else None,
            'scope': _scope(code, flat)}


def _extract(raw):
    reader = PdfReader(BytesIO(raw))
    if not 1 <= len(reader.pages) <= 6:
        raise ValueError('简报页数异常')
    return '\n'.join(page.extract_text() for page in reader.pages)


def _get_pdf(client, doc_id, url):
    for path in SALES_ROOT.glob(f'{doc_id}-*.pdf'):
        if path.stat().st_size <= MAX_SIZE:
            raw = path.read_bytes()
            if path.name == f'{doc_id}-{sha256(raw).hexdigest()}.pdf':
                return raw
    body = bytearray()
    with client.stream('GET', url) as response:
        response.raise_for_status()
        for chunk in response.iter_bytes():
            body.extend(chunk)
            if len(body) > MAX_SIZE:
                raise ValueError('简报文件过大')
    if not body.startswith(b'%PDF-'):
        raise ValueError('未取得 PDF 原件')
    return bytes(body)


def _archive(client, row, key):
    period, issued, doc_id = key
    code = row['code']
    raw = _get_pdf(client, doc_id, row['url'])
    values = _monthly_row(code, period, _extract(raw))
    digest = sha256(raw).hexdigest()
    record = {**values, 'code': code, 'title': row['title'], 'period': period, 'parser_version': PARSER_VERSION,
              'date': issued, 'url': row['url'], 'sha256': digest,
              'checked_at': datetime.now(SHANGHAI).isoformat(timespec='seconds')}
    folder = SALES_ROOT / code
    folder.mkdir(parents=True, exist_ok=True)
    pdf = SALES_ROOT / f'{doc_id}-{digest}.pdf'
    if not pdf.exists() or pdf.read_bytes() != raw:
        # Repair only a broken content-addressed file with its original bytes.
        atomic_write(pdf, raw)
    payload = json.dumps(record, ensure_ascii=False, allow_nan=False).encode()
    index = folder / f'{period}_{issued}_{doc_id}_{sha256(payload).hexdigest()}.json'
    if not index.exists() or index.read_bytes() != payload:
        atomic_write(index, payload)
    return record


def _cached(code):
    """Newest verified revision of each month, in descending reporting order."""
    seen = set()
    for path in sorted((SALES_ROOT / code).glob('*.json'), reverse=True):
        if path.name[:7] in seen:
            continue
        try:
            data = path.read_bytes()
            record = json.loads(data)
            key = _document(record)
            if (not key or record['code'] != code or record['period'] != key[0]
                    or record.get('parser_version') != PARSER_VERSION):
                continue
            if path.name != '_'.join(key) + '_' + sha256(data).hexdigest() + '.json':
                continue
            checked = datetime.fromisoformat(record['checked_at'])
            if not date.fromisoformat(record['date']) <= checked.date() <= datetime.now(SHANGHAI).date():
                continue
            if not re.fullmatch('[0-9a-f]{64}', record['sha256']):
                continue
            pdf = SALES_ROOT / f"{key[2]}-{record['sha256']}.pdf"
            if pdf.stat().st_size <= MAX_SIZE and sha256(pdf.read_bytes()).hexdigest() == record['sha256']:
                seen.add(key[0])
                yield record
        except (OSError, TypeError, ValueError, KeyError):
            continue


def load_history():
    """All archived observations from October 2026, without filling missing months."""
    return {code: list(_cached(code))[::-1] for code in NAMES}


def _snapshot(items):
    if not items:
        return None
    return {'date': max(r['date'] for r in items.values()),
            'checked_at': max(r['checked_at'] for r in items.values()), 'items': items}


def load_sales():
    return _snapshot({code: row for code in NAMES if (row := next(_cached(code), None)) is not None})


def refresh_sales(filings):
    """Backfill newly visible months without overwriting a more recent observation."""
    history = load_history()
    items = {code: rows[-1] for code, rows in history.items() if rows}
    if not isinstance(filings, dict) or not isinstance(filings.get('items'), list):
        return _snapshot(items), '沿用销售简报缓存' if items else '暂无可核对的销售简报'
    stored = {(code, r['period']): r for code, rows in history.items() for r in rows}
    latest = {}
    for row in filings['items']:
        try:
            key = _document(row)
            if not key:
                continue
            group = (row['code'], key[0])
            if group not in latest or key > latest[group][0]:
                latest[group] = (key, row)
        except (KeyError, TypeError, ValueError):
            continue
    pending = [(key, row) for group, (key, row) in latest.items()
               if group not in stored or key > _document(stored[group])]
    failures = set()
    if pending:
        with httpx.Client(timeout=httpx.Timeout(6, connect=3), trust_env=False, follow_redirects=False) as client:
            for key, row in pending:
                try:
                    record = _archive(client, row, key)
                    code = row['code']
                    stored[code, key[0]] = record
                    if code not in items or record['period'] >= items[code]['period']:
                        items[code] = record
                except (httpx.HTTPError, OSError, ValueError, TypeError, KeyError, IndexError, PyPdfError, ArithmeticError):
                    failures.add((row['code'], key[0]))
    failures.update(group for group, r in stored.items() if r['scope'] == MISSING)
    status = f'{len(failures)} 份月报待核' if failures else f'已核对 {len(items)} 家销售简报'
    return _snapshot(items), status if items else '暂无可核对的销售简报'
