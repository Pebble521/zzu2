---
name: scientific-figure
description: Generate or edit publication-ready scientific figures — experimental apparatus diagrams, process flowcharts, technical route maps, biological mechanism/pathway schematics, and data charts — as source-traceable, layered editable SVG plus 300-dpi PNG and vector PDF with embedded fonts. Every entity, connection, arrow direction, step number, value and unit traces to the input material via evidence quotes and locators; a read-back audit verifies the rendered geometry and legend against the model. Also supports source-preserving edits of existing SVG/draw.io. Use when the task is to draw or edit a figure from a paper, methods section, parts list, assembly note, source table, or existing vector file, and scientific correctness of component names, interfaces, flow direction, step order, data mapping and editability matters. Do NOT use for statistical method selection or significance computation itself, poster/cover layout, or artistic illustration.
---

# 科研图稿生成与编辑：装置图 / 流程图 / 技术路线图 / 机制图 + 数据图表

目标：交付一张**科学正确性可被复核**的图。每个实体、连接、箭头方向、步骤号、数值、单位都能
回溯到输入材料的逐字引文与定位；同时交付**可编辑 SVG 主源 + 300dpi PNG + 矢量 PDF（嵌入字体）**。
判断（实体识别、关系类型、方向、数据列映射、误差语义）由 **Agent 亲自做**；脚本只做解析、校验、
渲染、回读、导出。全程在 `/app/work` 工作，最终产物进 `/app/output`。
先读 `/input/case.json` 与 `task.md`，**以真实文件为准，不按记忆或标签假设内容**。

## 预算纪律（重要）

约 **64 次模型请求 / 900 秒**，3 个案例都要交付。按优先级走：**保底 result.json → 成图 → 补全 → 校验**。
到 **48 次调用或 700 秒**即停止润色，落 honest 的 `result.json`（`complete` 只在全部检查通过时，
否则 `partial` + 残留项）。任何一步失败都不清空已落盘产物，绝不空手。

## Step 0 — 分链

- **A 链（示意图）**：实验装置结构 / 步骤流程 / 技术路线 / 机制通路 / 物料·能量·信息流向 → 下方 A 链。
- **B 链（数据图表）**：柱状/折线/散点/箱线/热图/多面板，数值来自真实源数据表 → 下方 B 链。
- **编辑场景**：案例给已有 SVG/drawio + 修改要求 → 「编辑」小节；数据图表改图 = 改 chart_spec.json 重渲染。

## 红线（脚本强制，非自律）

1. 实体/关系/数值/步骤只能来自输入材料，**不代画源里没有的东西**。
2. 关系**无逐字引文时照画，但降级为 uncertain**（淡灰虚线 + `?`），记入 uncertainty——绝不悄悄当已证实，
   也不整体拒图；`from`/`to` 编码语句语义而非布局，方向未明 = `unknown`（虚线 + `?`）。
3. 包含 = 嵌套组框；时序 = `precedes` 带步骤号；装置接口必须落到部件侧面（`side`+`offset`），
   废料/回流用显式 `waste`/`recycle`。
4. 图上不得出现 model.json 之外的实体/数值；回读核对逐项覆盖。
5. 数据图表数值只来自源表，不补造、不四舍五入、不自行换算单位；`error_kind`（sd/sem/ci/range/iqr/none）
   与 `significance` 只标真实比较过的组对。
6. SVG 文字保持 `<text>` 可编辑；PDF 嵌入字体；`verify_*.py` fail=0 才算通过。

## A 链 — 示意图（装置 / 流程 / 路线 / 机制）

1. 读 `/input/case.json` 与 `task.md`；有 `environment/resources.yaml` 先读它。然后：
   ```bash
   python3 /skills/weekly-skill/run.py prepare --input /input --case /input/case.json --work /app/work --out /app/output
   ```
   （解析材料到 `materials_index.json` + 立刻写全 null 保底 `result.json`，含 case_id 与契约字段。）
2. **Agent 亲自写** `/app/work/model.json`（schema 见 `references/model-schema.md`），按图型选 `figure_type`：
   - **apparatus（装置结构）**：部件 `kind` ∈ {source,pump,meter,valve,reactor,heater,cooler,sensor,analyzer,controller,junction,outlet}，`qty`（相同件计数）、`sub`（只写原文给出的规格/单位）、`side`+`offset` 标接口；边用 `flow` ∈ {material,energy,information,recycle,waste,feedback,mechanical}。
   - **process（步骤流程）**：步骤号保真（`step`: 1,2,2a…，按源顺序）；`kind:decision` 只在源给出明确判定条件时用，分支边带条件标签；回流/循环 = `flow:loop`。
   - **route（技术路线）**：`groups`（`stage`/`lane`）+ `kind:io`/`method`/`milestone` + `flow:sequence`/`dependency`/`loop`，阶段目标、输入输出、里程碑依赖写清。
   - **mechanism/pathway（机制通路）**：受体/配体/转录因子按区室定位（`compartments`），基因斜体/蛋白正体，`recruits`/`modifies`(P/Ub)/`transports` 等见 `references/bio-naming.md`。
   > 渲染器统一按「实体+关系+groups+compartments+precedes」出图；apparatus/process/route 的 `kind`/`side`/`offset`/`flow`/`step` 只作溯源记录、**不改变绘制样式**（未实现专属图元），详见 `references/model-schema.md`。
   每条实体/关系带 `evidence:{quote,locator,source}`（quote 逐字复制，只修 PDF 换行）。
3. 一条命令渲染+校验+导出：
   ```bash
   python3 /skills/weekly-skill/run.py build --model /app/work/model.json --case /input/case.json --work /app/work --out /app/output
   ```
   （`model_check → make_schematic → verify_svg → export_svg → check_result`；缺引文的关系自动画成淡灰虚线+`?`。）
4. 读 `verify.json`、`layout.json`、`export_report.json` 并**亲自看渲染出的 PNG**：箭头方向、标签遮挡、中文方框、组件连接。有问题改 `model.json` 重跑，**不手改 SVG 坐标骗过检查**。
5. 补全 `/app/output/result.json`（契约字段 + `editable_source` + `entity_relation_table` + `verification_report` + `sources` + `uncertainty` + `change_records`）。

## B 链 — 数据图表（source_value_chart）

1. 读输入 + `run.py prepare`（同上）。
2. 写 `/app/work/chart_spec.json`（schema 见 `references/chart-schema.md`）：`chart_type` + `data.columns` 显式映射（x/series/y/err/n 或 err_lower/err_upper）+ `axes`（标签/单位/量级）+ `error_kind` + `significance` + `show_sample_size`。
   数据在 PDF/文本表格里 → `parse_tables.py` 提取；标 `UNCERTAIN` 的 CSV 逐格对照原表。
3. 一条命令渲染+校验+导出：
   ```bash
   python3 /skills/weekly-skill/run.py build --chart /app/work/chart_spec.json --case /input/case.json --work /app/work --out /app/output
   ```
   （`chart_check → make_chart → verify_chart → check_result`；产出 `figure.svg`+`figure_300dpi.png`+`figure.pdf`+`chart_provenance.json`。）
4. 补 `result.json`（额外加 `data_mapping`、`chart_spec`、`sources` 的 sha256）。

## 编辑已有 SVG / draw.io（source-preserving）

- **结构改动**（加删实体/关系、翻转方向）→ 改 `model.json` 重渲染，不手改。
- **局部改动**（改标签/颜色/边类型/标题、删无依赖元素）→ `edit_svg.py`，每个 op 带 reason，报告证明未动元素逐属性不变。
- **数据图表单格编辑** → `update_chart.py`，产出 revision_check 证明只有该格挂接图元变化。

## 失败处置速查（评分点「异常处理」逐项对应）

| 情况 | 动作 |
|---|---|
| 材料/案例读不了 | 保底 result.json 已落，`status:partial` + 点名文件与问题 |
| 关系引不出引文 | 照画，降级 uncertain（淡灰虚线+`?`）+ uncertainty；连定位都没有也照画标 uncertain，不拒图 |
| 方向未明/工艺描述歧义 | `unknown`（虚线+`?`）+ uncertainty |
| 部件参数缺失 | 部件照画，缺失参数 null + uncertainty，不补造数值 |
| 接口信息冲突 | 画更具体引文支撑的版本，双方进 uncertainty |
| 数据缺列/空值 | 显式跳过 + uncertainty，不补造 |
| 字体缺失/中文方框 | `check_env.py` 查字体；记 uncertainty，SVG 文字仍正确 |
| 画布溢出/标签遮挡 | 已自动加宽加高（`canvas_expanded`）；缩短标签/换方向重渲染 |
| 导出后端失败 | 降级链 cairosvg→matplotlib→PIL→stdlib PDF；全挂则 PNG 兜底 + PDF null + 原因 |
| 预算接近 48 次/700s | 停止润色，跑 check_result 落 honest result.json |

## 自检与示例

预算允许时跑一次金标准回归（证据用，非交付门槛）：
`python3 /skills/weekly-skill/scripts/self_test.py --out /app/work/self_test_report.json`（4 个内置示例全链路，fail=0 才通过）。
最小调用示例在 `examples/`（wnt-canonical、rtk-mapk、technical-route、source-value-chart、chart-case），均为示例、非正式案例结果。
