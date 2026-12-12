"""Valuation display semantics, independent of the Tk event loop."""
import pandas as pd
import pytest

from quant_workbench_app import valuation_display as view
from quant_workbench_app.swine_data import UNIVERSE, company_record


@pytest.mark.parametrize('code', UNIVERSE['core'])
def test_pb_band_and_earnings_test_use_the_displayed_sample(code):
    row = company_record(code)
    history = view.pb_history(row)
    assert history.index[-1].strftime('%Y%m%d') == row['quote_date']
    assert history.index[0].strftime('%Y%m%d') == row['pb_start']
    assert history.count() == row['pb_count']
    assert (history.dropna() <= row['pb']).mean() == pytest.approx(row['pb_percentile'])
    cards = view.valuation_cards(row, history)
    required = row['market_cap'] / 15 / 1e8
    last = row['annual_history'][-1]
    assert cards[2][1] == f'{required:,.2f} 亿元'
    assert str(last['year']) in cards[3][0]
    assert cards[3][1] == f"{abs(required - last['net_profit'] / 1e8):,.2f} 亿元"


def test_pb_invalid_quotes_leave_gaps_and_future_dates_are_excluded(monkeypatch):
    monkeypatch.setattr(view, 'read', lambda _: {'daily_basic': [
        {'trade_date': '20200101', 'pb': 1}, {'trade_date': '20210101', 'pb': 2},
        {'trade_date': '20210101', 'pb': 3}, {'trade_date': '20210102', 'pb': -1},
        {'trade_date': '20210103', 'pb': None}, {'trade_date': '20210104', 'pb': 9}]})
    series = view.pb_history({'code': 'example', 'pb_start': '20210101', 'quote_date': '20210103'})
    assert len(series) == 3
    assert series.iloc[0] == 3
    assert series.iloc[1:].isna().all()


def test_missing_pe_and_annual_profit_do_not_imply_loss_or_zero():
    row = {'pe_ttm': None, 'market_cap': 15e8, 'pb_start': None, 'pb': None, 'pb_percentile': None,
           'annual_history': [{'year': '2022', 'net_profit': 1e8}, {'year': '2024', 'net_profit': None}]}
    assert view.pe_text(row) == '未取得'
    assert view.annual_profits(row) == {2022: 1, 2023: None, 2024: None}
    cards = view.valuation_cards(row, pd.Series(dtype=float))
    assert cards[2][2] == '1 个财年中有 1 年达到'
    assert cards[3][1] == '未取得'
    row['annual_history'][-1]['net_profit'] = -2e8
    assert view.valuation_cards(row, pd.Series(dtype=float))[3][1] == '3.00 亿元'
    row['market_cap'] = None
    cards = view.valuation_cards(row, pd.Series(dtype=float))
    assert cards[2][1] == cards[3][1] == '未取得'
