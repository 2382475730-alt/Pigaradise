# 猪逻辑公园

原生 Tk 生猪养殖研究工作台，双击 `LaunchWorkbench.bat` 启动。包含研究总览、行业周期、公司经营和估值观察。

总览并排展示四类分省行情与六家核心猪企各自最新的月报销售均价、完全成本和价差。行业周期跟踪猪料比、猪粮比和月度经营数据，公司经营展示现金、负债和销售，估值观察提供历史 PB 和盈利反推。单股研究、指数增强和小资金配置的历史资料保存在研究基线中。

启动时先显示小猪动画并加载本地资料，主窗口就绪后后台核对行情、周报、销售简报、公告和估值。各页面列明数据日期和报告期。右上角「资料与工具」可开启「减少动态效果」。生猪基础研究和深入研究各提供一份文字修订版，数字、表格、代码与来源沿用原报告。

## 项目结构

| 路径 | 用途 |
|---|---|
| `LaunchWorkbench.bat` | Windows 桌面入口 |
| `quant_workbench/src/quant_workbench_app/` | 生猪桌面应用和研究模型 |
| `quant_workbench/config/`、`scripts/`、`tests/` | 研究配置、采集复算和验证 |
| `quant_workbench/docs/` | 快照恢复及历史迁移文档 |
| `quant_workbench/runtime/` | 本地生猪研究快照、阅读版、导出和核验记录 |
| `research_library/baseline_20261024/` | 冻结历史研究及共享依赖，沿用原路径 |

新增目录用小写英文和下划线。生猪专题用 `swine_<topic>`，日期版本加 `_YYYYMMDD`，例如 `swine_provincial_quotes_20261125`。已有恢复包、冻结资料及启动入口沿用原路径。

## GitHub中的内容

- 当前源码、配置、脚本、测试、依赖锁文件和说明。
- 研究基线源码保留原相对路径。原始数据与资料通过 GitHub Release 附件恢复。
- 基础数据：[snapshot-20261025](https://github.com/2382475730-alt/quant-workbench/releases/tag/snapshot-20261025)。
- 已发布增量：[update-20261101](https://github.com/2382475730-alt/quant-workbench/releases/tag/update-20261101)，包含总览官方资料、报告阅读版及后台界面核验记录。

凭据、`.env`、虚拟环境、个人界面状态、讨论笔记和浏览器缓存不上传。数据包恢复前核对SHA256，已有文件不同则停止，保留本地修改。

## 新电脑恢复与运行

需要 Windows、带 Tk 的 Python 3.11 及以上版本、Git 与 GitHub CLI。以下命令以 Python 3.11 为例，可将版本号换成本机已安装的版本。

```powershell
gh auth login
gh repo clone 2382475730-alt/quant-workbench
cd quant-workbench
gh release download snapshot-20261025 --repo 2382475730-alt/quant-workbench --dir .snapshot/base
py -3.11 quant_workbench/scripts/restore_github_snapshot.py .snapshot/base
gh release download update-20261101 --repo 2382475730-alt/quant-workbench --dir .snapshot/update-20261101
py -3.11 quant_workbench/scripts/restore_github_snapshot.py .snapshot/update-20261101 --manifest quant_workbench/docs/github/update-20261101-manifest.json
py -3.11 -m venv quant_workbench/.venv
quant_workbench/.venv/Scripts/python.exe -m pip install -e "./quant_workbench[dev,reports]"
.\LaunchWorkbench.bat
```

使用uv时，可用 `uv sync --project quant_workbench --python 3.11 --extra dev --extra reports --locked` 代替创建环境和安装依赖。既有工作区沿用原环境；已恢复基础数据时，只需下载并恢复增量包。

两份发布包恢复后即可启动。工作台优先读取本机 11 月 5 日总览，缺少该版本时使用增量包中的 10 月 29 日总览，观察日期按原文显示。新安装首次获取四项分省行情和地图需要联网，之后可离线读取已核对的快照。行情缓存、个人设置和导出保留在本机。

需要复现 11 月 5 日行业数据时，可在安装依赖后运行 `quant_workbench/.venv/Scripts/python.exe quant_workbench/scripts/update_swine_industry.py`，联网采集后重启。已有该版本时无需重建。完整研究数据和测试所需的其他本地快照见[项目说明](quant_workbench/README.md)。

## 检查与复现

进入 `quant_workbench` 后执行：

```powershell
.\.venv\Scripts\python.exe scripts\test_background.py
.\.venv\Scripts\python.exe scripts\capture_background.py
.\.venv\Scripts\python.exe scripts\verify.py
```

界面检查在独立 Windows 后台桌面运行，覆盖四个生猪研究页面、六家核心公司及标准和最小窗口。文件完整性核验与策略收益检验分别记录。

运行、数据重建与研究假设见[项目说明](quant_workbench/README.md)；快照恢复见[数据说明](quant_workbench/docs/github/README.md)。
