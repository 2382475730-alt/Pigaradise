"""Financial periods, cash exclusions and monthly changes behind the company view."""
import pytest

from quant_workbench_app.company_view import (
    PERIOD,
    VIEWS,
    amount,
    company_notes,
    comparison_record,
    focus_notes,
    monthly_change,
    ratio,
    table_values,
)
from quant_workbench_app.swine_data import ROOT, all_companies, read
from quant_workbench_app.swine_deep_panel import DEEP
from quant_workbench_app.swine_overview import OVERVIEW_ROOT, cost_text, reviewed_overview


def test_cost_review_preserves_disclosure_dates_units_and_missing_values():
    data, sources = reviewed_overview()
    expected = {
        '002714.SZ': ('2026-11', '约11.40', '2026-12-09'),
        '603477.SH': ('2026-09', '11.92', '2026-11-02'),
        '605296.SH': ('2026-09', '11.60', '2026-10-30'),
        '001201.SZ': ('2026-11', '13.40', '2026-12-14'),
        '002124.SZ': ('2026-10', '12.40', '2026-11-18'),
        '600975.SH': (None, '未核实可比值', '2026-12-04'),
    }
    for row in data['companies']:
        cost = row['cost']
        source = sources[row['cost_source']]
        assert ((cost or {}).get('period'), cost_text(cost), source['published_date']) == expected.pop(row['code'])
        assert row['cost_url'] == source['url'] and source['published_date'] <= data['cost_checked_on']
        if source['unit'] == '元/斤':
            assert source['value'] == 5.96 and cost['value'] == 11.92
    assert not expected


def test_half_year_comparison_keeps_later_filings_separate_and_uses_verified_cash():
    latest = {r['code']: r for r in all_companies()}
    verified = {r['code']: r for r in read(OVERVIEW_ROOT / 'overview.json')['companies']}
    deep = read(DEEP / 'model/results.json')
    profiles = {r['code']: r for r in deep['profiles']}
    costs = {r['code']: r for r in deep['costs']}
    rows = {
        code: comparison_record(r, profiles.get(code, {}), verified.get(code, {}), costs.get(code))
        for code, r in latest.items()
    }
    assert len(rows) == 22 and all(r['period'] == PERIOD for r in rows.values())
    for code, profile in profiles.items():
        for key in ('net_profit', 'operating_cashflow', 'debt_ratio'):
            assert rows[code][key] == pytest.approx(profile[key])
        assert rows[code]['available'] == verified[code]['cash_available']
        assert rows[code]['coverage'] == verified[code]['cash_available'] / profile['short_obligations_proxy']
    code = '002124.SZ'
    assert latest[code]['period'] == '20260930'
    assert latest[code]['net_profit'] != rows[code]['net_profit']
    assert rows[code]['available'] < profiles[code]['cash_available_proxy']
    assert ratio(rows[code]['coverage']) == '1.53%'
    notes = dict(company_notes(rows[code], latest[code], verified[code]))
    assert '2026-09-30' in notes['后续累计'] and '专用偿债' in notes['专用资金']
    assert cost_text(rows['002714.SZ']['cost']) == '＜11.50'
    assert cost_text(rows['603477.SH']['cost']) == '≤12.40'
    assert rows['600975.SH']['cost'] is None
    assert rows['603717.SH']['available'] is None
    assert table_values(rows['600975.SH'], 'liquidity')[:2] == ('未核实', '—')
    assert table_values(rows['603717.SH'], 'liquidity')[2:] == ('—', '—', '—')
    assert table_values(rows[code], 'liquidity') == ('12.65', '2026H1', '0.54', '35.01', '1.53%')
    assert table_values(rows[code], 'earnings')[:3] == ('36.56', '-15.43', '2.71')
    for mode, (_, titles) in VIEWS.items():
        assert len(table_values(rows[code], mode)) == len(titles) == 5
    for name, row in rows.items():
        compact = dict(focus_notes(row, verified.get(name)))
        assert '半年报分部' not in compact and '后续累计' not in compact
        if name in verified:
            assert '成本口径' in compact and '短期义务' in compact
            if row['cost']:
                assert cost_text(row['cost']) in compact['成本口径']
            assert '研究范围' not in compact
        else:
            assert compact['研究范围'] == row['reason']
    assert '专用偿债' in dict(focus_notes(rows[code], verified[code]))['专用资金']


def test_missing_or_mismatched_period_is_not_zero():
    record = {'period': PERIOD}
    profile = {'period': PERIOD, 'short_obligations_proxy': 100}
    overview = {'cash_period': '2026-09-30', 'cash_available': 10}
    row = comparison_record(record, profile, overview, None)
    assert row['coverage'] is None and row['available'] is None
    assert amount(None) == ratio(None) == '—'
    overview.update(cash_period='2026-06-30', cash_available=0)
    assert comparison_record(record, profile, overview, None)['coverage'] == 0
    profile.update(period='20260930')
    assert comparison_record(record, profile, overview, None)['coverage'] is None


def test_sales_changes_require_adjacent_months_and_valid_denominator():
    monthly = read(ROOT / 'results/monthly_operations.json')
    rows = sorted((r for r in monthly if r['code'] == '002714'), key=lambda r: r['month'])
    assert monthly_change(rows, 'price_per_kg') == pytest.approx(10.36 / 10.30 - 1)
    assert monthly_change(rows, 'volume_10k') == pytest.approx(642.3 / 703 - 1)
    assert monthly_change([rows[-3], rows[-1]], 'price_per_kg') is None
    assert monthly_change([dict(rows[-2], volume_10k=0), rows[-1]], 'volume_10k') is None
    assert monthly_change(rows[:1], 'revenue_100m') is None
