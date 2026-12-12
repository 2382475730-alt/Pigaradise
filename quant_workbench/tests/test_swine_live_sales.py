"""Synthetic issuer tables and a mock CNInfo client. No live downloads."""
import httpx
import pytest

from quant_workbench_app import swine_live_sales as sales

PERIOD = '2026-11'
TITLE = '2026年11月份销售简报'


def text(code, body):
    return f'证券代码：{code[:6]} 证券简称：{sales.NAMES[code]}\n{TITLE}\n{body}'


@pytest.mark.parametrize(('code', 'header', 'scope'), [
    ('002714.SZ', '商品猪销量 商品猪销售收入 商品猪价格\n（万头）（亿元）（元/公斤）', '商品猪'),
    ('603477.SH', '商品肥猪销售量 商品肥猪销售收入 商品肥猪销价\n（万头）（亿元）（元/公斤）', '商品肥猪'),
    ('605296.SH', '商品猪销量（万头） 商品猪销售收入（亿元） 商品猪销售均价（元/公斤）', '商品猪'),
    ('001201.SZ', '生猪销售数量 生猪销售收入 商品猪价格 （万头）（亿元）（元/公斤）', '价为商品猪'),
])
def test_reject_cumulative_or_last_year_columns(code, header, scope):
    sample = text(code, header + '\n当月 累计 当月 累计 当月\n'
                  '2025年11月 10.01 100.11 1.05 9.31 12.53\n'
                  '2026 年 10 月 525.1 5,300.8 60.20 826.61 9.84\n'
                  '2026 年 11 月 555.9 5,856.7 60.12 886.73 8.99')
    row = sales._monthly_row(code, PERIOD, sample)
    assert (row['volume'], row['revenue'], row['price']) == (555.9, 60.12, 8.99)
    assert scope in row['scope']
    missing = sales._monthly_row(code, PERIOD, sample.replace('60.12', '—'))
    assert missing['revenue'] is None
    unknown_units = sales._monthly_row(code, PERIOD, sample.replace('亿元', '万元'))
    assert all(unknown_units[field] is None for field in ('volume', 'revenue', 'price'))


def test_tianbang_units_and_specific_fattened_hog_price():
    code = '002124.SZ'
    sample = text(code, '公司2026年11月份销售商品猪58.32万头（其中仔猪销售9万头），销售收入42,110.10万元，'
                  '销售均价8.19元/公斤（商品肥猪均价为8.38元/公斤）。仅包括公司控股子公司。\n'
                  '年份 月份 销售数量（万头） 销售收入（万元） 商品肥猪均价（元/公斤）\n'
                  '当期 累计 当期 累计 当期\n2026\n11 58.32 689.13 42,110.10 565,667.33 8.38')
    row = sales._monthly_row(code, PERIOD, sample)
    assert (row['volume'], row['price'], row['revenue']) == (58.32, 8.38, 4.21101)
    assert '仔猪' in row['scope'] and '控股' in row['scope']
    with pytest.raises(ValueError):
        sales._monthly_row(code, PERIOD, sample.replace('均价为8.38', '均价为8.20'))


def test_new_wufeng_preserves_missing_revenue_and_validates_volume():
    code = '600975.SH'
    sample = text(code, '生猪销量（万头） 商品猪销量（万头） 商品猪销价（元/公斤）当月 累计 当月 累计\n'
                  '11 月 40.25 500.01 23.60 270.00 8.75')
    row = sales._monthly_row(code, PERIOD, sample)
    assert row['volume'] == 40.25 and row['price'] == 8.75 and row['revenue'] is None
    with pytest.raises(ValueError):
        sales._monthly_row(code, PERIOD, sample.replace('23.60', '50.22'))
    with pytest.raises(ValueError):
        sales._monthly_row(code, '2026-10', sample)
    with pytest.raises(ValueError):
        sales._monthly_row('002714.SZ', PERIOD, sample)


def test_caching_new_revisions_source_validation_and_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(sales, 'SALES_ROOT', tmp_path / 'sales')
    code = '002714.SZ'
    day = '2026-12-08'
    url = f'{sales.DOC}finalpage/{day}/1225711881.PDF'
    record = {'date': day, 'code': code, 'title': TITLE, 'url': url}
    calls = []

    def respond(request):
        calls.append(str(request.url))
        return httpx.Response(200, content=b'%PDF-' + request.url.path.encode())

    client = httpx.Client
    monkeypatch.setattr(sales.httpx, 'Client', lambda **kw: client(transport=httpx.MockTransport(respond), **kw))
    sample = text(code, '商品猪销量 商品猪销售收入 商品猪价格（万头）（亿元）（元/公斤）\n'
                  '当月 累计 当月 累计 当月\n2026年11月 4 11 2 10 8')
    monkeypatch.setattr(sales, '_extract', lambda raw: sample)
    bad = [{**record, 'url': 'https://example.org/bogus.pdf'}, {**record, 'title': '2026年11月担保情况公告'},
           {**record, 'code': '000000.SZ'}, {**record, 'date': '2026-12-09'}]
    assert sales.refresh_sales({'items': bad})[0] is None and not calls
    filings = {'items': [record, *bad]}
    snapshot, status = sales.refresh_sales(filings)
    assert snapshot == sales.load_sales() and snapshot['date'] == day and '已核对' in status
    assert snapshot['items'][code]['url'] == url
    assert sales.refresh_sales(filings)[0] == snapshot
    assert sales.refresh_sales(None)[0] == snapshot
    assert calls == [url]
    corrected = {**record, 'title': TITLE + '（更正后）', 'url': url.replace('1881', '1882')}
    current, _ = sales.refresh_sales({'items': [corrected, record]})
    assert calls == [url, corrected['url']]
    assert current['items'][code]['url'] == corrected['url']
    assert sales.refresh_sales(filings)[0] == current  # Never roll back an issuer.
    assert len(calls) == 2
    next(sales.SALES_ROOT.glob('1225711882-*.pdf')).write_bytes(b'truncated')
    assert sales.load_sales() == snapshot
    updated, _ = sales.refresh_sales({'items': [corrected]})
    assert sales.load_sales() == updated
    assert updated['items'][code]['url'] == corrected['url']


def test_late_month_backfill_revision_and_missing_price(tmp_path, monkeypatch):
    monkeypatch.setattr(sales, 'SALES_ROOT', tmp_path / 'sales')
    code = '001201.SZ'
    calls = []
    bodies = {}

    def filing(month, doc_id, price, unit):
        day = f'2026-{month + 1:02d}-08'
        title = f'2026年{month}月份生猪销售简报'
        url = f'{sales.DOC}finalpage/{day}/{doc_id}.PDF'
        body = (f'证券代码：001201 证券简称：东瑞股份\n{title}\n其中向{unit}子公司销售生猪\n'
                '生猪销售数量 生猪销售收入 商品猪价格 （万头）（亿元）（元/公斤）\n'
                f'当月 累计 当月 累计 当月\n2026年{month}月 10 120 5 60 {price}')
        bodies[url] = b'%PDF-' + body.encode()
        return {'date': day, 'code': code, 'title': title, 'url': url}

    def respond(request):
        calls.append(str(request.url))
        return httpx.Response(200, content=bodies[str(request.url)])

    client = httpx.Client
    monkeypatch.setattr(sales.httpx, 'Client', lambda **kw: client(transport=httpx.MockTransport(respond), **kw))
    monkeypatch.setattr(sales, '_extract', lambda raw: raw[5:].decode())
    september = filing(9, 100001, '12.02', '全资')
    october = filing(10, 100002, '11.09', '全资')
    revision = filing(10, 100003, '11.12', '全资')
    november = filing(11, 100004, '10.01', '控股')
    snapshot, _ = sales.refresh_sales({'items': [september, november]})
    filings = {'items': [revision, november, october]}
    assert sales.refresh_sales(filings)[0] == snapshot
    assert sales.load_sales() == snapshot
    rows = sales.load_history()[code]
    assert [(r['period'], r['price']) for r in rows] == [('2026-10', 11.12), ('2026-11', 10.01)]
    assert all('含内部销售' in r['scope'] for r in rows)
    assert sales.refresh_sales(filings)[0] == snapshot
    assert calls == [november['url'], revision['url']]
    unavailable = filing(10, 100005, '—', '全资')
    assert sales.refresh_sales({'items': [unavailable]})[0] == snapshot
    assert sales.refresh_sales(filings)[0] == snapshot
    assert sales.load_history()[code][0]['price'] is None
    assert len(list((sales.SALES_ROOT / code).glob('2026-10*.json'))) == 2
    assert calls == [november['url'], revision['url'], unavailable['url']]
