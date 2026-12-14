"""Source-backed swine overview, independent of the frozen strategy snapshot."""
import csv
import json
import os
import tkinter as tk
import webbrowser
from decimal import Decimal
from datetime import datetime
from tkinter import ttk
from zoneinfo import ZoneInfo

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.dates import DateFormatter, MonthLocator, date2num
from matplotlib.figure import Figure

from .display import FONT, geometry, px
from .market_board import MarketBoard
from .market_comparison import export_comparison
from .paths import PROJECT, RUNTIME, SETTINGS
from .swine_data import read
from .swine_market_quotes import archived_snapshot, legacy_snapshot
from .ui_presentation import DOWN_COLOR, NOTE_COLOR, UP_COLOR, change_color
from .widgets import set_text, table, text_panel
from .workbench_theme import card_corners


def overview_root(project, settings):
    # The two published GitHub snapshots end at the October overview. Always
    # take both files from the same edition, including after an interrupted rebuild.
    published = project / 'runtime/research/swine_overview_20261029'
    preferred = project / settings.get('swine_overview_root', published)
    files = ('overview.json', 'sources.json')
    if preferred == project / 'runtime/research/swine_overview_20261105':
        if not all((preferred / name).is_file() for name in files) and all(
                (published / name).is_file() for name in files):
            return published
    return preferred


OVERVIEW_ROOT = overview_root(PROJECT, SETTINGS)

__all__ = ["DOWN_COLOR", "NOTE_COLOR", "UP_COLOR", "OverviewMixin", "capacity_zone", "change_color", "cost_text"]


def capacity_zone(value, target=3750, limits=(.88, .92, 1.03, 1.06)):
    """Inclusive green endpoints; inclusive outer yellow endpoints."""
    low_red, low_green, high_green, high_red = [target * x for x in limits]
    if value < low_red:
        return '红色区域 · 产能过度减少', '#a54848'
    if value < low_green:
        return '黄色区域 · 产能大幅减少', '#986b25'
    if value <= high_green:
        return '绿色区域 · 产能正常波动', '#35755d'
    if value <= high_red:
        return '黄色区域 · 产能大幅增加', '#986b25'
    return '红色区域 · 产能过度增加', '#a54848'


def cost_text(cost):
    if cost is None:
        return '未核实可比值'
    qualifier = {'upper': '≤', 'strict_upper': '＜', 'approximate': '约'}.get(cost['qualifier'], '')
    return qualifier + f"{cost['value']:.2f}"


def reviewed_overview():
    """Apply the cost review only to the display copy, never to a historical strategy."""
    data = read(OVERVIEW_ROOT / 'overview.json')
    sources = {s['id']: s for s in read(OVERVIEW_ROOT / 'sources.json')}
    review = read(PROJECT / 'config/swine_costs.json')
    data['cost_checked_on'] = review['checked_on']
    data['notes'] = [n for n in data['notes'] if not n.startswith('新五丰未核实到可比绝对完全养殖成本')]
    data['notes'].append(f"完全成本核至 {review['checked_on']}，按公司披露期间列示。新五丰仅披露降本趋势，未取得可比绝对值。")
    for company in data['companies']:
        code = company['code']
        entry = review['companies'][code]
        sid = 'COST_' + code[:6]
        source = dict(entry, id=sid, publisher=company['name'],
                      provenance='深交所互动易公司答复' if 'question_id' in entry else '公司投资者关系活动记录，东方财富转存')
        sources[sid] = source
        company['cost_source'] = sid
        company['cost_published'] = entry['published_date']
        company['cost_url'] = entry['url']
        company['cost_note'] = entry['definition']
        company['cost'] = None
        if entry['value'] is not None:
            factor = {'元/公斤': 1, '元/斤': 2}[entry['unit']]
            value = Decimal(str(entry['value'])) * factor
            company['cost'] = dict(code=code, value=float(value), period=entry['period'],
                                   definition=entry['definition'], qualifier=entry['qualifier'],
                                   source_id=sid, locator=entry['locator'])
    return data, sources


class OverviewMixin:
    def build_overview(self):
        self.overview_profiles = self.company_verified
        self.overview_change_labels = []
        news = OVERVIEW_ROOT / 'industry_update.md'
        if news.exists():
            latest_page = ttk.Frame(self.research_books['cycle'], padding=10)
            self.research_books['cycle'].add(latest_page, text='行业更新记录')
            text_panel(latest_page, news.read_text(encoding='utf8'), report=True, source=news)
        page = ttk.Frame(self.pages)
        self.frames['overview'] = page
        self.pages.insert(0, page, text='研究总览')
        self.pages.select(page)
        style = ttk.Style(self)
        style.configure('Overview.Treeview', rowheight=px(42), font=(FONT, 11),
                        background='white', fieldbackground='white', foreground='#1d1d1f',
                        borderwidth=0)
        style.configure('Overview.Treeview.Heading', font=(FONT, 10, 'bold'),
                        background='#f5f5f7', foreground='#626267', padding=(10, 12),
                        relief='flat', borderwidth=0)
        style.map('Overview.Treeview', background=[('selected', '#e9e9ed')],
                  foreground=[('selected', '#1d1d1f')])
        style.map('Overview.Treeview.Heading', background=[('active', '#e6e6e8')])
        style.configure('Overview.Card.TButton', font=(FONT, 10), padding=(12, 8))
        surface = tk.Canvas(page, background='#f5f5f7', highlightthickness=0, yscrollincrement=px(24))
        scroll = ttk.Scrollbar(page, orient='vertical', command=surface.yview)
        def update_scroll(first, last):
            scroll.set(first, last)
            if float(first) <= 0 and float(last) >= .9999:
                scroll.pack_forget()
            elif not scroll.winfo_manager():
                scroll.pack(side='right', fill='y', before=surface)
        surface.configure(yscrollcommand=update_scroll)
        surface.pack(side='left', fill='both', expand=True)
        content = tk.Frame(surface, bg='#f5f5f7', padx=px(22), pady=px(15))
        item = surface.create_window((0, 0), window=content, anchor='nw')
        def adapt(event):
            surface.itemconfigure(item, width=min(px(1450), event.width))
            surface.coords(item, max(0, (event.width-px(1450))//2), 0)
            self.market_board.fit_board()
        surface.bind('<Configure>', adapt)
        def scroll_area(_):
            _, _, _, bottom = surface.bbox('all')
            surface.configure(scrollregion=(0, 0, surface.winfo_width(), bottom))
        content.bind('<Configure>', scroll_area)
        self.overview_scroll, self.overview_content = surface, content

        self.overview_market_snapshot = archived_snapshot() or legacy_snapshot()
        self.overview_market_window = None
        self.market_board = MarketBoard(content, self, cost_text)
        self.market_board.pack(fill='x')
        self.overview_export_note = tk.Label(content, bg='#e9e9ed', fg='#272729', padx=10, pady=6,
                                             font=(FONT, 10), anchor='w', justify='left')
        self.update_overview_market(self.overview_market_snapshot, '本地快照')
        self.overview_folds = {}
        self.overview_bar = tk.Frame(content, bg='#f5f5f7')
        self.overview_bar.pack(fill='x')
        self.build_overview_quotes(content)

        charts = tk.Frame(content, bg='#f5f5f7')
        charts.pack(fill='x')
        charts.columnconfigure(0, weight=5, uniform='overview_charts')
        charts.columnconfigure(1, weight=4, uniform='overview_charts')
        self.overview_capacity_card = tk.Frame(charts, bg='white', padx=20, pady=18)
        self.overview_capacity_card.grid(row=0, column=1, sticky='nsew', padx=(7, 0))
        self.overview_price_card = tk.Frame(charts, bg='white', padx=20, pady=18)
        self.overview_price_card.grid(row=0, column=0, sticky='nsew', padx=(0, 7))
        latest = self.overview_data['capacity'][-1]
        status, color = capacity_zone(latest['sows'])
        self.overview_capacity_status = status
        self.metric_heading(self.overview_capacity_card, '全国能繁母猪存栏',
                            f"{latest['sows']:,.0f}", '万头',
                            f"{latest['date'][:4]}年{int(latest['date'][5:7])}月末",
                            lambda: self.open_overview_metric('capacity'),
                            [('同比', latest['yoy_pct']), ('较上季', latest['mom_pct'])])
        self.overview_status_label = self.overview_label(
            self.overview_capacity_card, status, size=9, color=color, pady=(6, 0))
        price_header = tk.Frame(self.overview_price_card, bg='white')
        price_header.pack(fill='x')
        self.overview_price_range = tk.StringVar(master=self, value='all')
        for value, label in [('all', '全区间'), ('year', '近一年')]:
            ttk.Radiobutton(price_header, text=label, value=value, style='Segment.TRadiobutton', variable=self.overview_price_range,
                            command=self.refresh_overview_price_chart).pack(side='right', padx=(5, 0))
        self.overview_label(price_header, '全国生猪价格走势', size=12, bold=True)
        weekly = self.overview_data['latest_price']
        self.price_heading = self.metric_heading(self.overview_price_card, '', f"{weekly['hog']:.2f}", '元/公斤',
                            weekly['observation_date'], self.open_displayed_week,
                            [('同比', weekly.get('yoy_pct')), ('周环比', weekly.get('wow_pct'))])
        self.draw_overview_charts()

        self.overview_metric_cards = []
        cards = tk.Frame(content, bg='#f5f5f7')
        cards.pack(fill='x', pady=(16, 30))
        for column, (key, title) in enumerate([
            ('hog_inventory', '全国生猪存栏'), ('slaughter', '生猪出栏量'),
            ('pork_output', '猪肉产量'), ('psy', '行业 PSY（样本）')]):
            cards.columnconfigure(column, weight=1, uniform='overview_metric')
            row = self.overview_data['psy'] if key == 'psy' else self.overview_data['industry'][key]
            value = f"{row['value']:,.2f}" if key == 'psy' else f"{row['value']:,.0f}"
            note = '2025年 · 微猪行业样本' if key == 'psy' else row['period']
            card = tk.Frame(cards, bg='white', padx=16, pady=16, cursor='hand2')
            card.grid(row=0, column=column, sticky='nsew', padx=(0 if column == 0 else 8, 0 if column == 3 else 8))
            self.overview_label(card, title, size=10, color=NOTE_COLOR)
            values = tk.Frame(card, bg='white')
            values.pack(anchor='w', pady=(13, 10))
            tk.Label(values, text=value, font=(FONT, 21, 'bold'),
                     bg='white', fg='#1d1d1f').pack(side='left')
            tk.Label(values, text='  ' + ('头/年' if key == 'psy' else row['unit']),
                     font=(FONT, 10), bg='white', fg=NOTE_COLOR).pack(side='left', pady=(8, 0))
            self.change_note(card, note, [] if key == 'psy' else [('同比', row['yoy_pct'])])
            self.bind_overview_click(card, lambda metric=key: self.open_overview_metric(metric))
            self.overview_metric_cards.append(card)

        company = tk.Frame(content, bg='white', padx=22, pady=22)
        company.pack(fill='x')
        self.overview_company_section = company
        company_header = tk.Frame(company, bg='white')
        company_header.pack(fill='x', pady=(0, 18))
        ttk.Button(company_header, text='返回行情', command=lambda: self.show_extra(None),
                   style='Overview.Card.TButton').pack(side='right')
        self.overview_label(company_header, '六家核心公司    ·    财务对比', size=14, bold=True)
        table_frame = tk.Frame(company, bg='white')
        table_frame.pack(fill='x')
        columns = [('公司', 100), ('完全成本/元每公斤', 154), ('成本期间', 95),
                   ('可动用现金/亿元', 148), ('资产负债率', 110), ('PB（倍）', 90), ('负债率报告期', 137)]
        tree = ttk.Treeview(table_frame, columns=[str(i) for i in range(len(columns))],
                            show='headings', height=6, style='Overview.Treeview', selectmode='browse')
        for i, (title, width) in enumerate(columns):
            anchor = 'w' if i == 0 else 'center' if i in (2, 6) else 'e'
            tree.heading(str(i), text=title, anchor=anchor)
            tree.column(str(i), width=px(width), minwidth=px(width), anchor=anchor, stretch=True)
        tree.pack(fill='x')
        horizontal = ttk.Scrollbar(table_frame, orient='horizontal', command=tree.xview)
        def horizontal_state(first, last):
            horizontal.set(first, last)
            if float(first) <= 0 and float(last) >= .9999:
                horizontal.pack_forget()
            elif not horizontal.winfo_manager():
                horizontal.pack(fill='x', pady=(5, 0))
        tree.configure(xscrollcommand=horizontal_state)
        tree.tag_configure('alternate', background='#fafafa')
        self.overview_table = tree
        for i, r in enumerate(self.overview_data['companies']):
            tree.insert('', 'end', iid=r['code'], tags=('alternate',) if i % 2 else (), values=(
                r['name'], cost_text(r['cost']), r['cost']['period'] if r['cost'] else '—',
                f"{r['cash_available'] / 1e8:.2f}", f"{r['debt_ratio']:.1%}", f"{r['pb']:.2f}",
                r['debt_period']))
        tree.selection_set(next(iter(self.overview_profiles)))
        tree.bind('<Double-1>', lambda event: self.open_overview_company())
        controls = tk.Frame(company, bg='white')
        controls.pack(fill='x', pady=(20, 16))
        ttk.Button(controls, text='查看所选公司明细', command=self.open_overview_company,
                   style='Accent.TButton').pack(side='left')
        ttk.Button(controls, text='经营与成本研究', command=lambda: self.overview_navigate('companies'),
                   style='Overview.Card.TButton').pack(side='left', padx=10)
        ttk.Button(controls, text='现金压力试算', command=lambda: self.overview_navigate('funding'),
                   style='Overview.Card.TButton').pack(side='left', padx=(0, 10))
        ttk.Button(controls, text='估值观察', command=lambda: self.overview_navigate('valuation'),
                   style='Overview.Card.TButton').pack(side='left')
        self.overview_note = self.overview_label(
            company, '现金核实至 2026-06-30，负债率按表列报告期。PB 按 2026-10-23 市值与当时披露的净资产计算，估值页另列行情源 PB。',
            size=10, color=NOTE_COLOR)
        for block in (company, self.weekly_board, self.overview_capacity_card,
                      self.overview_price_card, *self.overview_metric_cards):
            card_corners(block)
        self.extra_blocks = {'industry': [self.weekly_board, charts, cards], 'financial': [company]}
        self.extra_layout = {}
        for blocks in self.extra_blocks.values():
            for block in blocks:
                self.extra_layout[block] = {k:v for k,v in block.pack_info().items() if k != 'in'}
                block.pack_forget()
        self.extra_section = None
        for key, name in [('industry', '全国周报与产能'), ('financial', '公司财务对比')]:
            trigger = ttk.Button(self.overview_bar, text='＋  '+name, command=lambda k=key: self.show_extra(k))
            trigger.pack(side='left', padx=(0, px(9)))
            self.overview_folds[key] = (trigger, name)
        for page, title in [('sales', '月度销售'), ('equities', '猪企股价')]:
            ttk.Button(self.overview_bar, text=title + '  ›', style='Quiet.TButton',
                       command=lambda key=page: self.winfo_toplevel().open_live(key)).pack(side='right', padx=px(4))
        # A local bindtag handles wheel events over labels, figures and table.
        # No bind_all: other modules and detail windows keep their own scrolling.
        tag = 'OverviewScroll_' + str(id(self))
        def wheel(event):
            amount = -max(1, abs(int(event.delta / 120))) * (1 if event.delta > 0 else -1)
            surface.yview_scroll(amount * 2, 'units')
            return 'break'
        self.bind_class(tag, '<MouseWheel>', wheel)
        def attach(widget):
            widget.bindtags((tag,) + tuple(t for t in widget.bindtags() if t != tag))
            for child in widget.winfo_children():
                attach(child)
        attach(surface)
        self.overview_scroll_tag = tag

    def build_overview_quotes(self, parent):
        market = self.overview_data['latest_price']
        products = self.overview_data.get('weekly_products', {})
        weekly_change = market.get('wow_pct')

        board = self.weekly_board = tk.Frame(parent, bg='white', padx=14, pady=10)
        board.pack(fill='x', pady=(0, 12))
        header = tk.Frame(board, bg='white')
        header.pack(fill='x', pady=(0, 8))
        self.week_sources = ttk.Button(header, text='研究来源', command=self.open_overview_sources)
        self.week_sources.pack(side='right')
        self.week_source = ttk.Button(header, text='周报与口径', command=lambda: self.open_overview_metric('price'))
        self.week_source.pack(side='right', padx=6)
        self.week_title = tk.Label(header, text='全国集贸市场周报', bg='white', fg='#1d1d1f',
                 font=(FONT, 12, 'bold'))
        self.week_title.pack(side='left')
        self.week_stamp = tk.Label(header, text=f"采集 {market['observation_date']}    发布 {market['published_date']}    ·    500 个县",
                 bg='white', fg=NOTE_COLOR, font=(FONT, 10))
        self.week_stamp.pack(side='left', padx=12)
        self.week_links = {}
        grid = tk.Frame(board, bg='white')
        grid.pack(fill='x')
        self.overview_quote_grid = grid
        quotes = [
            ('生猪', {'value': market['hog'], 'unit': '元/公斤', 'wow_pct': weekly_change}),
            ('仔猪', products.get('piglet', {})),
            ('猪肉', products.get('pork', {})),
            ('玉米', products.get('corn', {})),
            ('豆粕', products.get('soymeal', {})),
            ('育肥猪配合饲料', products.get('feed', {})),
        ]
        for column, (name, row) in enumerate(quotes):
            grid.columnconfigure(column, weight=1, uniform='quotes')
            bg = '#ffffff'
            card = tk.Frame(grid, bg=bg, padx=12 if column else 2, pady=5)
            card.grid(row=0, column=column, sticky='nsew', padx=(0 if column == 0 else 5, 0))
            self.overview_label(card, name, size=10, color=NOTE_COLOR, bg=bg)
            if column:
                tk.Frame(card, bg='#e9e9ec', width=1).place(x=0, y=5, relheight=1, height=-10, bordermode='outside')
            value, unit = row.get('value'), row.get('unit', '')
            price_text = f'{value:.2f} {unit}' if value is not None else '未取得'
            value_label = self.overview_label(card, price_text, size=13, bold=True, bg=bg)
            change = row.get('wow_pct')
            change_text = f'周环比 {change:+.1f}%' if change is not None else '周环比 —'
            label = self.overview_label(card, change_text, size=10, bg=bg,
                                        color=change_color(change) if change is not None else NOTE_COLOR)
            if change is not None:
                self.overview_change_labels.append((change, label))
            self.week_links[name] = (value_label, label)

    def open_displayed_week(self):
        if hasattr(self, 'current_price_history'):
            return self.winfo_toplevel().open_live('industry')
        return self.open_overview_metric('price')

    def show_current_week(self, snapshot):
        history = {r['period']: r for r in self.overview_data['price_history']}
        last = max(history)
        for week in (snapshot.get('history') or {'latest': snapshot}).values():
            period = week['observed'][:7]
            if period > last:
                history[period] = {'period': period, 'observation_date': week['observed'],
                                   'hog': week['items']['生猪']['value']}
        self.current_price_history = [history[k] for k in sorted(history)]
        price_label, note = self.price_heading
        hog = snapshot['items']['生猪']
        price_label.configure(text=f"{hog['value']:.2f}")
        note.fields[0].configure(text=snapshot['observed'])
        note.fields[1].configure(text=f"周环比 {hog['change_pct']:+.1f}%", fg=change_color(hog['change_pct']))
        for value in note.fields[2:]:
            value.configure(text='')
        note.layout()
        self.refresh_overview_price_chart()
        self.week_stamp.configure(text=f"采集 {snapshot['observed']}    发布 {snapshot['date']}    ·    500 个县")
        for name, (price, delta) in self.week_links.items():
            row = snapshot['items'][name]
            price.configure(text=f"{row['value']:.2f} 元/公斤")
            delta.configure(text=f"周环比 {row['change_pct']:+.1f}%", fg=change_color(row['change_pct']))
        self.week_source.configure(text='最新周报原文', command=lambda: self.winfo_toplevel().open_live('industry'))
        self.week_sources.configure(text='历史研究来源')

    def open_overview_provincial_map(self):
        from .swine_market_quotes import boundary_path
        from .swine_provincial_map import ProvincialQuoteMap

        window = self.overview_market_window
        if window is not None and window.winfo_exists():
            if self.market_board.key in window.snapshot['quotes']:
                window.series.set(self.market_board.key)
                window.refresh()
            window.lift()
            return window
        boundary = boundary_path()
        if boundary.is_file() and self.overview_market_snapshot:
            window = ProvincialQuoteMap(self, self.overview_market_snapshot, boundary)
            if self.market_board.key in window.snapshot['quotes']:
                window.series.set(self.market_board.key)
                window.refresh()
            window.market_status.configure(text=self.market_status_text)
            self.overview_market_window = window
            return window
        return self.winfo_toplevel().document(
            '省份报价地图', self.market_status_text + '\n本机尚无可用报价地图。'
        )

    def update_overview_market(self, snapshot, status):
        if snapshot is not None:
            self.overview_market_snapshot = snapshot
        current = self.overview_market_snapshot or {}
        if snapshot is not None or not self.market_board.products:
            self.market_board.set_snapshot(current)
        checked = current.get('checked_at')
        stamp = datetime.fromisoformat(checked).strftime('%m-%d %H:%M') if checked else ''
        if '无前日报价' in status:
            status = status.replace(' · 无前日报价', '')
        warnings = list(current.get('warnings', []))
        if current and len(current['quotes']) < 4:
            warnings.append('当前快照只有生猪和白条猪肉报价')
        if status not in ('本地快照', '正在检查', '已核对'):
            warnings = [status] + [w for w in warnings if w not in status]
        if current and not current.get('day_change_checked'):
            warnings.append('日涨跌沿用原表，缺少前日快照')
        if current and any(p['reference'] is None for p in self.market_board.products.values()):
            warnings.append('部分上月数据未核实')
        if warnings:
            self.market_board.warning.configure(text='  ·  '.join(warnings))
            self.market_board.warning.pack(before=self.market_board.grid_box, fill='x', pady=(0, 7))
        else:
            self.market_board.warning.pack_forget()
        short = '检查中…' if status == '正在检查' else (f'核对于 {stamp}' if stamp else '本地快照')
        self.overview_market_status.configure(text=short if current or status == '正在检查' else '')
        self.market_status_text = text = f"最近核对 {stamp or '—'}  ·  " + ('  ·  '.join(warnings) or status)
        window = self.overview_market_window
        if window is not None and window.winfo_exists():
            window.market_status.configure(text=text)
            if snapshot is not None:
                window.set_snapshot(snapshot)

    @staticmethod
    def overview_label(parent, text, size=10, color='#1d1d1f', bold=False, bg='white', pady=0):
        label = tk.Label(parent, text=text, bg=bg, fg=color, anchor='w', justify='left',
                         font=(FONT, size, 'bold' if bold else 'normal'))
        label.pack(anchor='w', fill='x', pady=pady)
        label.bind('<Configure>', lambda event: label.configure(wraplength=max(80, event.width - 2)))
        return label

    @staticmethod
    def bind_overview_click(widget, command):
        widget.configure(cursor='hand2')
        widget.bind('<Button-1>', lambda event: command())
        for child in widget.winfo_children():
            OverviewMixin.bind_overview_click(child, command)

    def change_note(self, parent, date, changes):
        frame = tk.Frame(parent, bg='white', height=22)
        frame.pack(fill='x')
        labels = [tk.Label(frame, text=date, fg=NOTE_COLOR, bg='white', font=(FONT, 10))]
        for title, value in changes:
            if value is None:
                continue
            item = tk.Label(frame, text=f'{title} {value:+.1f}%', fg=change_color(value),
                            bg='white', font=(FONT, 10, 'bold'))
            labels.append(item)
            self.overview_change_labels.append((value, item))
        def layout(event=None):
            width = max(1, frame.winfo_width())
            x, y = 0, 0
            for item in labels:
                requested = item.winfo_reqwidth()
                if x and x + requested > width:
                    x, y = 0, y + px(23)
                item.place(x=x, y=y)
                x += requested + 12
            frame.configure(height=y + px(23))
        frame.bind('<Configure>', layout)
        frame.fields = labels
        frame.layout = layout
        frame.after_idle(layout)
        return frame

    def metric_heading(self, parent, title, value, unit, note, command, changes=()):
        if title:
            self.overview_label(parent, title, size=12, bold=True)
        values = tk.Frame(parent, bg='white')
        values.pack(anchor='w', pady=(8, 4))
        number = tk.Label(values, text=value, fg='#1d1d1f', bg='white', font=(FONT, 28, 'bold'))
        number.pack(side='left')
        tk.Label(values, text='  ' + unit, fg=NOTE_COLOR, bg='white',
                 font=(FONT, 11)).pack(side='left', pady=(13, 0))
        line = self.change_note(parent, note, changes)
        for child in parent.winfo_children():
            if title or child is not parent.winfo_children()[0]:
                self.bind_overview_click(child, command)
        return number, line

    def show_extra(self, section, *, toggle=True):
        if toggle and self.extra_section == section:
            section = None
        self.extra_section = section
        for key, blocks in self.extra_blocks.items():
            for block in blocks:
                block.pack_forget()
                if key == section:
                    block.pack(**self.extra_layout[block])
            button, label = self.overview_folds[key]
            button.configure(text=('−  ' if key == section else '＋  ') + label)
        self.overview_bar.pack_configure(pady=px((0, 12)))
        self.overview_content.update_idletasks()
        height = max(1, self.overview_content.winfo_height())
        target = max(0, self.overview_bar.winfo_y() - px(12)) if section else 0
        self.overview_scroll.yview_moveto(target / height)

    def scroll_to_overview_companies(self):
        self.show_extra('financial', toggle=False)

    def draw_overview_charts(self):
        for key, card, draw in [
            ('capacity', self.overview_capacity_card, self.draw_overview_capacity_axis),
            ('price', self.overview_price_card, self.draw_overview_price_axis)]:
            figure = Figure(figsize=(6, 3), dpi=100, facecolor='white')
            axis = figure.add_subplot()
            draw(axis)
            figure.subplots_adjust(left=.12 if key == 'capacity' else .14, right=.96,
                                   bottom=.15, top=.86)
            canvas = FigureCanvasTkAgg(figure, master=card)
            canvas.get_tk_widget().configure(width=1, height=px(230))
            canvas.get_tk_widget().pack(fill='x', pady=(8, 0))
            def chart_size(event, current_figure=figure):
                # Reserve a fixed pixel margin for tick labels and the ylabel;
                # a percentage margin clips them on narrower Windows layouts.
                width = max(260, event.width)
                current_figure.subplots_adjust(left=px(65) / width, right=1 - px(15) / width,
                                               bottom=.15, top=.86)
                current_figure.canvas.draw_idle()
            canvas.get_tk_widget().bind('<Configure>', chart_size, add='+')
            canvas.draw_idle()
            if key == 'capacity':
                self.overview_figure, self.overview_canvas = figure, canvas
            else:
                self.overview_price_figure, self.overview_price_canvas = figure, canvas
        footer = tk.Frame(self.overview_capacity_card, bg='white')
        footer.pack(fill='x', pady=(12, 0))
        for column, (label, value, color) in enumerate([
            ('正常保有量 / 万头', '3,750', '#365b4a'),
            ('绿色区间 / 万头', '3,450–3,862.5', '#365b4a'),
            ('红线下界 / 上界', '3,300 / 3,975', '#9b6262')]):
            footer.columnconfigure(column, weight=1, uniform='policy')
            block = tk.Frame(footer, bg='white')
            block.grid(row=0, column=column, sticky='nw', padx=(0 if column == 0 else 8, 0))
            self.overview_label(block, label, size=10, color=NOTE_COLOR)
            self.overview_label(block, value, size=11, color=color, bold=True, pady=(7, 0))
        self.price_range_note = self.overview_label(self.overview_price_card, '', size=10,
                                                    color=NOTE_COLOR, pady=(12, 0))
        self.price_sample_range()

    def price_sample_range(self):
        history = getattr(self, 'current_price_history', self.overview_data['price_history'])
        rows = history[-12:] if self.overview_price_range.get() == 'year' else history
        low, high = [op(rows, key=lambda r: r['hog']) for op in (min, max)]
        self.price_range_note.configure(
            text=f"{len(rows)} 期周样本    低点 {low['hog']:.2f}（{low['period']}）    高点 {high['hog']:.2f}（{high['period']}）"
                 "\n历史按月取周样本，2026 年 11 月起取各月已收录的最新周。")

    def refresh_overview_price_chart(self):
        self.price_sample_range()
        axis = self.overview_price_figure.axes[0]
        axis.clear()
        self.draw_overview_price_axis(axis, recent=self.overview_price_range.get() == 'year')
        self.overview_price_canvas.draw_idle()

    @staticmethod
    def polish_overview_axis(axis):
        axis.tick_params(labelsize=10, colors=NOTE_COLOR, length=3, pad=7)
        axis.spines[['top', 'right']].set_visible(False)
        axis.spines[['bottom', 'left']].set_color('#d8d8dd')
        axis.grid(axis='y', color='#d8d8dd', alpha=.45)
        axis.set_axisbelow(True)
        axis.set_facecolor('white')

    def draw_overview_capacity_axis(self, ax):
        rows = self.overview_data['capacity']
        dates = [datetime.fromisoformat(r['date']) for r in rows]
        start, end = date2num(dates[0]) - 18, date2num(dates[-1]) + 35
        switch = date2num(datetime(2026, 5, 14))
        for lo, hi, target, ratios in [(start, switch, 3900, (.85, .92, 1.05, 1.10)),
                                       (switch, end, 3750, (.88, .92, 1.03, 1.06))]:
            bounds = [3200] + [target * x for x in ratios] + [4370]
            for lower, upper, color in zip(bounds, bounds[1:],
                    ['#f3e0e0', '#f9edcf', '#e1efe5', '#f9edcf', '#f3e0e0']):
                ax.fill_between([lo, hi], lower, upper, color=color, linewidth=0)
            ax.plot([lo, hi], [target, target], '--', color='#567761', lw=1)
        known = [r for r in rows if r['sows'] is not None]
        ax.bar([datetime.fromisoformat(r['date']) for r in known], [r['sows'] for r in known],
               width=18, color=['#79747e'] * (len(known) - 1) + ['#272729'], zorder=3)
        ax.axvline(switch, color='#acacb0', ls=':', lw=1)
        ax.annotate('2026版方案', (switch, 4370), xytext=(6, -12),
                    textcoords='offset points', va='top', fontsize=9, color=NOTE_COLOR)
        ax.annotate(f"{rows[-1]['sows']:,.0f}", (dates[-1], rows[-1]['sows']),
                    xytext=(3, 8), textcoords='offset points', ha='right',
                    fontsize=10, color='#272729', fontweight='bold')
        ax.set_ylim(3200, 4370)
        ax.set_xlim(start, end)
        ax.set_ylabel('万头', fontsize=10, color=NOTE_COLOR)
        ax.xaxis.set_major_locator(MonthLocator(interval=4))
        ax.xaxis.set_major_formatter(DateFormatter('%y-%m'))
        ax.text(0, 1.08, '缺数月份留空 · 纵轴从3,200起', transform=ax.transAxes,
                fontsize=9, color=NOTE_COLOR, va='bottom')
        self.polish_overview_axis(ax)

    def draw_overview_price_axis(self, ax, recent=False):
        history = getattr(self, 'current_price_history', self.overview_data['price_history'])
        if recent:
            history = history[-12:]
        dates = [datetime.fromisoformat(r.get('observation_date') or r.get('published_date') or r['period'] + '-15') for r in history]
        prices = [r['hog'] for r in history]
        ax.plot(dates, prices, color='#272729', lw=1.9)
        ax.fill_between(dates, prices, min(prices), color='#272729', alpha=.08)
        latest = history[-1]
        ax.scatter(dates[-1], latest['hog'], color='#272729', s=22)
        ax.annotate(f"{latest['hog']:.2f}", (dates[-1], latest['hog']), xytext=(-5, 12),
                    textcoords='offset points', ha='right', fontsize=10, color='#272729')
        ax.set_ylabel('元/公斤', fontsize=10, color=NOTE_COLOR)
        if recent:
            ax.xaxis.set_major_locator(MonthLocator(interval=3))
            ax.xaxis.set_major_formatter(DateFormatter('%y-%m'))
        else:
            ax.xaxis.set_major_locator(MonthLocator(interval=12))
            ax.xaxis.set_major_formatter(DateFormatter('%Y'))
        self.polish_overview_axis(ax)

    def make_overview_export_figure(self):
        figure = Figure(figsize=(14, 4.5), dpi=100, facecolor='white')
        grid = figure.add_gridspec(1, 2, width_ratios=[3, 2])
        capacity, price = figure.add_subplot(grid[0]), figure.add_subplot(grid[1])
        self.draw_overview_capacity_axis(capacity)
        self.draw_overview_price_axis(price)
        capacity.set_title('能繁母猪：目标3,750；绿色3,450–3,862.5；红线3,300 / 3,975',
                           loc='left', fontsize=10, pad=42)
        end = getattr(self, 'current_price_history', self.overview_data['price_history'])[-1]['observation_date']
        price.set_title('全国生猪价格 · 官方周样本    ' + end, loc='left', fontsize=11, pad=42)
        figure.subplots_adjust(left=.06, right=.985, bottom=.15, top=.78, wspace=.24)
        return figure

    def selected_overview_company(self):
        selection = self.overview_table.selection()
        return self.overview_profiles[selection[0] if selection else next(iter(self.overview_profiles))]

    def source_description(self, sid):
        source = self.overview_sources[sid]
        if 'excerpt' in source:
            return (f"{source['title']}\n披露日 {source['published_date']}    {source['provenance']}\n"
                    f"{source['locator']}\n“{source['excerpt']}”\n{source['definition']}\n{source['url']}\n")
        return (f"{source['title']}\n发布：{source.get('published_date') or '专题页未列发布日期'}\n"
                f"来源：{source['url']}\n原件：{OVERVIEW_ROOT / source['local_path']}\n"
                f"{source.get('provenance', '本轮从官方披露渠道取得并归档')}\n")

    def open_overview_company(self):
        r = self.selected_overview_company()
        window = tk.Toplevel(self)
        window.title(r['name'] + ' · 可动用现金与财报原文')
        window.geometry(geometry(990, 730))
        amount = lambda x: f'{x / 1e8:,.4f} 亿元'
        cost = r['cost']
        text = (f"{r['name']}  {r['code']}\n\n"
                f"可动用现金：{amount(r['cash_available'])}；余额日 {r['cash_period']}；公告日 {r['cash_published']}\n"
                f"合并货币资金 {amount(r['cash_gross'])}\n－非现金等价物内受限资金 {amount(r['cash_restricted'])}\n"
                f"－仍列现金等价物的专用资金 {amount(r['cash_purpose_bound'])}\n"
                f"＝可动用现金 {amount(r['cash_available'])}\n"
                f"定位：货币资金 PDF文件页{r['cash_balance_page']}；现金构成及限制说明 PDF文件页{r['cash_note_page']}及下一页。\n"
                '扣减项已按原文核实并去除重叠。余额按合并集团统计，母公司调拨仍受子公司及用途限制；未来经营与偿债支出尚未扣除。\n\n'
                f"最近已核实财报：{r['debt_period']}，公告日 {r['debt_published']}\n"
                f"资产负债率 {r['debt_ratio']:.2%}＝合并负债 {amount(r['liabilities'])} ÷ 合并资产 {amount(r['assets'])}\n"
                f"同期合并货币资金 {amount(r['latest_cash_gross'])}；{r['latest_cash_status']}。\n\n"
                f"完全养殖成本：{cost_text(cost)} 元/kg；期间 {cost['period'] if cost else '未披露可比值'}\n"
                f"{r['cost_note']}\n"
                f"PB {r['pb']:.2f}；{r['pb_source_note']}。净资产报告期 {r['pb_book_period']}。\n\n"
                '现金来源\n' + self.source_description(r['cash_source']) + '\n资产负债率来源\n' +
                self.source_description(r['debt_source']) + '\n成本来源\n' + self.source_description(r['cost_source']))
        bar = ttk.Frame(window, padding=8)
        bar.pack(fill='x')
        ttk.Button(bar, text='打开现金附注原件', command=lambda: self.open_overview_original(r['cash_source'])).pack(side='left')
        ttk.Button(bar, text='打开最近财报', command=lambda: self.open_overview_original(r['debt_source'])).pack(side='left', padx=6)
        ttk.Button(bar, text='成本披露', command=lambda: self.open_overview_original(r['cost_source'])).pack(side='left')
        text_panel(window, text)
        return window

    def open_overview_original(self, sid):
        source = self.overview_sources[sid]
        if 'excerpt' in source:
            window = tk.Toplevel(self)
            window.title(source['publisher'] + ' · 成本披露')
            window.geometry(geometry(800, 430))
            ttk.Button(window, text='打开披露原文 ↗', command=lambda: webbrowser.open_new_tab(source['url'])).pack(
                anchor='e', padx=px(16), pady=px(10))
            text_panel(window, self.source_description(sid))
            return window
        path = (OVERVIEW_ROOT / source['local_path']).resolve()
        if not path.is_relative_to(OVERVIEW_ROOT.resolve()) or not path.is_file():
            raise ValueError('原件路径不可用')
        if path.suffix == '.json':
            self.winfo_toplevel().document('公司原始答复归档', path.read_text(encoding='utf-8'))
        else:
            os.startfile(path)

    def open_overview_metric(self, key):
        data = self.overview_data
        if key == 'capacity':
            latest = data['capacity'][-1]
            text = (f"全国能繁母猪 {latest['sows']:,.0f} 万头；{latest['date']}\n"
                f"{self.overview_capacity_status}，占正常保有量 {latest['sows'] / 3750:.2%}。\n"
                '2026版：正常保有量3750万头；红线3300/3975，绿色区间3450—3862.5（含端点）。\n'
                '图中5/14为2026方案公开日期，此前采用2024版标准。状态按公开规则计算；具体调控措施的启动情况尚未核实。\n'
                '季末变化较上季，其他月份较上月。柱形只显示已公布值，缺数月份留空；纵轴从3,200万头起。\n\n'
                + '\n'.join(f"{r['period']}：" + (f"{r['sows']:,.0f} 万头；{r['statistical_basis']}"
                            if r['sows'] is not None else '未公布') for r in data['capacity']))
            ids = [latest['source'], 'POLICY_2026', 'POLICY_2024']
        elif key == 'price':
            row = data['latest_price']
            text = (f"全国生猪平均价格 {row['hog']:.2f} 元/公斤；采集 {row['observation_date']}，发布 {row['published_date']}。\n"
                '口径：农业农村部全国500个县集贸市场和采集点周监测，与屠宰企业收购价及公司月报售价分别统计。\n'
                '长期图取每月第3周，最新月份取已公布周；各点均为周样本。\n')
            for metric, title in [('piglet', '仔猪'), ('pork', '猪肉'), ('corn', '玉米'),
                                  ('soymeal', '豆粕'), ('feed', '育肥猪配合饲料')]:
                item = data.get('weekly_products', {}).get(metric)
                if item:
                    text += f"{title}：{item['value']:.2f}元/公斤；较前周 {item['wow_pct']:+.1f}%。\n"
            text += '来源与发布日期见下方原文记录。\n'
            ids = [r['source'] for r in data['price_comparison']]
        elif key == 'psy':
            row = data['psy']
            text = f"行业PSY（样本）：{row['value']:.2f} {row['unit']}；{row['period']}。\n{row['scope']}\n{row['definition']}\n定位：PDF文件页{row['page']}。\n"
            ids = [row['source']]
        else:
            row = data['industry'][key]
            text = f"{row['definition']}：{row['value']:,.0f} {row['unit']}\n期间：{row['period']}；同比 {row['yoy_pct']:+.1f}%。\n存栏为期末数，出栏和猪肉产量为年初至今累计数。\n"
            ids = [row['source'], 'NBS_Q3']
        window = tk.Toplevel(self)
        window.title('行业指标 · 原文与统计口径')
        window.geometry(geometry(960, 700))
        bar = ttk.Frame(window, padding=7)
        bar.pack(fill='x')
        for sid in ids:
            ttk.Button(bar, text='打开 ' + self.overview_sources[sid]['publisher'],
                       command=lambda source_id=sid: self.open_overview_original(source_id)).pack(side='left', padx=3)
        text_panel(window, text + '\n\n' + '\n'.join(self.source_description(sid) for sid in ids))
        return window

    def open_overview_sources(self):
        window = tk.Toplevel(self)
        window.title('总览 · 来源、口径与缺口')
        window.geometry(geometry(1020, 720))
        window.minsize(px(820), px(550))
        bar = ttk.Frame(window, padding=(12, 8))
        bar.pack(fill='x')
        ttk.Label(bar, text=f"基础资料 {self.overview_data['as_of']}    ·    成本核查 {self.overview_data['cost_checked_on']}",
                  style='Heading.TLabel').pack(side='left')
        view = table(window, [('资料与来源', 560), ('公布日期', 130), ('渠道', 240)], 10)
        detail = text_panel(window)
        for sid, source in self.overview_sources.items():
            view.insert('', 'end', iid=sid, values=(source['title'], source.get('published_date') or '专题页未列',
                        '公司原件既有归档' if sid.startswith('ARCHIVE_') else source.get('publisher', '')))
        def show(_=None):
            selection = view.selection()
            if selection:
                set_text(detail, self.source_description(selection[0]) + '\n展示口径与已知缺口\n' + '\n'.join(self.overview_data['notes']))
        view.bind('<<TreeviewSelect>>', show)
        view.selection_set(view.get_children()[0])
        show()
        window.open_button = ttk.Button(bar, text='打开所选原件', style='Accent.TButton',
            command=lambda: self.open_overview_original(view.selection()[0]) if view.selection() else None)
        window.open_button.pack(side='right')
        window.overview_source_view = view
        return window

    def export_overview(self):
        folder = RUNTIME / 'exports/swine_overview' / datetime.now(ZoneInfo('Asia/Shanghai')).strftime('%Y%m%d_%H%M%S_%f')
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'overview.json').write_text(json.dumps(self.overview_data, ensure_ascii=False, indent=2), encoding='utf-8')
        (folder / 'sources.json').write_text(json.dumps(list(self.overview_sources.values()), ensure_ascii=False, indent=2), encoding='utf-8')
        with (folder / 'companies.csv').open('w', encoding='utf-8-sig', newline='') as stream:
            writer = csv.writer(stream)
            writer.writerow(['公司', '完全成本/元kg', '成本期间', '可动用现金/亿元', '现金余额日',
                             '资产负债率', '负债率余额日', 'PB', '行情日', 'PB净资产期', '成本披露日', '成本披露原文'])
            for r in self.overview_data['companies']:
                writer.writerow([r['name'], cost_text(r['cost']), r['cost']['period'] if r['cost'] else '',
                    r['cash_available'] / 1e8, r['cash_period'], r['debt_ratio'], r['debt_period'],
                    r['pb'], r['pb_market_date'], r['pb_book_period'], r['cost_published'], r['cost_url']])
        self.make_overview_export_figure().savefig(folder / 'industry.png', dpi=160)
        (folder / '口径说明.txt').write_text('\n'.join(self.overview_data['notes']) + '\n\n' +
            '\n'.join(self.source_description(sid) for sid in self.overview_sources), encoding='utf-8')
        board = self.market_board
        export_comparison(folder, self.overview_market_snapshot, board.products,
                          self.overview_data['companies'], board.comparisons, cost_text)
        with (folder / '口径说明.txt').open('a', encoding='utf8') as stream:
            stream.write('\n\n分省行情与成本试算\n' + self.market_status_text + '\n')
            stream.write('猪好多网报价按省区市等权，均价和原表日涨跌分别取算术平均。月涨跌为同表对照日的差额。'
                         '地区报价与官方全国集贸市场周价的样本、时间和品种不同。\n')
            if board.by_company:
                stream.write('各公司分别取最新收录销售简报的当月均价，销售月、披露日、品种和原文见 cost_scenario.csv。\n')
            else:
                stream.write(f'统一售价试算采用{board.price_basis()}。\n')
            stream.write('售价减去各期披露的完全成本。成本上界对应价差下界，缺少售价或可比成本时不计算。'
                         '跨期试算未计销量和业务结构，不能代替实际利润。\n')
        live = self.winfo_toplevel().live
        if any(live.data.values()):
            snapshot = {'sources': live.data, 'status': live.status, 'as_of': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat()}
            (folder / 'updates.json').write_text(json.dumps(snapshot, ensure_ascii=False, indent=2, allow_nan=False),
                                                  encoding='utf8')
            with (folder / '口径说明.txt').open('a', encoding='utf8') as stream:
                stream.write('\n联网更新见 updates.json。各来源单列日期和获取时间。交易所快照可能延迟。'
                             '月报销量为万头，售价为元/公斤，收入为亿元。请对照各公司的披露口径。'
                             '日终估值取自 Tushare daily_basic，总市值单位万元。'
                             'overview.json 和 companies.csv 含已核验的成本更新，其他财务数据沿用原研究快照。industry.png 含已收录的周价更新。\n')
        self.overview_export_note.configure(text='已导出至 ' + str(folder), wraplength=px(900))
        self.overview_export_note.pack(before=self.market_board, fill='x', pady=(0, 8))
        self.overview_scroll.yview_moveto(0)
        self.overview_last_export = folder
        return folder
