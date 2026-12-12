# 研究资料库

`baseline_20261024/` 保存整理前工作区的完整研究材料，内部相对路径保持不变。

| 基线内路径 | 内容 |
|---|---|
| `quant_workbench/src/quant_workbench/` | 冻结计算、共享数据读取代码和历史界面 |
| `quant_workbench/data/` | 共享行情、标准化面板、原始响应和来源文档 |
| `quant_workbench/artifacts/` | 原实验、账本、冻结清单和历史检查证据 |
| `quant_workbench/reports/` | 完整研究报告、图表、可复核笔记 |
| `quant_workbench/research/` | 各研究协议、方法、边界和来源说明 |
| `quant_workbench/report_app/` | 历史网页报告工程，当前窗口不启动它 |
| `src/`、`data/`、`artifacts/` 等父层目录 | 更早的板块工作台代码与快照，保留备查 |

当前生猪工作台通过 `quant_workbench/config/workbench.json` 定位基线。历史文件中的“当前”“最新”对应各自的交付时间。工作台入口和当前数据路径见[根目录说明](../README.md)。

所有来源、失败实验和旧版本仍保留。后续如果要压缩缓存或抽取公共引擎，应单独做映射及账本一致性检查；不要直接重排冻结包内部路径。
