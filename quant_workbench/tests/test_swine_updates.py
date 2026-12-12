"""Controlled feed fixtures. Never use live credentials or a workstation cache."""
from datetime import date
from types import SimpleNamespace

import httpx
import pytest

from quant_workbench_app import swine_updates as api
from quant_workbench_app.live_data import LiveData

DAY = date(2026, 12, 8)
URL = api.WEEKLY + '202612/t20261208_1234567.htm'
REPORT = '日期：2026-12-08 全国500个县 采集日为12月3日\n' + '\n'.join(
    f'全国{k}平均价格10.00元/公斤，比前一周下跌0.5%' for k in api.WEEK_ITEMS)


def sample():
    return dict(api.weekly_data(REPORT, URL, DAY), checked_at='2026-12-08T10:00:00+08:00')


def test_weekly_status_units_period():
    report = api.weekly_data(REPORT.replace('比前一周下跌0.5%', '与前一周持平', 1), URL, DAY)
    assert report['observed'] == '2026-12-03'
    assert report['items']['生猪']['change_pct'] == 0
    assert report['items']['玉米']['change_pct'] == -.5
    assert api.valid('industry', sample(), DAY)
    for wrong in ('元/公斤', '豆粕', '500个县'):
        with pytest.raises(api.SourceError):
            api.weekly_data(REPORT.replace(wrong, ''), URL, DAY)
    assert not api.valid('industry', dict(sample(), url='https://example.com/'), DAY)
    assert not api.valid('industry', dict(sample(), history={'2026-11': sample()}), DAY)


def test_check_failure_retains_verified_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(api, 'ROOT', tmp_path)
    monkeypatch.setitem(api.GETTERS, 'industry', lambda *_: sample())
    first, _ = api.refresh_update('industry')
    assert first and first == api.load_update('industry')
    for bad in (dict(sample(), date='2026-12-07'), dict(sample(), items={})):
        monkeypatch.setitem(api.GETTERS, 'industry', lambda *_, payload=bad: payload)
        assert api.refresh_update('industry')[0] is None
        assert first == api.load_update('industry')


def test_multi_company_filing_search_checks_dates_codes_and_pdf_hosts():
    row = {'secCode': '002714', 'adjunctUrl': 'finalpage/2026-12-08/1.PDF', 'announcementTitle': '<em>销售</em>'}

    def dispatch(req):
        assert str(req.url) == api.FILINGS
        return httpx.Response(200, json={'announcements': [row, row, dict(row, secCode='000000'),
            dict(row, adjunctUrl='https://bad.invalid/1.pdf'), dict(row, adjunctUrl='finalpage/2026-12-09/2.PDF')],
            'totalAnnouncement': 5})

    with httpx.Client(transport=httpx.MockTransport(dispatch)) as client:
        docs = api.get_filings(client, DAY, None)
    assert len(docs['items']) == 1
    assert docs['items'][0]['code'] == '002714.SZ'
    assert docs['items'][0]['title'] == '销售'
    assert api.valid('filings', dict(docs, checked_at=DAY.isoformat()), DAY)


def test_valuation_batch_one_close_date_and_no_credentials(monkeypatch):
    import json

    monkeypatch.setattr(api, 'basic_token', lambda: 'fixture-only')
    dates = dict.fromkeys(api.ORGS, '20261208')

    def dispatch(req):
        assert req.url.host == 'api.tushare.pro'
        code = json.loads(req.content)['params']['ts_code']
        return httpx.Response(200, json={'code': 0, 'data': {
            'fields': list(api.BASIC), 'items': [[code, dates[code], 12, 2, None, 37800]]}})

    with httpx.Client(transport=httpx.MockTransport(dispatch)) as client:
        values = api.get_valuation(client, DAY, None)
        assert api.valid('valuation', dict(values, checked_at=DAY.isoformat()), DAY)
        assert 'fixture-only' not in json.dumps(values)
        assert api.get_valuation(client, DAY, values) == values
        dates['002714.SZ'] = '20261207'
        with pytest.raises(api.SourceError):
            api.get_valuation(client, DAY, None)


def test_worker_results_reschedule_independently_and_keep_last_good(monkeypatch):
    root = SimpleNamespace(track_market=False, after=lambda delay, *args: delay)
    live = LiveData(root)
    root.track_market = True
    called = []
    monkeypatch.setattr(live, 'render', lambda: None)
    monkeypatch.setattr(live, 'publish', called.append)
    live.busy.update(['equities', 'valuation', 'industry'])
    live.data['valuation'] = {'date': '2026-12-07'}
    live.results.put(('equities', {'date': '2026-12-08'}, '已核对'))
    live.results.put(('valuation', None, '访问失败'))
    live.results.put(('industry', sample(), '已核对'))
    live.receive()
    assert live.data['valuation']['date'] == '2026-12-07'
    assert called == ['equities', 'industry']
    assert live.jobs == {'equities': 60000, 'valuation': 1800000, 'industry': 10800000}
    assert not live.busy and live.poll is None
