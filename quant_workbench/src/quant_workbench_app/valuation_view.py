"""The optional PB sensitivity view and its company selector."""
import tkinter as tk
from tkinter import ttk

from .swine_data import UNIVERSE
from .ui_presentation import WARNING_COLOR
from .valuation_display import (
    bind_chart_details,
    formatted,
    pe_text,
    refresh_display,
    required_profit,
    show_comparison,
    valuation_data,
)
from .widgets import chart, set_text, text_panel
from .workbench_theme import INK


class ValuationViewMixin:
    def build_valuation(self):
        page = self.split_research_page('valuation', '净资产折损试算', '跨周期恢复模型')
        controls = ttk.Frame(page)
        controls.pack(fill='x', pady=(6, 4))
        self.valuation_names = {self.by_code[c]['name'] + ' ' + c: c for c in UNIVERSE['core']}
        self.valuation_company = tk.StringVar(value=next(iter(self.valuation_names)))
        ttk.Label(controls, text='公司').pack(side='left', padx=(0, 6))
        choice = ttk.Combobox(controls, textvariable=self.valuation_company, state='readonly',
                              values=list(self.valuation_names), width=22)
        choice.pack(side='left')
        choice.bind('<<ComboboxSelected>>', self.draw_valuation)
        self.scenario_pb = tk.StringVar(value='2.0')
        self.haircut = tk.StringVar(value='10')
        for title, variable in [('情景 PB（倍）', self.scenario_pb), ('净资产折损（%）', self.haircut)]:
            ttk.Label(controls, text=title).pack(side='left', padx=(16, 4))
            entry = ttk.Entry(controls, textvariable=variable, width=7)
            entry.pack(side='left')
            entry.bind('<Return>', self.draw_valuation)
        ttk.Button(controls, text='更新试算', command=self.draw_valuation,
                   style='Accent.TButton').pack(side='left', padx=12)
        self.valuation_summary = self.label(page, '')
        self.valuation_scenario = self.label(page, '', True)
        bottom = ttk.Frame(page)
        bottom.pack(side='bottom', fill='x')
        self.valuation_detail = text_panel(bottom)
        self.valuation_detail.configure(height=4, fg=INK)
        self.valuation_figure, self.valuation_canvas = chart(page, 240)
        bind_chart_details(self.valuation_canvas)
        self.draw_valuation()

    def draw_valuation(self, _=None):
        row, history = valuation_data(self)
        refresh_display(self, history, row)
        try:
            multiple = float(self.scenario_pb.get())
            haircut = float(self.haircut.get()) / 100
            if not 0 < multiple <= 20 or not 0 <= haircut < 1:
                raise ValueError
        except ValueError:
            self.valuation_scenario.configure(fg=WARNING_COLOR, text='请输入大于 0 且不超过 20 的 PB，净资产折损须在 0% 至 100% 之间（不含 100%）。')
            self.valuation_summary.configure(text=f"{row['name']} · 输入无效，旧情景已清除")
            self.valuation_figure.clear()
            self.valuation_canvas.draw_idle()
            set_text(self.valuation_detail, '更正参数后，按回车或点击“更新试算”。')
            return

        close, pb = row['close'], row['pb']
        self.valuation_summary.configure(
            text=f"{row['name']}   ·   行情快照 {row['quote_date'] or '未取得'}   ·   收盘 {formatted(close, ' 元')}"
                 f"   ·   数据源总市值 {formatted(row['market_cap'], ' 亿元', 1e8)}"
                 f"   ·   PB {formatted(pb, ' 倍')}   ·   PE（TTM）{pe_text(row)}")
        if close and close > 0 and pb and pb > 0:
            implied = close / pb
            scenario = implied * (1 - haircut) * multiple
            result = (f"每股净资产 {implied:.2f} 元   ×   折损后保留 {(1 - haircut) * 100:g}%"
                      f"   ×   {multiple:g} 倍 PB   =   {scenario:.2f} 元    "
                      f"较快照收盘价 {scenario / close - 1:+.1%}")
        else:
            result = '收盘价或 PB 缺少有效正值，无法反推每股净资产。'
        self.valuation_scenario.configure(text=result, fg=INK)
        # The hidden model is drawn when opened. Its summary and assumptions stay current.
        if getattr(self, 'valuation_display_details', False) or not self.valuation_figure.axes:
            show_comparison(self.valuation_canvas, row, history, multiple)
        required = '，'.join(f"{pe} 倍需 {formatted(required_profit(row, pe), ' 亿元')}" for pe in (10, 15, 20))
        percentile = row['pb_percentile']
        rank = '未取得' if percentile is None else f'{percentile:.2%}'
        set_text(self.valuation_detail,
                 '每股净资产按收盘价除以 PB 反推。折损比例和 PB 倍数均为试算假设，结果不代表目标价或上涨概率。\n'
                 f"PB 历史分位 {rank}，样本为 {row['pb_start'] or '未知日期'} 以来的 {row['pb_count']:,} 个正值。"
                 f"{row['history_scope']}。亏损、减值和股本变化会影响可比性。\n"
                 f"以快照市值和假设 PE 反推全年归母净利润，{required}。"
                 '数据源总市值由万元折算，A/H 公司未按两地股价分别计价。\n'
                 '年度归母净利润含非经常性损益。重整、资产处置及减值需单独核对。历史财务接口数据未经逐年原文复核。\n'
                 '持续盈利能力还取决于猪价、成本、销量及资产周转。本页未建立完整盈利预测或独立 DCF。')
