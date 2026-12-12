"""A single, in-window inspector shared by the overview and company pages."""
import tkinter as tk
import webbrowser
from tkinter import ttk

from .display import FONT, px
from .swine_updates import NAMES
from .ui_presentation import change_color
from .workbench_theme import BASE, INK, MUTED, RULE

PAGES = {'equities': '股票报价', 'sales': '月度销售', 'filings': '公司公告', 'industry': '行业周报', 'status': '更新状态'}
FREQUENCY = {'market': '猪好多网  ·  分省日报，每 30 分钟核对', 'equities': '沪深交易所  ·  交易时段约每分钟',
             'filings': '巨潮资讯  ·  每 15 分钟', 'industry': '农业农村部  ·  每 3 小时',
             'valuation': 'Tushare  ·  日终指标，每小时核对', 'sales': '销售月报  ·  随新公告核对'}


class DataDrawer(tk.Frame):
    def __init__(self, root):
        super().__init__(root.container, bg='white', highlightthickness=1, highlightbackground=RULE)
        self.root = root
        self.live = root.live
        self.key = tk.StringVar(self)
        self.company = tk.StringVar(self, '全部公司')
        self.urls = {}
        self.details = {}
        self.signature = None
        self.page = None
        self.place(relx=1, rely=0, anchor='ne', relheight=1, width=px(702))
        self.lift()
        box = tk.Frame(self, bg='white', padx=px(24), pady=px(18))
        box.pack(fill='both', expand=True)
        top = tk.Frame(box, bg='white')
        top.pack(fill='x')
        tk.Label(top, text='数据更新', font=(FONT, 18, 'bold'), fg=INK, bg='white').pack(side='left')
        self.close = ttk.Button(top, text='关闭', style='Card.TButton', command=self.dismiss)
        self.close.pack(side='right')
        self.sync = ttk.Button(top, text='刷新本页', style='Card.Accent.TButton', command=self.reload)
        self.sync.pack(side='right', padx=px(8))
        tabs = tk.Frame(box, bg=BASE, padx=3, pady=3)
        tabs.pack(fill='x', pady=px(16))
        for key, name in PAGES.items():
            ttk.Radiobutton(tabs, text=name, style='Peer.Toolbutton', value=key, variable=self.key,
                            command=self.refresh).pack(side='left', expand=True, fill='x')
        self.meta = tk.Label(box, fg=MUTED, bg='white', justify='left', anchor='w', wraplength=px(600))
        self.meta.pack(fill='x')
        self.controls = tk.Frame(box, bg='white')
        self.controls.pack(fill='x', pady=px(9))
        self.filter_title = tk.Label(self.controls, text='公司', bg='white', fg=INK)
        self.filter = ttk.Combobox(self.controls, values=['全部公司', *NAMES.values()], state='readonly',
                                   textvariable=self.company, width=12)
        self.filter.bind('<<ComboboxSelected>>', lambda _: self.refresh())
        self.source = ttk.Button(self.controls, text='打开原文', command=self.open_source, style='Card.TButton')
        self.foot = tk.Label(box, fg=MUTED, bg='white', justify='left', anchor='w', wraplength=px(600))
        self.foot.pack(side='bottom', fill='x', pady=(px(12), 0))
        frame = tk.Frame(box, bg='white')
        frame.pack(fill='both', expand=True)
        self.tree = table = ttk.Treeview(frame, style='Feed.Treeview', show='headings', selectmode='browse')
        style = ttk.Style(self)
        style.configure('Feed.Treeview', rowheight=px(44), font=(FONT, 10))
        y = ttk.Scrollbar(frame, orient='vertical', command=table.yview)
        x = ttk.Scrollbar(frame, orient='horizontal', command=table.xview)
        def scroll(bar, side, fill, lo, hi):
            bar.set(lo, hi)
            if float(lo) <= 0 and float(hi) >= .9999:
                bar.pack_forget()
            elif not bar.winfo_manager():
                bar.pack(side=side, fill=fill, before=table)

        table.configure(xscrollcommand=lambda a, b: scroll(x, 'bottom', 'x', a, b),
                        yscrollcommand=lambda a, b: scroll(y, 'right', 'y', a, b))
        table.pack(fill='both', expand=True)
        table.bind('<Double-1>', self.open_source)
        table.bind('<Return>', self.open_source)
        table.bind('<<TreeviewSelect>>', self.selected)
        for sign in (-1, 1):
            table.tag_configure(str(sign), foreground=change_color(sign))
        self.message = tk.Label(frame, bg='white', fg=MUTED, font=(FONT, 12))
        self.binding = root.bind('<Escape>', lambda _: self.dismiss(), add='+')

    def dismiss(self):
        self.root.unbind('<Escape>', self.binding)
        self.destroy()
        self.root.live_button.focus_set()

    def show(self, key, code=None):
        self.key.set(key)
        self.company.set(NAMES.get(code, '全部公司'))
        self.lift()
        self.close.focus_set()
        self.refresh()

    def reload(self):
        key = self.key.get()
        if key == 'status':
            self.root.check_market()
            for feed in ('equities', 'filings', 'industry', 'valuation'):
                self.live.check(feed, True)
        else:
            self.live.check('filings' if key == 'sales' else key, True)

    def open_source(self, _=None):
        picked = self.tree.selection()
        if picked and picked[0] in self.urls:
            webbrowser.open_new_tab(self.urls[picked[0]])

    def selected(self, _=None):
        picked = self.tree.selection()
        if picked and picked[0] in self.details:
            self.foot.configure(text=self.details[picked[0]])
        elif picked and self.key.get() == 'filings' and self.tree.exists(picked[0]):
            self.foot.configure(text=self.tree.item(picked[0], 'values')[-1])

    def refresh(self):
        key = self.key.get()
        if not key:
            return
        data = self.live.data.get(key) or {}
        when = data.get('date', '—')
        notes = ''
        busy = self.live.busy
        if key == 'status':
            meta = '按来源独立检查，数据时间和获取时间均为北京时间。'
            running = bool(busy or self.root.market_busy)
        else:
            meta = FREQUENCY[key] + '\n' + self.live.info(key)
            running = key in busy or (key == 'sales' and 'filings' in busy)
        self.sync.configure(text='全部刷新' if key == 'status' else '刷新本页')
        self.sync.state(['disabled'] if running else ['!disabled'])
        self.meta.configure(text=meta)
        signature = (key, self.company.get(), id(self.live.data.get(key)))
        if key != 'status' and signature == self.signature:
            return
        self.signature = signature
        self.filter_title.pack_forget()
        self.filter.pack_forget()
        self.source.pack_forget()
        self.urls.clear()
        self.details.clear()
        rows = []
        if key == 'equities':
            columns = [('公司', 100), ('报价（元）', 100), ('涨跌额', 92), ('涨跌幅', 92), ('交易所时间', 190)]
            for code, quote in data.get('quotes', {}).items():
                diff = quote['change_pct']
                rows.append((code, (NAMES[code], f"{quote['price']:.2f}", f"{quote['change']:+.2f}",
                                    f'{diff:+.2f}%', quote['as_of']), (diff > 0) - (diff < 0)))
            notes = '交易所快照可能延迟。时间为交易所发布时刻，估值使用独立的日终行情。'
        elif key == 'filings':
            self.filter_title.pack(side='left')
            self.filter.pack(side='left', padx=px(9))
            columns = [('公司', 85), ('披露日', 110), ('公告标题', 620)]
            for i, item in enumerate(data.get('items', [])):
                name = NAMES[item['code']]
                if self.company.get() in ('全部公司', name):
                    rows.append((str(i), (name, item['date'], item['title']), 0))
                    self.urls[str(i)] = item['url']
            notes = '近 75 天的公告，按披露日排序。'
        elif key == 'industry':
            columns = [('全国集贸市场', 186), ('均价（元/公斤）', 184), ('周环比', 124)]
            for name, row in data.get('items', {}).items():
                change = row['change_pct']
                rows.append((name, (name, f"{row['value']:.2f}", f'{change:+.1f}%'), (change > 0) - (change < 0)))
                self.urls[name] = data['url']
            notes = f"全国 500 个县  ·  采集 {data.get('observed', '—')}    发布 {when}"
        elif key == 'sales':
            columns = [('公司', 93), ('销售月份', 98), ('销量 / 万头', 102), ('售价 / 元每公斤', 130),
                       ('收入 / 亿元', 105), ('披露日', 110)]
            for code, row in data.get('items', {}).items():
                values = ['—' if row[k] is None else f'{row[k]:,.2f}' for k in ('volume', 'price', 'revenue')]
                rows.append((code, (NAMES[code], row['period'], *values, row['date']), 0))
                self.urls[code] = row['url']
                self.details[code] = f"{NAMES[code]}    {row['scope']}。各公司披露范围不同，未核实字段显示为 —。"
            notes = '选择一行查看披露口径。'
        else:
            columns = [('来源与频率', 241), ('数据日期', 112), ('状态与获取时间', 278)]
            for k, title in FREQUENCY.items():
                sample = self.root.panel.overview_market_snapshot if k == 'market' else self.live.data.get(k)
                status = self.live.info(k)
                self.details[k] = title + '    ' + status
                rows.append((k, (title, (sample or {}).get('date', '—'), '    ' + status), 0))
            notes = '网络异常时保留通过核验的上次数据。销售与周报取最新披露，历史研究与回测不随接口更新。'
        self.foot.configure(text=notes)
        table = self.tree
        selected = table.selection()
        table.delete(*table.get_children())
        table.configure(columns=tuple(str(i) for i in range(len(columns))))
        for i, (title, width) in enumerate(columns):
            align = 'w' if i == 0 or (key in ('filings', 'status') and i == 2) else 'e'
            table.column(str(i), anchor=align, width=px(width), minwidth=px(width))
            table.heading(str(i), text=title, anchor=align)
        for iid, values, tag in rows:
            table.insert('', 'end', iid=iid, values=values, tags=(str(tag),))
        if self.urls:
            self.source.pack(side='right')
        if rows:
            self.message.place_forget()
            if selected and table.exists(selected[0]) and self.page == key and key != 'filings':
                table.selection_set(selected)
                self.selected()
            elif self.urls:
                table.selection_set(rows[0][0])
        else:
            self.message.configure(text='近 75 天无匹配公告' if data and key == 'filings' else '暂无已核实的数据')
            self.message.place(relx=.5, rely=.5, anchor='center')
        if self.page != key:
            table.xview_moveto(0)
            table.yview_moveto(0)
        self.page = key
