"""Industry snapshots and comparable feed-price and company sales series."""
import os
import re
import tkinter as tk
import webbrowser
from statistics import median
from tkinter import font, ttk

import pandas as pd
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator
from matplotlib.transforms import Bbox

from .display import NUMBER, geometry, px
from .motion import animate, cancel, finish_chart, reveal_chart
from .paths import PROJECT
from .swine_data import ROOT, read
from .swine_overview import OVERVIEW_ROOT
from .ui_presentation import change_color, style_figure
from .widgets import text_panel
from .workbench_theme import ACCENT, FONT, INK, MUTED, RULE, SELECTED, card_corners

APRICOT = '#df723a'
LINES = (ACCENT, '#7554b8', '#b45c25', '#a44272')
SUPPLY = ('能繁母猪存栏', '生猪出栏', '猪肉产量')
ONLINE_REPORT = re.compile(
    r'https://(?:xmsyj\.moa\.gov\.cn/jcyj/\d{6}/t\d{8}_\d+\.htm|'
    r'static\.cninfo\.com\.cn/finalpage/\d{4}-\d{2}-\d{2}/\d+\.pdf)', re.IGNORECASE)
MODES = {
    'feed': ('猪料比', '育肥猪配合饲料'),
    'corn': ('猪粮比', '玉米'),
    'price_per_kg': ('公司售价', '元/公斤'),
    'volume_10k': ('公司销量', '万头'),
    'revenue_100m': ('销售收入', '亿元'),
}


def _set_ratios(row):
    for key in ('feed', 'corn'):
        price = row.get(key)
        row[key + '_ratio'] = row['hog'] / price if price and price > 0 and row['hog'] is not None else None


def weekly_samples(data):
    """Fill the last point only from the matching weekly bulletin, never a nearby week."""
    latest = data['latest_price']
    products = data.get('weekly_products', {})
    samples = {}
    for raw in data['price_history']:
        row = dict(raw)
        if (row['source'] == latest['source'] and row.get('observation_date')
                and row['observation_date'] == latest['observation_date']
                and row['hog'] == latest['hog'] == products.get('hog', {}).get('value')):
            for key in ('feed', 'corn'):
                product = products.get(key, {})
                if product.get('unit') == '元/公斤':
                    row[key] = product.get('value')
        _set_ratios(row)
        samples[row['period']] = row
    return samples


def _months(records):
    return [str(month) for month in pd.period_range(min(records), max(records), freq='M')]


def _append_weeks(samples, week):
    """Use the observation month, even for bulletins published the following month."""
    updated = samples.copy()
    history = week.get('history')
    for report in history.values() if history else (week,):
        observed = report['observed']
        period = observed[:7]
        old = updated.get(period)
        if old and ('url' not in old or (observed, report['date']) < (old['observation_date'], old['publication'])):
            continue
        items = report['items']
        hog = items.get('生猪', {}).get('value')
        row = {'period': period, 'observation_date': observed, 'publication': report['date'],
               'url': report['url'], 'hog': hog}
        for key in ('feed', 'corn'):
            row[key] = items.get(MODES[key][1], {}).get('value')
        _set_ratios(row)
        updated[period] = row
    return updated


def _append_sales(months, sales, firms):
    """Preserve the snapshot's four issuers, units and gaps, including partial months."""
    updated = {period: rows.copy() for period, rows in months.items()}
    for ticker, records in sales.items():
        code = ticker[:6]
        if code not in firms:
            continue
        for record in records:
            if record['code'] != ticker:
                continue
            period = record['period']
            old = updated.get(period, {}).get(code)
            if old and (old.get('source_path') or record['date'] < old['publication']):
                continue
            updated.setdefault(period, {})[code] = {
                'month': period, 'code': code, 'volume_10k': record['volume'], 'price_per_kg': record['price'],
                'revenue_100m': record['revenue'], 'scope': record['scope'], 'title': record['title'],
                'publication': record['date'], 'source': record['url'], 'source_path': None,
            }
    return updated


def indexed_values(values):
    """Use a common base month, even when a later month has a valid observation."""
    base = values[0]
    return [x / base * 100 if x is not None and base else None for x in values]


def _value(number):
    return '—' if number is None else f'{number:,.2f}'


def supply_summary(facts):
    """Describe only the observed contrast between period-end stock and cumulative flows."""
    change = {r['indicator']: r['yoy'] for r in facts if r.get('yoy') is not None}
    if change.get('能繁母猪存栏', 0) < 0 and change.get('生猪出栏', 0) > 0 and change.get('猪肉产量', 0) > 0:
        return '全国能繁母猪存栏同比下降，出栏和猪肉产量同比增长'
    return '全国生猪供给'


def supply_details(data):
    """Keep the policy benchmark and slaughterhouse quote in the full snapshot."""
    facts = {r['indicator']: r for r in data['facts']}
    lines = [f"全国生猪供给　研究快照 {data['as_of']}", '']
    for row in data['facts']:
        value = row['value']
        shown = _value(value) if value is None or row['unit'] == '元/公斤' else f'{value:,.0f}'
        yoy = row.get('yoy')
        change = f'　同比 {yoy:+.1f}%' if yoy is not None else ''
        lines.append(f"{row['indicator']}　{shown} {row['unit']}{change}　{row['period']}")
    actual = facts.get('能繁母猪存栏', {}).get('value')
    target = facts.get('能繁母猪正常保有量目标', {}).get('value')
    if actual is not None and target:
        lines.append(f'\n能繁母猪存栏为政策目标的 {actual / target:.1%}。')
    lines += ['存栏为期末数，出栏和产量为年初累计。屠企收购价与全国集贸市场价格分列。', '', data['interpretation']]
    return '\n'.join(lines)


def ratio_details(samples, periods, key, index):
    """Include the actual historical extremes with dates, using the plotted observations."""
    series = [samples.get(p, {}).get(key + '_ratio') for p in periods]
    values = [v for v in series if v is not None]
    if not values:
        return '未取得可比样本。'
    center = median(values)
    deviation = _change(series[index], center)[0]
    high, low = max(values), min(values)
    return (f'全样本 {len(values)} 期　中位数 {_value(center)}　所选样本较中位数 {deviation}\n'
            f'最高 {_value(high)}（{periods[series.index(high)]}）　最低 {_value(low)}（{periods[series.index(low)]}）')


def _change(value, previous):
    if value is None or not previous:
        return '—', MUTED
    delta = value / previous - 1
    return (f'{delta:+.1%}' if delta else '持平'), change_color(delta)


def _label(parent, text, size=10, color=INK, bold=False, *, family=FONT, **options):
    font = (family, size, 'bold' if bold else 'normal')
    return tk.Label(parent, text=text, bg=parent['bg'], fg=color, borderwidth=0,
                    font=font, padx=0, pady=0, **options)


def _shade_curve(ax, series):
    """Render one feathered fill per continuous run, keeping the line's data limits."""
    if len(series) < 2:
        return
    bottom, top = ax.get_ylim()
    values = [v if v is not None else float('nan') for v in series]
    area = ax.fill_between(range(len(values)), values, bottom, facecolor='none', edgecolor='none')
    fill = LinearSegmentedColormap.from_list('apricot', ['#ffffff', '#fcd7bd'])
    for path in area.get_paths():
        gradient = ax.imshow([[x] for x in range(128)], extent=(0, len(values) - 1, bottom, top),
                             aspect='auto', origin='lower', interpolation='bilinear', cmap=fill, zorder=1)
        gradient.set_clip_path(path, transform=ax.transData)
    ax.set_ylim(bottom, top)


class CycleViewMixin:
    def build_cycle(self):
        page = self.split_research_page('cycle', '周期概览', '供给传导与饲料')
        self._cycle_facts = read(ROOT / 'results/cycle.json')
        self._weekly = weekly_samples(read(OVERVIEW_ROOT / 'overview.json'))
        self._sales = {}
        for item in read(ROOT / 'results/monthly_operations.json'):
            self._sales.setdefault(item['month'], {})[item['code']] = item
        self._cycle_snapshot_latest = {True: max(self._weekly), False: max(self._sales)}
        codes = {code for rows in self._sales.values() for code in rows}
        self._firms = {r['code'][:6]: r['name'] for r in self.records if r['code'][:6] in codes}
        self._build_supply_band(page)

        body = tk.Frame(page, bg='white', padx=px(24), pady=px(18))
        card_corners(body, 20)
        body.pack(fill='both', expand=True)
        bar = tk.Frame(body, bg='white')
        bar.pack(fill='x', pady=px((0, 12)))
        selector = tk.Frame(bar, bg=SELECTED, padx=px(4), pady=px(4))
        selector.pack(side='left')
        card_corners(selector, 12, surround='white')
        self.cycle_mode = tk.StringVar(self, 'feed')
        self.cycle_period = tk.StringVar(self)
        self._cycle_periods = {}
        self._cycle_weekly = None
        self.cycle_mode_buttons = {}
        for key, (title, _) in MODES.items():
            button = ttk.Radiobutton(selector, text=title, variable=self.cycle_mode, value=key, cursor='hand2',
                                     command=self._choose_cycle, style='Peer.Toolbutton')
            button.pack(side='left')
            self.cycle_mode_buttons[key] = button
        ttk.Button(bar, text='样本与原文', style='Card.Quiet.TButton', command=self.open_cycle_sources).pack(side='right')
        self._cycle_select = ttk.Combobox(bar, textvariable=self.cycle_period, state='readonly', width=10)
        self._cycle_select.pack(side='right', padx=px((8, 14)))
        self._cycle_select.bind('<<ComboboxSelected>>', self._choose_cycle)
        self._cycle_select.bind('<MouseWheel>', lambda event: 'break')
        _label(bar, '观察月', color=MUTED).pack(side='right')

        # Reserve both text layouts so switching series doesn't resize and repaint the canvas.
        def line_height(family, size):
            return font.Font(root=body, font=(family, size, 'bold')).metrics('linespace')
        height = max(line_height(NUMBER, 29), line_height(FONT, 11) + line_height(NUMBER, 15))
        self._cycle_detail = tk.Frame(body, bg='white', height=height)
        self._cycle_detail.pack(fill='x')
        self._cycle_detail.pack_propagate(False)
        self._cycle_detail.grid_propagate(False)
        self._cycle_detail.grid_rowconfigure(0, weight=1)
        self._cycle_plot = plot = tk.Frame(body, bg='white')
        plot.pack(fill='both', expand=True)
        self._chart_note = _label(plot, '', 11, color=MUTED, justify='left', anchor='w')
        self._chart_note.pack(side='bottom', fill='x', pady=px((5, 0)))
        plot.bind('<Configure>', lambda event: self._chart_note.configure(wraplength=max(px(100), event.width - px(5))))
        self.cycle_canvas = self.cycle_figure = None
        self._cycle_background = None
        self._cycle_rendered = None
        plot.bind('<Map>', self._show_cycle)
        plot.bind('<Unmap>', self._hide_cycle)
        self.draw_cycle()

    def _build_cycle_canvas(self):
        self.cycle_figure = Figure(figsize=(6, 3), dpi=100, facecolor='white')
        self.cycle_canvas = FigureCanvasTkAgg(self.cycle_figure, master=self._cycle_plot)
        graph = self.cycle_canvas.get_tk_widget()
        graph.configure(width=px(300), height=px(150), highlightthickness=0, cursor='crosshair')
        graph.pack(fill='both', expand=True)
        self.cycle_canvas.mpl_connect('button_press_event', self._select_cycle_point)
        self.cycle_canvas.mpl_connect('draw_event', self._save_cycle_background)
        self.cycle_canvas.mpl_connect('motion_notify_event', self._preview_cycle)
        self.cycle_canvas.mpl_connect('figure_leave_event', self._preview_cycle)
        graph.bind('<Map>', lambda _: style_figure(self.cycle_figure), add='+')

    def _build_supply_band(self, page):
        snapshot = self._cycle_facts
        band = tk.Frame(page, bg='white', padx=px(24), pady=px(17))
        card_corners(band, 20)
        band.pack(fill='x', pady=px((4, 14)))
        head = tk.Frame(band, bg='white')
        head.pack(fill='x', pady=px((0, 16)))
        _label(head, supply_summary(snapshot['facts']), 15, bold=True).pack(side='left')
        _label(head, f"快照  {snapshot['as_of']}", 11, color=MUTED).pack(side='left', padx=px(14))
        self.cycle_live = ttk.Button(head, text='最新周报', style='Card.Accent.TButton', cursor='hand2',
                                     command=lambda: self.winfo_toplevel().open_live('industry'))
        self.cycle_live.pack(side='right')
        ttk.Button(head, text='统计与来源', style='Card.Quiet.TButton', command=self.open_cycle_facts).pack(
            side='right', padx=px((0, 8)))
        ttk.Button(head, text='供给试算', style='Card.Quiet.TButton', command=lambda: self.research_books['cycle'].select(
            self.deep_frames['cycle'])).pack(side='right', padx=px((0, 8)))
        strip = tk.Frame(band, bg=RULE)
        strip.pack(fill='x')
        visible = [r for r in snapshot['facts'] if r['indicator'] in SUPPLY]
        for column, row in enumerate(visible):
            strip.grid_columnconfigure(column, weight=1, uniform='supply')
            item = tk.Frame(strip, bg='white', padx=px(24) if column else 0)
            item.grid(row=0, column=column, sticky='nsew', padx=(1 if column else 0, 0))
            title = tk.Frame(item, bg='white')
            title.pack(anchor='w')
            _label(title, row['indicator'], 11, bold=True).pack(side='left')
            _label(title, row['period'], 11, color=MUTED).pack(side='left', padx=px((12, 0)))
            line = tk.Frame(item, bg='white')
            line.pack(anchor='w', pady=px((3, 0)))
            value = '—' if row['value'] is None else f"{row['value']:,.0f}"
            _label(line, value, 24, bold=True, family=NUMBER).pack(side='left')
            _label(line, row['unit'], 11, color=MUTED).pack(side='left', padx=px(6), anchor='s', pady=px((0, 5)))
            change = row.get('yoy')
            delta = f'同比 {change:+.1f}%' if change is not None else '同比 —'
            _label(line, delta, 11, color=change_color(change), bold=True).pack(
                side='left', anchor='s', padx=px((12, 0)), pady=px((0, 5)))

    def cycle_state(self):
        state = {'mode': self.cycle_mode.get(), 'period': self.cycle_period.get()}
        if state['period'] == self._periods[-1]:
            state['latest'] = True
        elif state['period'] == self._cycle_snapshot_latest[self._cycle_weekly]:
            state['latest'] = False
        return state

    def restore_cycle(self, state):
        if isinstance(state, dict) and isinstance(state.get('mode'), str) and state['mode'] in MODES:
            self._cycle_weekly = None
            self.cycle_mode.set(state['mode'])
            # Before live updates, the last snapshot month doubled as the default selection.
            saved = state.get('period', '')
            was_latest = saved == self._cycle_snapshot_latest[state['mode'] in ('feed', 'corn')]
            self.cycle_period.set('' if state.get('latest', was_latest) is True else saved)
            self.draw_cycle()

    def apply_cycle_updates(self, week=None, sales=None):
        """Publish verified additions on the UI thread, retaining both chart selections."""
        updated = {True: _append_weeks(self._weekly, week) if week else self._weekly,
                   False: _append_sales(self._sales, sales, self._firms) if sales else self._sales}
        changed = False
        for weekly, previous in ((True, self._weekly), (False, self._sales)):
            if updated[weekly] == previous:
                continue
            if self._cycle_periods.get(weekly) == max(previous):
                self._cycle_periods[weekly] = max(updated[weekly])
            if self._cycle_weekly == weekly:
                changed = True
                if self.cycle_period.get() == max(previous):
                    self.cycle_period.set(max(updated[weekly]))
        self._weekly, self._sales = updated[True], updated[False]
        if changed:
            self.draw_cycle()

    def _select_cycle_point(self, event):
        if event.inaxes is not None and event.button == 1 and event.xdata is not None:
            index = round(event.xdata)
            if 0 <= index < len(self._periods):
                self.cycle_period.set(self._periods[index])
                self._choose_cycle()

    def _save_cycle_background(self, event):
        """The curves and axes stay fixed while the user picks a different month."""
        self._cycle_background = self.cycle_canvas.copy_from_bbox(self.cycle_figure.bbox)
        self._focus_bounds = None
        self._hover_index = None
        self._paint_cycle_selection(1)

    def _paint_cycle_selection(self, t):
        index = self._cycle_index
        line = self._cycle_guide
        ax = line.axes
        line.set_xdata([index, index])
        line.set_linewidth(.85 + 1.2 * (1 - t))
        ax.draw_artist(line)
        for marker, values, size in self._cycle_markers:
            value = values[index]
            if value is not None:
                marker.set_data([index], [value])
                marker.set_markersize(size * (1 + .65 * (1 - t)))
                ax.draw_artist(marker)

    def _focus_cycle(self, t):
        if self._cycle_background is not None:
            self.cycle_canvas.restore_region(self._cycle_background)
            self._paint_cycle_selection(t)
            self.cycle_canvas.blit(self._focus_bounds)
            # Only the selected marker and guide change after the first frame.
            ax = self._cycle_guide.axes
            x = ax.transData.transform((self._cycle_index, 0))[0]
            self._focus_bounds = Bbox.from_extents(x - px(22), 0, x + px(22), self.cycle_figure.bbox.height)

    def _preview_cycle(self, event):
        """Show the value under the pointer without changing the selected report."""
        if self._cycle_background is None:
            return
        ax = self._hover_rule.axes
        index = None
        if event.name != 'figure_leave_event' and event.inaxes is ax and event.xdata is not None:
            index = max(0, min(round(event.xdata), len(self._periods) - 1))
        if index == self._hover_index:
            return
        cancel(self._cycle_plot, 'cycle-month')
        self._hover_index = index
        canvas = self.cycle_canvas
        canvas.restore_region(self._cycle_background)
        self._paint_cycle_selection(1)
        if index is not None:
            key = self.cycle_mode.get()
            period = self._periods[index]
            below = False
            if self._cycle_weekly:
                row = self._weekly.get(period, {})
                value = row.get(key + '_ratio')
                below = value is not None and value > sum(ax.get_ylim()) / 2
                note = f"{row.get('observation_date') or period}    {MODES[key][0]}  {_value(value)}"
            else:
                rows = self._sales.get(period, {})
                note = f"{period} · 实际值（{MODES[key][1]}）\n" + '\n'.join(
                    f"{name}    {_value(rows.get(code, {}).get(key))}" for code, name in self._firms.items())
            right = index >= len(self._periods) / 2
            self._hover_rule.set_xdata([index, index])
            self._hover_label.xy = (index, .08 if below else .92)
            self._hover_label.set_va('bottom' if below else 'top')
            self._hover_label.set_position((-12 if right else 12, 0))
            self._hover_label.set_ha('right' if right else 'left')
            self._hover_label.set_text(note)
            ax.draw_artist(self._hover_rule)
            ax.draw_artist(self._hover_label)
        canvas.blit()

    def _choose_cycle(self, event=None):
        self.draw_cycle(user=True)

    def draw_cycle(self, event=None, *, user=False):
        key = self.cycle_mode.get()
        weekly = key in ('feed', 'corn')
        if not user or self._cycle_weekly != weekly:
            self._periods = _months(self._weekly if weekly else self._sales)
            self._cycle_select.configure(values=self._periods)
        periods = self._periods
        if self._cycle_weekly is not None and self._cycle_weekly != weekly:
            self.cycle_period.set(self._cycle_periods.get(weekly, periods[-1]))
        if self.cycle_period.get() not in periods:
            self.cycle_period.set(periods[-1])
        self._cycle_weekly = weekly
        self._cycle_periods[weekly] = self.cycle_period.get()
        if not user or not self._cycle_plot.winfo_viewable():
            self._cycle_rendered = None
        self._show_cycle(user=user)

    def _hide_cycle(self, event):
        if self.cycle_canvas is not None:
            cancel(self._cycle_plot, 'cycle-month')
            finish_chart(self.cycle_canvas)
            self._hover_index = None

    def _show_cycle(self, event=None, *, user=False):
        if not self._cycle_plot.winfo_viewable():
            return
        initial = self.cycle_canvas is None
        if initial:
            self._build_cycle_canvas()
        self._focus_bounds = None
        key = self.cycle_mode.get()
        periods = self._periods
        weekly = self._cycle_weekly
        index = periods.index(self.cycle_period.get())
        if self._cycle_rendered == (key, index):
            if not user:
                self._focus_cycle(1)
            return
        cancel(self._cycle_plot, 'cycle-month')
        finish_chart(self.cycle_canvas)
        previous = self._cycle_rendered
        self._cycle_rendered = (key, index)
        self._cycle_index = index
        self._hover_index = None
        if previous and previous[0] == key and self._cycle_background is not None:
            self._update_cycle_values(index)
            animate(self._cycle_plot, 'cycle-month', self._focus_cycle, duration=180)
            return
        for child in self._cycle_detail.winfo_children():
            child.destroy()
        self._cycle_background = None
        self._cycle_markers = []
        self._cycle_readouts = []
        self.cycle_figure.clear()
        ax = self.cycle_figure.add_subplot()
        self.cycle_figure.subplots_adjust(left=.052, right=.972, top=.95, bottom=.145)
        ax.spines[:].set_visible(False)
        ax.grid(axis='y', color='#ebebee', linewidth=.55)
        ax.set_axisbelow(True)
        ax.tick_params(length=0, pad=8, colors=MUTED, labelsize=11)
        ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
        ax.margins(y=.07)
        margin = max(.2, len(periods) * .015)
        ax.set_xlim(-margin, len(periods) - 1 + margin)
        if weekly:
            ticks = [0] + [i for i, p in enumerate(periods) if i >= 5 and p.endswith('-01') and len(periods) - i > 5]
            if len(periods) > 1:
                ticks.append(len(periods) - 1)
        else:
            ticks = range(0, len(periods), max(1, (len(periods) + 11) // 12))
        ax.set_xticks(ticks, [periods[i].replace('-', '.') if weekly else f'{int(periods[i][5:])}月' for i in ticks])
        self._cycle_guide = ax.axvline(index, color='#f9d6c3' if weekly else '#dedee2', linewidth=.85, animated=True)
        if weekly:
            self._draw_weekly(ax, key)
        else:
            self._draw_operations(ax, key)
        self._update_cycle_values(index)
        self._hover_rule = ax.axvline(index, color='#a7a7ad', linewidth=.75, animated=True)
        self._hover_label = ax.annotate('', xy=(index, .92), xycoords=('data', 'axes fraction'), xytext=(12, 0),
                                        textcoords='offset points', color='white', fontsize=10.5, linespacing=1.5,
                                        multialignment='left',
                                        bbox={'boxstyle': 'round,pad=.52', 'fc': INK, 'ec': 'none', 'alpha': .94},
                                        animated=True)
        if user and previous and previous[0] != key:
            reveal_chart(self.cycle_canvas)
        # On first map TkAgg draws at the final widget size after layout completes.
        if not initial:
            self.cycle_canvas.draw_idle()

    def _update_cycle_values(self, index):
        """Update actual values synchronously, including non-indexed sales on indexed charts."""
        for values, amount, change in self._cycle_readouts:
            delta, color = _change(values[index], values[index - 1] if index else None)
            amount.configure(text=_value(values[index]))
            change.configure(text=delta, fg=color)
        periods = self._periods
        if self._cycle_weekly:
            row = self._weekly.get(periods[index], {})
            self._cycle_stamp.configure(text=row.get('observation_date') or ('采集日未列' if row else '当月缺报'))
        else:
            count = len(self._sales.get(periods[index], {}))
            total = len(self._firms)
            sample = f'{total} 家公司月报' if count == total else f'当月已收录 {count}/{total} 家'
            self._chart_note.configure(text=f"{sample} · {periods[0]} 至 {periods[-1]}。"
                                       "巨星只计商品肥猪，东瑞列生猪总销量，部分含内部销售。售价差异不代表成本差异。")

    def _draw_weekly(self, ax, key):
        name, denominator = MODES[key]
        series = [self._weekly.get(p, {}).get(key + '_ratio') for p in self._periods]
        observed = [x for x in series if x is not None]
        center = median(observed) if observed else None
        gaps = '缺月断线。' if len(observed) < len(series) else ''
        self._chart_note.configure(text=f"全国集贸市场 · 每月第 3 周，2026-10 起取月内最新采集周。{gaps}"
                                   f"{name}为生猪价与{denominator}价格之比，不代表养殖利润。")
        isolated = [i for i, value in enumerate(series) if value is not None
                    and (not i or series[i - 1] is None) and (i == len(series) - 1 or series[i + 1] is None)]
        ax.plot(series, linewidth=2.1, color=APRICOT, solid_capstyle='round', solid_joinstyle='round', zorder=3,
                marker='o', markevery=isolated, markersize=5)
        if center is not None:
            ax.axhline(center, color='#89898f', linestyle=(0, (3, 4)), linewidth=.85)
            _shade_curve(ax, series)
        halo, = ax.plot([], [], 'o', color=APRICOT, markeredgecolor='none', alpha=.2, animated=True)
        dot, = ax.plot([], [], 'o', color=APRICOT, markeredgecolor='white', markeredgewidth=1.3, animated=True)
        self._cycle_markers.extend([(halo, series, 14), (dot, series, 8)])

        card = self._cycle_detail
        amount = _label(card, '', 29, bold=True, family=NUMBER)
        amount.pack(side='left')
        _label(card, '较上期样本', 11, MUTED).pack(side='left', padx=px((16, 6)))
        change = _label(card, '', 13, bold=True)
        change.pack(side='left')
        self._cycle_readouts.append((series, amount, change))
        self._cycle_stamp = _label(card, '', 11, MUTED)
        self._cycle_stamp.pack(side='left', padx=px(16))
        _label(card, _value(center), 15, bold=True, family=NUMBER).pack(side='right')
        _label(card, f'{len(observed)} 期中位数（虚线）', 11, MUTED).pack(side='right', padx=px((0, 8)))

    def _draw_operations(self, ax, key):
        _, unit = MODES[key]
        indexed = key != 'price_per_kg'
        periods = self._periods
        basis = f'走势以 {periods[0]} 为 100' if indexed else f'售价（{unit}）'
        card = self._cycle_detail
        lead = tk.Frame(card, bg='white')
        lead.grid(row=0, column=0, sticky='w', padx=px((0, 24)))
        _label(lead, basis, 11, bold=True).pack(anchor='w')
        legend = f'实际值（{unit}）及环比' if indexed else '实际值及环比'
        _label(lead, legend, 11, MUTED).pack(anchor='w')
        for n, (code, name) in enumerate(self._firms.items()):
            values = [self._sales.get(period, {}).get(code, {}).get(key) for period in periods]
            color = LINES[n % len(LINES)]
            series = indexed_values(values) if indexed else values
            ax.plot(series, color=color, marker=('o', 's', '^', 'D')[n % 4], markersize=3.5,
                    label=name, linewidth=1.7, solid_capstyle='round', solid_joinstyle='round')
            dot, = ax.plot([], [], 'o', color=color, markeredgecolor='white', animated=True)
            self._cycle_markers.append((dot, series, 8))
            card.grid_columnconfigure(n + 1, weight=1, uniform='firms')
            firm = tk.Frame(card, bg='white')
            firm.grid(row=0, column=n + 1, sticky='w')
            _label(firm, name, 11, color, True).pack(anchor='w')
            amount = _label(firm, '', 15, bold=True, family=NUMBER)
            amount.pack(side='left')
            change = _label(firm, '', 11)
            change.pack(side='left', padx=px((8, 0)))
            self._cycle_readouts.append((values, amount, change))

    def open_cycle_facts(self):
        data = self._cycle_facts
        buttons = {'capacity': '产能政策', 'q3': '母猪存栏', 'q3release': '出栏与产量', 'price': '屠企收购价'}
        sources = [(buttons[s['id']], s['title'], s['date'], s['url'], s['path']) for s in data['sources']]
        return self._cycle_documents('全国供给与屠企收购价', supply_details(data), sources)

    def open_cycle_sources(self):
        period = self.cycle_period.get()
        key = self.cycle_mode.get()
        if key in ('feed', 'corn'):
            row = self._weekly.get(period)
            if not row:
                return self.winfo_toplevel().document('全国集贸市场', f'{period} 未取得周样本。')
            name, denominator = MODES[key]
            if 'url' in row:
                sources = [('采样周报', '农业农村部 · 畜产品和饲料集贸市场价格情况',
                            row['publication'], row['url'], None)]
            else:
                source = self.overview_sources[row['source']]
                sources = [('采样周报', source['title'], source['published_date'], source['url'],
                            OVERVIEW_ROOT / source['local_path'])]
            context = ratio_details(self._weekly, self._periods, key, self._periods.index(period))
            note = (f"{row.get('observation_date') or '采集日未列'}   全国集贸市场周样本，单位元/公斤。\n"
                    f"{name} = 生猪价格 ÷ {denominator}价格 = {_value(row['hog'])} ÷ {_value(row.get(key))}"
                    f" = {_value(row.get(key + '_ratio'))}\n\n{context}\n\n"
                    "生猪与饲料、玉米价格取自同一周报，按采集月归档。2026-10 起取每月最新可用周。"
                    "较上期样本按相邻月份的未舍入比值计算。"
                    "中位数、最高和最低均取图中全样本。缺月断线。\n"
                    "“历史周样本”保留原研究的采样截止日，末期取 2026-10-15。")
            return self._cycle_documents(name + ' · ' + period, note, sources)
        rows = self._sales.get(period, {})
        sources = []
        for code, r in rows.items():
            report = f"公告第 {r['page']} 页" if r['source_path'] else f"巨潮资讯 · {r['title']}"
            sources.append((self._firms[code], f"{self._firms[code]} · {report} · {r['scope']}",
                            r['publication'], r['source'], r['source_path']))
        note = (f"{period} 经营月报，已收录 {len(rows)}/{len(self._firms)} 家。缺报或未核实的字段显示为 —。\n"
                "销量、销售收入按各公司首月值折算为 100，图上方列示实际值。环比按相邻月实际值计算。\n\n" +
                '\n'.join(f"{self._firms[code]}    售价 {_value(r.get('price_per_kg'))} 元/公斤    "
                          f"销量 {_value(r.get('volume_10k'))} 万头    收入 {_value(r.get('revenue_100m'))} 亿元"
                          for code, r in rows.items()))
        return self._cycle_documents('经营月报 · ' + period, note, sources)

    def _cycle_documents(self, title, note, sources):
        window = tk.Toplevel(self)
        window.title(title)
        window.geometry(geometry(940, 620))
        window.minsize(px(720), px(400))
        bar = ttk.Frame(window, padding=px(10))
        bar.pack(fill='x')
        for index, (short, name, published, url, location) in enumerate(sources, 1):
            note += f'\n\n{index}. {name}\n发布日  {published or "未列"}\n{url}'
            if location is None:
                button = ttk.Button(bar, text=f'打开{short}原文', command=lambda link=url: webbrowser.open_new_tab(link))
                button.pack(side='left', padx=px((0, 8)))
                if not ONLINE_REPORT.fullmatch(url):
                    button.configure(state='disabled')
                continue
            path = (PROJECT / location).resolve()
            note += f'\n{path}'
            button = ttk.Button(bar, text=f'打开{short}原文', command=lambda file=path: os.startfile(file))
            button.pack(side='left', padx=px((0, 8)))
            if not (path.is_file() and path.suffix.lower() in ('.pdf', '.html', '.htm')
                    and any(path.is_relative_to(root.resolve()) for root in (ROOT, OVERVIEW_ROOT))):
                button.configure(state='disabled')
        text_panel(window, note)
        return window
