"""Checks for the two quote horizons, verified inputs and cost sensitivity."""
from decimal import Decimal
from hashlib import sha256

import pytest

from quant_workbench_app import market_comparison as metrics
from quant_workbench_app import swine_market_quotes as market


def source(month='2026-11-12', delta='0.18'):
    return (f'<table><tr><th>省市</th><th>2026-12-12</th><th>{month}</th>'
            '<th>较昨日涨跌</th><th>较上月涨跌</th></tr>'
            f'<tr><td>辽宁</td><td>8.80</td><td>8.62</td><td>-0.01</td><td>{delta}</td></tr>'
            '<tr><td>北京</td><td>9.23</td><td>9.26</td><td>0.07</td><td>-0.03</td></tr></table>').encode()


def test_read_month_only_from_matching_table(tmp_path, monkeypatch):
    monkeypatch.setattr(market, 'MARKET_ROOT', tmp_path)
    raw = source()
    day = '2026-12-12'
    folder = tmp_path / day
    folder.mkdir()
    archive = folder / 'hog.html'
    archive.write_bytes(raw)
    prices = market.parse_quotes(raw, day)
    record = {'label': '外三元生猪', 'unit': '元/公斤', 'url': 'test', 'prices': prices,
              'sha256': sha256(raw).hexdigest(), 'archive': 'hog.html'}
    snapshot = {'date': day, 'quotes': {'hog': record}}
    product = metrics.compare_market(snapshot)['hog']
    assert product['price'] == pytest.approx(9.015)
    assert product['day_change'] == pytest.approx(.03)
    assert product['month_change'] == pytest.approx(.075)
    assert product['reference'] == '2026-11-12'
    assert metrics.ordered_changes(product, 'month_change') == [('辽宁', .18), ('北京', -.03)]
    assert not any('month_change' in row for row in prices.values())
    archive.write_bytes(raw + b' ')
    recovered = metrics.compare_market(snapshot)['hog']
    assert recovered['month_change'] is None and recovered['price'] == product['price']
    assert metrics.ordered_changes(recovered, 'month_change') == []
    assert metrics.monthly_reference(source(delta='0.17'), day, prices) is None
    assert metrics.monthly_reference(source(month='2026-10-12'), day, prices) is None
    assert metrics.monthly_reference(raw, day, {'辽宁': prices['辽宁']}) is None
    assert metrics.compare_market(None) == {}


@pytest.mark.parametrize('value', ['', '0', '0.00', '10.123', '-1', 'NaN', '1e2', '1_2', '1000', None])
def test_bad_assumption_never_produces_a_gap(value):
    assert metrics.price_input(value) is None
    assert metrics.difference(None, {'value': 10, 'qualifier': 'reported'}) == '—'


def test_reverses_upper_cost_bounds_and_keeps_missing_cost():
    scenario = metrics.price_input(' 9.32 ')
    assert scenario == Decimal('9.32')
    assert metrics.difference(scenario, None) == '—'
    assert metrics.difference(scenario, {'value': 11.5, 'qualifier': 'strict_upper'}) == '＞-2.18'
    assert metrics.difference(scenario, {'value': 12.4, 'qualifier': 'upper'}) == '≥-3.08'
    assert metrics.difference(scenario, {'value': 9, 'qualifier': 'approximate'}) == '约+0.32'
    assert metrics.difference(scenario, {'value': 9.32, 'qualifier': 'reported'}) == '0.00'
