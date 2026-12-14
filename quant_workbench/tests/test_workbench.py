"""Integration tests of swine research, six companies, exports, and page state."""
import json
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

from quant_workbench_app import LIBRARY
from quant_workbench_app.desktop import Workbench
from quant_workbench_app.paths import read_json


def pump(app, predicate=lambda: True, seconds=30):
    deadline = time.monotonic() + seconds
    while True:
        app.update()
        if predicate():
            return
        if time.monotonic() > deadline:
            raise AssertionError("UI task did not finish")
        time.sleep(.02)


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    from quant_workbench_app import pork
    from quant_workbench_app import swine_deep_panel
    patch = pytest.MonkeyPatch()
    output_root = tmp_path_factory.mktemp("outputs")
    patch.setattr(pork, "RUNTIME", output_root)
    patch.setattr(swine_deep_panel,"RUNTIME",output_root)
    ui = Workbench(state_path=tmp_path_factory.mktemp("ui") / "state.json")
    ui.test_output_root = output_root
    ui.withdraw()
    failures = []
    ui.report_callback_exception = lambda exc, value, tb: failures.append(value)
    pump(ui, lambda: ui.panel is not None)
    yield ui
    ui.close()
    patch.undo()
    assert not failures, failures


def test_motion_interrupt_reduce_and_destroy(app, monkeypatch):
    from quant_workbench_app import motion

    monkeypatch.setattr(motion, "system_motion", lambda: True)
    window = tk.Toplevel(app)
    widget = tk.Canvas(window)
    widget.pack()
    pump(app, widget.winfo_ismapped)
    frames, completed = [], []
    try:
        motion.animate(widget, "value", frames.append, duration=2000, done=lambda: completed.append("old"))
        assert frames[-1] < 1
        replaced = widget._tweens["value"]
        motion.animate(widget, "value", frames.append, duration=45, done=lambda: completed.append("new"))
        assert replaced not in app.tk.call("after", "info")
        pump(app, lambda: not widget._tweens)
        assert completed == ["new"] and frames[-1] == 1
        window.motion_enabled = False
        frames.clear()
        motion.animate(widget, "value", frames.append)
        assert frames == [1] and not widget._tweens
        window.motion_enabled = True
        motion.animate(widget, "value", frames.append, duration=2000)
        pending = widget._tweens["value"]
    finally:
        window.destroy()
    assert pending not in app.tk.call("after", "info")


def test_startup_mascot_and_motion_preference(tmp_path, monkeypatch):
    from quant_workbench_app import startup

    path = tmp_path / "state.json"
    path.write_text('{"motion": false}', encoding="utf-8")
    ui = Workbench(state_path=path, show_startup=True)
    failures = []
    ui.report_callback_exception = lambda exc, value, tb: failures.append(value)
    try:
        assert ui.splash is not None and ui.splash._timer is None
        assert len(startup._FRAME_ENDS_MS) == 96
        monkeypatch.setattr(startup, "system_motion", lambda: True)
        ui.motion_enabled = True
        ui.splash.play()
        assert ui.splash._timer
        pump(ui, lambda: failures or (ui.panel is not None and ui.winfo_ismapped()))
        assert not failures and ui.splash is None
        assert len(ui.panel.pages.tabs()) == 4
    finally:
        ui.close()
    assert read_json(path)["motion"] is True


def test_pork_background_replay_and_export_stay_outside_library(app):
    replay = app.panel
    assert replay.model.entry_dates[0] == pd.Timestamp('2026-06-01')
    replay.date.set('2026-10-23')
    replay.horizon.set('共同终点')
    replay.recalculate()
    assert replay.result['summary']['start'] == '2026-10-23'
    replay.export()
    folder = max((app.test_output_root / "exports/swine").iterdir(), key=lambda p: p.stat().st_mtime_ns)
    exported = read_json(folder / "summary.json")
    assert exported["start"] == "2026-10-23"
    assert (folder / "comparison.png").is_file()
    assert not folder.is_relative_to(LIBRARY)
    assert len(replay.replay_table.get_children()) == 5
    replay.horizon.set('60个交易日')
    replay.recalculate()
    assert replay.result is None
    assert not replay.replay_table.get_children()
    replay.capital.set('nan')
    replay.calculate_capital()
    assert replay.capital_result is None
    replay.capital.set('100000')
    replay.calculate_capital()
    assert replay.capital_result['cash'] >= 0


@pytest.mark.parametrize("previous_module", ["stocks", "enhancement", "small"])
def test_old_module_state_opens_swine_and_preserves_preferences(app, tmp_path, previous_module):
    state_path = tmp_path / "state.json"
    swine_state = app.panel.state()
    swine_state.update(tab=2)
    retired = {"period": "legacy"}
    state_path.write_text(json.dumps({
        "active": previous_module,
        "panels": {"pork": swine_state, previous_module: retired},
    }), encoding="utf-8")
    restored = Workbench(state_path=state_path)
    restored.withdraw()
    restored.report_callback_exception = lambda exc, value, tb: pytest.fail(str(value))
    try:
        pump(restored, lambda: restored.panel is not None)
        assert restored.container.winfo_children() == [restored.panel]
        assert restored.panel.pages.select() == str(restored.panel.frames["companies"])
    finally:
        restored.close()
    saved = read_json(state_path)
    assert saved["active"] == "pork"
    assert saved["panels"][previous_module] == retired


def test_close_cancels_pending_child_draws_without_affecting_other_windows(app, tmp_path):
    restored = Workbench(state_path=tmp_path / "state.json")
    restored.withdraw()
    child = tk.Frame(restored)
    pending = child.after_idle(lambda: None)
    original = app.after_idle(lambda: None)
    try:
        restored.destroy()
        assert pending not in restored.tk.splitlist(restored.tk.call("after", "info"))
        assert original in app.tk.splitlist(app.tk.call("after", "info"))
    finally:
        app.after_cancel(original)


def test_closing_detail_before_first_draw_releases_idle_jobs(app):
    from quant_workbench_app.ui_presentation import responsive_controls
    from quant_workbench_app.widgets import chart

    window = tk.Toplevel(app)
    controls = tk.Frame(window)
    controls.pack(fill='x')
    tk.Button(controls, text='详情').pack(side='left')
    plot = tk.Frame(window)
    plot.pack()
    previous = set(app.tk.splitlist(app.tk.call('after', 'info')))
    chart(plot)  # styling schedules the initial draw
    responsive_controls(controls)
    scheduled = set(app.tk.splitlist(app.tk.call('after', 'info'))) - previous
    window.destroy()
    assert len(scheduled) >= 2
    assert not scheduled.intersection(app.tk.splitlist(app.tk.call('after', 'info')))


def test_current_report_and_cost_report_use_correct_period(app, monkeypatch):
    from quant_workbench_app import pork
    opened=[]
    monkeypatch.setattr(pork.os,'startfile',lambda path:opened.append(Path(path)))
    panel=app.panel
    panel.company_table.selection_set('002124.SZ')
    panel.open_company_document()
    panel.open_company_document(half_year=True)
    assert opened[0].is_file() and opened[1].is_file()
    assert opened[0]!=opened[1]
    docs=pork.source_documents('002124.SZ')
    current=next(d for d in docs if pork.PROJECT/d['path']==opened[0])
    assert '三季度报告' in current['title']


def test_swine_valuation_company_switch_and_bad_scenario(app):
    panel=app.panel
    for label,code in panel.valuation_names.items():
        panel.valuation_company.set(label)
        panel.draw_valuation()
        assert panel.by_code[code]['name'] in panel.valuation_summary.cget('text')
        assert len(panel.valuation_figure.axes)==2
    panel.scenario_pb.set('nan')
    panel.draw_valuation()
    assert '请输入' in panel.valuation_scenario.cget('text')
    assert not panel.valuation_figure.axes
    panel.scenario_pb.set('2')


def test_swine_core_filter_keeps_candidate_boundaries_separate(app):
    panel=app.panel
    panel.company_scope.set('核心生猪公司')
    panel.filter_companies()
    assert len(panel.company_table.get_children())==6
    assert '300498.SZ' not in panel.company_table.get_children()
    panel.company_scope.set('观察公司')
    panel.filter_companies()
    assert len(panel.company_table.get_children())==3
    assert '603717.SH' in panel.company_table.get_children()
    panel.company_scope.set('全部候选及边界')
    panel.filter_companies()
    assert len(panel.company_table.get_children())==22
    panel.company_scope.set('核心生猪公司')
    panel.filter_companies()


def test_library_root_is_relocated_and_computation_seal_survives():
    from quant_workbench.data import ROOT
    assert ROOT == LIBRARY
    assert (LIBRARY / 'artifacts/small_capital_v1/delivery_manifest.json').is_file()


def test_deep_six_company_switch_inputs_and_export_clear_invalid_state(app):
    p=app.panel
    for label,code in p.deep_names.items():
        p.recovery_company.set(label);p.funding_company.set(label)
        p.calculate_recovery();p.calculate_funding()
        assert p.recovery_result['code']==code
        assert p.deep_profiles[code]['name'] in p.funding_note.cget('text')
        assert abs(p.recovery_result['identity_error'])<1e-9
    p.export_recovery()
    folder=max((app.test_output_root/'exports/swine_recovery').iterdir(),key=lambda x:x.stat().st_mtime_ns)
    result=read_json(folder/'scenario.json')
    assert result['code']==code and (folder/'scenario.png').is_file()
    p.required_return.set('0');p.calculate_recovery()
    assert p.recovery_result is None and not p.recovery_figure.axes and not p.recovery_history.cget('text')
    p.required_return.set('10');p.calculate_recovery()
    before=p.recovery_result['required_terminal_roe']
    p.book_adjustment.set('-10');p.calculate_recovery()
    assert p.recovery_result['required_terminal_roe']>before
    assert p.recovery_result['book_per_share']==pytest.approx(p.recovery_result['reported_bps']*.9)
    p.book_adjustment.set('0');p.calculate_recovery()
    p.refinancing.set('101');p.calculate_funding()
    assert p.funding_result is None
    p.refinancing.set('50');p.calculate_funding()
    p.efficiency.set('nan');p.calculate_supply()
    assert p.supply_result is None
    p.efficiency.set('5');p.calculate_supply()


def test_overview_links_selected_company_and_actual_cost_source(app,monkeypatch):
    from quant_workbench_app import swine_overview
    p = app.panel
    opened = []
    monkeypatch.setattr(swine_overview.webbrowser, 'open_new_tab', opened.append)
    assert len(p.overview_table.get_children())==6
    p.overview_table.selection_set('001201.SZ');p.overview_navigate('funding')
    assert p.pages.select()==str(p.frames['companies'])
    assert p.research_books['companies'].index(p.research_books['companies'].select())==1
    assert p.deep_names[p.funding_company.get()]=='001201.SZ'
    p.overview_navigate('companies')
    assert '2026-11' in p.company_detail.get('1.0','end')
    for code, profile in p.overview_profiles.items():
        assert p.company_rows[code]['cost'] == profile['cost']
        p.company_table.selection_set(code)
        p.show_company()
        window = p.open_cost_document()
        try:
            next(child for child in window.winfo_children() if child.winfo_class() == 'TButton').invoke()
            assert opened[-1] == profile['cost_url']
            assert profile['cost_published'] in p.source_description(profile['cost_source'])
        finally:
            window.destroy()


def test_official_overview_company_provenance_and_export(app,monkeypatch):
    from quant_workbench_app import swine_overview
    import csv
    p=app.panel;opened=[]
    monkeypatch.setattr(swine_overview,'RUNTIME',app.test_output_root)
    monkeypatch.setattr(swine_overview.os,'startfile',lambda path:opened.append(Path(path)))
    assert app.title()=='猪逻辑公园'
    assert '资产负债率' in [p.overview_table.heading(c,'text') for c in p.overview_table['columns']]
    assert '绿色区域' in p.overview_capacity_status
    # Each published observation remains a bar at its actual month; gaps stay empty.
    bars = p.overview_figure.axes[0].containers[0]
    known = [r for r in p.overview_data['capacity'] if r['sows'] is not None]
    assert [b.get_height() for b in bars] == [r['sows'] for r in known]
    from datetime import datetime
    from matplotlib.dates import date2num
    assert [b.get_x() + b.get_width() / 2 for b in bars] == pytest.approx(
        [date2num(datetime.fromisoformat(r['date'])) for r in known])
    from quant_workbench_app.swine_overview import change_color, NOTE_COLOR, UP_COLOR, DOWN_COLOR
    assert change_color(1) == UP_COLOR == '#b02a37'
    assert change_color(-1) == DOWN_COLOR == '#187345'
    assert change_color(0) == change_color(None) == NOTE_COLOR
    assert any(value > 0 for value, _ in p.overview_change_labels)
    assert any(value < 0 for value, _ in p.overview_change_labels)
    for value, label in p.overview_change_labels:
        assert label.cget('fg') == change_color(value)
    def luminance(hex_color):
        values = [int(hex_color[i:i+2], 16) / 255 for i in (1, 3, 5)]
        linear = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in values]
        return sum(c * v for c, v in zip((.2126, .7152, .0722), linear))
    assert 1.05 / (luminance(NOTE_COLOR) + .05) >= 4.5
    for code in p.overview_profiles:
        p.overview_table.selection_set(code)
        window=p.open_overview_company();pump(app)
        assert window.winfo_exists();window.destroy()
        p.open_overview_original(p.overview_profiles[code]['cash_source'])
    assert len(opened)==6 and all(path.is_file() for path in opened)
    for key in ('capacity','price','hog_inventory','slaughter','pork_output','psy'):
        window=p.open_overview_metric(key);pump(app);window.destroy()
    window=p.open_overview_sources();pump(app)
    assert len(window.overview_source_view.get_children())==len(p.overview_sources)
    window.destroy()
    folder=p.export_overview()
    assert folder.is_relative_to(app.test_output_root/'exports/swine_overview')
    with (folder/'companies.csv').open(encoding='utf-8-sig',newline='') as stream:
        rows=list(csv.DictReader(stream))
    assert len(rows)==6 and all(row['现金余额日']=='2026-06-30' for row in rows)
    assert float(next(r for r in rows if r['公司']=='天邦食品')['可动用现金/亿元'])==pytest.approx(.5355807396)
    assert (folder/'industry.png').is_file() and (folder/'sources.json').is_file()


@pytest.mark.parametrize('version',['swine_v2','swine_v3'])
def test_swine_deep_state_survives_restart(app,tmp_path,version):
    p=app.panel;p.required_return.set('12');p.interim_roes.set('-15,-5,10,15')
    p.bridge_pe.set('20');p.bridge_volume.set('10')
    p.research_books['companies'].select(2);p.pages.select(p.frames['companies'])
    state={'active':'pork','panels':{'pork':p.state()}}
    state['panels']['pork'].update(version=version,capital_basis='跨周期规则最新目标')
    file=tmp_path/'deep_state.json';file.write_text(json.dumps(state,ensure_ascii=False),encoding='utf8')
    restored=Workbench(state_path=file);restored.withdraw()
    try:
        pump(restored,lambda: restored.panel is not None)
        q=restored.panel
        assert q.required_return.get()=='12' and len(q.recovery_result['path'])==4
        assert q.bridge_result['normal_pe']==20 and q.bridge_result['volume_change']==.1
        assert q.research_books['companies'].index(q.research_books['companies'].select())==2
        assert q.pages.select()==str(q.frames['companies'])
        assert q.capital_basis.get()==('当前分档条件草案' if version=='swine_v2' else '跨周期规则最新目标')
    finally:restored.destroy()
    p.required_return.set('10');p.interim_roes.set('-10,0,10');p.calculate_recovery()
    p.bridge_pe.set('15');p.bridge_volume.set('0');p.calculate_profit_bridge()


def test_profit_bridge_three_companies_state_and_export(app):
    p=app.panel
    assert len(p.bridge_names)==3
    for name,code in p.bridge_names.items():
        p.bridge_company.set(name);p.calculate_profit_bridge()
        assert p.bridge_result['code']==code
        assert len(p.bridge_figure.axes)==1
    p.export_profit_bridge()
    folder=max((app.test_output_root/'exports/swine_profit_bridge').iterdir(),key=lambda x:x.stat().st_mtime_ns)
    exported=read_json(folder/'scenario.json')
    assert exported['code']==code and exported['scope'] and (folder/'scenario.png').is_file()
    p.bridge_pe.set('nan');p.calculate_profit_bridge()
    assert p.bridge_result is None and not p.bridge_figure.axes
    p.bridge_pe.set('15');p.bridge_volume.set('-95');p.calculate_profit_bridge()
    assert p.bridge_result is not None
    p.bridge_volume.set('0');p.calculate_profit_bridge()


def test_capital_basis_preserves_policy_targets_across_amounts(app):
    p=app.panel;p.capital_basis.set('跨周期规则最新目标')
    p.capital.set('10000');p.calculate_capital();small=p.capital_result
    p.capital.set('1000000');p.calculate_capital();large=p.capital_result
    assert [r['target_weight'] for r in small['rows']]==[r['target_weight'] for r in large['rows']]
    assert small['cash_weight']!=large['cash_weight']
    assert small['target_basis']=='跨周期规则最新目标'
    p.capital_basis.set('80%等权研究对照');p.calculate_capital()
    assert sum(r['target_weight'] for r in p.capital_result['rows'])==pytest.approx(.8)
    p.capital_basis.set('跨周期规则最新目标');p.capital.set('100000');p.calculate_capital()


def test_current_tier_weights_link_capital_export_and_clear_bad_inputs(app):
    p=app.panel;p.capital_basis.set('当前分档条件草案')
    p.allocation_roe.set('25');p.calculate_allocation()
    p.capital.set('10000');p.calculate_capital();small=p.capital_result
    p.capital.set('10000000');p.calculate_capital();large=p.capital_result
    assert [r['target_weight'] for r in small['rows']]==[r['target_weight'] for r in large['rows']]
    assert large['allocation_evidence']['rows']==p.allocation_result['rows']
    p.allocation_roe.set('40');p.export_capital()
    assert p.capital_result['allocation_evidence']['terminal_roe']==.4
    p.export_allocation()
    folder=max((app.test_output_root/'exports/swine_allocation').iterdir(),key=lambda x:x.stat().st_mtime_ns)
    assert read_json(folder/'allocation.json')['terminal_roe']==.4
    p.allocation_return.set('0');p.calculate_capital()
    assert p.allocation_result is None and p.capital_result is None
    assert not p.scale_table.get_children() and not p.capital_table.get_children()
    p.allocation_return.set('10');p.allocation_roe.set('25');p.capital.set('100000');p.calculate_allocation()


def test_source_search_and_price_periods_are_readable_evidence(app):
    p=app.panel;sources=p.open_source_catalog()
    try:
        total=len(sources.source_view.get_children())
        sources.source_query.set('002714')
        assert 0<len(sources.source_view.get_children())<total
        sources.source_query.set('不存在的检索条件')
        assert not sources.source_view.get_children()
        sources.source_query.set('2022-10-25')
        assert sources.source_view.get_children()
    finally:sources.destroy()
    prices=p.open_price_observations()
    try:
        assert len(prices.price_view.get_children())==58
        assert prices.price_view.selection()==('2026-10',)
        assert prices.price_view.item('2026-10','values')[1:3]==('2026-10-15','2026-10-20')
    finally:prices.destroy()


def test_report_buttons_open_reviewed_swine_report(app, monkeypatch):
    captured = []
    monkeypatch.setattr(app, "document", lambda title, content, **_: captured.append(content))
    app.open_reports()
    app.panel.open_deep_report()
    app.panel.open_research_note()
    assert len(captured) == 3
    assert all(text.startswith("# 生猪养殖研究：供给、公司现金与跨周期估值") for text in captured)


def test_swine_presentation_has_only_four_main_pages(app):
    p = app.panel
    assert [p.pages.tab(t, 'text') for t in p.pages.tabs()] == ['研究总览', '行业周期', '公司经营', '估值观察']
    p.pages.select(p.frames['valuation'])
    if p.valuation_display_details:
        p.toggle_valuation_details()
    for label, code in p.valuation_names.items():
        p.valuation_company.set(label)
        p.draw_valuation()
        app.update()
        assert p.by_code[code]['name'] in p.valuation_display_date.cget('text')
        quote_day = datetime.strptime(p.by_code[code]['quote_date'], '%Y%m%d').date().isoformat()
        assert quote_day in p.valuation_display_date.cget('text')
        assert len(p.valuation_display_figure.axes) == 2
        assert p.valuation_display_values[0].cget('text') == f"{p.by_code[code]['pb']:.2f}倍"
    p.toggle_valuation_details()
    app.update()
    assert p.research_books['valuation'].winfo_manager() == 'pack'
    assert not p.valuation_display.winfo_manager()
    p.toggle_valuation_details()
    app.update()
    assert not p.research_books['valuation'].winfo_manager()
    assert p.valuation_display.winfo_manager() == 'pack'


def test_company_sales_drive_overview_and_export(app, monkeypatch):
    import csv
    from quant_workbench_app import swine_overview

    monkeypatch.setattr(swine_overview, 'RUNTIME', app.test_output_root)
    panel, board = app.panel, app.panel.market_board
    table = board.scenario_table
    original = panel.company_months
    monkeypatch.setattr(panel, 'company_months', {})

    def sale(month, price):
        return dict(period=month, date='2026-12-08', price=price, scope='商品猪',
                    url='https://example.org/report.pdf', volume=10, revenue=1)

    try:
        board.restore({})
        assert board.by_company
        panel.apply_months({
            '002714.SZ': [sale('2026-11', 8.93), sale('2026-10', 10.01)],
            '603477.SH': [sale('2026-10', 9.99)],
            '605296.SH': [sale('2026-10', 10.50), sale('2026-11', None)],
            '600975.SH': [sale('2026-11', 8.7)],
        })
        assert table.set('002714.SZ', 'gap') == '约-2.47'
        assert table.set('603477.SH', 'month') == '2026-10'
        assert table.set('603477.SH', 'gap') == '-1.93'
        assert table.set('605296.SH', 'month') == '2026-11'
        assert table.set('605296.SH', 'sale') == table.set('605296.SH', 'gap') == '—'
        assert table.set('600975.SH', 'sale') == '8.70'
        assert table.set('600975.SH', 'gap') == table.set('001201.SZ', 'gap') == '—'
        board.set_snapshot(None)
        assert table.set('002714.SZ', 'gap') == '约-2.47'
        board.set_snapshot(panel.overview_market_snapshot)
        assert board.by_company and table.set('002714.SZ', 'sale') == '8.93'
        folder = panel.export_overview()
        with (folder/'cost_scenario.csv').open(encoding='utf-8-sig', newline='') as stream:
            rows = list(csv.reader(stream))[1:]
        assert rows[0][4:10] == ['8.93', '公司销售简报', '2026-11', '2026-12-08', '商品猪',
                                 'https://example.org/report.pdf']
        assert rows[0][10:] == ['2026-12-09', panel.overview_profiles['002714.SZ']['cost_url'], '约-2.47']
        assert rows[2][4] == '' and rows[2][-1] == '—'
        panel.apply_months({'002714.SZ': [sale('2026-11', 9.00)]})
        assert table.set('002714.SZ', 'gap') == '约-2.40'
        board.mode_button.invoke()
        board.price.set('12.50')
        panel.apply_months({'002714.SZ': [sale('2026-12', 10.50)]})
        assert table.set('002714.SZ', 'gap') == '约+1.10'
        board.mode_button.invoke()
        assert table.set('002714.SZ', 'gap') == '约-0.90'
    finally:
        panel.overview_export_note.pack_forget()
        panel.company_months = original
        panel.apply_months({})
        board.set_snapshot(panel.overview_market_snapshot)
        board.use_company_prices()


def test_market_board_selection_scenario_and_export(app, monkeypatch):
    import csv
    from quant_workbench_app import swine_overview
    from quant_workbench_app.swine_market_quotes import legacy_snapshot

    monkeypatch.setattr(swine_overview, 'RUNTIME', app.test_output_root)
    panel, board = app.panel, app.panel.market_board
    original = panel.overview_market_snapshot
    legacy = legacy_snapshot()
    assert legacy and len(legacy['quotes']) == 2
    try:
        panel.overview_market_snapshot = None
        board.reset_price()
        board.set_snapshot(None)
        assert not board.price.get() and board.detail_button.instate(['disabled'])
        assert all(board.scenario_table.set(code, 'gap') == '—' for code in panel.overview_profiles)
        panel.update_overview_market(legacy, '本地快照')
        board.restore({'product': 'corn', 'comparison': 'month_change'})
        assert board.key == 'hog' and len(board.ordered) == 31
        assert board.choices['corn'].instate(['disabled'])
        board.open_quotes()
        assert board.sort_order == ('month', True)
        assert board.detail.get_children()[0] == board.ordered[0][0]
        board.detail.selection_set('广东')
        board.use_selected_quote()
        assert board.price.get() == f"{legacy['quotes']['hog']['prices']['广东']['price']:.2f}"
        assert board.price_basis() == '广东猪价'
        saved = board.state()
        board.price.set('12.50')
        assert board.scenario_table.set('002714.SZ', 'gap') == '约+1.10'
        assert board.scenario_table.set('600975.SH', 'gap') == '—'
        assert board.scenario_table.set('603477.SH', 'gap') == '+0.58'
        manual = board.state()
        board.restore(saved)
        assert board.scenario_region == '广东'
        board.restore(manual)
        panel.update_overview_market(legacy, '本地快照')
        assert board.price.get() == '12.50' and board.custom
        panel.update_overview_market(None, '报价网站访问失败')
        assert '访问失败' in board.warning['text'] and panel.overview_market_snapshot == legacy
        folder = panel.export_overview()
        with (folder/'cost_scenario.csv').open(encoding='utf-8-sig', newline='') as stream:
            costs = list(csv.reader(stream))
        assert len(costs) == 7 and costs[1][-1] == '约+1.10'
        with (folder/'provincial_quotes.csv').open(encoding='utf-8-sig', newline='') as stream:
            quotes = list(csv.reader(stream))
        assert len(quotes) == 63 and all(row[0] == legacy['date'] for row in quotes[1:])
        assert read_json(folder/'market_snapshot.json') == legacy
        board.price.set('nan')
        assert all(board.scenario_table.set(code, 'gap') == '—' for code in panel.overview_profiles)
        assert not board.state()['scenario']
        board.restore({'product': ['invalid']})
        assert board.key == 'hog'
    finally:
        panel.overview_export_note.pack_forget()
        board.use_company_prices()
        board.field.set('day_change')
        panel.update_overview_market(original, '本地快照')


def test_reopen_saved_research_choices(app, tmp_path):
    state = app.panel.state()
    state.update(operations={'scope': '核心生猪公司', 'code': '002124.SZ'},
                 market={'product': 'pork', 'comparison': 'month_change', 'scenario': '13.14'},
                 cycle={'mode': 'volume_10k', 'period': '2026-06'})
    state['research_tabs'].update(companies=3)
    path = tmp_path / 'state.json'
    path.write_text(json.dumps({'panels': {'pork': state}}), encoding='utf8')
    restored = Workbench(state_path=path)
    restored.withdraw()
    restored.report_callback_exception = lambda exc, value, tb: pytest.fail(str(value))
    try:
        pump(restored, lambda: restored.panel is not None)
        p = restored.panel
        assert p.cycle_state() == state['cycle']
        assert p.company_state() == state['operations']
        assert p.market_board.price.get() == '13.14'
        assert p.market_board.key == 'pork'
        assert p.market_board.field.get() == 'month_change'
        assert p.research_books['companies'].index('current') == 0
    finally:
        restored.close()


def test_navigation_buttons_track_selected_page(app):
    tabs = app.navigation.winfo_children()
    assert [b.cget('text') for b in tabs] == ['研究总览', '行业周期', '公司经营', '估值观察']
    for index in (2, 3, 1, 0):
        tabs[index].invoke()
        app.update()
        assert app.panel.pages.index('current') == index
        assert [i for i, b in enumerate(tabs) if b.instate(['selected'])] == [index]


def test_focus_disclosures_are_exclusive_and_keep_selection(app):
    panel = app.panel
    panel.show_extra(None)
    assert not panel.weekly_board.winfo_manager()
    assert not panel.overview_company_section.winfo_manager()
    picked = panel.market_board.scenario_table.selection()
    panel.show_extra('industry')
    pump(app)
    assert panel.weekly_board.winfo_manager() == 'pack'
    panel.show_extra('financial')
    pump(app)
    assert panel.overview_company_section.winfo_manager() == 'pack'
    assert not panel.weekly_board.winfo_manager()
    panel.show_extra('financial')
    assert not panel.overview_company_section.winfo_manager()
    assert picked == panel.market_board.scenario_table.selection()


def test_running_app_rechecks_quotes_and_keeps_manual_scenario(app, monkeypatch):
    from copy import deepcopy

    from quant_workbench_app import live_data, swine_market_quotes

    panel, live = app.panel, app.live
    board = panel.market_board
    original = panel.overview_market_snapshot
    saved = board.state()
    quotes = live.data.copy()
    statuses = live.status.copy()
    selected = panel.valuation_company.get()
    code = panel.valuation_names[selected]
    calls = []
    samples = []

    def stock(*, force):
        calls.append(force)
        value = 20 + min(2, len(calls))
        return {'quotes': {code: {'price': value, 'change_pct': .2, 'as_of': '2026-12-11 15:00:00'}}}, '已核对'

    def daily():
        samples.append(len(samples) + 1)
        copy = deepcopy(original)
        for row in copy['quotes']['hog']['prices'].values():
            row['price'] = 10.0 + min(2, len(samples))
        return copy, '已核对'

    monkeypatch.setattr(live_data.equities, 'refresh_equities', stock)
    monkeypatch.setattr(swine_market_quotes, 'refresh_market', daily)
    monkeypatch.setattr(swine_market_quotes, 'INTERVAL_MS', 150)
    monkeypatch.setitem(live_data.FREQUENCIES, 'equities', 150)
    app.track_market = True
    try:
        board.select_product('hog')
        board.price.set('13.14')
        app.check_market()
        live.check('equities')
        pump(app, lambda: panel.equity_quote.cget('text').startswith('股价  22.00')
             and board.products['hog']['price'] == 12.0, seconds=8)
        assert len(calls) >= 2 and not any(calls) and len(samples) >= 2
        assert board.price.get() == '13.14' and board.custom
        board.reset_price()
        assert board.price.get() == '12.00'
    finally:
        app.track_market = False
        if app.market_timer:
            app.after_cancel(app.market_timer)
            app.market_timer = None
        if 'equities' in live.jobs:
            app.after_cancel(live.jobs.pop('equities'))
        pump(app, lambda: not live.busy and not app.market_busy)
        live.data = quotes
        live.status = statuses
        live.publish('equities')
        panel.update_overview_market(original, '本地快照')
        board.restore(saved)


def test_display_type_and_dimensions(app):
    from quant_workbench_app.display import font_families, px

    assert font_families({'SF Pro SC', 'PingFang SC', 'SF Pro Text'}) == ('SF Pro SC', 'SF Pro Text')
    assert font_families({'Noto Sans SC', 'PingFang SC', 'SF Pro Display'}) == ('PingFang SC', 'SF Pro Display')
    assert font_families({'Noto Sans SC'}) == ('Noto Sans SC', 'Segoe UI')
    assert px(96) == app.display_dpi
    assert float(app.tk.call('tk', 'scaling')) == pytest.approx(app.display_dpi / 72, abs=.02)
