"""Synthetic network responses; tests must not contact the exchanges."""
from datetime import datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest

from quant_workbench_app import swine_live_equities as live
from quant_workbench_app.swine_data import UNIVERSE


def stamp(value):
    return datetime.fromisoformat(value).replace(tzinfo=live.SHANGHAI)


@pytest.fixture
def feed(tmp_path, monkeypatch):
    monkeypatch.setattr(live, 'EQUITY_ROOT', tmp_path / 'swine_live_equities')
    monkeypatch.setattr(live, '_calendar', {})
    monkeypatch.setattr(live, '_retry', {})
    state = SimpleNamespace(now=stamp('2026-12-11 10:00:01'), holiday=False, calls=[],
                            offline=False, mutate=lambda code, payload: None)

    def source(request):
        url = str(request.url)
        assert request.method == 'GET' and request.url.scheme == 'https'
        assert not any(h in request.headers for h in ('authorization', 'cookie', 'proxy-authorization'))
        state.calls.append(url)
        if state.offline:
            raise httpx.ReadTimeout('example', request=request)
        if url == live.CALENDAR + '2026-12':
            return httpx.Response(200, json={'data': [{'jyrq': state.now.date().isoformat(),
                                                     'jybz': '0' if state.holiday else '1'}]})
        code = next(c for c in live.NAMES if live._url(c) == url)
        if code.endswith('.SH'):
            payload = {'code': code[:6], 'date': 20261211, 'time': 95959,
                       'snap': [code[:6], live.NAMES[code], 17.24, 17.26, .02, .12]}
        else:
            payload = {'code': '0', 'data': {'code': code[:6], 'name': live.NAMES[code],
                                              'marketTime': '2026-12-11 09:59:58', 'close': '44.57',
                                              'now': '44.36', 'delta': '-0.21', 'deltaPercent': '-0.47'}}
        state.mutate(code, payload)
        return httpx.Response(200, json=payload)

    state.refresh = lambda force=False: live.refresh_equities(
        force=force, now=state.now, transport=httpx.MockTransport(source))
    return state


def test_verified_batch_roundtrip_and_exact_percent_units(feed):
    snapshot, status = feed.refresh()
    assert set(snapshot['quotes']) == set(UNIVERSE['core'])
    assert snapshot['source'] == '沪深交易所'
    assert '可能延迟' in status and '实时' not in status
    assert snapshot['date'] == '2026-12-11'
    assert snapshot['fetched_at'] == feed.now.isoformat()
    sh, sz = snapshot['quotes']['603477.SH'], snapshot['quotes']['002714.SZ']
    assert (sh['exchange'], sh['price'], sh['change_pct']) == ('上交所', 17.26, .12)
    assert (sz['exchange'], sz['price'], sz['change_pct']) == ('深交所', 44.36, -.47)
    assert sz['prev_close'] == 44.57 and sz['change'] == -.21
    assert sh['as_of'] == '2026-12-11 09:59:59' and sz['as_of'] == '2026-12-11 09:59:58'
    assert all(q['url'] == live._url(c) for c, q in snapshot['quotes'].items())
    assert live.load_equities(now=feed.now) == snapshot
    assert live.load_equities(now=feed.now - timedelta(minutes=1)) is None
    feed.now += timedelta(seconds=59)
    assert feed.refresh()[0] == snapshot and len(feed.calls) == 7
    feed.now += timedelta(seconds=1)
    feed.refresh()
    assert len(feed.calls) == 13  # The trading calendar is shared within the day.


@pytest.mark.parametrize(('field', 'value'), [
    ('code', '600975'), ('name', '其他公司'), ('now', None), ('now', 0), ('now', float('inf')),
    ('delta', '-0.02'), ('deltaPercent', '0.47'), ('close', '0'), ('deltaPercent', None),
    ('marketTime', '2026-12-09 09:59:59'), ('marketTime', '2026-12-11 10:30:00'),
])
def test_reject_bad_single_quote_and_keep_previous_batch(feed, field, value):
    snapshot, _ = feed.refresh()

    def change(code, data):
        if code == '002714.SZ':
            data['data'][field] = value

    feed.mutate = change
    current, status = feed.refresh(force=True)
    assert current == snapshot and '校验' in status and '缓存' in status
    assert len(list(live.EQUITY_ROOT.glob('*/*.json'))) == 1


def test_older_batch_and_corrupt_cache_do_not_replace_valid_quotes(feed):
    first, _ = feed.refresh()
    feed.now += timedelta(minutes=1)
    second, _ = feed.refresh()
    older, newer = sorted(live.EQUITY_ROOT.glob('*/*.json'))
    assert first != second

    def rewind(code, payload):
        if code.endswith('.SH'):
            payload['time'] = 95955

    feed.mutate = rewind
    assert feed.refresh(force=True)[0] == second
    newer.write_bytes(newer.read_bytes().replace(b'17.26', b'77.26'))
    assert live.load_equities(now=feed.now) == first
    older.write_bytes(b'{')
    assert live.load_equities(now=feed.now) is None


def test_timeout_and_failure_backoff(feed):
    feed.offline = True
    snapshot, status = feed.refresh()
    assert snapshot is None and '超时' in status
    assert not live.EQUITY_ROOT.exists()
    count = len(feed.calls)
    feed.offline = False
    assert feed.refresh() == (None, status) and len(feed.calls) == count
    snapshot, _ = feed.refresh(force=True)
    assert snapshot
    feed.offline = True
    current, status = feed.refresh(force=True)
    assert snapshot == current and '缓存' in status and '超时' in status


def test_off_hours_cache_holiday_and_manual_checks(feed):
    feed.now = stamp('2026-12-12 11:00:00')
    snapshot, status = feed.refresh()
    assert '非交易时段' in status and len(feed.calls) == 6
    feed.now += timedelta(hours=1)
    assert feed.refresh()[0] == snapshot and len(feed.calls) == 6
    feed.refresh(force=True)
    assert len(feed.calls) == 12
    feed.now = stamp('2026-12-14 10:00:00')
    feed.holiday = True
    assert '休市' in feed.refresh()[1]
    assert len(feed.calls) == 13
    feed.now += timedelta(minutes=2)
    assert '休市' in feed.refresh()[1] and len(feed.calls) == 13


def test_lunch_and_close_recheck_when_intraday_cache_is_old(feed):
    feed.refresh()
    feed.now = stamp('2026-12-11 11:32:00')
    feed.refresh()
    assert len(feed.calls) == 13
    feed.now = stamp('2026-12-11 15:03:00')
    feed.refresh()
    assert len(feed.calls) == 19
