"""UI-thread publication uses report dates, issuer scope and the selected month."""
from copy import deepcopy
from unittest.mock import Mock

import pytest

from quant_workbench_app.cycle_view import (
    ONLINE_REPORT,
    CycleViewMixin,
    _append_sales,
    _append_weeks,
    _months,
    weekly_samples,
)
from quant_workbench_app.swine_data import ROOT, read
from quant_workbench_app.swine_overview import OVERVIEW_ROOT

WEEK = {'observed': '2026-12-03', 'date': '2026-12-08',
        'items': {'生猪': {'value': 10.31}, '玉米': {'value': 2.39}, '育肥猪配合饲料': {'value': 3.34}},
        'url': 'https://xmsyj.moa.gov.cn/jcyj/202612/t20261208_6490087.htm'}
NOV = {**WEEK, 'observed': '2026-11-26', 'date': '2026-12-03',
       'items': {**WEEK['items'], '生猪': {'value': 10.26}},
       'url': 'https://xmsyj.moa.gov.cn/jcyj/202612/t20261203_6489958.htm'}
SALES = {'code': '002714.SZ', 'period': '2026-11', 'date': '2026-12-08',
         'scope': '商品猪', 'price': 8.93, 'volume': 598.9, 'revenue': 68.87,
         'title': '2026年11月份销售简报', 'url': 'https://static.cninfo.com.cn/finalpage/2026-12-08/1225711881.PDF'}


def test_cycle_reports_are_sampled_by_observation_month_without_bridging_gaps():
    snapshot = weekly_samples(read(OVERVIEW_ROOT / 'overview.json'))
    previous = deepcopy(snapshot)
    latest = _append_weeks(snapshot, WEEK)
    assert _months(latest)[-3:] == ['2026-10', '2026-11', '2026-12']
    assert '2026-11' not in latest
    assert latest['2026-12']['feed_ratio'] == pytest.approx(10.31 / 3.34)
    assert latest['2026-12']['corn_ratio'] == pytest.approx(10.31 / 2.39)
    history = {'2026-11': NOV, '2026-12': WEEK}
    updated = _append_weeks(latest, {**WEEK, 'history': history})
    assert updated['2026-11']['feed_ratio'] == pytest.approx(10.26 / 3.34)
    assert updated['2026-11']['publication'] == '2026-12-03'
    assert _append_weeks(updated, {**WEEK, 'observed': '2026-10-30'}) == updated
    assert _append_weeks(updated, {**WEEK, 'observed': '2026-11-15'}) == updated
    assert snapshot == previous
    assert _append_weeks(snapshot, {**WEEK, 'items': {'生猪': {'value': 10.31}}})['2026-12']['feed_ratio'] is None


def test_cycle_sales_filter_and_keep_original_units_and_missing_values():
    base = {}
    for r in read(ROOT / 'results/monthly_operations.json'):
        base.setdefault(r['month'], {})[r['code']] = r
    firms = base['2026-09'].keys()
    assert len(firms) == 4
    reports = {'002714.SZ': [{**SALES, 'period': '2026-09'}, {**SALES, 'period': '2026-10'}, SALES],
               '001201.SZ': [{**SALES, 'code': '001201.SZ', 'revenue': None, 'scope': '生猪总量，价为商品猪'}],
               '600975.SH': [{**SALES, 'code': '600975.SH'}], '605296.SH': [SALES]}
    previous = deepcopy(base)
    merged = _append_sales(base, reports, firms)
    assert merged['2026-09'] == base['2026-09']
    assert len(merged['2026-10']) == 1
    assert set(merged['2026-11']) == {'002714', '001201'}
    r = merged['2026-11']['002714']
    assert (r['price_per_kg'], r['volume_10k'], r['revenue_100m']) == (8.93, 598.9, 68.87)
    assert merged['2026-11']['001201']['revenue_100m'] is None
    assert merged['2026-11']['001201']['scope'] == '生猪总量，价为商品猪'
    assert base == previous


@pytest.mark.parametrize('selected,pinned', [('2026-10', False), ('2026-07', True)])
def test_updates_keep_manual_month_and_follow_latest_even_on_inactive_chart(selected, pinned):
    panel = CycleViewMixin()
    panel._weekly = weekly_samples(read(OVERVIEW_ROOT / 'overview.json'))
    panel._sales = {'2026-09': {}}
    panel._firms = {'002714': '牧原股份'}
    panel._cycle_weekly = True
    panel._cycle_periods = {True: selected, False: '2026-09'}
    panel.cycle_period = Mock()
    panel.cycle_period.get.return_value = selected
    panel.draw_cycle = Mock()
    panel.apply_cycle_updates(WEEK, {'002714.SZ': [SALES]})
    assert panel._cycle_periods == {True: selected if pinned else '2026-12', False: '2026-11'}
    if pinned:
        panel.cycle_period.set.assert_not_called()
    else:
        panel.cycle_period.set.assert_called_once_with('2026-12')
    panel.apply_cycle_updates(None, None)
    panel.apply_cycle_updates(WEEK, {'002714.SZ': [SALES]})
    panel.draw_cycle.assert_called_once()


def test_live_source_dialog_provides_the_selected_report_and_online_publication_date():
    panel = CycleViewMixin()
    panel._cycle_documents = Mock(side_effect=lambda title, note, sources: sources)
    panel._firms = {'002714': '牧原股份'}
    panel._periods = ['2026-11']
    panel.cycle_period = Mock()
    panel.cycle_period.get.return_value = '2026-11'
    panel.cycle_mode = Mock()
    panel._weekly = _append_weeks({}, NOV)
    panel._sales = _append_sales({}, {'002714.SZ': [SALES]}, panel._firms)
    for mode, record in [('feed', NOV), ('price_per_kg', SALES)]:
        panel.cycle_mode.get.return_value = mode
        source, = panel.open_cycle_sources()
        assert source[2:] == (record['date'], record['url'], None)
        assert ONLINE_REPORT.fullmatch(record['url'])
        assert not ONLINE_REPORT.fullmatch(record['url'].replace('https://', 'file:///'))


def test_default_from_before_updates_follows_latest_but_reselecting_that_month_pins_it():
    panel = CycleViewMixin()
    panel._cycle_snapshot_latest = {True: '2026-10', False: '2026-09'}
    panel._periods = ['2026-10', '2026-11', '2026-12']
    panel.cycle_period = Mock()
    panel.cycle_mode = Mock()
    panel.draw_cycle = Mock()
    panel.restore_cycle({'mode': 'feed', 'period': '2026-10'})
    panel.cycle_period.set.assert_called_once_with('')
    panel._cycle_weekly = True
    panel.cycle_period.get.return_value = '2026-10'
    panel.cycle_mode.get.return_value = 'feed'
    saved = panel.cycle_state()
    assert saved['latest'] is False
    panel.restore_cycle(saved)
    panel.cycle_period.set.assert_called_with('2026-10')
