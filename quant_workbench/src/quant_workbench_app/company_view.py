"""Comparable company financials, verified cost bounds and monthly operating data."""
import os
import tkinter as tk
import webbrowser
from datetime import date, timedelta
from tkinter import font, ttk

from PIL import Image, ImageChops, ImageDraw, ImageTk

from .display import NUMBER, px
from .motion import animate, cancel, enabled
from .paths import PROJECT
from .swine_data import ROOT, latest_statement, read
from .swine_overview import cost_text, reviewed_overview
from .ui_presentation import WARNING_COLOR, change_color, style_tree
from .widgets import set_text, text_panel
from .workbench_theme import ACCENT, BASE, FONT, INK, MUTED, RULE, card_corners

PERIOD = '20260630'
DEBT_SCREEN = .70
GROUPS = {'core': '核心', 'watch': '观察', 'excluded': '排除'}
SCOPES = {'核心生猪公司': 'core', '观察公司': 'watch', '全部候选及边界': None}
BODY_TEXT = '#48484a'
STRIPE = '#fbfbfc'
SELECTED_ROW = '#fff0e4'
APRICOT = '#d87339'
VIEWS = {
    'liquidity': ('成本与偿债', ('完全成本（元/公斤）', '成本期间', '可动用现金', '短期义务', '现金覆盖率')),
    'earnings': ('利润与现金流', ('营业收入', '归母净利', '经营现金净额', '购建长期资产支出', '资产负债率')),
}


def amount(value, scale=1e8):
    return '—' if value is None else f'{value / scale:,.2f}'


def ratio(value):
    return '—' if value is None else f'{value:.2%}'


def table_values(row, mode):
    if mode == 'earnings':
        return (amount(row['revenue']), amount(row['net_profit']), amount(row['operating_cashflow']),
                amount(row['capex_cash']), ratio(row['debt_ratio']))
    cost = row['cost']
    return (cost_text(cost) if cost else '未核实', cost['period'] if cost else '—',
            amount(row['available']), amount(row['due']), ratio(row['coverage']))


def focus_notes(row, verified):
    """Only put basis-changing facts beside the comparison. Full notes stay available."""
    if row['group'] != 'core':
        return [('研究范围', row['reason']), ('资金口径', '未核实可动用现金与可比完全成本。')]
    cost = row['cost']
    basis = f"{cost['period']}  {cost_text(cost)} 元/公斤，{cost['definition']}" if cost else (verified or {}).get('cost_note', '未核实可比完全成本。')
    notes = [('成本口径', basis)]
    notes.append(('短期义务', '短期借款加一年内到期的非流动负债，含部分租赁。'))
    if row['code'] == '002124.SZ':
        notes.append(('专用资金', '已扣除专用偿债资金。压力试算仍沿用原研究口径。'))
    if verified and verified.get('debt_period', '') > '2026-06-30':
        notes.append(('后续财报', f"{verified['debt_period']} 资产负债率 {ratio(verified['debt_ratio'])}。"))
    return notes


def comparison_record(record, profile, overview, cost):
    """Keep latest reports intact. Never compare nine-month flows to six-month flows."""
    row = record.copy()
    if row['period'] != PERIOD:
        raw = read(row['source_path'])
        income = latest_statement(raw['income'], PERIOD)
        balance = latest_statement(raw['balancesheet'], PERIOD)
        flows = latest_statement(raw['cashflow'], PERIOD)
        assets, liabilities = balance.get('total_assets'), balance.get('total_liab')
        row.update(period=PERIOD, ann_date=income.get('f_ann_date') or income.get('ann_date'),
                   revenue=income.get('revenue'), net_profit=income.get('n_income_attr_p'),
                   operating_cashflow=flows.get('n_cashflow_act'), capex_cash=flows.get('c_pay_acq_const_fiolta'),
                   cash=balance.get('money_cap'),
                   debt_ratio=liabilities / assets if assets and liabilities is not None else None)
    cash = overview.get('cash_available') if overview.get('cash_period') == date.fromisoformat(PERIOD).isoformat() else None
    due = profile.get('short_obligations_proxy') if profile.get('period') == PERIOD else None
    # The later cash verification also deducts Tianbang's earmarked repayment funds.
    row.update(cost=cost, available=cash, due=due, coverage=cash / due if cash is not None and due else None)
    return row


def previous_month(rows):
    if len(rows) < 2:
        return {}
    previous = date.fromisoformat(rows[-1]['month'] + '-01') - timedelta(days=1)
    return rows[-2] if rows[-2]['month'] == previous.strftime('%Y-%m') else {}


def monthly_change(rows, field):
    current = rows[-1].get(field) if rows else None
    prior = previous_month(rows).get(field)
    return current / prior - 1 if current is not None and prior else None


def company_notes(row, latest, verified):
    """Explain the selected row in the order needed to check its figures."""
    notes = []
    cost = row['cost']
    if row['group'] != 'core':
        notes.append(('研究范围', row['reason']))
    if cost:
        notes.append(('完全成本', (f"{cost['period']}   {cost_text(cost)} 元/公斤，{cost['definition']}。"
                            f"原文见{cost['locator']}。")))
    elif row['group'] == 'core':
        notes.append(('完全成本', (verified or {}).get('cost_note', '尚无可核实的可比值，不能由毛利率倒推。')))
    if row['due'] is not None:
        notes.append(('现金覆盖', (f"可动用现金 {amount(row['available'])} 亿元，短期义务 {amount(row['due'])} 亿元，"
                            f"覆盖率 {ratio(row['coverage'])}。短期义务取短期借款加一年内到期的非流动负债，"
                            "含部分租赁，不涵盖全部未来付款。")))
    if verified and verified.get('debt_period', '') > '2026-06-30':
        notes.append(('后续财报', (f"{verified['debt_period']} 资产负债率 {ratio(verified['debt_ratio'])}，"
                            f"{verified['debt_published']} 公告。可动用现金仍核实至半年末。")))
    if row['code'] == '002124.SZ':
        notes.append(('专用资金', '本页已扣除专用偿债资金，现金承受力模型保留原研究的扣减口径。'))
    flow, capex = row['operating_cashflow'], row['capex_cash']
    if flow is not None and capex is not None:
        notes.append(('现金收支', (f"半年经营现金净额 {amount(flow)} 亿元，扣除购建长期资产支出 {amount(capex)} 亿元后"
                            f"为 {amount(flow-capex)} 亿元。该差额未计全部投融资收支。")))
    if row['net_profit'] is not None and row['net_profit'] < 0:
        notes.append(('盈利', '上半年归母净亏损，需核实盈利恢复的幅度和持续性。'))
    if row['debt_ratio'] is not None and row['debt_ratio'] >= DEBT_SCREEN:
        notes.append(('负债提示', '半年末资产负债率达到本页 70% 筛查线，需核对短债、受限资金和续贷安排。'))
    if row['group'] == 'core':
        notes.append(('研究范围', row['reason']))
    published = date.fromisoformat(row['ann_date']).isoformat() if row['ann_date'] else '未取得'
    notes.append(('半年报', f"2026-06-30 报告期，公告日 {published}。货币资金 {amount(row['cash'])} 亿元，未扣受限款。"))
    if latest['period'] and latest['period'] != PERIOD:
        notes.append(('后续累计', (f"截至 {date.fromisoformat(latest['period'])}，营收 {amount(latest['revenue'])} 亿元，"
                            f"归母净利 {amount(latest['net_profit'])} 亿元，经营现金净额 "
                            f"{amount(latest['operating_cashflow'])} 亿元。公告日 {date.fromisoformat(latest['ann_date'])}。")))
    period = date.fromisoformat(latest['period']) if latest['period'] else '期间未知'
    notes.append(('债务估算', (f"{period} 债务代理 {amount(latest['debt_proxy'])} 亿元，"
                        "合计短借、长借、债券和一年内到期的非流动负债，含部分非借款项和租赁。")))
    business = [f"{b['bz_item']}  {amount(b.get('bz_sales'))} 亿元" for b in row['business']
                if b['bz_item'] not in ('产品', '合计特别调整')]
    notes.append(('半年报分部', '分部可能包含内部销售抵消，合计行不重复相加。\n' + ('\n'.join(business) or '未取得')))
    return notes


def price_trend(graph, rows, detailed=False, reveal=False):
    """Show the same company's selling price only. Missing months break the line."""
    cancel(graph, 'price')
    graph.delete('all')
    graph.points = {}
    width, height = graph.winfo_width(), graph.winfo_height()
    prices = [r['price_per_kg'] for r in rows if r.get('price_per_kg') is not None]
    if len(prices) < 2 or width < px(250) or height < px(72):
        return
    if detailed:
        graph.create_text(0, px(10), anchor='w', text='月报售价', font=(FONT, 10, 'bold'), fill=INK)
        graph.create_text(width-px(2), px(10), anchor='e', text='元/公斤', font=(FONT, 10), fill=MUTED)
    top = px(39 if detailed else 13)
    span = height - top - px(32)
    low, high = min(prices), max(prices)
    if low == high:
        low, high = low - 1, high + 1
    for fraction in ((0, .5, 1) if span >= px(65) else (0, 1)):
        y = top + span * fraction
        graph.create_line(px(54), y, width - px(18), y, fill=RULE)
        graph.create_text(px(42), y, anchor='e', text=f'{high - fraction * (high - low):.2f}', fill=MUTED, font=(FONT, 10))
    months = [date.fromisoformat(r['month'] + '-01') for r in rows]
    month_index = [m.year * 12 + m.month for m in months]
    paths = []
    points = {}
    for i, row in enumerate(rows):
        x = px(56) + (width - px(76)) * (month_index[i] - month_index[0]) / max(1, month_index[-1] - month_index[0])
        if i % 2 == 0 or i == len(rows)-1:
            graph.create_text(x, height - px(10), text=f'{months[i].month}月', fill=MUTED, font=(FONT, 10))
        if row.get('price_per_kg') is None:
            continue
        y = top + span * (high - row['price_per_kg']) / (high - low)
        if i-1 not in points or month_index[i] != month_index[i-1] + 1:
            paths.append([])
        paths[-1].append((x, y))
        points[i] = (x, y)
    graph.points = points
    graph.trend = trend_layer(graph, paths, width, height, top+span)
    graph.create_image(0, 0, anchor='nw', image=graph.trend, tags='curve')
    index = getattr(graph, 'month_index', len(rows)-1)
    highlight_month(graph, index, index != len(rows)-1)
    if reveal and enabled(graph):
        reveal_trend(graph, width, height)


def trend_layer(graph, paths, width, height, base):
    """Supersample just the ink. Keep the six core companies at the current size only."""
    if getattr(graph, 'layer_size', None) != (width, height):
        graph.layer_size = width, height
        graph.layers = {}
    key = tuple(tuple(path) for path in paths)
    if key in graph.layers:
        return graph.layers[key]
    size = width, height
    mask = Image.new('L', size)
    stroke = Image.new('L', (width*2, height*2))
    fill, draw = ImageDraw.Draw(mask), ImageDraw.Draw(stroke)
    for path in paths:
        line = [(round(x*2), round(y*2)) for x, y in path]
        if len(line) > 1:
            fill.polygon([*path, (path[-1][0], base), (path[0][0], base)], fill=255)
            draw.line(line, fill=255, width=px(4), joint='curve')
        r = px(4)
        for x, y in line:
            draw.ellipse((x-r, y-r, x+r, y+r), fill=255)
    wash = Image.new('RGBA', size, '#f5b989')
    opacity = Image.linear_gradient('L').transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    opacity = opacity.point(lambda n: n * .36).resize(size, Image.Resampling.NEAREST)
    wash.putalpha(ImageChops.multiply(opacity, mask))
    wash.paste(ACCENT, (0, 0, width, height), stroke.resize(size, Image.Resampling.BOX))
    layer = ImageTk.PhotoImage(wash, master=graph)
    if len(graph.layers) >= 6:
        graph.layers.pop(next(iter(graph.layers)))
    graph.layers[key] = layer
    return layer


def reveal_trend(graph, width, height):
    """Copy only new strips from the final plot. No redraw, easing or interpolation of prices."""
    if getattr(graph, 'reveal_size', None) == (width, height):
        graph.partial.blank()
    else:
        graph.reveal_size = width, height
        graph.partial = tk.PhotoImage(master=graph, width=width, height=height)
    graph.itemconfigure('curve', image=graph.partial)
    graph.itemconfigure('marker', state='hidden')
    edge = px(50)

    def draw(t):
        nonlocal edge
        stop = round(px(50)+(width-px(62))*t)
        if stop > edge:
            graph.tk.call(str(graph.partial), 'copy', str(graph.trend), '-from', edge, 0, stop, height, '-to', edge, 0)
            edge = stop

    def finish():
        graph.itemconfigure('curve', image=graph.trend)
        graph.itemconfigure('marker', state='normal')

    animate(graph, 'price', draw, duration=210, done=finish)


def highlight_month(graph, index, guide=False):
    graph.delete('marker')
    if index not in graph.points:
        return
    x, y = graph.points[index]
    if guide:
        graph.create_line(x, px(8), x, graph.winfo_height()-px(30), tags='marker', fill=APRICOT, dash=(3, 4))
    for radius, color in ((8, '#ffe5d2'), (4, APRICOT)):
        r = px(radius)
        graph.create_oval(x-r, y-r, x+r, y+r, outline='', fill=color, tags='marker')


class MonthlyTrend(tk.Canvas):
    """Keep the card and its bindings alive across consecutive company selections."""
    def __init__(self, card):
        super().__init__(card, height=1, width=1, highlightthickness=0, bg='white',
                         cursor='crosshair', takefocus=True)
        header = tk.Frame(card, bg='white')
        header.pack(fill='x')
        self.title = tk.Label(header, fg=INK, bg='white', font=(FONT, 12, 'bold'))
        self.title.pack(side='left')
        self.period = tk.Label(header, fg=MUTED, bg='white', font=(FONT, 10))
        self.period.pack(side='left', padx=px((8, 0)), pady=px((3, 0)))
        self.source = ttk.Button(header, text='月报原文  ↗', style='Link.TButton',
                                 command=lambda: webbrowser.open_new_tab(self.rows[-1]['url']))
        line = tk.Frame(card, bg='white')
        line.pack(fill='x')
        self.price = tk.Label(line, bg='white', fg=INK, font=(NUMBER, 22, 'bold'))
        self.price.pack(side='left')
        tk.Label(line, text='元/公斤', bg='white', fg=MUTED, font=(FONT, 10)).pack(side='left', padx=px(5))
        self.delta = tk.Label(line, bg='white', font=(FONT, 11))
        self.delta.pack(side='right')
        self.pack(fill='both', expand=True, pady=px((4, 0)))
        self.caption = tk.Label(card, fg=MUTED, bg='white', font=(FONT, 10), justify='left')
        self.caption.pack(anchor='w', pady=px((5, 0)))
        self.rows = ()
        self.points = {}
        self.bind('<Configure>', self.redraw)
        self.bind('<Unmap>', self.finish)
        self.bind('<Motion>', self.hover)
        self.bind('<Button-1>', lambda _: self.focus_set())
        self.bind('<Left>', lambda _: self.preview(max(0, self.month_index-1)))
        self.bind('<Right>', lambda _: self.preview(min(len(self.rows)-1, self.month_index+1)))
        for event in ('<Leave>', '<FocusOut>', '<Escape>', '<End>'):
            self.bind(event, lambda _: self.preview(len(self.rows)-1))

    def set_series(self, code, rows, reveal):
        self.rows = rows
        self.title.configure(text='商品肥猪售价' if code in ('603477.SH', '002124.SZ') else '商品猪售价')
        if rows[-1].get('url'):
            self.source.pack(side='right')
        else:
            self.source.pack_forget()
        self.quote(len(rows)-1)
        self.redraw(reveal=reveal)

    def redraw(self, _=None, *, reveal=False):
        if self.rows:
            price_trend(self, self.rows, reveal=reveal)

    def quote(self, index):
        self.month_index = index
        row = self.rows[index]
        self.period.configure(text=row['month'])
        self.price.configure(text=amount(row.get('price_per_kg'), 1))
        change = monthly_change(self.rows[:index+1], 'price_per_kg')
        self.delta.configure(text=f'环比 {change:+.1%}' if change is not None else '环比 —', fg=change_color(change))
        self.caption.configure(text=monthly_caption(row))

    def finish(self, _=None):
        cancel(self, 'price')
        if self.points:
            self.itemconfigure('curve', image=self.trend)
            self.itemconfigure('marker', state='normal')

    def preview(self, index):
        if self.month_index != index:
            self.finish()
            self.quote(index)
            highlight_month(self, index, index != len(self.rows)-1)

    def hover(self, event):
        if self.points:
            self.preview(min(self.points, key=lambda i: abs(event.x-self.points[i][0])))

    def destroy(self):
        cancel(self, 'price')
        self.points = {}
        self.layers = {}
        self.trend = self.partial = None
        super().destroy()


def monthly_caption(row):
    if row.get('scope'):
        return f"{row['publication']} 公告，未经审计。{row['scope']}。"
    return f"{row['publication']} 公告，未经审计。环比按表内值计算。"


def ratio_bar(canvas, x, y, width, height, value, color, track=RULE):
    """Clip to the measured fraction. Round caps alone overstate very low coverage."""
    key = width, height, value, color, track
    if getattr(canvas, 'bar_key', None) != key:
        w, h = width*3, height*3
        image = Image.new('RGBA', (w, h))
        ImageDraw.Draw(image).rounded_rectangle((0, 0, w-1, h-1), radius=h//2, fill=track)
        fill = round(w * value)
        if fill:
            box = (0, 0, fill, h)
            image.paste(color, box, mask=image.getchannel('A').crop(box))
        canvas.bar = ImageTk.PhotoImage(image.resize((width, height), Image.Resampling.LANCZOS), master=canvas)
        canvas.bar_key = key
    return canvas.create_image(x, y, anchor='w', image=canvas.bar)


def tint_selection(bar, item, neutral):
    """Sweep the selected tint over a bar of identical length, never between ratios."""
    bar.tint_layer = neutral
    bar.itemconfigure(item, image=bar.tint_layer)
    edge = 0

    def tint(t):
        nonlocal edge
        stop = round(bar.bar.width()*t)
        if stop > edge:
            bar.tk.call(str(bar.tint_layer), 'copy', str(bar.bar), '-from', edge, 0, stop, bar.bar.height(),
                        '-to', edge, 0, '-compositingrule', 'set')
            edge = stop

    def finish():
        bar.itemconfigure(item, image=bar.bar)
        bar.tint_layer = None

    animate(bar, 'tint', tint, duration=180, done=finish)


class CompanyViewMixin:
    def build_companies(self):
        page = self.split_research_page('companies', '经营与成本', '现金承受力')
        self.overview_data, self.overview_sources = reviewed_overview()
        self.company_verified = {r['code']: r for r in self.overview_data['companies']}
        profiles = {r['code']: r for r in self.deep['profiles']}
        self.company_rows = {
            code: comparison_record(r, profiles.get(code, {}), self.company_verified.get(code, {}),
                                    self.company_verified.get(code, {}).get('cost'))
            for code, r in self.by_code.items()
        }
        self.company_months = {}
        for row in sorted(read(ROOT / 'results/monthly_operations.json'), key=lambda r: r['month']):
            self.company_months.setdefault(row['code'], []).append(row)
        sales = self.winfo_toplevel().live.data.get('sales')
        if sales:
            self._merge_months(sales['history'])

        bar = ttk.Frame(page)
        bar.pack(fill='x', pady=px((6, 10)))
        ttk.Label(bar, text='公司范围', style='Sub.TLabel').pack(side='left')
        self.company_scope = tk.StringVar(value='核心生猪公司')
        choice = ttk.Combobox(bar, textvariable=self.company_scope, values=list(SCOPES), state='readonly', width=16)
        choice.pack(side='left', padx=px((8, 24)))
        choice.bind('<<ComboboxSelected>>', self.filter_companies)
        self.company_mode = tk.StringVar(self, 'liquidity')
        self.company_modes = {}
        for key, (title, _) in VIEWS.items():
            button = ttk.Radiobutton(bar, text=title, value=key, variable=self.company_mode,
                                     style='Segment.TRadiobutton', command=self._change_columns)
            button.pack(side='left', padx=px((0, 4)))
            self.company_modes[key] = button
        self.company_count = ttk.Label(bar, style='Sub.TLabel')
        self.company_count.pack(side='right', padx=px(6))

        surface = tk.Frame(page, bg='white', padx=px(14), pady=px(6))
        surface.pack(fill='x')
        card_corners(surface, radius=17)
        frame = tk.Frame(surface, bg='white')
        frame.pack(fill='x')
        columns = [('公司 / 分类', 138), *zip(VIEWS['liquidity'][1], (160, 105, 130, 150, 187))]
        style = ttk.Style(self)
        style.configure('Company.Treeview', rowheight=px(34), font=(FONT, 11), foreground=INK, borderwidth=0,
                        bordercolor='white', lightcolor='white', darkcolor='white')
        style.map('Company.Treeview', background=[('selected', SELECTED_ROW)], foreground=[('selected', INK)])
        style.configure('Company.Treeview.Heading', background='white', foreground=MUTED, font=(FONT, 10),
                        padding=px((4, 6)), lightcolor='white', darkcolor='white')
        style.map('Company.Treeview.Heading', background=[('active', 'white')])
        self.company_table = tree = ttk.Treeview(frame, columns=[str(i) for i in range(len(columns))],
                                                 show='headings', style='Company.Treeview', height=6, selectmode='browse')
        for i, (title, width) in enumerate(columns):
            anchor = 'w' if i == 0 else 'e'
            tree.heading(str(i), text=title, anchor=anchor)
            tree.column(str(i), width=px(width), minwidth=px(width), anchor=anchor)
        tree.tag_configure('stripe', background=STRIPE)
        tree.pack(fill='x')
        self._ratio_bars = {}
        self._ratio_update = None
        for direction, command, option in [('horizontal', tree.xview, 'xscrollcommand'),
                                           ('vertical', tree.yview, 'yscrollcommand')]:
            scrollbar = ttk.Scrollbar(frame, orient=direction, command=command)

            def sync(first, last, scroll=scrollbar, horizontal=direction == 'horizontal'):
                self._schedule_ratios()
                scroll.set(first, last)
                if float(first) <= 0 and float(last) >= .9999:
                    scroll.pack_forget()
                elif not scroll.winfo_manager():
                    if horizontal:
                        scroll.pack(fill='x')
                    else:
                        scroll.pack(side='right', fill='y', before=tree)
            tree.configure(**{option: sync})
        tree.bind('<<TreeviewSelect>>', self.show_company)
        tree.bind('<Configure>', self._schedule_ratios, add='+')
        style_tree(tree)
        self._company_row_height = px(34)
        page.bind('<Configure>', self._size_company_table, add='+')

        actions = ttk.Frame(page)
        actions.pack(fill='x', pady=px((13, 10)))
        self.company_name = ttk.Label(actions, font=(FONT, 16, 'bold'), foreground=INK)
        self.company_name.pack(side='left')
        self.company_code = ttk.Label(actions, style='Sub.TLabel')
        self.company_code.pack(side='left', padx=px((9, 3)), pady=px((4, 0)))
        self.company_quote_label = tk.Label(actions, bg=BASE, fg=MUTED, font=(FONT, 11), bd=0)
        self.company_quote_label.pack(side='left', padx=px((10, 0)), pady=px((4, 0)))
        self.company_note = ttk.Label(actions, style='Sub.TLabel', foreground=WARNING_COLOR)
        self.company_note.pack(side='left', padx=px(12))
        self.company_expanded = False
        self.company_filings = ttk.Button(actions, text='最新公告', style='Quiet.TButton',
                                          command=lambda: self._company_action('filings'))
        self.company_more = ttk.Button(actions, text='明细与原文', command=self.toggle_company_details)
        self.company_valuation = ttk.Button(actions, text='查看估值', style='Accent.TButton',
                                           command=lambda: self._company_action('valuation'))
        self.company_pressure = ttk.Button(actions, text='压力试算', command=lambda: self._company_action('funding'))
        for button in (self.company_valuation, self.company_pressure, self.company_more, self.company_filings):
            button.configure(cursor='hand2')
            button.pack(side='right', padx=px((7, 0)))

        body = ttk.Frame(page)
        body.pack(fill='both', expand=True)
        body.columnconfigure(0, weight=9, uniform='company')
        body.columnconfigure(1, weight=11, uniform='company')
        body.rowconfigure(0, weight=1)
        self.company_sales = tk.Frame(body, bg='white', padx=px(18), pady=px(10))
        card_corners(self.company_sales, radius=17)
        self.company_sales.grid(row=0, column=0, sticky='nsew', padx=px((0, 12)))
        self._monthly_chart = None
        self._selected_company = None
        self.company_sales.bind('<Configure>', self._size_company_chart)
        details = tk.Frame(body, bg='white', pady=px(12), padx=px(5))
        card_corners(details, radius=17)
        details.grid(row=0, column=1, sticky='nsew')
        self.company_caption = tk.Frame(details, bg='white')
        self.company_caption.pack(fill='x', padx=px(14), pady=px((0, 8)))

        def metric(column, title):
            box = tk.Frame(self.company_caption, bg='white')
            box.grid(row=0, column=column, sticky='ew')
            self.company_caption.columnconfigure(column, weight=1, uniform='cash')
            tk.Label(box, bg='white', fg=INK, font=(FONT, 11, 'bold'), text=title).pack(anchor='w')
            value = tk.Label(box, bg='white', fg=INK, font=(NUMBER, 22, 'bold'))
            value.pack(side='left')
            tk.Label(box, bg='white', fg=MUTED, font=(FONT, 10), text='亿元').pack(side='left', padx=px(5))
            return value
        self.company_value = metric(0, '上半年经营现金净额')
        self.company_profit = metric(1, '上半年归母净利')
        self.company_sources = tk.Frame(details, bg='white')
        self.company_cash = ttk.Button(self.company_sources, text='现金与财报明细', style='Card.Quiet.TButton',
                                       command=lambda: self._company_action('cash'))
        self.company_cost = ttk.Button(self.company_sources, text='成本原文', style='Card.Quiet.TButton',
                                       command=self.open_cost_document)
        report = ttk.Button(self.company_sources, text='半年报原文', style='Card.Quiet.TButton',
                            command=lambda: self.open_company_document(half_year=True))
        for button in (report, self.company_cost, self.company_cash):
            button.pack(side='left', padx=px((0, 7)))
        self._company_ratio = tk.Canvas(details, height=px(85), width=1, bg='white', bd=0, highlightthickness=0)
        self._company_ratio.bind('<Configure>', self._size_company_summary)
        details.bind('<Configure>', self._size_company_summary)
        self.company_detail = text_panel(details)
        detail = self.company_detail
        scroll = next(w for w in detail.master.winfo_children() if isinstance(w, ttk.Scrollbar))

        def sync_notes(first, last):
            scroll.set(first, last)
            if float(first) <= 0 and float(last) >= .9999:
                scroll.pack_forget()
            elif not scroll.winfo_manager():
                scroll.pack(side='right', fill='y', before=detail)
        detail.configure(yscrollcommand=sync_notes)
        label_width = font.Font(self, font=(FONT, 10, 'bold')).measure('半年报分部') + px(16)
        self.company_detail.configure(width=1, height=1, padx=px(14), pady=px(2), wrap='char',
                                      fg=BODY_TEXT, font=(FONT, 10), spacing1=px(4), spacing2=px(2), spacing3=px(5), tabs=(label_width,))
        self.company_detail.tag_configure('section', foreground=INK, font=(FONT, 10, 'bold'))
        self.company_detail.tag_configure('warning', foreground=WARNING_COLOR, font=(FONT, 10, 'bold'))
        self.company_detail.tag_configure('description', lmargin2=label_width)
        self.filter_companies()

    def _size_company_table(self, event):
        height = px(47 if event.height >= px(860) else 42 if event.height >= px(670) else 34)
        if height != self._company_row_height:
            self._company_row_height = height
            ttk.Style(self).configure('Company.Treeview', rowheight=height)

    def _schedule_ratios(self, _=None):
        if self._ratio_update is None:
            self._ratio_update = self.company_table.after_idle(self._paint_ratios)

    def _paint_ratios(self):
        """Fit a common 0–100% scale into the free space before each final-column value."""
        self._ratio_update = None
        tree = self.company_table
        hidden = set(self._ratio_bars)
        selection = tree.selection()
        field = 'coverage' if self.company_mode.get() == 'liquidity' else 'debt_ratio'
        for code in tree.get_children():
            value = self.company_rows[code][field]
            bounds = tree.bbox(code, '5')
            if not bounds or value is None or not 0 <= value <= 1:
                continue
            x, y, width, height = bounds
            length = min(px(122), width-px(102))
            right = x + width-px(79)
            if length < px(46) or right-length < 0 or right > tree.winfo_width():
                continue
            if code not in self._ratio_bars:
                bar = self._ratio_bars[code] = tk.Canvas(tree, highlightthickness=0, bd=0, takefocus=False)
                bar.bind('<Button-1>', lambda _, key=code: (tree.focus_set(), tree.focus(key), tree.selection_set(key)))
                bar.bind('<MouseWheel>', lambda event: tree.event_generate('<MouseWheel>', delta=event.delta))
            bar = self._ratio_bars[code]
            hidden.discard(code)
            selected = code in selection
            bg = SELECTED_ROW if selected else STRIPE if 'stripe' in tree.item(code, 'tags') else 'white'
            position = right-length, y+height//2, length
            state = position, value, bg
            if getattr(bar, 'draw_state', None) == state:
                continue
            bar.draw_state = state
            cancel(bar, 'tint')
            bar.tint_layer = None
            bar.configure(bg=bg)
            bar.delete('all')
            mid = px(6)
            neutral = getattr(bar, 'bar', None)
            shape = length-2*mid, px(5), value
            tint = selected and neutral and bar.bar_key[:3] == shape and bar.bar_key[3] != APRICOT
            item = ratio_bar(bar, mid, mid, *shape, APRICOT if selected else '#606065', '#ebdbd1' if selected else RULE)
            bar.place(x=right-length, y=y+height//2-mid, width=length, height=2*mid)
            if tint and enabled(bar):
                tint_selection(bar, item, neutral)
        for code in hidden:
            bar = self._ratio_bars[code]
            if bar.draw_state is not None:
                cancel(bar, 'tint')
                bar.tint_layer = None
                bar.draw_state = None
                bar.place_forget()

    def _size_company_summary(self, _=None):
        """On tall displays, pair the table's percentage with the complementary ratio."""
        selected = self.company_table.selection()
        if not selected:
            return
        row = self.company_rows[selected[0]]
        graph = self._company_ratio
        large = graph.master.winfo_height() >= px(330)
        detail = self.company_detail
        roomy = large and not self.company_expanded
        detail.configure(spacing1=px(10 if roomy else 3), spacing3=px(9 if roomy else 4))
        debt = self.company_mode.get() == 'liquidity'
        value = row['debt_ratio'] if debt else row['coverage']
        if not roomy or value is None or not 0 <= value <= 1:
            graph.pack_forget()
            return
        graph.pack(before=detail.master, fill='x', padx=px(14), pady=px((14, 10)))
        graph.delete('all')
        width = graph.winfo_width()
        if width < px(290):
            return
        title = '半年末资产负债率' if debt else '半年末短期义务现金覆盖率'
        graph.create_text(px(1), px(12), text=f'{title}   {ratio(value)}', font=(FONT, 11, 'bold'), fill=INK, anchor='w')
        ratio_bar(graph, px(1), px(41), width-px(2), px(8), value, ACCENT)
        labels = ('0%', '100%') if debt else (f"可动用现金  {amount(row['available'])} 亿元",
                                             f"短期义务  {amount(row['due'])} 亿元")
        for x, anchor, label in ((px(1), 'w', labels[0]), (width-px(2), 'e', labels[1])):
            graph.create_text(x, px(66), text=label, font=(FONT, 10), fill=MUTED, anchor=anchor)

    def company_state(self):
        selected = self.company_table.selection()
        saved = {'scope': self.company_scope.get(), 'code': selected[0] if selected else None}
        if self.company_mode.get() != self._default_view():
            saved['view'] = self.company_mode.get()
        return saved

    def restore_company(self, state):
        if not isinstance(state, dict) or not isinstance(state.get('scope'), str) or state['scope'] not in SCOPES:
            return
        self.company_scope.set(state['scope'])
        self.filter_companies()
        if state.get('view') in tuple(VIEWS) and self.company_scope.get() != '观察公司':
            self.company_mode.set(state['view'])
            self._change_columns()
        code = state.get('code')
        if isinstance(code, str) and code in self.company_rows and self.company_table.exists(code):
            self.company_table.selection_set(code)
            self.company_table.focus(code)
            self.company_table.see(code)
            self.show_company()

    def _default_view(self):
        return 'liquidity' if self.company_scope.get() == '核心生猪公司' else 'earnings'

    def _change_columns(self):
        tree = self.company_table
        mode = self.company_mode.get()
        for i, title in enumerate(VIEWS[mode][1], 1):
            tree.heading(str(i), text=title)
        for code in tree.get_children():
            row = self.company_rows[code]
            name = row['name']
            if self.company_scope.get() == '全部候选及边界':
                name += f"  /  {GROUPS[row['group']]}"
            tree.item(code, values=(name, *table_values(row, mode)))
        self._schedule_ratios()
        self._size_company_summary()

    def filter_companies(self, _=None):
        group = SCOPES[self.company_scope.get()]
        rows = [r for r in self.company_rows.values() if group is None or r['group'] == group]
        tree = self.company_table
        tree.delete(*tree.get_children())
        tree.configure(height=min(len(rows), 6))
        tree.heading('0', text='公司 / 分类' if group is None else '公司')
        for i, row in enumerate(rows):
            tree.insert('', 'end', iid=row['code'], tags=('stripe',) if i % 2 else ())
        self.company_mode.set(self._default_view())
        self.company_modes['liquidity'].state(['disabled'] if group == 'watch' else ['!disabled'])
        self._change_columns()
        self.company_count.configure(text=f"2026 年半年报    ·    {len(rows)} 家    ·    金额单位 亿元")
        if rows:
            code = rows[0]['code']
            tree.selection_set(code)
            tree.focus(code)
            tree.see(code)
            self.show_company()

    def _company_action(self, action):
        selected = self.company_table.selection()
        if selected and action == 'filings':
            return self.winfo_toplevel().open_live('filings', selected[0])
        if selected and self.overview_table.exists(selected[0]):
            self.overview_table.selection_set(selected[0])
            if action == 'cash':
                return self.open_overview_company()
            self.overview_navigate(action)

    def toggle_company_details(self):
        self.company_expanded = not self.company_expanded
        self.company_more.configure(text='收起明细' if self.company_expanded else '明细与原文')
        self.company_caption.pack_forget()
        self.company_sources.pack_forget()
        top = self.company_sources if self.company_expanded else self.company_caption
        top.pack(before=self.company_detail.master, fill='x', padx=px(14), pady=px((0, 8)))
        self.show_company()

    def show_company(self, event=None):
        selected = self.company_table.selection()
        if not selected:
            return
        code = selected[0]
        if event is not None and self._selected_company == code:
            return  # selection_set can queue a second event after a direct navigation.
        switching = self._selected_company is not None and self._selected_company != code
        self._selected_company = code
        row = self.company_rows[code]
        verified = self.company_verified.get(code)
        self.company_name.configure(text=row['name'])
        self.company_code.configure(text=code)
        paint_quote = getattr(self.winfo_toplevel(), 'paint_quote', None)
        if paint_quote:
            paint_quote(self.company_quote_label, code)
        warning = row['debt_ratio'] is not None and row['debt_ratio'] >= DEBT_SCREEN
        self.company_note.configure(text=f'半年末资产负债率达到 {DEBT_SCREEN:.0%} 筛查线' if warning else '')
        self.company_cost.configure(state='normal' if verified else 'disabled')
        for button in (self.company_cash, self.company_pressure, self.company_valuation):
            button.configure(state='normal' if verified else 'disabled')
        self.company_filings.configure(state='normal' if verified else 'disabled')
        self.company_valuation.configure(style='Accent.TButton' if verified else 'TButton')
        detail = self.company_detail
        self.company_value.configure(text=amount(row['operating_cashflow']))
        self.company_profit.configure(text=amount(row['net_profit']))
        self._schedule_ratios()
        notes = company_notes(row, self.by_code[code], verified) if self.company_expanded else focus_notes(row, verified)
        set_text(detail, '\n'.join(f'{label}\t{text}' for label, text in notes))
        for line, (label, _) in enumerate(notes, 1):
            detail.tag_add('description', f'{line}.0', f'{line}.end')
            detail.tag_add('warning' if label == '负债提示' else 'section', f'{line}.0', f'{line}.{len(label)}')
        detail.yview_moveto(0)
        self._size_company_summary()
        self._show_company_sales(row, verified, switching)

    def _size_company_chart(self, _=None):
        graph = self._monthly_chart
        if graph is None:
            return
        height = self.company_sales.winfo_height()
        if not self.company_expanded:
            self._sales_caption.configure(wraplength=max(px(100), self.company_sales.winfo_width()-px(36)))
            return
        if height >= px(340):
            graph.configure(height=height - px(232))
            if not graph.winfo_manager():
                graph.pack(before=self._sales_caption, fill='x', pady=px((6, 0)))
        else:
            graph.pack_forget()

    def _merge_months(self, history):
        for code, records in history.items():
            series = {r['month']: r for r in self.company_months.get(code[:6], ())}
            for item in records:
                series[item['period']] = {
                    'month': item['period'], 'publication': item['date'], 'url': item['url'],
                    'price_per_kg': item['price'], 'scope': item['scope'],
                    'volume_10k': item['volume'], 'revenue_100m': item['revenue']}
            self.company_months[code[:6]] = [series[p] for p in sorted(series)]

    def apply_months(self, history):
        self._merge_months(history)
        if self.market_board.by_company:
            self.market_board.reprice()
        self.show_company()

    def _show_company_sales(self, row, verified, switching):
        card = self.company_sales
        rows = self.company_months.get(row['code'][:6], [])
        compact = rows and not self.company_expanded
        if compact and isinstance(self._monthly_chart, MonthlyTrend):
            self._monthly_chart.set_series(row['code'], rows, switching)
            return
        self._monthly_chart = None
        for widget in card.winfo_children():
            if widget not in card._corners:
                widget.destroy()
        if compact:
            self._monthly_chart = graph = MonthlyTrend(card)
            self._sales_caption = graph.caption
            self._size_company_chart()
            graph.set_series(row['code'], rows, switching)
            return
        header = tk.Frame(card, bg='white')
        header.pack(fill='x')
        grid = tk.Frame(card, bg='white')
        grid.pack(fill='both', expand=True)

        def cell(i, j, value, *, fg=MUTED, bold=False):
            field = tk.Label(grid, text=value, foreground=fg, background='white',
                             font=(FONT, 11 if bold else 10, 'bold' if bold else 'normal'))
            field.grid(row=i, column=j, sticky='w' if j == 0 else 'e')
            grid.rowconfigure(i, weight=1)
            grid.columnconfigure(j, weight=1)

        if rows:
            latest = rows[-1]
            def source():
                if latest.get('url'):
                    webbrowser.open_new_tab(latest['url'])
                    return
                path = (PROJECT / latest['source_path']).resolve()
                if path.is_relative_to(ROOT.resolve()) and path.is_file():
                    os.startfile(path)
                else:
                    self.company_note.configure(text='销售月报原件不可用')
            ttk.Button(header, text='月报原文', command=source, style='Card.Quiet.TButton').pack(side='right')
            title = '销售月报'
            species = '指标' if latest.get('scope') else {
                '603477.SH': '商品肥猪', '001201.SZ': '生猪（售价为商品猪）'}.get(row['code'], '商品猪')
            previous = previous_month(rows)
            for col, label in enumerate([species, '上月', '本月', '环比']):
                cell(0, col, label)
            for i, (key, label) in enumerate([('price_per_kg', '售价（元/公斤）'), ('volume_10k', '销量（万头）'),
                                              ('revenue_100m', '销售收入（亿元）')], 1):
                cell(i, 0, label)
                cell(i, 1, amount(previous.get(key), 1))
                cell(i, 2, amount(latest.get(key), 1), fg=INK, bold=True)
                change = monthly_change(rows, key)
                cell(i, 3, f'{change:+.1%}' if change is not None else '—', fg=change_color(change))
            foot = monthly_caption(latest)
            self._monthly_chart = graph = tk.Canvas(card, height=1, width=1, highlightthickness=0, bg='white')
            graph.bind('<Configure>', lambda _: price_trend(graph, rows, self.company_expanded))
        elif verified:
            title = '半年末可动用现金'
            for i, (key, label) in enumerate([('cash_gross', '合并货币资金'), ('cash_restricted', '减  受限资金'),
                                              ('cash_purpose_bound', '减  专用资金'), ('cash_available', '可动用现金')]):
                if not self.company_expanded and i in (1, 2) and verified[key] == 0:
                    continue
                cell(i, 0, label)
                cell(i, 1, amount(verified[key]), bold=i == 3, fg=INK)
            foot = '未收录可比销售月报。已扣受限和专用资金。'
        else:
            title = '半年报收支'
            for i, (key, label) in enumerate([('revenue', '营业收入'), ('operating_cashflow', '经营现金净额'),
                                              ('capex_cash', '购建长期资产支出'), ('cash', '期末货币资金')]):
                if not self.company_expanded and i in (0, 1):
                    continue
                cell(i, 0, label)
                cell(i, 1, amount(row[key]), fg=INK, bold=True)
            foot = '期末货币资金未扣受限款。'
        tk.Label(header, text=title, fg=INK, bg='white', font=(FONT, 12, 'bold')).pack(side='left')
        date_label = tk.Label(header, text=rows[-1]['month'] if rows else '亿元', fg=MUTED, bg='white', font=(FONT, 10))
        date_label.pack(side='left', padx=px((8, 0)), pady=px((3, 0)))
        self._sales_caption = caption = tk.Label(card, text=foot, fg=MUTED, bg='white', font=(FONT, 10), justify='left')
        caption.pack(anchor='w', pady=px((5, 0)))
        caption.bind('<Configure>', lambda _: caption.configure(wraplength=max(px(100), card.winfo_width()-px(36))))
        self._size_company_chart()
