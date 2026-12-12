# 猪逻辑公园

双击工作区根目录的 `LaunchWorkbench.bat` 启动生猪养殖研究工作台。启动后先显示本地快照，随后独立核对行情、周报、销售简报、公告和估值。

加载时会显示原来的小猪动画。主窗口准备好后即可进入，无需等整段动画播完。切换行情品种、比较期、行业指标或公司时，数值立即更新，图表随之展开。连续点击会中断上一次过渡。

在右上角「资料与工具」勾选「减少动态效果」可以关闭过渡，启动时小猪改为静态显示。正常退出后保留设置。工作台也遵循启动时 Windows 的动画效果设置。

## 页面与报告

1. **研究总览**默认查看外三元生猪。选择品种，切换较昨日或上月对照日，观察 31 个省区市的涨跌分布。光标移到柱子上，或聚焦图表后按左右键查看当地报价。生猪报价可直接带入成本试算。完整表格在「分省明细」，全国周报、产能和公司财务在底部按需展开。
2. **行业周期**先看能繁母猪存栏、生猪出栏和猪肉产量。主图可切换猪料比、猪粮比、企业售价、销量和收入，按月份查看数值。销量和收入以 2026 年 1 月为 100。政策目标和收购价在「完整统计与来源」，观察值和历史极值在「样本与原文」。
3. **公司经营**默认比较六家公司的成本与偿债数据，再按需切到「利润与现金流」。横向比较统一使用 2026 年半年报，成本另列期间。点「明细与原文」查业务范围、月报和财报依据。
4. **估值观察**集中展示市净率、历史分位和按 15 倍市盈率反推的年归母净利。与上年实绩的差额放在试算值下方。「口径与来源」列出收盘价和财报期末，「模型与明细」可调整假设。缺失的滚动市盈率显示为「未取得」。

顶部导航支持 Ctrl+1 至 Ctrl+4。正常退出时在 `runtime/ui_state.json` 记录页面、品种、比较日期类型、试算方式、公司和周期选择。恢复时，均价和分省试算跟随当前快照，手动输入的有效售价保持不变。旧版分档与权重研究保留在研究记录中。

## 运行中的数据更新

点右上角「数据更新」可查看数据日期、最近一次成功获取时间和异常原因。按 F5 打开状态面板并立即检查全部来源，按 Esc 关闭面板。自动更新只在工作台运行时执行，程序关闭后停止。

| 数据 | 运行期间的检查频率 | 查看位置 |
| --- | --- | --- |
| [猪好多网](https://www.yangzhu360.com/)分省日报 | 每 30 分钟 | 总览、分省明细、地图和成本试算 |
| [上交所](https://www.sse.com.cn/)和[深交所](https://www.szse.cn/)公开行情 | 交易时段约每分钟，盘外优先使用缓存 | 公司名称旁、估值页和「股票报价」 |
| [巨潮资讯](https://www.cninfo.com.cn/)公告 | 每 15 分钟检查近 75 天披露 | 公司经营「最新公告」，可筛选公司并打开原文 |
| 六家企业销售简报 | 随新公告检查，按月份保存原文 | 「月度销售」、公司经营和行业周期的四家可比样本 |
| [农业农村部](https://xmsyj.moa.gov.cn/jcyj/)集贸市场周报 | 每 3 小时 | 总览「全国周报与产能」、行业周期和「行业周报」 |
| [Tushare 日终指标](https://tushare.pro/document/2?doc_id=32) | 每小时核对最近交易日 | 估值观察及净资产折损试算 |

所有时间按北京时间显示。交易所提供的快照可能延迟，显示时间为交易所发布时间。Tushare 使用本机已有配置，按六家同一交易日的收盘价、市值和市净率更新历史分位与反推利润。无配置、接口异常或校验不通过时保留上次有效数据。手动填写的售价不随行情重置。

销售简报按各公司的月表口径读取，可能包含仔猪或内部销售。缺失值以「—」显示。半年报、成本披露、季度产能、历史模型和回测沿用页面标示的资料日期。联网更新不覆盖冻结资料和旧研究。

新增缓存保存在 `runtime/research/swine_updates/` 和 `runtime/research/swine_live_equities/`。有联网数据时，导出总览同时保存 `updates.json`，包括各来源时间与状态。请在本地研究范围内使用来源数据。

## 显示

在 Windows 上，工作台按启动时的系统 DPI 绘制，使用原生字号和图表像素比。改变系统缩放后请重启工作台。中文优先匹配已安装的 SF Pro SC、PingFang SC 和 HanHei SC，再依次匹配 Noto Sans SC、Source Han Sans SC 和 Microsoft YaHei UI。大号报价数字优先使用 SF Pro Display 或 SF Pro Text，缺少时使用 Helvetica Neue 或 Segoe UI。

## 研究报告

选择「资料与工具」中的「研究报告」打开生猪研究报告。基础研究和深入研究的 Markdown 与 HTML 阅读版位于 `runtime/reports/swine_editorial_20261031/`。表格、数字、代码与来源链接沿用原件，修改记录及原文哈希见 `manifest.json`。若原报告或阅读版内容变化，界面回退到原报告。从旧发布包恢复时，界面也可读取包内已有的生猪阅读版。运行以下命令生成两份阅读版。

```powershell
.\.venv\Scripts\python.exe scripts\build_plain_reports.py
```

原始公告、研究协议、系统提示词、计算笔记与核验记录保留原文。历史报告的数据日期沿用原件；文字修订日期不代表数据已更新。报告中的旧版命令应在独立研究副本中使用。

## 生猪数据与模型

**日报**取自[猪好多网](https://www.yangzhu360.com/)。外三元生猪、白条猪肉批发价按元/公斤，玉米、豆粕按元/吨。四项分别对 31 个省区市等权平均，未按交易量加权。日涨跌和月涨跌是原表各省变动额的算术平均。月度对照取自同一张表列示的上月日期，须验证上月、地区、价格和差额，缺失时留空。地图按日涨跌着色。分省猪粮比用生猪价格除以换算为元/公斤的同省玉米价格。

**成本试算**默认取外三元等权均价，保留两位小数。也可用分省报价或手动填写假设售价。售价减去各期完全成本，严格上界“＜”对应价差下界“＞”，上界“≤”对应“≥”。成本未核实的公司不计算。跨期价差不代表公司的实际销售价、毛利或净利润。总览导出保留公司、官方资料和图表，同时输出 `cost_scenario.csv`，有报价时另附 `market_snapshot.json` 和 `provincial_quotes.csv`。

**官方周报**沿用全国集贸市场独立样本，分别显示生猪、仔猪、猪肉、玉米、豆粕和育肥猪配合饲料。走势图可切换全区间和最近 12 个月。原总览末期采样日为 2026-10-29。联网后从 2026 年 11 月起按采集月补入各月已收录的最新周，旧模型保留原有样本。分省日价、全国周价和公司月报售价不拼接。

也可以在总览点击「刷新报价」单独检查分省日报。程序按标题中的报价品种识别原表，白条猪肉采用批发均价表。四个品种须在同一天都有报价，且日期、单位和 31 个省区市的覆盖范围均通过检查。原表和哈希保存在 `runtime/research/swine_market_quotes/YYYY-MM-DD/`。

读取快照时，程序核对日期、来源链接和原表哈希，再逐条比对快照和原表中的价格及日涨跌。最新快照损坏时，地图回退到最近一组通过检查的报价，实际日期见地图上方。只有前一自然日的快照也通过检查时，程序才用两天的价格复核日涨跌，并显示超出舍入误差的省份数。没有前日快照时，地图箭头沿用原表公布的涨跌方向。

`swine_provincial_quotes_root` 指向首次运行可用的生猪和白条快照及底图。以下命令用于恢复指定日期的这类快照。

```powershell
.\.venv\Scripts\python.exe scripts\collect_swine_provincial_quotes.py 2026-11-25 --pork https://www.yangzhu360.com/zhuru/20261125/909077.html --hog https://www.yangzhu360.com/shengzhu/20261125/909071.html
```

原总览快照核查日为2026-11-05；全国生猪价格更新至10月29日采集、11月4日发布的官方周报，较前周变化使用原文公布值。产能仍为9月、产量为前三季度；未取得10月官方产能数据。能繁母猪主图按方案公开日期切换调控区间，状态由公开规则计算；全国生猪存栏是期末数，出栏和猪肉产量是累计数。价格图采用集贸市场固定周样本。PSY来自正式年报引述的行业样本，全国官方均值尚缺。

总览的财务对比表保留成本的“≤”“＜”及未核实状态，列示可动用现金、资产负债率和PB。可动用现金按合并货币资金扣除已披露受限资金及不重叠的专用资金计算，统一核实至2026-06-30；负债率使用各公司最近已披露报告，PB沿用10月23日快照。每项注明期间与原件。总览资料在 `runtime/research/swine_overview_20261105/`（旧版本保留），导出在 `runtime/exports/swine_overview/`。

行业与策略研究观察日为2026-10-25，行情截至2026-10-23。该版本的现金压力模型保留原输入；天邦专用偿债资金在后续总览中另作扣减，两版现金口径应按明细区分。

公司池按核心业务判断，包含6家核心公司、3家观察公司，其余候选列明排除原因。5家公司等权篮子用于对照，当前公司池的历史回放存在选股回看偏差。

- 行业周期：展示官方产能、出栏和价格资料。2022年1月至2026年10月共58个月固定周样本，与公司月报售价分开。
- 公司经营：核对成本、利润、减值与资金压力；6家公司92项金额已定位原文。成本期间及财报期间分别列示。
- 估值：提供PB历史、净资产折损、盈利恢复与经营反推情景。倍数和盈利路径是研究输入，条件价值随输入变化。
- 历史建仓实验（UI入口已移除，保留研究文件）：从2026-06-01逐交易日起算，比较共同终点及20/60交易日，共1,080个情景。起点高度重叠，不能作为独立胜率样本。
- 历史资金适配（UI入口已移除，保留研究文件）：按成本、现金和估值条件释放候选额度，再根据本金、100股单位、费用、滑点与容量计算股数。未释放或买不起的部分保留现金。

分档规则在 `config/swine_allocation.json`，保留12组估值敏感性。跨周期规则在 `config/swine_cycle_policy.json`：每20个交易日重评产能、财报和PB条件，决定新增、冻结、兑现或退出。冻结新增时保留原股数；历史财报货币资金采用未扣受限的上界代理。当前分档不回填历史信号。

费用和分红扣留为研究假设。生猪回放分红按20%保守扣留，期末持仓按收盘价估值，结果未扣期末清仓费用。策略采用仍需前向执行及收益证据。

## 文件位置

当前源码在 `src/quant_workbench_app/`，工作台配置在 `config/workbench.json`。本地研究快照放在 `runtime/research/`，阅读版和报告视图放在 `runtime/reports/`，导出放在 `runtime/exports/`，核验结果放在 `runtime/verification_artifacts/`。

生猪基础研究在 `runtime/research/swine_v1_20261025/`，深入研究在 `runtime/research/swine_deep_20261025/`。报告分别为 `results/research_report.md` 与 `report/research.md`。账本和资金计划导出到 `runtime/exports/swine/`、`runtime/exports/swine_capital/`。

单股研究、指数增强和小资金配置的历史资料归档于 `../research_library/baseline_20261024/quant_workbench/`。新研究应建立独立版本，保留原计算、输入和结果。环境与凭据沿用原位置。

旧生猪研究的授权删除记录在 `runtime/cleanup/deletion_manifest.json`；暂留缓存记录在 `runtime/cleanup/blocked_cache_cleanup.json`。具体维护规则见本目录 `AGENTS.md`。

## 运行与检查

两份 GitHub 数据包已包含启动所需的 10 月 29 日总览。工作台优先使用本地的 11 月 5 日总览，缺失时沿用旧版总览及对应原件。首次运行时如果尚未缓存分省报价，联网核对后才会显示相关数字。

完整回归测试还使用 11 月 5 日总览、11 月 25 日分省原文、新版阅读报告和四项行情。新环境恢复旧包后，可在本目录运行 `.\.venv\Scripts\python.exe scripts\update_swine_industry.py`，按上文命令补采 11 月 25 日分省原文，再执行 `.\.venv\Scripts\python.exe scripts\build_plain_reports.py` 并打开工作台获取四项行情。已有对应数据时无需重复采集。

在本目录 PowerShell 执行以下检查。

```powershell
.\.venv\Scripts\python.exe launch.pyw
.\.venv\Scripts\python.exe scripts\test_background.py
.\.venv\Scripts\python.exe scripts\verify.py
.\.venv\Scripts\python.exe scripts\reconcile_swine.py
.\.venv\Scripts\python.exe scripts\audit_swine.py
.\.venv\Scripts\python.exe scripts\audit_swine_deep.py
.\.venv\Scripts\python.exe scripts\capture_background.py
```

界面检查在独立Windows后台桌面的子进程中执行，通过PrintWindow捕获该进程窗口。截图保存在 `runtime/verification_artifacts/background/`，需检查实际显示并修复后复验。核验结果说明文件与程序状态；数据口径和研究局限见各报告。

## 研究复现

总览原文采集与复算：`scripts/collect_overview_official.py` → `scripts/build_overview_official.py`。原流程截止日固定为10月29日。11月5日行业增量使用 `scripts/update_swine_industry.py`，建立独立版本，保留原研究与公司数据；入口见“行业周期 → 行业更新记录”。

基础研究：`collect_swine.py` → `collect_swine_documents.py` → `collect_swine_history.py` → `build_swine_research.py` → `reconcile_swine.py` → `run_swine_research.py` → `audit_swine.py`。采集器复用该版本缓存；完成深入研究打包后，运行 `write_swine_report.py` 同步原报告入口，再生成文字阅读版。

深入研究：运行 `scripts/collect_swine_deep.py`、`scripts/collect_swine_financial_originals.py`、`scripts/collect_swine_answers.py`、`scripts/collect_swine_price_history.py` 后，以 `scripts/build_swine_deep.py` 建模，`scripts/stress_swine_policy.py` 计算敏感性，`scripts/package_swine_deep.py` 打包。研究目录中的 `python model/run.py` 复算资金、供给、恢复、经营反推和分档模型；`python model/run_policy.py` 复算1,080个情景及686个门槛敏感性情景。
