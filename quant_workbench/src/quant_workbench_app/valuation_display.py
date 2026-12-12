"""Compare valuation history with the earnings required by a fixed PE scenario."""
import tkinter as tk
from datetime import datetime
from tkinter import ttk

import numpy as np
import pandas as pd
from matplotlib.dates import DateFormatter, date2num
from matplotlib.path import Path as PlotPath
from matplotlib.ticker import FixedLocator, MaxNLocator

from .display import px
from .motion import reveal_chart
from .swine_data import ROOT, finite, read
from .ui_presentation import DOWN_COLOR, UP_COLOR, NoteLabel
from .widgets import chart
from .workbench_theme import FONT, INK, MUTED, RULE, SELECTED, SOFT, card_corners

PLUM = '#70508f'
SCENARIO_PE = 15


def formatted(value, unit='', scale=1):
    return '未取得' if value is None else f'{value / scale:,.2f}{unit}'


def date_text(value):
    return datetime.strptime(value, '%Y%m%d').strftime('%Y-%m-%d') if value else '未取得'


def pe_text(row):
    pe = row['pe_ttm']
    if pe is None:
        return '未取得'
    return formatted(pe, ' 倍') if pe > 0 else '非正值，不适用'


def history_path(row):
    path = ROOT / 'data/history' / (row['code'] + '.json')
    return path if path.exists() else ROOT / 'data' / (row['code'] + '.json')


def pb_history(row):
    """Use the same observations as company_record, preserving gaps for invalid PB."""
    start, end = row['pb_start'], row['quote_date']
    if not start or not end:
        return pd.Series(dtype=float)
    observations = {
        r['trade_date']: finite(r.get('pb')) for r in read(history_path(row))['daily_basic']
        if start <= r['trade_date'] <= end
    }
    observations.update({r['trade_date']: finite(r.get('pb')) for r in row.get('extension', ())
                         if start <= r['trade_date'] <= end})
    series = pd.Series(observations, dtype=float).sort_index()
    series.index = pd.to_datetime(series.index)
    return series.where(series > 0)


def valuation_data(panel):
    """Use one snapshot for both views. Cache only its price history, never today's quote."""
    choice = panel.valuation_company.get()
    code = panel.valuation_names.get(choice, choice)
    row = panel.by_code[code]
    extra = getattr(panel, 'live_valuation', {}).get('items', {}).get(code, ())
    if extra and extra[-1]['trade_date'] > (row['quote_date'] or ''):
        quote = extra[-1]
        row = dict(row, close=quote['close'], quote_date=quote['trade_date'], pb=quote['pb'],
                   market_cap=quote['total_mv'] * 10000, pe_ttm=quote['pe_ttm'], extension=extra)
    path = history_path(row)
    # Include every additional observation, since the provider may revise a prior trading day.
    modified = path.stat().st_mtime_ns if path.exists() else None
    key = (path, modified, row['pb_start'], row['quote_date'],
           tuple((r['trade_date'], r.get('pb')) for r in row.get('extension', ())))
    if not hasattr(panel, '_valuation_history'):
        panel._valuation_history = {}
    previous, history = panel._valuation_history.get(code, (None, None))
    if key != previous:
        history = pb_history(row)
        panel._valuation_history[code] = (key, history)
    if 'extension' in row:
        pb = row['pb']
        count = int(history.count())
        rank = int((history <= pb).sum()) / count if pb and pb > 0 and count else None
        row.update(pb_count=count, pb_percentile=rank)
    return row, history


def valuation_row(panel):
    return valuation_data(panel)[0]


def annual_profits(row):
    """Annual reported parent profit, in RMB 100m. Keep missing years distinct from zero."""
    values = {int(r['year']): r['net_profit'] / 1e8 if r['net_profit'] is not None else None
              for r in row['annual_history']}
    if not values:
        return {}
    return {year: values.get(year) for year in range(min(values), max(values) + 1)}


def required_profit(row, pe=SCENARIO_PE):
    cap = row['market_cap']
    return cap / pe / 1e8 if cap is not None and cap > 0 else None


def valuation_cards(row, history):
    profits = annual_profits(row)
    year = max(profits, default=None)
    latest = profits.get(year)
    required = required_profit(row)
    published = [v for v in profits.values() if v is not None]
    comparison = '总市值未取得' if required is None else '历史年度数据不足'
    if required is not None and published:
        reached = sum(v >= required for v in published)
        comparison = f'{len(published)} 个财年中有 {reached} 年达到'
    gap = None if required is None or latest is None else required - latest
    title = '较上年实绩的差额'
    if gap is not None:
        if gap > 0:
            title = f'较 {year} 年还需增加'
        elif gap < 0:
            title = f'{year} 年实绩已超出'
        else:
            title = f'与 {year} 年实绩持平'
    rank = row['pb_percentile']
    median = None if history.count() == 0 else history.median()
    return (
        ('市净率 PB', formatted(row['pb'], '倍'), f"历史中位数  {formatted(median, ' 倍')}"),
        ('历史 PB 分位', f'{rank:.1%}' if rank is not None else '未取得',
         f"{date_text(row['pb_start'])} 起  ·  {history.count():,} 个正值"),
        (f'{SCENARIO_PE} 倍 PE 所需年归母净利', formatted(required, ' 亿元'), comparison),
        (title, formatted(abs(gap) if gap is not None else None, ' 亿元'),
         f"{year} 年归母净利  {formatted(latest, ' 亿元')}" if year else '年度归母净利未取得'),
    )


def open_valuation_source(panel):
    row = valuation_row(panel)
    table = '\n'.join(
        f"{r['year']} 年        {formatted(r['net_profit'], ' 亿元', 1e8)}          公告 {date_text(r['ann_date'])}"
        for r in reversed(row['annual_history']))
    panel.winfo_toplevel().document(
        '估值口径与来源',
        f"{row['name']}   {row['code']}    ·    行情快照 {date_text(row['quote_date'])}\n\n"
        f"收盘 {formatted(row['close'], ' 元')}    财报期末 {date_text(row['period'])}\n"
        f"市净率  ·  {row['history_scope']}。起始日期 {date_text(row['pb_start'])}。"
        "分位为小于或等于快照 PB 的正值笔数占全部正值的比例。阴影对应全样本第 25 至 75 百分位，"
        "未按各历史日期滚动计算。不同公司的样本期可能不同。\n\n"
        f"利润试算  ·  总市值 {formatted(row['market_cap'], ' 亿元', 1e8)} 除以假设的 {SCENARIO_PE} 倍 PE。"
        "数据源总市值未对 A/H 两地股价分别计价。历史达到次数只比较已披露年度的归母净利润与本次试算值，"
        "未剔除非经常性损益，不能用于推断未来达标概率。各项均按未舍入值计算。\n\n"
        f"归母净利润  ·  最近财报期末 {date_text(row['period'])}，当期累计 {formatted(row['net_profit'], ' 亿元', 1e8)}。"
        "年度对比只取完整财年，未将中期累计值年化。\n\n"
        f"{table or '未取得年度数据'}\n\n"
        "Tushare  ·  daily_basic（close、pb、pe_ttm、total_mv）与 income（n_income_attr_p）\n"
        f"日终更新取自 Tushare daily_basic。交易所快照仅用于行情对照，报价可能延迟。\n"
        f"历史估值及年度报表    {history_path(row)}\n当期报表    {row['source_path']}")


def build_display(panel):
    parent = panel.frames['valuation']
    book = panel.research_books['valuation']
    book.pack_forget()
    toolbar = ttk.Frame(parent)
    toolbar.pack(fill='x', pady=(0, 10))
    selector = tk.Frame(toolbar, bg=SELECTED, padx=px(8), pady=px(4))
    selector.pack(side='left')
    card_corners(selector, 8)
    style = ttk.Style(parent)
    style.configure('Peer.Toolbutton', padding=px((13, 6)), width=8, borderwidth=0, font=(FONT, 10),
                    background=SELECTED, foreground=MUTED, anchor='center')
    style.map('Peer.Toolbutton', background=[('selected', 'white'), ('active', SOFT)],
              foreground=[('selected', INK), ('active', INK)], font=[('selected', (FONT, 10, 'bold'))])
    for label, code in panel.valuation_names.items():
        ttk.Radiobutton(selector, text=panel.by_code[code]['name'], value=label,
                        variable=panel.valuation_company, style='Peer.Toolbutton',
                        command=panel.draw_valuation).pack(side='left')
    display = ttk.Frame(parent)
    display.pack(fill='both', expand=True)
    panel.valuation_display = display
    panel.valuation_display_book = book
    panel.valuation_display_details = False

    def toggle():
        panel.valuation_display_details = not panel.valuation_display_details
        if panel.valuation_display_details:
            # Detail tabs have their own company selectors. Synchronize where supported.
            code = panel.valuation_names[panel.valuation_company.get()]
            for names, variable, calculate in (
                    (panel.deep_names, panel.recovery_company, panel.calculate_recovery),
                    (panel.bridge_names, panel.bridge_company, panel.calculate_profit_bridge)):
                match = next((name for name, candidate in names.items() if candidate == code), None)
                if match is not None and variable.get() != match:
                    variable.set(match)
                    calculate()
            if book.index('current') == 2 and code not in panel.bridge_names.values():
                book.select(0)
            toolbar.pack_forget()
            display.pack_forget()
            book.pack(fill='both', expand=True)
            back.place(relx=1, anchor='ne')
            back.lift()
            panel.draw_valuation()
        else:
            back.place_forget()
            book.pack_forget()
            toolbar.pack(fill='x', pady=(0, 10))
            display.pack(fill='both', expand=True)
            refresh_display(panel)

    panel.toggle_valuation_details = toggle
    back = ttk.Button(parent, text='返回估值概览', command=toggle, style='Accent.TButton')
    button = ttk.Button(toolbar, text='模型与明细', command=toggle, style='Accent.TButton')
    button.pack(side='right')
    sources = ttk.Button(toolbar, text='口径与来源', command=lambda: open_valuation_source(panel))
    sources.pack(side='right', padx=10)
    info = tk.Frame(display, bg='#f5f5f7')
    info.pack(fill='x', pady=px((3, 11)))
    panel.equity_quote = tk.Label(info, font=(FONT, 11), bg='#f5f5f7', cursor='hand2', bd=0)
    panel.equity_quote.pack(side='right')
    panel.equity_quote.bind('<Button-1>', lambda _: panel.winfo_toplevel().open_live('equities'))
    panel.valuation_display_date = tk.Label(info, font=(FONT, 10), fg=MUTED, bg='#f5f5f7', anchor='w', bd=0)
    panel.valuation_display_date.pack(side='left', fill='x', expand=True)
    cards = tk.Frame(display, bg='white')
    cards.pack(fill='x', pady=(0, 6))
    panel.valuation_display_values = []
    panel.valuation_cards = []
    for i in range(3):
        cards.columnconfigure(i, weight=1, uniform='valuation')
        card = tk.Frame(cards, bg='white', padx=px(18), pady=px(14))
        card.grid(row=0, column=i, sticky='nsew')
        title = tk.Label(card, bg='white', fg=MUTED, font=(FONT, 10))
        title.pack(anchor='w')
        value = tk.Label(card, bg='white', fg=INK, font=(FONT, 23, 'bold'))
        value.pack(anchor='w', pady=(3, 4))
        note = tk.Label(card, bg='white', fg=MUTED, font=(FONT, 10))
        note.pack(anchor='w')
        panel.valuation_display_values.append(value)
        panel.valuation_cards.append((title, value, note))
    for i in range(1, 3):
        tk.Frame(cards, bg=RULE).place(relx=i / 3, rely=.18, relheight=.64, width=1)
    footer = NoteLabel(display, text='年度归母净利含非经常性损益。15 倍 PE 按数据源总市值反推，A/H 股未分市场计价。试算结果不代表盈利预测。')
    footer.pack(side='bottom', fill='x', pady=(4, 0))
    card_corners(cards)
    panel.valuation_display_figure, panel.valuation_display_canvas = chart(display, 300)
    plot = panel.valuation_display_canvas.get_tk_widget()
    plot.configure(bg='white')
    card_corners(plot)
    bind_chart_details(panel.valuation_display_canvas)
    refresh_display(panel)


def refresh_display(panel, history=None, row=None):
    if not hasattr(panel, 'valuation_display_figure'):
        return
    if row is None:
        row, current = valuation_data(panel)
        if history is None:
            history = current
    elif history is None:
        history = pb_history(row)
    pb, rank, target, gap = valuation_cards(row, history)
    target = (target[0], target[1], gap[0] + '  ' + gap[1])
    for widgets, fields in zip(panel.valuation_cards, (pb, rank, target)):
        for widget, field in zip(widgets, fields):
            widget.configure(text=field)
    panel.winfo_toplevel().paint_quote(panel.equity_quote, row['code'])
    panel.valuation_display_date.configure(
        text=f"{row['name']}   {row['code']}     ·     日终估值 {date_text(row['quote_date'])}"
             f"     ·     总市值 {formatted(row['market_cap'], ' 亿元', 1e8)}"
             f"     ·     PE（TTM）{pe_text(row)}")
    if not panel.valuation_display_details:
        show_comparison(panel.valuation_display_canvas, row, history)


def show_comparison(canvas, row, history, scenario_pb=None):
    """An unchanged quote, a haircut edit or a reselected company need no new plot."""
    key = (row['code'], row['market_cap'], tuple(annual_profits(row).items()), scenario_pb)
    previous = getattr(canvas, '_comparison_key', None)
    if canvas.figure.axes and previous == key and canvas._comparison_history is history:
        return
    draw_comparison(canvas.figure, row, history, scenario_pb)
    canvas._comparison_key = key
    canvas._comparison_history = history
    if previous and previous[0] != key[0] and canvas.get_tk_widget().winfo_ismapped():
        reveal_chart(canvas)
    canvas.draw_idle()


def bind_chart_details(canvas):
    """Use a native readout so pointer movement does not redraw the entire figure."""
    widget = canvas.get_tk_widget()
    readout = tk.Label(widget, bg=INK, fg='white', padx=9, pady=5, font=(FONT, 10))

    def inspect(event):
        if event.inaxes is None or event.xdata is None:
            readout.place_forget()
            return
        text = event.inaxes.format_coord(event.xdata, event.ydata)
        if not text:
            readout.place_forget()
            return
        readout.configure(text=text)
        y = widget.winfo_height() - event.y
        left = event.x < widget.winfo_width() / 2
        readout.place(x=event.x + (12 if left else -12), y=y, anchor='w' if left else 'e')

    canvas.mpl_connect('motion_notify_event', inspect)
    canvas.mpl_connect('figure_leave_event', lambda _: readout.place_forget())
    canvas.mpl_connect('draw_event', lambda _: readout.place_forget())
    canvas.mpl_connect('resize_event', lambda _: _size_comparison(canvas.figure))


def _size_comparison(figure):
    """Reserve title and label space in points instead of remeasuring all artists on every draw."""
    figure.set_layout_engine('none')
    width, height = figure.get_size_inches() * 72
    if width > 180 and height > 75:
        figure.subplots_adjust(left=35 / width, right=1 - 15 / width,
                               top=1 - 38 / height, bottom=30 / height, wspace=110 / (width - 105))


def shade_history(ax, history, dates):
    """Clip one low-cost gradient to the observed curve, keeping data gaps open."""
    low, high = history.min(), history.max()
    if low == high or len(dates) < 2:
        return
    areas = ax.fill_between(dates, history.to_numpy(), low, color='none')
    rgba = np.empty((128, 1, 4), dtype=np.uint8)
    rgba[:, 0, :3] = [250, 135, 54]
    rgba[:, 0, 3] = np.linspace(3, 76, len(rgba))
    image = ax.imshow(rgba, extent=(dates[0], dates[-1], low, high), aspect='auto',
                      origin='lower', interpolation='nearest', zorder=1)
    image.set_clip_path(PlotPath.make_compound_path(*areas.get_paths()), ax.transData)
    image.sticky_edges.x.clear()
    image.sticky_edges.y.clear()
    ax.autoscale()


def _comparison_axes(figure):
    """Keep the axes and tick objects. Remove every previous company's data artist."""
    if len(figure.axes) == 2:
        for axis in figure.axes:
            for bars in list(axis.containers):
                bars.remove()
            for item in (*axis.patches, *axis.lines, *axis.collections, *axis.images, *axis.texts):
                item.remove()
            axis.relim()
            axis.set_autoscale_on(True)
            axis.set_axis_on()
            axis.set_title('', loc='right')
            axis.format_coord = lambda x, y: ''
        return figure.axes
    figure.set_facecolor('white')
    ax, profit = figure.subplots(1, 2)
    for axis in (ax, profit):
        axis.spines[:].set_visible(False)
        axis.tick_params(length=0, pad=7, colors=MUTED)
        axis.yaxis.set_major_locator(MaxNLocator(nbins=5))
        axis.set_axisbelow(True)
        axis.grid(axis='y', color=RULE, linewidth=.55)
        axis.format_coord = lambda x, y: ''
    ax.set_title('历史市净率  /  倍', loc='left', color=INK, fontsize=12, weight='bold', y=1)
    profit.set_title('年度归母净利润  /  亿元', loc='left', color=INK, fontsize=12, weight='bold', y=1)
    _size_comparison(figure)
    return ax, profit


def draw_comparison(figure, row, history, scenario_pb=None):
    ax, profit = _comparison_axes(figure)
    if history.count():
        dates = date2num(history.index)
        q1, q3 = history.quantile([.25, .75])
        ax.axhspan(q1, q3, facecolor='#efeaf7', edgecolor='none', zorder=0)
        ax.plot(dates, history, color='#b65728', linewidth=1.33, solid_capstyle='round')
        shade_history(ax, history, dates)
        if pd.notna(history.iloc[-1]):
            ax.scatter(dates[-1], history.iloc[-1], s=62, color='#d9612e', edgecolor='white', zorder=5)
        ax.margins(x=.025, y=.09)
        # Keep the extra plot margin from adding an apparent future year in December.
        first, last = history.index[0].year, history.index[-1].year
        years = range(first, last + 1, 2 if last - first > 6 else 1)
        ax.xaxis.set_major_locator(FixedLocator(date2num([datetime(year, 1, 1) for year in years])))
        ax.xaxis.set_major_formatter(DateFormatter('%Y'))

        def inspect_pb(x, y):
            i = min(dates.searchsorted(x), len(dates) - 1)
            if i and x - dates[i - 1] < dates[i] - x:
                i -= 1
            value = history.iloc[i]
            label = f'{value:.2f} 倍' if pd.notna(value) else '未取得正值'
            return f'{history.index[i]:%Y-%m-%d}    PB  {label}'

        ax.format_coord = inspect_pb
        if scenario_pb is None:
            ax.set_title(f'25%–75% 分位带  {q1:.2f}–{q3:.2f}', loc='right', fontsize=10, color=PLUM)
        else:
            ax.axhline(scenario_pb, color=PLUM, linestyle='--', linewidth=1.2)
            ax.set_title(f'虚线  情景 PB  {scenario_pb:g} 倍', loc='right', fontsize=10, color=PLUM)
    else:
        ax.set_axis_off()
        ax.text(.5, .5, '未取得历史 PB 正值', ha='center', color=MUTED, transform=ax.transAxes)

    annual = annual_profits(row)
    known = {year: value for year, value in annual.items() if value is not None}
    if known:
        bars = profit.bar(list(known), list(known.values()), width=.54,
                          color=[UP_COLOR if value >= 0 else DOWN_COLOR for value in known.values()])
        profit.bar_label(bars, labels=[f'{v:+.1f}' if v else '0' for v in known.values()],
                         padding=3, color=INK, fontsize=9,
                         bbox={'facecolor': 'white', 'edgecolor': 'none', 'pad': .3, 'alpha': .9})
    if annual:
        profit.format_coord = lambda x, y: (f"{round(x)} 年归母净利  {formatted(annual[round(x)], ' 亿元')}"
                                             if round(x) in annual else '')
        profit.set_xticks(list(annual))
        profit.set_xlim(min(annual) - .6, max(annual) + .6)
        for year, value in annual.items():
            if value is None:
                profit.annotate('缺失', (year, 0), xytext=(0, 4), textcoords='offset points',
                                va='bottom', ha='center', color=MUTED)
    else:
        profit.text(.5, .5, '未取得年度利润', ha='center', color=MUTED, transform=profit.transAxes)
        profit.set_xticks([])
    profit.axhline(0, color='#a8a8ad', linewidth=.8)
    required = required_profit(row)
    if required is not None:
        profit.axhline(required, color=PLUM, dashes=(4, 3), linewidth=1.25)
        profit.set_title(f'虚线  {SCENARIO_PE} 倍 PE 试算  {required:.2f}', loc='right', fontsize=10, color=PLUM)
    profit.margins(y=.18)
