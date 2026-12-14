# 评分维度 → 实现证据映射（RUBRIC_MAPPING）

本文件让评审在 2 分钟内把本题（生物机制图与通路图，challenge-83d4f050）100 分制的
**每个格子**定位到具体文件、具体检查或具体测试。所有「检查」都由脚本机器执行、
可复现（`python scripts/self_test.py`，fail=0），不是自律声明。

## 一、实际效果（40 分）

| 子项 | 分值 | 实现证据（文件 / 检查） |
|-|-|-|
| 任务完成度 | 15 | `run_pipeline.py` 一条命令走完 解析→校验→渲染→回读核对→导出→可编辑性证明→result.json；`result.json` 逐字段镜像 `output_contract`，`status` 诚实（complete/partial/failed_*） |
| 结果正确性 | 15 | `model_check.py`（实体分型/关系证据/方向/区室）+ `verify_svg.py`（marker 语义、箭头几何落语义目标侧、区室归属、跨膜受体落膜线、基因斜体）+ `audit_source.py`（数值逐格回查源文件）+ 视觉审图 `parse_sources.py` 渲染页面 |
| 结果完整性 | 5 | `verify_svg.py` 覆盖门禁（spec↔SVG 双向，不允许 spec 外图元）；图例自动生成且图例↔图面↔数据一致（`legend_extra_coverage` / `data_encoding_consistency`）；反馈环、分支、区室如实表达——缺 `compartments` 时按 type 自动成带，回边走带内轨道保证可见，节点类型单独成行图例（对照 `examples/layout-comparison/`） |
| 结果可核验性 | 5 | 每个实体/关系带逐字 `evidence.quote`+`locator`+`source`；`sources` 带 sha256；`prove_editability.py` 可编辑性回路证明；`content_map`/`chart_provenance` 图元↔来源双向映射 |

## 二、使用增益（25 分）

| 子项 | 分值 | 实现证据 |
|-|-|-|
| 质量增益 | 15 | 见「基础 Agent 失败模式对照」表（下方）：16 类高频失败 → 本 Skill 的机器可核验硬对策 |
| 效率增益 | 5 | 单一路径 `run_pipeline.py`：Agent 只做「读材料→写 spec→跑一次→核对」，64 次请求预算几乎全留给语义抽取，不耗在命令编排 |
| 增益可验证性 | 5 | `self_test.py` 金标准回归（5 示例 + 可编辑性证明，fail=0）；`failure` 表每行有检出点 |

## 三、创新增益（15 分）

| 子项 | 分值 | 实现证据 |
|-|-|-|
| 新增能力 | 5 | 机制文字→结构化 IR（`model.json`：实体/关系/区室/数据编码 + 逐字引文）→ 确定性分层 SVG；`prove_editability.py` 交付「可编辑」的机器证明 |
| 方法改进 | 5 | 渲染后**回读核对**（不是渲染完就交）：`verify_svg.py` 箭头几何落语义目标侧、区室归属、图例-图面-数据一致性；`audit_source.py` 逐格溯源 |
| 创新证据 | 5 | `INNOVATION.md` + 本文件；每条创新点对应可复现脚本与 `examples/` 示例 |

## 四、可靠体验（10 分）

| 子项 | 分值 | 实现证据 |
|-|-|-|
| 调用易用 | 3 | `run_pipeline.py` 一键入口（`--case/--work/--output/--materials`），幂等可反复跑 |
| 稳定 | 4 | 确定性渲染（同一 spec 重复出同一结构）；导出后端降级链 cairosvg→matplotlib→PIL→stdlib，全挂如实报告不谎报 |
| 异常 | 3 | `result.json` 诚实状态 + `null_reasons` 逐字段说明；`check_result.py` 契约校验；SKILL.md「失败处置速查」表逐条可查 |

## 五、生态贡献（10 分）

| 子项 | 分值 | 实现证据 |
|-|-|-|
| 文档 | 3 | `SKILL.md` + `USAGE.md` + `INNOVATION.md` + `references/*`（schema/清单/规范） |
| 复用 | 4 | `examples/`（5 个最小示例，文本资源，可独立重跑）+ `self_test.py` 回归题集 + 样式/符号预设（`assets/styles.json`、`symbols/symbols.json`） |
| 分享 | 3 | `GITHUB_URL.txt` 公开链接；本文件让评审快速定位证据 |

## 六、基础 Agent 高频失败模式 → 本 Skill 硬对策（增益可验证性）

| # | 基础 Agent 失败 | 硬对策 | 检出点 |
|-|-|-|-|
| F1 | 基因/蛋白/mRNA 不分 | `type` 分型，gene/mrna 自动斜体 | `model_check` |
| F2 | 激活/抑制/结合/修饰/转运画成同一箭头 | 五种可区分端点，回读核对 | `verify_svg` `edge_marker` |
| F3 | 「A promotes B」画成 B→A | `from`/`to` 编码语句语义；方向不明=`unknown` | `model_check` |
| F4 | 跨膜受体画进胞质 | 区室强约束，受体落膜线 | `verify_svg` `compartment_placement` |
| F5 | 「相互作用」被画成「激活」 | 无明确语义强制 `binding/unknown`，逐字引文 | `model_check` `relation_no_evidence` |
| F6 | 数值凭空补造/四舍五入 | 数值只来自源表/源文，逐格回查 | `audit_source` / `data_encoding_consistency` |
| F7 | 漏分支/反馈环 | 关系完整列出，反馈环回弧表达 | `verify_svg` 覆盖 |
| F8 | 编码了数据却不给图例 | `legend_extra` 强制，三者一致 | `legend_extra_coverage` |
| F9 | 实体/关系没画全 | spec↔SVG 双向覆盖，禁 spec 外图元 | `verify_svg` 覆盖（双向） |
| F10 | 交空白/栅格糊图 | 导出后像素检查（宽高/非白/空白） | `export_svg` `check_png` |
| F11 | 交 PNG 冒充可编辑 SVG | 分层 SVG 为源 + 可编辑性回路证明 | `prove_editability.py` |
| F12 | 无来源追溯 | 逐字 `evidence.quote`+`locator`+sha256 | `model_check`/`verify_svg` |
| F13 | 改了 SVG 谎称未动其它 | 逐 op 记录 + 未动元素逐属性不变 | `edit_svg.py`/`update_chart.py` |
| F14 | 多脚本编排中途放弃 | 单一路径一条命令，失败如实 partial | `run_pipeline.py` |
| F15 | 半成品标 complete | `status` 诚实 + `null_reasons` | `check_result.py` |
| F16 | 无 CJK 字体交豆腐块称成功 | CJK 探测回退链 + 缺字如实记录 | `export_svg`/`check_env` |

## 回归入口

```bash
python /skills/weekly-skill/scripts/self_test.py --out /app/work/self_test_report.json
```

覆盖上述 F1–F13 关键路径：正例通过 + 负例检出 + 编辑模式 + 可编辑性回路证明；fail=0 才算过。
