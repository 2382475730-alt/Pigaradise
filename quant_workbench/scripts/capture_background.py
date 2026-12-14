"""Render our own Tk window on an isolated desktop; capture only its HWND."""
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import sys
import time
import subprocess
import os
import faulthandler

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / 'src'))
from PIL import Image
from quant_workbench_app.desktop import Workbench
from quant_workbench_app.display import FONT, NUMBER, px, geometry

ARTIFACTS = PROJECT / 'runtime/verification_artifacts'
OUT = (ARTIFACTS / os.environ.get('SWINE_CAPTURE_RUN', 'background')).resolve()
if not OUT.is_relative_to(ARTIFACTS.resolve()):
    raise ValueError('Capture output must stay in verification_artifacts')
OUT.mkdir(parents=True, exist_ok=True)
u, g = ctypes.windll.user32, ctypes.windll.gdi32
u.GetParent.argtypes = [wintypes.HWND]
u.GetParent.restype = wintypes.HWND
u.GetWindowDC.argtypes = [wintypes.HWND]
u.GetWindowDC.restype = wintypes.HDC
g.CreateCompatibleDC.argtypes = [wintypes.HDC]
g.CreateCompatibleDC.restype = wintypes.HDC
g.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
g.CreateCompatibleBitmap.restype = wintypes.HBITMAP
g.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
g.SelectObject.restype = wintypes.HGDIOBJ
u.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
g.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT]
g.DeleteObject.argtypes = [wintypes.HGDIOBJ]
g.DeleteDC.argtypes = [wintypes.HDC]
u.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]

class Header(ctypes.Structure):
    _fields_ = [('size',wintypes.DWORD),('width',wintypes.LONG),('height',wintypes.LONG),
                ('planes',wintypes.WORD),('bits',wintypes.WORD),('compression',wintypes.DWORD),
                ('image_size',wintypes.DWORD),('x',wintypes.LONG),('y',wintypes.LONG),
                ('used',wintypes.DWORD),('important',wintypes.DWORD)]

def capture(app, name, *, settle=True):
    app.update_idletasks()
    if settle and getattr(app, 'panel', None) is not None:
        def animating(widget):
            if not widget.winfo_ismapped():
                return False
            return bool(getattr(widget, '_tweens', None)) or any(animating(c) for c in widget.winfo_children())

        deadline = time.monotonic() + 3
        header = app.panel.market_board.header
        while animating(app) or (header.timer and header.winfo_ismapped()):
            assert time.monotonic() < deadline, f'Unfinished animation on {name}'
            time.sleep(.010)
            app.update()
    check_notes(app, name)
    if hasattr(app, 'price_view'):
        assert app.price_view.bbox(app.price_view.selection()[0])
    if hasattr(app, 'open_button'):
        button = app.open_button
        assert button.winfo_ismapped() and button.winfo_height() >= button.winfo_reqheight()
        assert button.winfo_width() >= button.winfo_reqwidth()
        assert button.winfo_rooty() + button.winfo_height() <= app.winfo_rooty() + app.winfo_height()
    hwnd = u.GetParent(app.winfo_id())
    rect = wintypes.RECT()
    u.GetWindowRect(hwnd, ctypes.byref(rect))
    if rect.bottom - rect.top < 100:
        # Restore only our isolated desktop window before measuring/capturing it.
        app.deiconify()
        u.ShowWindow(hwnd, 9)
        app.update()
        u.GetWindowRect(hwnd, ctypes.byref(rect))
    width, height = rect.right-rect.left, rect.bottom-rect.top
    assert '--isolated' in sys.argv, 'Capture requires isolated desktop'
    dc = u.GetWindowDC(hwnd)
    memory = g.CreateCompatibleDC(dc)
    bitmap = g.CreateCompatibleBitmap(dc, width, height)
    old = g.SelectObject(memory, bitmap)
    try:
        if not u.PrintWindow(hwnd, memory, 2):
            raise RuntimeError('PrintWindow failed')
        header = Header(ctypes.sizeof(Header), width, -height, 1, 32, 0, width*height*4, 0, 0, 0, 0)
        buffer = ctypes.create_string_buffer(width*height*4)
        if not g.GetDIBits(memory, bitmap, 0, height, buffer, ctypes.byref(header), 0):
            raise RuntimeError('GetDIBits failed')
        img = Image.frombytes('RGB', (width,height), buffer.raw, 'raw', 'BGRX')
        if all(lo == hi for lo, hi in img.getextrema()):
            raise RuntimeError('Blank screenshot')
        img.save(OUT / (name+'.png'))
        return {'name':name, 'size':[width,height], 'window_origin':[rect.left,rect.top]}
    finally:
        g.SelectObject(memory, old)
        g.DeleteObject(bitmap)
        g.DeleteDC(memory)
        u.ReleaseDC(hwnd, dc)

if '--isolated' not in sys.argv:
    u.CreateDesktopW.argtypes = [wintypes.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
    u.CreateDesktopW.restype = wintypes.HANDLE
    u.CloseDesktop.argtypes = [wintypes.HANDLE]
    desktop_name = 'QuantWorkbenchQA_' + str(os.getpid())
    handle = u.CreateDesktopW(desktop_name, None, None, 0, 0x01FF, None)
    if not handle:
        raise ctypes.WinError()
    try:
        startup = subprocess.STARTUPINFO()
        startup.lpDesktop = desktop_name
        result = subprocess.run([sys.executable, __file__, '--isolated'], startupinfo=startup, capture_output=True, text=True)
        print(result.stdout)
        if result.returncode:
            print(result.stderr)
        sys.exit(result.returncode)
    finally:
        u.CloseDesktop(handle)

app = Workbench(state_path=OUT/f'capture_state_{time.time_ns()}.json')
diagnostics=(OUT/'layout_diagnostics.log').open('w',encoding='utf8')
faulthandler.dump_traceback_later(75,repeat=True,file=diagnostics)
app.withdraw()
app.geometry(geometry(1420, 940)+'+40+40')
app.report_callback_exception = lambda exc,value,tb: app.errors.append(str(value))
records=[]
note_geometry=[]
def check_notes(widget, name):
    from quant_workbench_app.ui_presentation import NoteLabel
    if isinstance(widget, NoteLabel) and widget.winfo_ismapped():
        note_geometry.append({'page':name,'text':widget.cget('text'),
            'width':widget.winfo_width(),'height':widget.winfo_height(),
            'requested':widget.winfo_reqheight(),'lines':widget.cget('height'),
            'display_lines':widget.count('1.0','end-1c','displaylines'),
            'end_visible':widget.dlineinfo('end-1c') is not None})
    for child in widget.winfo_children():check_notes(child,name)

def capture_market_ranges(panel, name):
    suffix = '_small' if 'small' in name else ''
    board = panel.market_board
    assert len(board.choices) == 4 and len(board.scenario_table.get_children()) == 6
    viewport = panel.overview_scroll
    assert board.winfo_rooty() + board.winfo_height() <= viewport.winfo_rooty() + viewport.winfo_height()
    for field, product in [('month_change', 'hog'), ('day_change', 'pork'),
                           ('month_change', 'corn'), ('day_change', 'soymeal')]:
        board.field.set(field)
        board.select_product(product)
        active = 'bars' in getattr(board.chart, '_tweens', {})
        app.update_idletasks()
        if active:
            assert 'bars' in board.chart._tweens, 'Layout interrupted the market chart transition'
        app.update()
        assert board.scenario_table.xview()[1] == 1.0
        if board.ordered and product in board.products:
            assert len(board.ordered) == 31
            assert board.product.get() == product and board.breadth.cget('text')
            assert all(board.chart.bbox(item)[3] <= board.chart.winfo_height()
                       for item in board.chart.find_all() if board.chart.type(item) == 'text')
        records.append(capture(app, f'market_{product}{suffix}'))
    board.field.set('day_change')
    board.select_product('hog')
    popup = board.open_quotes()
    popup.geometry(geometry(850, 480)+'+40+40' if suffix else geometry(958, 660)+'+40+40')
    app.update()
    records.append(capture(popup, 'market_quotes'+suffix))
    if board.detail.exists('广东'):
        board.detail.selection_set('广东')
        board.use_selected_quote()
        app.update()
        assert board.scenario_region == '广东'
        records.append(capture(app, 'market_scenario'+suffix))
    else:
        popup.destroy()
    board.price.set('bad')
    app.update()
    assert all(board.scenario_table.set(code, 'gap') == '—' for code in panel.overview_profiles)
    records.append(capture(app, 'market_invalid'+suffix))
    board.use_company_prices()
    app.update()
    panel.show_extra('industry', toggle=False)
    app.update()
    viewport.yview_moveto(max(0, panel.weekly_board.winfo_y()-8)/panel.overview_content.winfo_height())
    app.update()
    grid = panel.overview_quote_grid
    cards = grid.grid_slaves(row=0)
    assert len(cards) == 6
    viewport = panel.overview_scroll
    assert grid.winfo_rooty() + grid.winfo_height() <= viewport.winfo_rooty() + viewport.winfo_height()
    assert all(label.winfo_reqheight() <= label.winfo_height()
               for card in cards for label in card.winfo_children())
    chart_header = panel.overview_price_card.winfo_children()[0]
    controls = {button.cget('value'): button for button in chart_header.winfo_children()
                if button.winfo_class() == 'TRadiobutton'}
    history = [row['hog'] for row in panel.overview_data['price_history']]
    axis = panel.overview_price_figure.axes[0]
    for key, expected in [('year', history[-12:]), ('all', history)]:
        controls[key].invoke()
        app.update()
        assert list(axis.lines[0].get_ydata()) == expected
        records.append(capture(app, name if key == 'year' else 'overview_weekly'+suffix))
    viewport.yview_moveto(0)
    app.update()

def capture_provincial_map(panel, small=False):
    # Open through the displayed action, exactly as in the workbench.
    if panel.overview_map_button.instate(['disabled']):
        return
    before = set(panel.winfo_children())
    panel.overview_map_button.invoke()
    window, = set(panel.winfo_children()) - before
    try:
        window.geometry(geometry(900, 530)+'+40+40' if small else geometry(1050, 655)+'+40+40')
        suffix = '_small' if small else ''
        if not hasattr(window, 'snapshot'):
            app.update()
            records.append(capture(window, f'provincial_map_missing{suffix}'))
            return
        controls = {button.cget('value'): button for button in window.winfo_children()[0].winfo_children()
                    if button.winfo_class() == 'TRadiobutton'}
        for key in ('pork', 'hog', 'corn', 'soymeal'):
            if key not in window.snapshot['quotes']:
                continue
            controls[key].invoke()
            app.update()
            quotes = window.snapshot['quotes'][key]['prices']
            labels = [item.get_text() for item in window.ax.texts]
            assert len(labels) == 68
            for name, quote in quotes.items():
                position = labels.index(name)
                decimals = 0 if key in ('corn', 'soymeal') else 2
                assert labels[position + 1].rstrip('↑↓') == f"{quote['price']:.{decimals}f}"
            for name in {'台湾', '香港', '澳门'} - quotes.keys():
                assert labels[labels.index(name) + 1] == '—'
            renderer = window.canvas.get_renderer()
            boxes = [label.get_window_extent(renderer) for label in window.ax.texts]
            overlaps = [(labels[i - i % 2], labels[j - j % 2])
                        for i, box in enumerate(boxes) for j in range(i + 1, len(boxes))
                        if i // 2 != j // 2 and box.overlaps(boxes[j])]
            assert not overlaps, overlaps
            records.append(capture(window, f'provincial_map_{key}{suffix}'))
    finally:
        window.destroy()

try:
    app.deiconify()
    for _ in range(10):
        app.update()
        time.sleep(.02)
    panel = app.panel
    from quant_workbench_app.swine_live_sales import load_history
    panel.apply_months(load_history())
    assert panel is not None and app.container.winfo_children() == [panel]
    assert not panel.weekly_board.winfo_ismapped() and not panel.overview_company_section.winfo_ismapped()
    for index in range(len(panel.pages.tabs())):
        panel.pages.select(index)
        app.update()
        records.append(capture(app, f'pork_{index}'))
    panel.pages.select(panel.frames['overview'])
    app.update()
    capture_market_ranges(panel, 'pork_market_year')
    capture_provincial_map(panel)
    before = panel.overview_scroll.yview()[0]
    panel.overview_quote_grid.winfo_children()[0].winfo_children()[0].event_generate('<MouseWheel>',delta=-120)
    app.update()
    assert panel.overview_scroll.yview()[0] > before, 'Nested card wheel must scroll overview'
    panel.scroll_to_overview_companies();app.update()
    records.append(capture(app, 'overview_company_section'))
    panel.show_extra(None);app.update()
    for code in panel.overview_profiles:
        panel.overview_table.selection_set(code)
        details = panel.open_overview_company()
        details.geometry(geometry(990, 730)+'+40+40');app.update()
        records.append(capture(details, f'overview_cash_{code}'));details.destroy()
        source = panel.open_overview_original(panel.overview_profiles[code]['cost_source'])
        app.update()
        records.append(capture(source, f'cost_source_{code}'))
        source.destroy()
    for metric in ('capacity','price','hog_inventory','slaughter','pork_output','psy'):
        details = panel.open_overview_metric(metric)
        details.geometry(geometry(960, 700)+'+40+40');app.update()
        records.append(capture(details, f'overview_metric_{metric}'));details.destroy()
    details = panel.open_overview_sources();app.update()
    records.append(capture(details, 'overview_official_sources'))
    details.geometry('%dx%d+40+40' % details.minsize())
    app.update()
    records.append(capture(details, 'overview_official_sources_small'))
    details.destroy()
    # Check all data exports without activating an external application.
    folder = panel.export_overview()
    assert folder.is_relative_to(PROJECT/'runtime/exports/swine_overview')
    assert (folder/'companies.csv').is_file() and (folder/'sources.json').is_file()
    assert (folder/'cost_scenario.csv').is_file()
    if panel.overview_market_snapshot:
        assert (folder/'provincial_quotes.csv').is_file() and (folder/'market_snapshot.json').is_file()
    app.update()
    assert panel.overview_export_note.winfo_ismapped()
    assert panel.overview_export_note.winfo_rooty() >= panel.overview_scroll.winfo_rooty()
    records.append(capture(app, 'overview_export'))
    panel.overview_export_note.pack_forget()
    for section in ('cycle','companies','valuation'):
        panel.pages.select(panel.frames[section])
        if section == 'valuation': panel.toggle_valuation_details()
        for index in range(1,len(panel.research_books[section].tabs())):
            panel.research_books[section].select(index)
            app.update()
            records.append(capture(app,f'swine_deep_{section}'+('' if index==1 else f'_{index}')))
        panel.research_books[section].select(0)
        if section == 'valuation': panel.toggle_valuation_details()
    panel.pages.select(panel.frames['valuation'])
    for label, code in panel.valuation_names.items():
        panel.valuation_company.set(label)
        panel.draw_valuation()
        app.update()
        records.append(capture(app, f'swine_valuation_{code}'))
    panel.pages.select(panel.frames['companies'])
    for code in panel.valuation_names.values():
        panel.company_table.selection_set(code)
        panel.show_company()
        app.update()
        records.append(capture(app, f'swine_company_{code}'))
    panel.toggle_valuation_details()
    for label,code in panel.deep_names.items():
        panel.pages.select(panel.frames['companies']);panel.research_books['companies'].select(1)
        panel.funding_company.set(label);panel.calculate_funding();app.update()
        records.append(capture(app,f'swine_funding_{code}'))
        panel.pages.select(panel.frames['valuation']);panel.research_books['valuation'].select(1)
        panel.recovery_company.set(label);panel.calculate_recovery();app.update()
        records.append(capture(app,f'swine_recovery_{code}'))
    panel.research_books['companies'].select(0);panel.research_books['valuation'].select(2)
    for label,code in panel.bridge_names.items():
        panel.bridge_company.set(label);panel.calculate_profit_bridge();app.update()
        records.append(capture(app,f'swine_profit_bridge_{code}'))
    panel.research_books['valuation'].select(0)
    panel.toggle_valuation_details()
    sources=panel.open_source_catalog();sources.geometry(geometry(1000, 680)+'+40+40');sources.source_query.set('002714');app.update()
    records.append(capture(sources, 'swine_source_search'))
    sources.geometry('%dx%d+40+40' % sources.minsize())
    app.update()
    records.append(capture(sources, 'swine_source_search_small'))
    sources.destroy()
    prices=panel.open_price_observations();prices.geometry(geometry(1060, 660)+'+40+40');app.update()
    records.append(capture(prices, 'swine_price_observations'))
    prices.geometry('%dx%d+40+40' % prices.minsize())
    app.update()
    records.append(capture(prices, 'swine_price_observations_small'))
    prices.destroy()
    report = app.open_reports()
    report.geometry(geometry(1000, 740)+'+40+40')
    app.update()
    records.append(capture(report, 'pork_reading_dialog'))
    report.destroy()
    panel.company_table.selection_set(next(iter(panel.valuation_names.values())))
    panel.show_company()
    panel.valuation_company.set(next(iter(panel.valuation_names)))
    panel.draw_valuation()
    app.geometry(geometry(1100, 700)+'+40+40')
    for index in range(len(panel.pages.tabs())):
        panel.pages.select(index)
        app.update()
        records.append(capture(app, f'pork_small_{index}'))
        if index == 0:
            capture_market_ranges(panel, 'pork_small_market_year')
            capture_provincial_map(panel, small=True)
            panel.scroll_to_overview_companies();app.update()
            records.append(capture(app, 'pork_small_overview_jump'))
            panel.overview_scroll.yview_moveto(1.0);app.update()
            records.append(capture(app, 'pork_small_overview_bottom'))
            panel.show_extra(None)
    for section in ('cycle','companies','valuation'):
        panel.pages.select(panel.frames[section])
        if section == 'valuation': panel.toggle_valuation_details()
        for index in range(1,len(panel.research_books[section].tabs())):
            panel.research_books[section].select(index)
            app.update()
            records.append(capture(app,f'swine_deep_small_{section}'+('' if index==1 else f'_{index}')))
            check_notes(panel,f'swine_deep_small_{section}_{index}')
        panel.research_books[section].select(0)
        if section == 'valuation': panel.toggle_valuation_details()
    panel.pages.select(panel.frames['companies'])
    for code in panel.valuation_names.values():
        panel.company_table.selection_set(code)
        panel.show_company()
        app.update()
        records.append(capture(app, f'swine_company_small_{code}'))
    panel.pages.select(panel.frames['valuation'])
    for label,code in panel.valuation_names.items():
        panel.valuation_company.set(label)
        panel.draw_valuation()
        app.update()
        records.append(capture(app,f'swine_valuation_small_{code}'))
    panel.toggle_valuation_details()
    panel.research_books['valuation'].select(0)
    app.update()
    records.append(capture(app, 'valuation_model_small'))
    panel.toggle_valuation_details()
    panel.pages.select(panel.frames['cycle'])
    for key in panel.cycle_mode_buttons:
        panel.cycle_mode_buttons[key].invoke()
        app.update()
        records.append(capture(app,'cycle_'+key+'_small'))
    panel.pages.select(panel.frames['companies'])
    for scope,name in [('观察公司','watch'),('全部候选及边界','all')]:
        panel.company_scope.set(scope)
        panel.filter_companies()
        app.update()
        records.append(capture(app, 'companies_'+name+'_small'))
    panel.company_scope.set('核心生猪公司')
    panel.filter_companies()
    panel.company_modes['earnings'].invoke()
    app.update()
    records.append(capture(app, 'company_earnings_small'))
    panel.company_more.invoke()
    app.update()
    records.append(capture(app, 'company_more_small'))
    panel.company_more.invoke()
    panel.company_modes['liquidity'].invoke()
    panel.pages.select(panel.frames['overview'])
    app.update()
    panel.market_board.select_product('hog')
    panel.cycle_mode_buttons['feed'].invoke()
    panel.valuation_company.set(next(iter(panel.valuation_names)))
    panel.draw_valuation()
    app.state('zoomed')
    for _ in range(4):
        app.update()
        time.sleep(.05)
    for i in range(4):
        panel.pages.select(i)
        app.update()
        records.append(capture(app, f'pork_zoom_{i}'))
    metrics={'dpi':app.display_dpi,'scaling':float(app.tk.call('tk','scaling')),
             'font':FONT, 'numeric_font':NUMBER, 'maximized':[app.winfo_width(),app.winfo_height()],
             'chart_ratio':panel.valuation_display_canvas.device_pixel_ratio}
    (OUT/'display.json').write_text(json.dumps(metrics,ensure_ascii=False,indent=2),encoding='utf8')
    clipped=[row for row in note_geometry if not row['end_visible'] or row['height']<row['requested']]
    if clipped:
        raise RuntimeError('Clipped explanatory text: '+str([(row['page'],row['text'][:40]) for row in clipped]))
    if app.errors:
        raise RuntimeError(str(app.errors))
finally:
    faulthandler.cancel_dump_traceback_later()
    diagnostics.close()
    app.destroy()
    (OUT/'capture_report.json').write_text(json.dumps({'captures':records,'errors':app.errors},ensure_ascii=False,indent=2),encoding='utf-8')
    (OUT/'note_geometry.json').write_text(json.dumps(note_geometry,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps({'captures':len(records),'errors':app.errors}))
