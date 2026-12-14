"""Derive like-for-like province comparisons without rewriting archived snapshots."""
import csv
import json
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from statistics import fmean

from . import swine_market_quotes as market
from .swine_quote_table import QuoteTable


def monthly_reference(raw, day, prices):
    """Accept the separate monthly columns only for a dated, reconciled full sample."""
    parser = QuoteTable()
    parser.feed(raw.decode('utf8'))
    current = date.fromisoformat(day)
    previous_month = current.replace(day=1) - timedelta(days=1)
    for table in parser.tables:
        if not table or table[0][:2] != ['省市', day] or table[0][3:] != ['较昨日涨跌', '较上月涨跌']:
            continue
        reference = date.fromisoformat(table[0][2])
        if reference.replace(day=1) != previous_month.replace(day=1):
            continue
        result = {}
        for name, price, old, _, delta in table[1:]:
            value, previous, change = map(Decimal, (price, old, delta))
            if not all(n.is_finite() for n in (value, previous, change)) or previous <= 0:
                return None
            if name in result or name not in prices or float(value) != prices[name]['price']:
                return None
            if value - previous != change:
                return None
            result[name] = float(change)
        if result.keys() == prices.keys():
            return reference.isoformat(), result
    return None


def _monthly(snapshot, item):
    # Legacy two-series archives predate the four-series folders.
    root = market.MARKET_ROOT / snapshot['date']
    if len(snapshot['quotes']) == 2:
        root = market.PROJECT / market.SETTINGS.get('swine_provincial_quotes_root', '')
    try:
        raw = (root / item['archive']).read_bytes()
        if sha256(raw).hexdigest() == item['sha256']:
            return monthly_reference(raw, snapshot['date'], item['prices'])
    except (OSError, ValueError, KeyError, InvalidOperation):
        pass
    return None


def compare_market(snapshot):
    products = {}
    for key, item in (snapshot or {}).get('quotes', {}).items():
        reference, changes = _monthly(snapshot, item) or (None, {})
        rows = {name: dict(row, month_change=changes.get(name))
                for name, row in item['prices'].items()}
        if not rows:
            continue
        products[key] = {
            'label': item['label'], 'unit': item.get('unit') or snapshot['unit'], 'rows': rows,
            'url': item['url'], 'reference': reference,
            'price': fmean(row['price'] for row in rows.values()),
            'day_change': fmean(row['day_change'] for row in rows.values()),
            'month_change': fmean(changes.values()) if changes else None,
        }
    return products


def ordered_changes(product, field):
    rows = [(name, row[field]) for name, row in product['rows'].items() if row[field] is not None]
    return sorted(rows, key=lambda item: -item[1])


def price_input(value):
    """Two decimals keep strict cost bounds mathematically meaningful after display."""
    if not isinstance(value, str) or not re.fullmatch(r'(?:[0-9]{1,3}(?:\.[0-9]{0,2})?|\.[0-9]{1,2})', value.strip()):
        return None
    try:
        parsed = Decimal(value.strip())
        if parsed.is_finite() and 0 < parsed <= 999 and parsed == parsed.quantize(Decimal('0.01')):
            return parsed
    except InvalidOperation:
        pass
    return None


def difference(price, cost):
    if price is None or not cost:
        return '—'
    qualifier = {'strict_upper': '＞', 'upper': '≥', 'approximate': '约',
                 'reported': ''}.get(cost['qualifier'])
    if qualifier is None:
        return '—'
    gap = price - Decimal(str(cost['value']))
    return f'{qualifier}{gap:+.2f}' if gap else qualifier + '0.00'


def latest_sale(records):
    """Select the issuer's latest period first, even if its price is unavailable."""
    row = max(records, key=lambda r: (r['month'], r.get('publication') or ''), default={})
    return {
        'price': price_input(str(row.get('price_per_kg'))),
        'period': row.get('month'), 'date': row.get('publication'),
        'basis': '公司销售简报', 'scope': row.get('scope'),
        'url': row.get('url') or row.get('source'),
    }


def export_comparison(folder, snapshot, products, companies, comparisons, cost_text):
    if snapshot:
        (folder / 'market_snapshot.json').write_text(
            json.dumps(snapshot, ensure_ascii=False, indent=2), encoding='utf8')
        with (folder / 'provincial_quotes.csv').open('w', newline='', encoding='utf-8-sig') as stream:
            writer = csv.writer(stream)
            writer.writerow(['报价日', '品种', '地区', '单位', '报价', '日涨跌', '上月对照日', '较上月涨跌', '原表'])
            for product in products.values():
                for name, row in product['rows'].items():
                    writer.writerow([snapshot['date'], product['label'], name, product['unit'],
                                     row['price'], row['day_change'], product['reference'],
                                     row['month_change'], product['url']])
    with (folder / 'cost_scenario.csv').open('w', newline='', encoding='utf-8-sig') as stream:
        writer = csv.writer(stream)
        writer.writerow(['公司', '完全成本/元每公斤', '成本期间', '成本口径', '售价/元每公斤', '售价来源',
                         '销售月', '披露日或报价日', '售价口径', '售价原文', '成本披露日', '成本披露原文', '售价减成本/元每公斤（非实际利润）'])
        for company in companies:
            cost = company['cost']
            sale = comparisons[company['code']]
            price = sale['price']
            writer.writerow([company['name'], cost_text(cost), (cost or {}).get('period'),
                             company['cost_note'], f'{price:.2f}' if price is not None else None,
                             sale['basis'], sale.get('period'), sale.get('date'), sale.get('scope'),
                             sale.get('url'), company['cost_published'], company['cost_url'], sale['gap']])
