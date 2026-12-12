"""The cycle view must not combine prices from different source weeks."""
from copy import deepcopy

import pytest

from quant_workbench_app.cycle_view import (
    SUPPLY,
    _change,
    _months,
    indexed_values,
    ratio_details,
    supply_details,
    supply_summary,
    weekly_samples,
)
from quant_workbench_app.swine_data import ROOT, read
from quant_workbench_app.swine_overview import OVERVIEW_ROOT


def test_snapshot_ratios_follow_the_overview_week_not_the_historical_model():
    data = read(OVERVIEW_ROOT / 'overview.json')
    original = deepcopy(data)
    samples = weekly_samples(data)
    assert data == original
    assert len(samples) == 58
    assert samples['2026-10']['observation_date'] == '2026-10-29'
    assert samples['2026-10']['feed_ratio'] == pytest.approx(10.41 / 3.36)
    assert samples['2026-10']['corn_ratio'] == pytest.approx(10.41 / 2.41)
    assert samples['2026-09']['corn_ratio'] == pytest.approx(11.48 / 2.45)
    assert _change(samples['2026-10']['feed_ratio'], samples['2026-09']['feed_ratio'])[0] == '-9.3%'


@pytest.mark.parametrize('field,invalid', [('source', 'other'), ('observation_date', '2026-10-15'), ('hog', 10.89)])
def test_unmatched_sample_does_not_inherit_latest_feed_quotes(field, invalid):
    data = read(OVERVIEW_ROOT / 'overview.json')
    data['price_history'][-1][field] = invalid
    sample = weekly_samples(data)['2026-10']
    assert sample['feed_ratio'] is None
    assert sample['corn_ratio'] is None


def test_missing_data_and_tonne_prices_cannot_be_used_as_kg_prices():
    data = read(OVERVIEW_ROOT / 'overview.json')
    data['weekly_products']['corn']['unit'] = '元/吨'
    data['weekly_products']['feed']['value'] = 0
    samples = weekly_samples(data)
    assert samples['2026-10']['feed_ratio'] is None
    assert samples['2026-10']['corn_ratio'] is None
    assert _change(None, 2)[0] == _change(3, None)[0] == _change(3, 0)[0] == '—'
    assert _change(0, 2)[0] == '-100.0%'


def test_monthly_indices_keep_gaps_and_a_common_start():
    assert _months({'2025-12': {}, '2026-02': {}}) == ['2025-12', '2026-01', '2026-02']
    assert indexed_values([40, None, 60]) == [100, None, 150]
    assert indexed_values([None, 4]) == [None, None]
    assert indexed_values([0, 4]) == [None, None]


def test_supply_contrast_requires_all_three_year_on_year_observations():
    facts = read(ROOT / 'results/cycle.json')['facts']
    assert '同比下降' in supply_summary(facts)
    next(row for row in facts if row['indicator'] == '猪肉产量')['yoy'] = None
    assert '同比增长' not in supply_summary(facts)


def test_supply_details_preserve_policy_target_and_procurement_quote():
    data = read(ROOT / 'results/cycle.json')
    assert SUPPLY == ('能繁母猪存栏', '生猪出栏', '猪肉产量')
    text = supply_details(data)
    assert '3,750 万头' in text and '96.1%' in text
    assert '11.61 元/公斤' in text and '2026-10-12至18日' in text
    for row in data['facts']:
        assert row['indicator'] in text and row['period'] in text


def test_ratio_details_retain_extreme_dates_and_skip_missing_months():
    rows = {'2026-01': {'feed_ratio': 2}, '2026-03': {'feed_ratio': 6}}
    months = _months(rows)
    text = ratio_details(rows, months, 'feed', 0)
    assert '全样本 2 期' in text and '中位数 4.00' in text and '-50.0%' in text
    assert '最低 2.00（2026-01）' in text and '最高 6.00（2026-03）' in text
    assert '较中位数 —' in ratio_details(rows, months, 'feed', 1)
    assert '未取得' in ratio_details(rows, months, 'corn', 1)
