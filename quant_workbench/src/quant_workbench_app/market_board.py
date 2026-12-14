"""Daily quotes and historical cost sensitivity on the first screen."""
import tkinter as tk
import webbrowser
from tkinter import ttk

from .display import geometry, px
from .market_comparison import compare_market, difference, latest_sale, ordered_changes, price_input
from .market_header import QuoteHeader
from .motion import animate, cancel, enabled
from .swine_market_quotes import SERIES
from .ui_presentation import WARNING_COLOR, change_color, style_tree
from .workbench_theme import ACCENT, BASE, FONT, INK, MUTED, RULE, card_corners

WHITE = '#ffffff'
POSITIVE = '#cf464a'
NEGATIVE = '#24845b'
LEVEL = '#c9c9cb'
LABELS = {'hog': '外三元生猪', 'pork': '白条猪肉批发', 'corn': '玉米', 'soymeal': '豆粕'}


def label(parent, text='', size=10, color=INK, bold=False, **options):
    return tk.Label(parent, text=text, font=(FONT, size, 'bold' if bold else 'normal'),
                    fg=color, bg=parent['bg'], bd=0, padx=0, pady=0, **options)


def amount(value, key, *, change=False, mean=False):
    if value is None:
        return '—'
    digits = (1 if mean else 0) if key in ('corn', 'soymeal') else (3 if mean and change else 2)
    prefix = '+' if change and value > 0 else ''
    return f'{prefix}{value:,.{digits}f}'


class MarketBoard(tk.Frame):
    def __init__(self, parent, panel, cost_text):
        super().__init__(parent, bg=BASE)
        self.panel = panel
        self.cost_text = cost_text
        self.products = {}
        self.key = 'hog'
        self.field = tk.StringVar(self, 'day_change')
        self.by_company = True
        self.custom = False
        self._setting_price = False
        self.scenario_region = None
        self.price = tk.StringVar(self)
        self.detail_window = None
        self.province = None
        self.ordered = []
        bar = tk.Frame(self, bg=BASE)
        bar.pack(fill='x', pady=(0, px(12)))
        options = tk.Frame(bar, bg='#e9e9ed', padx=px(8), pady=px(4))
        options.pack(side='left')
        ttk.Style(self).configure('Market.Peer.Toolbutton', width=0, padding=px((16, 6)))
        self.product = tk.StringVar(self, 'hog')
        self.choices = {}
        for key in SERIES:
            button = ttk.Radiobutton(options, text=LABELS[key], value=key, variable=self.product,
                                     command=lambda k=key: self.select_product(k), style='Market.Peer.Toolbutton')
            button.pack(side='left')
            self.choices[key] = button
        card_corners(options, 8)
        ttk.Button(bar, text='导出总览', command=panel.export_overview).pack(side='right')
        panel.refresh_button = ttk.Button(bar, text='刷新报价', command=panel.winfo_toplevel().check_market)
        panel.refresh_button.pack(side='right', padx=px(8))
        panel.overview_market_status = label(bar, color=MUTED)
        panel.overview_market_status.pack(side='right', padx=px(6))
        self.header = QuoteHeader(self)
        self.header.pack(fill='x', pady=(0, px(13)))
        self.warning = label(self, color=WARNING_COLOR, anchor='w', justify='left')
        self.warning.bind('<Configure>', lambda e: self.warning.configure(wraplength=max(100, e.width - 4)))
        self.grid_box = split = tk.Frame(self, bg=BASE)
        split.pack(fill='x', pady=(0, px(14)))
        split.columnconfigure(0, weight=53, uniform='daily')
        split.columnconfigure(1, weight=47, uniform='daily')
        left = tk.Frame(split, bg=WHITE, padx=px(21), pady=px(15))
        left.grid(row=0, column=0, sticky='nsew', padx=(0, px(7)))
        right = tk.Frame(split, bg=WHITE, padx=px(21), pady=px(15))
        right.grid(row=0, column=1, sticky='nsew', padx=(px(7), 0))
        self.build_plot(left)
        self.build_scenario(right)
        card_corners(left, 20)
        card_corners(right, 20)
        self.bind('<Configure>', self.fit_board)

    def fit_board(self, _=None):
        # Preserve a large hit area without letting a maximized window stretch the data.
        extra = max(0, min(340, round(self.panel.winfo_toplevel().winfo_height()*100/px(100)) - 720))
        if getattr(self, '_extra', None) == extra:
            return
        self._extra = extra
        self.pack_configure(pady=(px(round(extra*.035)), 0))
        ttk.Style(self).configure('Cost.Treeview', rowheight=px(35+round(extra*.092)), font=(FONT, 11))
        self.chart.configure(height=px(127+round(extra*.49)))
        self.header.configure(height=px(110+round(extra*.256)))

    def build_plot(self, parent):
        row = tk.Frame(parent, bg=WHITE)
        row.pack(fill='x', pady=px((0, 5)))
        label(row, '分省涨跌', 13, bold=True).pack(side='left')
        self.breadth = label(row, size=10, color=MUTED)
        self.breadth.pack(side='left', padx=px(13))
        for key, title in (('month_change', '较上月'), ('day_change', '较昨日')):
            button = ttk.Radiobutton(row, text=title, style='Segment.TRadiobutton', value=key, variable=self.field,
                                     command=lambda: self.select_product(self.key))
            button.pack(side='right', padx=2)
            if key == 'month_change':
                self.month_button = button
        self.chart = tk.Canvas(parent, bg=WHITE, height=px(127), width=1, highlightthickness=1,
                               highlightbackground=WHITE, highlightcolor=ACCENT, takefocus=1, bd=0)
        self.chart.pack(fill='both', expand=True, pady=px((5, 10)))
        self.chart.bind('<Configure>', self.draw_plot)
        self.chart.bind('<Motion>', self.highlight)
        self.chart.bind('<Button-1>', self.choose_bar)
        self.chart.bind('<Left>', lambda _: self.move_province(-1))
        self.chart.bind('<Right>', lambda _: self.move_province(1))
        self.chart.bind('<Return>', lambda _: self.open_quotes())
        foot = tk.Frame(parent, bg='#f5f5f7', padx=px(10), pady=px(5))
        foot.pack(fill='x')
        self.readout = label(foot, bold=True)
        self.readout.pack(side='left')
        self.readout_change = label(foot, bold=True)
        self.readout_change.pack(side='left', padx=px(10))
        # Keep the plot height stable as the hog-only action appears or hides.
        action = tk.Frame(foot, bg=foot['bg'])
        self.apply_quote = ttk.Button(action, text='带入试算', command=lambda: self.reset_price(self.province))
        action.configure(width=self.apply_quote.winfo_reqwidth(), height=self.apply_quote.winfo_reqheight())
        action.pack(side='right')
        action.pack_propagate(False)
        card_corners(foot, 10, WHITE)
        actions = tk.Frame(parent, bg=WHITE)
        actions.pack(fill='x', pady=px((7, 0)))
        self.origin = ttk.Button(actions, text='报价原文  ↗', style='Link.TButton', command=self.open_source)
        self.origin.pack(side='left')
        self.panel.overview_map_button = ttk.Button(actions, text='报价地图', style='Link.TButton', command=self.panel.open_overview_provincial_map)
        self.panel.overview_map_button.pack(side='right')
        self.detail_button = ttk.Button(actions, text='分省明细', style='Link.TButton', command=self.open_quotes)
        self.detail_button.pack(side='right', padx=px(7))

    def build_scenario(self, parent):
        top = tk.Frame(parent, bg=WHITE)
        top.pack(fill='x', pady=px((0, 9)))
        self.scenario_title = label(top, '猪企售价与成本', 13, bold=True)
        self.scenario_title.pack(side='left')
        self.mode_button = ttk.Button(top, text='统一试算', command=self.reset_price, style='Quiet.TButton')
        self.mode_button.pack(side='right')
        self.inputs = tk.Frame(top, bg=WHITE)
        self.reset_button = ttk.Button(self.inputs, text='全国价', command=self.reset_price, style='Quiet.TButton')
        self.reset_button.pack(side='right')
        self.entry = ttk.Entry(self.inputs, textvariable=self.price, width=7, justify='right')
        self.entry.pack(side='right', padx=px(5))
        self.unit = label(top, '元/公斤', color=MUTED)
        self.unit.pack(side='right', padx=px(6))
        self.price.trace_add('write', self.reprice)
        table = ttk.Treeview(parent, columns=('name', 'month', 'sale', 'period', 'cost', 'gap'),
                             show='headings', selectmode='browse', height=6, style='Cost.Treeview')
        for key, name, width, anchor in [('name', '公司', 69, 'w'), ('month', '销售月', 69, 'center'),
                                        ('sale', '均价', 50, 'e'), ('period', '成本期', 69, 'center'),
                                        ('cost', '完全成本', 75, 'e'), ('gap', '售价减成本', 89, 'e')]:
            table.column(key, anchor=anchor, width=px(width), minwidth=px(width))
            table.heading(key, text=name, anchor=anchor)
        style = ttk.Style(self)
        style.configure('Cost.Treeview.Heading', padding=px((6, 5)), background='white',
                        font=(FONT, 10), foreground=MUTED)
        style.map('Cost.Treeview', background=[('selected', '#fff1e6')], foreground=[('selected', INK)])
        table.tag_configure('alt', background='#fafafa')
        for i, code in enumerate(self.panel.overview_profiles):
            table.insert('', 'end', iid=code, tags=('alt',) if i%2 else ())
        table.selection_set(table.get_children()[0])
        table.pack(fill='x')
        self.scenario_table = table
        table.bind('<Double-1>', lambda _: self.company_action('companies'))
        table.bind('<Return>', lambda _: self.company_action('companies'))
        bottom = tk.Frame(parent, bg=WHITE)
        bottom.pack(fill='x', side='bottom', pady=px((10, 0)))
        ttk.Button(bottom, text='经营详情', style='Accent.TButton',
                   command=lambda: self.company_action('companies')).pack(side='right')
        self.scenario_table.bind('<<TreeviewSelect>>', self.sync_selection)
        self.note = label(bottom, color=MUTED, anchor='w', justify='left')
        self.note.pack(side='left', fill='x', expand=True)
        self.note.bind('<Configure>', lambda e: self.note.configure(wraplength=max(80, e.width - 3)))
        self.reprice()

    def sync_selection(self, _=None):
        if self.scenario_table.selection() and hasattr(self.panel, 'overview_table'):
            self.panel.overview_table.selection_set(self.scenario_table.selection()[0])

    def company_action(self, target):
        self.sync_selection()
        self.panel.overview_navigate(target)

    def _set_basis(self, by_company, value=None, region=None):
        self.by_company = by_company
        self.custom = False
        self.scenario_region = region
        self._setting_price = True
        try:
            self.price.set('' if value is None else f'{value:.2f}')
        finally:
            self._setting_price = False
        self.reprice()

    def use_company_prices(self):
        self._set_basis(True)

    def reset_price(self, region=None):
        hog = self.products.get('hog', {})
        rows = hog.get('rows', {})
        if not isinstance(region, str) or region not in rows:
            region = None
        value = rows[region]['price'] if region else hog.get('price')
        self._set_basis(False, value, region)

    def price_basis(self):
        if self.by_company:
            return '公司销售简报'
        if self.custom:
            return '手动售价'
        return f'{self.scenario_region}猪价' if self.scenario_region else '外三元均价'

    def use_selected_quote(self):
        selected = self.detail.selection()
        if selected:
            self.reset_price(selected[0])
            self.detail_window.destroy()
            self.entry.focus_set()

    def _show_columns(self, columns):
        # Tk defers stretching after a displaycolumns change until the next resize.
        table = self.scenario_table
        visible = table['displaycolumns']
        if '#all' in visible:
            visible = table['columns']
        width = sum(table.column(key, 'width') for key in visible)
        table.configure(displaycolumns=columns)
        minimum = [table.column(key, 'minwidth') for key in columns]
        extra, remainder = divmod(max(0, width - sum(minimum)), len(columns))
        for i, (key, size) in enumerate(zip(columns, minimum)):
            table.column(key, width=size + extra + (i < remainder))

    def reprice(self, *args):
        if self._setting_price:
            return
        if args:
            self.by_company = False
            self.custom = True
            self.scenario_region = None
        if self.by_company and self.inputs.winfo_manager():
            self.inputs.pack_forget()
            self.scenario_title.configure(text='猪企售价与成本')
            self.mode_button.configure(text='统一试算', command=self.reset_price)
            self._show_columns(self.scenario_table['columns'])
        elif not self.by_company and not self.inputs.winfo_manager():
            self.inputs.pack(side='right', before=self.unit, padx=(0, px(5)))
            self.scenario_title.configure(text='统一售价试算')
            self.mode_button.configure(text='回到公司均价', command=self.use_company_prices)
            self._show_columns(('name', 'period', 'cost', 'gap'))

        self.comparisons = {}
        scenario = {'price': price_input(self.price.get()), 'basis': self.price_basis()}
        if not self.by_company and not self.custom:
            scenario.update(date=self.snapshot_day, url=self.products.get('hog', {}).get('url'))
        for code, row in self.panel.overview_profiles.items():
            sale = latest_sale(self.panel.company_months.get(code[:6], ())) if self.by_company else scenario
            cost = row['cost']
            price = sale['price']
            gap = difference(price, cost)
            self.comparisons[code] = dict(sale, gap=gap)
            self.scenario_table.item(code, values=(
                row['name'], sale.get('period') or '—', f'{price:.2f}' if price is not None else '—',
                cost['period'] if cost else '—', self.cost_text(cost) if cost else '未核实', gap))
        if self.by_company:
            comparable = [code for code, sale in self.comparisons.items() if sale['gap'] != '—']
            same = sum(self.comparisons[code]['period'] == self.panel.overview_profiles[code]['cost']['period']
                       for code in comparable)
            self.note.configure(text=f'月报均价 · {same} 家同月，{len(comparable) - same} 家跨期 · 价差非利润', fg=MUTED)
        elif scenario['price'] is None:
            note = '售价须大于 0 且不超过 999，最多两位小数' if self.custom else '无外三元报价，可输入售价'
            self.note.configure(text=note, fg=WARNING_COLOR)
        else:
            self.note.configure(text=f'{self.price_basis()} · 跨期价差，非利润', fg=MUTED)

    def set_snapshot(self, snapshot):
        products = compare_market(snapshot)
        if self.products and self.products == products and self.snapshot_day == snapshot['date']:
            return
        self.snapshot_day = snapshot.get('date') if snapshot else None
        self.products = products
        day = snapshot['date'] if snapshot else '暂无报价'
        count = len(self.products.get('hog', {}).get('rows', {}))
        scope = f'猪好多网  ·  {count} 省区市等权均价' if count else '猪好多网'
        self.price_title = f'{day}      {scope}'
        for control in (self.reset_button, self.detail_button, self.panel.overview_map_button):
            control.state(['!disabled'] if count else ['disabled'])
        if not self.by_company and not self.custom:
            self.reset_price(self.scenario_region)
        for name, button in self.choices.items():
            button.state(['!disabled'] if name in self.products else ['disabled'])
        if self.key not in self.products:
            self.key = 'hog'
        self.select_product(self.key)

    def state(self):
        return {'by_company': self.by_company, 'product': self.key, 'comparison': self.field.get(), 'region': self.scenario_region,
                'scenario': self.price.get() if self.custom and price_input(self.price.get()) else None}

    def restore(self, state):
        if not isinstance(state, dict):
            return
        if state.get('comparison') in ('day_change', 'month_change'):
            self.field.set(state['comparison'])
        if isinstance(state.get('scenario'), str) and price_input(state['scenario']):
            self.price.set(state['scenario'])
        elif state.get('region') or state.get('by_company') is False:
            self.reset_price(state.get('region'))
        else:
            self.use_company_prices()
        product = state.get('product')
        self.select_product(product if isinstance(product, str) and product in self.products else 'hog')

    def select_product(self, key):
        if key not in self.products and self.products:
            return
        field = self.field.get()
        transition = (key, field) != getattr(self, '_shown_series', None)
        self._shown_series = (key, field)
        self.key = key
        self.product.set(key)
        current = self.products.get(key, {})
        reference = current.get('reference')
        self.month_button.configure(text='较上月 ' + reference[5:] if reference else '较上月')
        delta = current.get(field)
        compare = '较昨日' if field == 'day_change' else self.month_button.cget('text')
        self.header.update_price(getattr(self, 'price_title', '暂无报价'), amount(current.get('price'), key, mean=True),
                                 SERIES[key][3], compare, amount(delta, key, change=True, mean=True), change_color(delta))
        self.ordered = ordered_changes(current, field) if current else []
        n_up = sum(v > 0 for _, v in self.ordered)
        n_down = sum(v < 0 for _, v in self.ordered)
        flat = len(self.ordered) - n_up - n_down
        self.breadth.configure(text=f'{n_up} 涨    {flat} 平    {n_down} 跌' if self.ordered else '无可比样本')
        if key == 'hog' and self.ordered:
            self.apply_quote.pack(side='right')
        else:
            self.apply_quote.pack_forget()
        self.province = self.ordered[0][0] if self.ordered else None
        self.origin.state(['!disabled'] if current else ['disabled'])
        self.draw_plot(transition=transition)
        if self.detail_window and self.detail_window.winfo_exists():
            self.sort_order = ('day' if field == 'day_change' else 'month', True)
            self.fill_quotes()

    def draw_plot(self, _=None, *, transition=False):
        canvas = self.chart
        cancel(canvas, 'bars')
        canvas.delete('all')
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width < 100:
            return
        if not self.ordered:
            canvas.create_text(width/2, height/2, text='暂无可比报价', font=(FONT, 12), fill=MUTED)
            self.readout.configure(text='—')
            self.readout_change.configure(text='')
            return
        left, right, top, bottom = px(53), width - px(4), px(18), height - px(36)
        self.step = (right - left) / len(self.ordered)
        self.plot_left = left
        high = max(0, self.ordered[0][1])
        low = min(0, self.ordered[-1][1])
        if high == low:
            high, low = 1, -1
        scale = (bottom-top) / (high-low)
        zero = top + high*scale
        for value in dict.fromkeys((high, 0, low)):
            y = zero-value*scale
            if value and abs(y-zero) < px(20):
                continue
            canvas.create_line(left, y, right, y, fill=RULE if value else '#bcbcc0', dash=(3, 4) if value else ())
            canvas.create_text(left - px(8), y, anchor='e', text=amount(value, self.key, change=True),
                               font=(FONT, 10), fill=MUTED)
        bars = []
        for i, (name, value) in enumerate(self.ordered):
            x = left + self.step*(i + .5)
            y = zero-value*scale
            color = POSITIVE if value > 0 else NEGATIVE if value < 0 else LEVEL
            half = self.step * .30
            if value:
                body = canvas.create_rectangle(0, 0, 0, 0, fill=color, outline='')
                tip = canvas.create_oval(0, 0, 0, 0, fill=color, outline='')
                bars.append((body, tip, x, y-zero))
            else:
                canvas.create_rectangle(x-half, zero, x+half, zero+2, fill=color, outline='')
            if i in (0, len(self.ordered)-1):
                at = left if i == 0 else right
                anchor = 'nw' if i == 0 else 'ne'
                canvas.create_text(at, bottom + px(9), text=name, anchor=anchor, font=(FONT, 10), fill=MUTED)
        canvas.create_text((left+right)/2, bottom+px(9), text='按涨跌额排序', anchor='n', font=(FONT, 10), fill=MUTED)
        self.mark()

        def reveal(t):
            for body, tip, x, full in bars:
                dy = full * (.12 + .88*t)
                r = min(half, abs(dy)*.5)
                end = zero+dy+(r if dy < 0 else -r)
                canvas.coords(body, x-half, zero, x+half, end)
                canvas.coords(tip, x-half, end-r, x+half, end+r)
        if transition and enabled(canvas):
            animate(canvas, 'bars', reveal, duration=215)
        else:
            reveal(1.)

    def mark(self):
        if not self.province or not hasattr(self, 'step'):
            return
        index = next(i for i, (name, _) in enumerate(self.ordered) if name == self.province)
        self.chart.delete('marker')
        x = self.plot_left + self.step * index
        self.chart.create_rectangle(x, 5, x+self.step, self.chart.winfo_height()-px(34),
                                    tags='marker', fill='#fff1e6', outline='')
        self.chart.tag_lower('marker')
        row = self.products[self.key]['rows'][self.province]
        value = row[self.field.get()]
        name = '较昨日' if self.field.get() == 'day_change' else '较上月'
        self.readout.configure(text=f'{self.province}    {amount(row["price"], self.key)} {SERIES[self.key][3]}')
        self.readout_change.configure(text=f'{name} {amount(value, self.key, change=True)}', fg=change_color(value))

    def choose_bar(self, event):
        self.chart.focus_set()
        self.highlight(event)

    def move_province(self, step):
        if self.province:
            index = next(i for i, (name, _) in enumerate(self.ordered) if name == self.province)
            self.province = self.ordered[(index + step) % len(self.ordered)][0]
            self.mark()

    def highlight(self, event):
        if not self.ordered or not hasattr(self, 'step'):
            return
        index = int((event.x-self.plot_left)//self.step)
        if 0 <= index < len(self.ordered) and self.province != self.ordered[index][0]:
            self.province = self.ordered[index][0]
            self.mark()

    def open_source(self):
        if self.key in self.products:
            webbrowser.open_new_tab(self.products[self.key]['url'])

    def open_quotes(self):
        if self.detail_window and self.detail_window.winfo_exists():
            self.detail_window.deiconify()
            self.detail_window.lift()
        else:
            window = self.detail_window = tk.Toplevel(self)
            window.title('省级报价明细')
            window.geometry(geometry(958, 660))
            window.minsize(px(850), px(480))
            self.detail_head = ttk.Label(window, style='Heading.TLabel', padding=(14, 12))
            self.detail_head.pack(fill='x')
            box = ttk.Frame(window, padding=(14, 0, 14, 8))
            box.pack(fill='both', expand=True)
            self.detail = tree = ttk.Treeview(box, show='headings', selectmode='browse',
                                              columns=('region', *SERIES, 'day', 'month', 'ratio'))
            scroll = ttk.Scrollbar(box, command=tree.yview)
            scroll.pack(side='right', fill='y')
            tree.configure(yscrollcommand=scroll.set)
            tree.pack(fill='both', expand=True)
            footer = ttk.Frame(window, padding=(14, 0, 14, 12))
            footer.pack(fill='x')
            ttk.Button(footer, text='用所选省猪价试算', command=self.use_selected_quote,
                       style='Accent.TButton').pack(side='right')
            ttk.Button(footer, text='报价原文  ↗', style='Link.TButton', command=self.open_source).pack(side='right', padx=6)
            self.detail_note = ttk.Label(footer, style='Sub.TLabel', wraplength=px(545))
            self.detail_note.pack(side='left', fill='x')
            tree.tag_configure('alt', background='#fafafa')
        self.sort_order = ('day' if self.field.get() == 'day_change' else 'month', True)
        self.fill_quotes()
        return self.detail_window

    def fill_quotes(self):
        tree = self.detail
        reference = self.products.get(self.key, {}).get('reference') or '未核实'
        day = (self.panel.overview_market_snapshot or {}).get('date', '未取得')
        self.detail_head.configure(text=f'猪好多网    {day}     ·     {LABELS[self.key]}涨跌    {SERIES[self.key][3]}')
        self.detail_note.configure(text=f'生猪、白条猪肉为元/公斤，玉米、豆粕为元/吨。上月对照日 {reference}。\n'
                                        '猪粮比按同省外三元报价除以折成元/公斤的玉米报价计算，仅反映相对价格。')
        column, reverse = self.sort_order
        columns = ('省区市', '外三元', '白条猪肉', '玉米', '豆粕', '日涨跌', '月涨跌', '猪粮比')
        for col, heading in zip(tree['columns'], columns):
            anchor = 'e' if col != 'region' else 'w'
            suffix = (' ↓' if reverse else ' ↑') if col == column else ''
            tree.heading(col, text=heading + suffix, anchor=anchor, command=lambda k=col: self.sort_quotes(k))
            tree.column(col, width=px(96), minwidth=px(85), anchor=anchor)
        style_tree(tree)
        rows = {}
        for name in self.products.get('hog', {}).get('rows', {}):
            values = [self.products.get(k, {}).get('rows', {}).get(name, {}).get('price') for k in SERIES]
            item = self.products.get(self.key, {}).get('rows', {}).get(name, {})
            ratio = values[0]*1000/values[2] if values[0] and values[2] else None
            rows[name] = [name, *values, item.get('day_change'), item.get('month_change'), ratio]
        index = list(tree['columns']).index(column)
        tree.delete(*tree.get_children())
        for i, row in enumerate(sorted(rows.values(), key=lambda r: r[index] or 0, reverse=reverse)):
            values = [row[0], *(amount(value, key) for value, key in zip(row[1:5], SERIES)),
                      *(amount(value, self.key, change=True) for value in row[5:7]), amount(row[7], 'ratio')]
            tree.insert('', 'end', iid=row[0], values=values, tags=('alt',) if i%2 else ())
        tree.yview_moveto(0)
        if self.province and tree.exists(self.province):
            tree.selection_set(self.province)
            tree.focus(self.province)

    def sort_quotes(self, column):
        selection = self.detail.selection()
        previous, reverse = self.sort_order
        self.sort_order = (column, not reverse if previous == column else column != 'region')
        self.fill_quotes()
        if selection:
            self.detail.selection_set(selection)
            self.detail.focus(selection[0])
