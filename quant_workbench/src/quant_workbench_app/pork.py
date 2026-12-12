"""Native swine research: cycle, operations, valuation, entry dates, execution."""
from datetime import datetime, timedelta
import os
import tkinter as tk
from tkinter import ttk

import pandas as pd

from .display import FONT, px
from .paths import PROJECT, RUNTIME
from .swine_data import ROOT, UNIVERSE, all_companies, dump, read, source_documents
from .swine_engine import STRATEGIES, SwineModel, capital_plan, export_run
from .widgets import chart, set_text, table, text_panel
from .swine_deep_panel import DeepResearchMixin, DEEP
from .swine_allocation import tier_allocation
from .swine_overview import OverviewMixin
from .ui_presentation import NoteLabel
from .company_view import CompanyViewMixin
from .cycle_view import CycleViewMixin
from .valuation_view import ValuationViewMixin


def number(value, scale=1):
    return '未取得' if value is None else f'{value/scale:,.2f}'


def percent(value):
    return '未取得' if value is None else f'{value:.2%}'


class PorkPanel(OverviewMixin, CycleViewMixin, CompanyViewMixin, ValuationViewMixin,
                DeepResearchMixin, ttk.Frame):
    @staticmethod
    def prepare():
        # This part may run on a worker. Keep it free of Tk and plotting calls.
        return all_companies(), SwineModel(), read(DEEP/'model/results.json')

    def __init__(self, parent, prepared=None):
        super().__init__(parent)
        self.records, self.model, self.deep = prepared or self.prepare()
        self.by_code = {r['code']: r for r in self.records}
        self.result = None
        self.allocation_policy=read(PROJECT/'config/swine_allocation.json')
        self.allocation_result=tier_allocation(self.deep['profiles'],self.deep['costs'],self.allocation_policy)
        self.pages = ttk.Notebook(self, style='Main.TNotebook')
        self.pages.pack(fill='both', expand=True)
        self.frames = {}
        for key, name in [('cycle','行业周期'), ('companies','公司经营'), ('valuation','估值观察'),
                          ('replay','建仓实验'), ('capital','资金适配'), ('evidence','证据与讨论')]:
            page = ttk.Frame(self.pages, padding=px((18, 13, 18, 12)))
            self.pages.add(page, text=name)
            self.frames[key] = page
        if prepared is None:
            for _ in self.build_steps():
                pass

    def build_steps(self):
        for build in (self.build_cycle, self.build_companies, self.build_valuation,
                      self.build_replay, self.build_capital, self.build_evidence):
            build()
            yield
        yield from self.build_deep_research()
        for key in ('replay', 'capital', 'evidence'):
            self.pages.forget(self.frames[key])
        self.build_overview()
        yield
        from .valuation_display import build_display
        build_display(self)

    def label(self, parent, text, heading=False):
        item = NoteLabel(parent, text=text, heading=heading)
        item.pack(anchor='w', fill='x', pady=(3,5))
        return item

    def open_cost_document(self):
        selected=self.company_table.selection()
        cost=next((r for r in self.deep['costs'] if selected and r['code']==selected[0]),None)
        if cost:
            path=DEEP/cost['source_path']
            if path.suffix=='.json':
                rows=read(path)['data']
                self.winfo_toplevel().document('成本公司答复原文','\n\n'.join(r['answerdate']+'\n'+r['question']+'\n'+r['answer'] for r in rows if '成本' in r['answer']))
            else:os.startfile(path)
        else:self.company_note.configure(text='尚无已核实的同口径完全成本原文。')

    def open_company_document(self,half_year=False):
        selected=self.company_table.selection()
        if not selected:
            return
        word='半年度报告' if half_year or self.by_code[selected[0]]['period'].endswith('0630') else '三季度报告'
        docs=[d for d in source_documents(selected[0]) if word in d['title']]
        if docs:
            os.startfile(PROJECT / docs[0]['path'])
        else:
            self.company_note.configure(text='此候选未下载原报表；财务表仅有数据源记录。')

    def build_replay(self):
        page=self.frames['replay']
        self.label(page,'2026年6月起的建仓日比较',True)
        self.label(page,'当前五家公司研究篮子：等权、技术对照与跨周期条件持仓分别比较，有选股回看偏差。失败订单等待下一次允许交易的复评。')
        bar=ttk.Frame(page)
        bar.pack(fill='x')
        self.date=tk.StringVar(value='2026-06-01')
        self.strategy=tk.StringVar(value=STRATEGIES['cycle_hold'])
        self.horizon=tk.StringVar(value='共同终点')
        dates=[d.strftime('%Y-%m-%d') for d in self.model.entry_dates]
        ttk.Combobox(bar,textvariable=self.date,values=dates,width=12,state='readonly').pack(side='left')
        ttk.Combobox(bar,textvariable=self.strategy,values=list(STRATEGIES.values()),width=24,state='readonly').pack(side='left',padx=5)
        ttk.Combobox(bar,textvariable=self.horizon,values=['共同终点','20个交易日','60个交易日'],width=15,state='readonly').pack(side='left')
        ttk.Button(bar,text='重算',command=self.recalculate).pack(side='left',padx=5)
        ttk.Button(bar,text='导出账本',command=self.export).pack(side='left')
        ttk.Button(bar,text='决策依据',command=self.show_decisions).pack(side='left',padx=5)
        self.replay_status=self.label(page,'')
        bottom=ttk.Frame(page)
        bottom.pack(side='bottom',fill='x')
        self.replay_table=table(bottom,[('方案',230),('区间收益',110),('最大回撤',110),('平均仓位',110),('首笔成交',120)],5)
        page.bind('<Configure>',lambda event:self.replay_table.configure(height=3 if event.height<650 else 5),add='+')
        self.rolling_note=self.label(bottom,'')
        self.label(bottom,'单位模型允许碎股、无最低佣金；佣金万3、过户成本万0.1、卖出税费万5、单边滑点10bp为研究假设。分红扣留20%保守估计；期末未清仓。')
        self.replay_figure,self.replay_canvas=chart(page,220)
        # This retired view has no tab. A requested replay still runs explicitly.

    def recalculate(self):
        start=pd.Timestamp(self.date.get())
        count={'共同终点':0,'20个交易日':20,'60个交易日':60}[self.horizon.get()]
        index=self.model.dates.get_loc(start)
        if count and index+count-1>=len(self.model.dates):
            self.result=None
            self.replay_status.configure(text='此起点尚无完整持有期，不能用较短区间代替；请选择更早起点。')
            self.replay_figure.clear()
            self.replay_canvas.draw_idle()
            self.replay_table.delete(*self.replay_table.get_children())
            self.rolling_note.configure(text='')
            return
        end=self.model.dates[index+count-1] if count else self.model.dates[-1]
        selected=next(k for k,v in STRATEGIES.items() if v==self.strategy.get())
        self.replay_figure.clear()
        ax=self.replay_figure.add_subplot()
        self.replay_table.delete(*self.replay_table.get_children())
        for key,label in STRATEGIES.items():
            run=self.model.run(start,key,end=end)
            summary=run['summary']
            frame=pd.DataFrame(run['nav'])
            x=[start.to_pydatetime()-timedelta(hours=1)]+[pd.Timestamp(v).to_pydatetime() for v in frame.date]
            ax.plot(x,[1]+list(frame.nav),label=label,linewidth=2.2 if key==selected else 1,alpha=1 if key==selected else .6)
            self.replay_table.insert('','end',values=(label,percent(summary['return']),percent(summary['max_drawdown']),percent(summary['mean_exposure']),summary['first_fill'] or '未成交'))
            if key==selected:
                self.result=run
        ax.set_ylabel('净值')
        ax.grid(alpha=.2)
        ax.legend(fontsize=8,ncol=2)
        self.replay_figure.tight_layout()
        self.replay_canvas.draw_idle()
        self.replay_status.configure(text=f"{start.date()} → {end.date()} · {self.result['summary']['sessions']}个交易日 · 各方案从全现金独立起算")
        summary=next(r for r in read(ROOT/'results/rolling_summary.json') if r['strategy']==selected and r['horizon']==count)
        self.rolling_note.configure(text=f"全部{summary['count']}个起点：正收益占比{summary['positive_share']:.1%}，收益中位数{summary['median_return']:.1%}，最差{summary['worst_return']:.1%}，最深回撤{summary['worst_drawdown']:.1%}。起点高度重叠，不是独立胜率样本。")
        folder=RUNTIME/'explorations/swine'
        folder.mkdir(parents=True,exist_ok=True)
        with (folder/'requests.jsonl').open('a',encoding='utf-8') as file:
            import json
            file.write(json.dumps({'at':datetime.now().isoformat(),'start':str(start.date()),'end':str(end.date()),'strategy':selected},ensure_ascii=False)+'\n')

    def export(self):
        if self.result is None:
            self.replay_status.configure(text='没有完整有效的回放结果可以导出。')
            return
        destination=RUNTIME/'exports/swine'/datetime.now().strftime('%Y%m%d_%H%M%S_%f')
        try:
            export_run(self.result,destination)
            self.replay_figure.savefig(destination/'comparison.png',dpi=150)
            dump(destination/'plot_scope.json',{'plot':'五方案同起点比较','ledger':self.result['summary']['strategy']})
            self.replay_status.configure(text=f'所选方案账本、决策依据与五方案图已导出：{destination}')
        except (OSError,ValueError) as exc:
            self.replay_status.configure(text=f'导出失败：{exc}')

    def build_capital(self):
        page=self.frames['capital']
        self.label(page,'按本金计算整数股数与剩余现金',True)
        self.label(page,'默认沿用公司经营页的当前分档条件草案；历史规则目标和等权保留作对照。各口径独立，目标不随本金变化，未释放或买不起的额度保留现金。')
        bar=ttk.Frame(page)
        bar.pack(fill='x')
        self.capital=tk.StringVar(value='100000')
        self.capital_basis=tk.StringVar(value='当前分档条件草案')
        choice=ttk.Combobox(bar,textvariable=self.capital_basis,values=['当前分档条件草案','跨周期规则最新目标','80%等权研究对照'],state='readonly',width=22)
        choice.pack(side='left',padx=4);choice.bind('<<ComboboxSelected>>',lambda _:self.calculate_capital())
        ttk.Label(bar,text='资金 / 元').pack(side='left')
        ttk.Entry(bar,textvariable=self.capital,width=15).pack(side='left',padx=8)
        ttk.Button(bar,text='试算',command=self.calculate_capital).pack(side='left')
        ttk.Button(bar,text='导出资金计划',command=self.export_capital).pack(side='left',padx=8)
        self.capital_table=table(page,[('公司',130),('参考价格',100),('目标权重',100),('股数',100),('实际权重',110),('偏差',100),('费用',100)],5)
        self.capital_status=self.label(page,'')
        self.scale_table=table(page,[('资金/元',130),('实际现金占比',130),('最大权重偏差',135),('未买入公司数',135),('容量天数代理',125),('费用/元',100)],5)
        self.scale_table.configure(height=3)
        self.capital_notes=text_panel(page,'')
        self.capital_notes.configure(height=3,pady=5,padx=5)
        self.capital_result = None

    def calculate_capital(self):
        try:
            amount=float(self.capital.get())
            prices={c:self.by_code[c]['close'] for c in self.model.codes}
            weights={c:.8/len(prices) for c in prices}
            basis_date='80%等权对照'
            allocation=None
            if self.capital_basis.get()=='当前分档条件草案':
                if hasattr(self,'allocation_budget'):self.calculate_allocation(refresh_capital=False)
                allocation=self.allocation_result
                if allocation is None:
                    self.clear_capital('分档参数无效，请先修正公司经营页参数。');return
                prices={r['code']:self.by_code[r['code']]['close'] for r in allocation['rows']}
                weights={r['code']:r['target_weight'] for r in allocation['rows']}
                basis_date=allocation['as_of']+'当前研究条件'
            if self.capital_basis.get()=='跨周期规则最新目标':
                if not hasattr(self,'capital_policy_run'):
                    self.capital_policy_run=self.model.run('2026-06-01','cycle_hold')
                weights={r['code']:r['target'] for r in self.capital_policy_run['decisions']}
                basis_date=self.capital_policy_run['decisions'][-1]['decision_date']+'计划'
            volumes={c:float(self.model.adv[-1,j]) for j,c in enumerate(self.model.codes)}
            for code in prices.keys()-volumes.keys():
                daily=sorted(read(ROOT/'data'/f'{code}.json')['daily'],key=lambda r:r['trade_date'])
                volumes[code]=sum(float(r['vol'])*100 for r in daily[-21:-1])/20
            plan=capital_plan(amount,prices,weights,volumes=volumes)
            plan.update(target_basis=self.capital_basis.get(),target_date=basis_date,quote_date='2026-10-23')
            if allocation is not None:plan['allocation_evidence']=allocation
        except (ValueError,OverflowError):
            self.clear_capital('请输入有效正数资金；不能输入空值、负数或无穷大。')
            return
        self.capital_result=plan
        self.capital_table.delete(*self.capital_table.get_children())
        for r in plan['rows']:
            self.capital_table.insert('','end',values=(self.by_code[r['code']]['name'],number(r['reference_price']),percent(r['target_weight']),r['shares'],percent(r['actual_weight']),percent(r['weight_gap']),number(r['fees'])))
        self.capital_status.configure(text=f"{basis_date} · 目标总仓位{sum(weights.values()):.1%} · 10月23日价格参考 · 余现金{plan['cash']:,.2f}元（{plan['cash_weight']:.2%}） · 未能买入{len(plan['omitted_names'])}家公司。{plan['warning']}")
        set_text(self.capital_notes,f"非零目标各至少1手的理论本金下限约{plan['minimum_capital_for_one_lot_each']:,.0f}元；不是建议本金。目标现金{plan['target_cash_weight']:.1%}，整手/容量及费用使额外现金余量{plan['implementation_cash_gap']:.1%}。\n100股单位、最低佣金5元、单只前20日均量1%。小资金可合并分批、减少频率、接受余量；大资金按容量分日，不自动增加目标仓位。历史保留权重不是新开账户的当前买入信号。")
        self.scale_table.delete(*self.scale_table.get_children())
        for amount in (10000,50000,100000,1000000,10000000):
            p=capital_plan(amount,prices,weights,volumes=volumes)
            self.scale_table.insert('','end',values=(f'{amount:,}',percent(p['cash_weight']),percent(p['max_weight_gap']),len(p['omitted_names']),p['capacity_days_proxy'],number(p['fees'])))

    def export_capital(self):
        self.calculate_capital()
        if not self.capital_result:
            return
        folder=RUNTIME/'exports/swine_capital'/datetime.now().strftime('%Y%m%d_%H%M%S_%f')
        dump(folder/'plan.json',self.capital_result)
        pd.DataFrame(self.capital_result['rows']).to_csv(folder/'orders_reference.csv',index=False,encoding='utf-8-sig')
        self.capital_status.configure(text=f'参考计划已导出：{folder}')

    def clear_capital(self,message):
        self.capital_result=None;self.capital_status.configure(text=message)
        self.capital_table.delete(*self.capital_table.get_children())
        self.scale_table.delete(*self.scale_table.get_children());set_text(self.capital_notes,'')

    def build_evidence(self):
        page=self.frames['evidence']
        self.label(page,'研究来源与讨论记录',True)
        bar=ttk.Frame(page)
        bar.pack(fill='x')
        ttk.Button(bar,text='打开研究资料',command=lambda:os.startfile(ROOT)).pack(side='left')
        ttk.Button(bar,text='完整研究说明',command=self.open_research_note).pack(side='left',padx=5)
        ttk.Button(bar,text='来源与原文目录',command=self.open_source_catalog).pack(side='left',padx=5)
        ttk.Button(bar,text='保存讨论记录',command=self.save_notes).pack(side='left',padx=10)
        self.notes_status=ttk.Label(bar,style='Sub.TLabel')
        self.notes_status.pack(side='left')
        bottom=ttk.Frame(page)
        bottom.pack(side='bottom',fill='x')
        self.label(bottom,'讨论笔记（仅保存本地，不会改变策略参数）')
        self.notes=tk.Text(bottom,height=4,wrap='word',font=(FONT,10))
        self.notes.pack(fill='x')
        path=RUNTIME/'research/swine_discussion.txt'
        if path.exists():
            self.notes.insert('1.0',path.read_text(encoding='utf-8'))
        evidence=read(ROOT/'results/cycle.json')
        lines=['公司池：'+UNIVERSE['rule'],UNIVERSE['basket_note'],'研究协议与规则在config，数据与原始公告在runtime/research/swine_v1_20261025。',
               '全部建仓日起点、20/60日比较与账本可复算。没有前向绩效，不把重叠起点当独立统计样本。',
               '三批：第1/11/21个交易日目标40%/60%/80%；风险方案每20个交易日检查前期60日均线及波动。',
               '行业来源：']
        lines += [s['title']+'  '+s['date']+'\n'+s['url'] for s in evidence['sources']]
        lines += ['跨周期持有条件：同口径成本下降、产能去化逐步传导、经营现金流与净资产改善，且正常化盈利足以支持估值。',
                  '重新评估条件：成本竞争力持续恶化、流动性或稀释风险上升、经营恢复假设被后续报告证伪，或价格已提前兑现乐观情景。短期跌价本身不是自动退出条件。',
                  '跨周期草案每20交易日按此前公告的产能、财报、PB分位重评，决定冻结新增、分批兑现或资金恶化退出。阈值预先设定，尚缺前向业绩验证。']
        text_panel(page,'\n\n'.join(lines))

    def save_notes(self):
        path=RUNTIME/'research/swine_discussion.txt'
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(self.notes.get('1.0','end-1c'),encoding='utf-8')
        self.notes_status.configure(text='讨论记录已保存')

    def open_research_note(self):
        from .reading import read_report
        path=DEEP/'report/research.md'
        self.winfo_toplevel().document('生猪养殖：跨周期研究说明',read_report(path),source=path)

    def state(self):
        return {'version':'swine_v3','tab':self.pages.index(self.pages.select()),'date':self.date.get(),
                'strategy':self.strategy.get(),'horizon':self.horizon.get(),'capital':self.capital.get(),
                'operations': self.company_state(), 'cycle': self.cycle_state(), 'market': self.market_board.state(),
                'company':self.valuation_company.get(),'scenario_pb':self.scenario_pb.get(),'haircut':self.haircut.get(),
                'deep':{key:getattr(self,key).get() for key in self.deep_state_fields},
                'research_tabs':{key:book.index(book.select()) for key,book in self.research_books.items()},
                'capital_basis':self.capital_basis.get()}

    def restore(self,state):
        if state.get('version') not in ('swine_v2','swine_v3'):
            return
        self.restore_company(state.get('operations'))
        self.restore_cycle(state.get('cycle', {}))
        self.market_board.restore(state.get('market', {}))
        if state.get('date') in [d.strftime('%Y-%m-%d') for d in self.model.entry_dates]:
            self.date.set(state['date'])
        if state.get('strategy') in STRATEGIES.values():
            self.strategy.set(state['strategy'])
        if state.get('horizon') in ('共同终点','20个交易日','60个交易日'):
            self.horizon.set(state['horizon'])
        for key in ('capital','scenario_pb','haircut'):
            if key in state:
                getattr(self,key).set(state[key])
        if state.get('company') in self.valuation_names:
            self.valuation_company.set(state['company'])
        elif state.get('company') in UNIVERSE['core']:
            self.valuation_company.set(next(k for k,v in self.valuation_names.items() if v==state['company']))
        self.draw_valuation()
        if state.get('version')=='swine_v3' and state.get('capital_basis') in ('当前分档条件草案','跨周期规则最新目标','80%等权研究对照'):self.capital_basis.set(state['capital_basis'])
        for key,value in state.get('deep',{}).items():
            if key in self.deep_state_fields:
                if key in ('funding_company','recovery_company') and value not in self.deep_names:continue
                if key=='bridge_company' and value not in self.bridge_names:continue
                getattr(self,key).set(value)
        for key,index in state.get('research_tabs',{}).items():
            if key in self.research_books and isinstance(index,int) and 0<=index<len(self.research_books[key].tabs()):self.research_books[key].select(index)
        self.calculate_supply()
        self.calculate_funding()
        self.calculate_recovery()
        self.calculate_profit_bridge()
        self.calculate_allocation(refresh_capital=False)
