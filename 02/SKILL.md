---
name: scientific-figure
description: Generate or edit publication-ready scientific figures — both data charts and entity-relationship schematics — as traceable, editable SVG with verified semantics, plus 300-dpi PNG and vector PDF with embedded fonts. For data charts (bar/line/scatter/box/heatmap/band/multi-panel) it maps every glyph back to the exact source column, row and value via a provenance record, checks axis labels/units, legend-series bijection, error-bar meaning, significance marks and sample size, and renders from a chart_spec.json. For schematics (mechanism diagrams, pathway chains, workflows, apparatus/containment figures) it parses materials into an evidence-quoted entity/relation model, renders layered SVG, reads the drawing back to verify relation types and arrow geometry, and exports. Use when the task is to draw or edit a data chart from a source table/statistical result, or a mechanism/workflow/relationship/containment figure from a paper/case/table, and scientific correctness of values, entity names, arrow directions, hierarchy, units and editability matters. Do NOT use for statistical method selection or significance computation itself, poster/cover layout, or artistic illustration.
---

# 科研图稿生成与编辑：数据图表 + 示意图，可溯源、可编辑、可复核

目标：交付一张**科学正确性可被审稿人核验**的图——数据图表的每个图元（柱高、点
位置、色阶、误差棒长度、显著性标注）都能回溯到源数据的列/行/值；示意图的每个实体、
箭头方向、层级、数值单位都能回溯到来源材料的逐字引文。同时交付可编辑 SVG 主源与
合规导出件（300dpi PNG + 矢量 PDF，嵌入字体）。判断（实体识别、关系类型、方向、
数据列映射、误差语义）由 Agent 解析后**亲自完成**；脚本只做解析、校验、渲染、回读、
导出。全程在 `/app/work` 工作，最终产物进 `/app/output`。
先读 `/input/case.json` 与 `task.md`，**以真实文件为准，不要按记忆或标签假设材料内容**。

## Step 0 — 判断案例类型（先分链，再走链）

读 `task.md` 与材料后，按图型要求分到两条链之一：

- **B 链（数据图表）**：柱状图 / 折线图 / 散点图 / 箱线图 / 热图 / 多面板组合图，
  数值来自真实源数据表（CSV/TSV/JSON/XLSX/PDF 表格）。→ 走下方「B 链」。
- **A 链（示意图）**：机制图 / 通路链 / 实验流程 / 装置结构 / 技术路线 / 物料流向 /
  结构包含图。→ 走下方「A 链」。
- **编辑场景**：案例给的是改图（已有 SVG + 修改要求）→ 按「编辑已有 SVG」处理；
  数据图表改图 = 改 chart_spec.json 重渲染，不手改 SVG 里的数字。

## 红线（脚本强制，非自律）

示意图（A 链）：

1. **关系表先行**：无逐字引文的关系拒画（`model_check` error `relation_no_evidence`）。
2. **`from`/`to` 编码语句语义而非布局**；方向未明画成 `unknown`（虚线 + `?`）。
3. **包含 = 嵌套组框**；时序 = `precedes` 带步骤标。
4. **图上不得出现 model.json 之外的实体/数值**：回读核对逐项覆盖。

数据图表（B 链）：

5. **数值只来自源表**：不补造、不四舍五入、不自行换算单位；`chart_provenance.json`
   逐图元记录源列/行/值 + raw + sha256，并维护 `cell_to_marks`↔`mark_to_cells`
   双向索引，`audit_source.py` 读回真实源文件逐格核对。
6. **误差与显著性必须说清语义**：`error_kind`（sd/sem/ci/range/iqr/none）与图注一致；
   `significance` 只标真实比较过的组对。
7. **SVG 文字保持可编辑**：`svg.fonttype=none`（`<text>` 而非轮廓）；PDF `fonttype=42`
   嵌入字体；`verify_chart.py` 的 fail=0 才可交付。

## B 链 — 数据图表（source_value_chart）

进度自检：读输入保底 → 读源数据 → chart_spec.json → 画前校验 → 渲染 → 回读核对
→ 契约输出。

### B1 读输入 + 亲笔保底

1. 读 `/input/case.json` 与 `task.md`，确认 `case_id`、材料路径、图面约束、
   `output_contract`。有 `environment/resources.yaml` 先读它。
2. **立刻亲笔写** `/app/output/result.json` 保底版：`case_id` + 契约全部字段镜像
   （dict 用其键、list 用每项字符串或 `name`；无契约用 `references/output-schema.md`
   §3 默认契约）+ 每字段 `null` + `null_reasons` + `status:"running"`。
   （`scripts/init_result.py --case /input/case.json --output /app/output` 可一键生成
   同款脚手架；跑不了就亲笔写。）
3. 脚本一律绝对路径调用（`/skills/weekly-skill/scripts/`）。

### B2 读源数据

- 数据是 CSV/TSV/JSON/XLSX → 直接供 make_chart.py 读（`data.path`）。
- 数据在 PDF/文本表格里 → `python /skills/weekly-skill/scripts/parse_tables.py
  --input <材料> --out-dir /app/work --report /app/work/tables_provenance.json`，
  提取出的 CSV 若标 `UNCERTAIN` 必须逐格对照原表，不许照单全收。
- 记下源文件 sha256 与定位（表号/页/行列），供 provenance 与复现。

### B3 写 chart_spec.json（Agent 亲自）

按 `references/chart-schema.md` 写 `/app/work/chart_spec.json`：

- `chart_type` + `data.columns` 显式映射（x/series/y/err/n 或 err_lower/err_upper；
  包络/置信区间曲线用 `band` + `y_low`/`y_high` 两列）。
- `data.where` 按列精确值筛行（画前过滤，如 `{"group":"drug"}`），不丢源行定位。
- `axes` 写清标签 + 单位 + 量级；`error_kind` 写清误差语义；`significance` 只标真实
  比较；`show_sample_size` + n 列。
- 科学实体名（基因/蛋白/物种/化合物）逐字保真；中文标签原样保留。

### B4 画前校验

```bash
python /skills/weekly-skill/scripts/chart_check.py /app/work/chart_spec.json
```

error = 拒画必须修（缺 y 列、数据文件不存在、significance 缺 x、multi 缺 panels 等）；
warn = 合法状态如实带出（缺误差列、缺 n、缺单位、缺标题）。

> 快捷入口：`run.py` 一键串起确定性链路，Agent 每个案例只跑两条命令——
> `run.py prepare --input /input --case /input/case.json --work /app/work --out /app/output`
> 然后 `run.py build --chart /app/work/chart_spec.json --case /input/case.json --work
> /app/work --out /app/output`（内部依次 chart_check→make_chart→verify_chart→
> audit_source→check_result，逐个报退出码）。逐条手动调用时仍走下方 B5–B7。

### B5 渲染（SVG + PDF + PNG + provenance）

```bash
python /skills/weekly-skill/scripts/make_chart.py /app/work/chart_spec.json \
  -o /app/output --name figure --report /app/output/chart_provenance.json
```

产出 `figure.svg`（`<text>` 可编辑 + 每个图元 gid + `data-value/data-raw/data-mapping-ids`
等溯源属性）、`figure.pdf`（嵌入字体）、`figure_<dpi>dpi.png`、`chart_provenance.json`
（源列/行/值 + raw + sha256 + `cell_to_marks`/`mark_to_cells` 双向索引 + 输出件哈希），
并同时写入**自包含可重跑包**：`plot_chart.py` + `fig_common.py` + `chart_spec.json` +
冻结数据文件，评审人脱离 skill 目录、只凭 `/app/output` 即可 `python plot_chart.py
chart_spec.json` 独立重跑得到字节一致的 SVG（`provenance.reproduce` 记录该命令）。
gid 保留中文（Unicode 合法 XML id），保证不同中文系列/类别不会撞成同一 id。

### B6 回读核对 + 导出

```bash
python /skills/weekly-skill/scripts/verify_chart.py \
  --spec /app/work/chart_spec.json \
  --provenance /app/output/chart_provenance.json \
  --svg /app/output/figure.svg --out /app/work/verify_chart.json
```

检查项（fail=0 才算通过）：图元↔SVG gid 双射（含篡改检测）、图例↔系列双射、图例
色块↔系列色板一致（读 SVG 真实 fill/stroke）、轴/单位存在、数值有限无静默丢失、误差棒
语义、显著性引用有效、SVG 文本无替换字符/方框、SVG/PDF/PNG 齐全且 PDF 嵌入字体、
`cell_to_marks`/`mark_to_cells` 可重建一致、SVG `data-value` 与 provenance 一致、
**柱高与数值成线性、误差棒 stem 长度与 err 和成线性、散点/折线 marker 中心 y 与数值成
线性（geometry read-back，读 SVG 原始几何而非轻信 metadata）**、PNG 尺寸=画布×dpi、
PDF MediaBox 纵横比=SVG 画布、**文字溢出画布/文字相互遮挡/字号低于下限（design
audit）**、**同输入重渲染字节一致（确定性重渲染）**。
反向查询用 `run.py lookup --provenance ... (--mark GID | --cell KEY | --row ROW_ID)`。
需要更细图例 diff 时用 `legend_check.py`。
导出件由 make_chart 已产出；需要更多格式用 `export_svg.py`（cairosvg→matplotlib→PIL
降级链，每失败都记入报告）。

### B6.5 源数据复核（source audit）

```bash
python /skills/weekly-skill/scripts/audit_source.py \
  --spec /app/work/chart_spec.json \
  --provenance /app/output/chart_provenance.json \
  --out /app/output/source_audit.json
```

重新读回真实源文件：核对源文件 sha256、逐格比对每个数据图元声称的列/行/raw/value。
fail=0 才关闭「源→单元格→图元」闭环；对 inline 数据（无文件可查）如实记 warn。

### B7 契约输出与复核

1. 把 `/app/output/result.json` 补成终稿：契约字段逐项填；额外加
   `data_mapping`（chart_provenance.json 路径 + 图元计数）、`chart_spec`（路径）、
   `sources`（源数据 sha256）、`verification_report`（verify_chart 摘要）。
   `status` 只有 verify fail=0 且导出全成才 `complete`，否则 `partial` + 残留项。
   `uncertainty` 记：提取表 UNCERTAIN、缺字体、缺 n、降级后端等。
2. 校验直到退出码 0：`python /skills/weekly-skill/scripts/check_result.py --result
   /app/output/result.json --case /input/case.json`。
3. 完成前三问：每个柱子/点的数值能回到源表哪一行哪一列吗？图例与系列一一对应吗？
   误差线含义与显著性比较对写清了吗？任何一问答"否"→ 回对应步骤修复。

## A 链 — 示意图（机制/通路/流程/装置/技术路线）

进度自检清单：

```
- [ ] A1 读输入 + 亲笔保底 result.json
- [ ] A2 解析材料（脚本）
- [ ] A3 实体关系表（Agent 亲自）
- [ ] A4 model.json + 画前校验
- [ ] A5 渲染分层 SVG
- [ ] A6 回读核对 + 导出
- [ ] A7 契约输出 + 校验
```

### A1 读输入，亲笔保底

同 B1，先写全 null 保底 result.json（`scripts/init_result.py` 可一键生成）。

### A2 解析材料（脚本）

```bash
python /skills/weekly-skill/scripts/parse_sources.py --input <材料文件或目录> \
  --out /app/work/materials_index.json
```

引文从解析文本**逐字复制**（只修 PDF 换行），定位（文件 + 页/节/行）随之确定。
PDF 文字极少（扫描件）→ 记 `uncertainty`，有 OCR 工具就 OCR 后重跑；某文件
`status:"error"` → 不编造内容，缺口进 `uncertainty`。

### A3 实体关系表（Agent 亲自）

写 `/app/work/relation_table.json`（形状见 `references/output-schema.md` §2）：

- 实体：`label`（源文印刷名）+ `type`（功能副标）+ 逐字引文 + 定位 + source id。
- 关系：`from`/`to`（语义主体/客体）+ `type`（10 种：activates/inhibits/binds/
  modifies/transports/recruits/indirect/precedes/contains/parallels）+ `direction`
  （A_to_B/B_to_A/bidirectional/unknown）+ 逐字引文 + 定位 + source id。

硬 case 规则：同义词/缩写合并为单实体（等价关系进 uncertainty）；方向未明 =
`unknown`；间接证据优先拆链、拆不了用 `indirect`；数值/单位进 label 逐字保真；
包含 = 组 + 成员 + `contains`；时序 = `precedes` 带步骤标。**生物机制/通路**：受体/配体
/转录因子按区室定位，基因名斜体、蛋白名正体，募集=`recruits`、磷酸化=`modifies`（P）、
泛素化=`modifies`（Ub）、转运/易位=`transports`——详见 `references/scenario-playbooks.md`
§5.5 与 `references/bio-naming.md`。装置/技术路线/物料流向的抽取判据见
`references/scenario-playbooks.md` §5。

### A4 model.json（关系语义层）

把两表装进 `/app/work/model.json`（结构见 `references/model-schema.md`）。关系
`evidence.quote` 必填（无引文 = error），实体 quote 强烈建议（缺了是 warn）。
画前校验：`python /skills/weekly-skill/scripts/model_check.py /app/work/model.json`，
error 拒画、warn（`entity_no_evidence`、`direction_uncertain`、`cycle_in_rank_graph`）
是合法科学状态，保留并带进 result.json，不靠编造"修复"。

### A5 渲染分层 SVG（脚本）

```bash
python /skills/weekly-skill/scripts/make_schematic.py /app/work/model.json \
  -o /app/work/figure.svg --report /app/work/layout.json
```

产出 `layer-compartments`（有区室时）/`layer-groups`/`layer-edges`/`layer-nodes`/
`layer-legend` 分层，每个元素带 `data-evidence-quote/-locator/-source`。符号语义
（实线=直接、虚线=间接/未明、三角=激活、杠线=抑制、嵌套框=包含、双线膜=区室边界、
基因名斜体）从 `symbols/symbols.json` 读取，约定见 `references/symbol-conventions.md`。
有 `compartments` 时自动画区室带（细胞外→膜→胞质→核），跨膜受体落在膜线上。

### A6 回读核对 + 导出

```bash
python /skills/weekly-skill/scripts/verify_svg.py /app/work/model.json \
  /app/work/figure.svg --out /app/work/verify.json
```

核心防失效门（fail=0 才过）：entity/relation 覆盖 + 篡改检测、marker 语义（杠=抑制、
三角=激活）、**箭头尖端几何落在语义目标一侧**、containment（组框真包住成员）、
compartment（区室都画了 + 实体落在所属区室带内、受体在膜上）、text_fit、legend 覆盖。
失败就修模型重渲染，绝不手补 SVG 骗过检查。

通过后导出：

```bash
python /skills/weekly-skill/scripts/export_svg.py /app/work/figure.svg \
  -o /app/output --pdf --report /app/work/export_report.json
```

写 `<name>_300dpi.png` + `<name>.pdf`，后端降级链 cairosvg→matplotlib→PIL，每次失败
记入报告。把 figure.svg 和 model.json 拷进 `/app/output` 作可编辑主源。

### A7 契约输出与复核

同 B7 的填充与校验纪律，字段见 `references/output-schema.md` §3（`editable_source`、
`exported_artifacts`、`rendered_preview`、`entity_relation_table`、`verification_report`、
`sources`）；`status` 只有 verify fail=0 且导出全成才 `complete`。

## 编辑已有 SVG（source-preserving）

- **局部改动**（改标签/颜色/边类型/标题、删无依赖元素）→ 写 edits JSON 跑
  `edit_svg.py`，每个 op 带 reason；报告证明未动元素逐属性不变。改边类型要同步
  model.json 的对应 `type`，再重跑 verify_svg 重导出。
- **结构改动**（加删实体/关系、翻转方向）→ edit_svg 设计上拒绝，改 model 重渲染。
- **外来 SVG**（无 data 属性）→ 从源材料重建 model 重渲染，不手改。
- **数据图表改图** → 改 chart_spec.json 重渲染，不手改 SVG 里的数字；数据更新后图
  同步更新 = 重渲染。
- **数据图表单格编辑（source-preserving）** → 用 `update_chart.py`：改一格源数据，
  重渲染，并产出 `revision_check.json` 证明只有该格挂接的图元动了、其余图元逐值不变：

```bash
python /skills/weekly-skill/scripts/update_chart.py \
  --spec /app/work/chart_spec.json \
  --provenance /app/output/chart_provenance.json \
  --cell '{"source_column":"<列名>","row_id":"<行ID>","value":"<新原始值>"}' \
  --out-dir /app/work --name figure --out /app/output/revision_check.json
```

  原源文件字节不被就地修改；编辑后的数据写成副本并重指向。脚本会**机械重读编辑后的
  源格并拒绝字面格式不符**（raw 连十进制/科学计数法写法都不同就 fail，防伪造值滑入）。
  改完对 `.edited` 产物再跑 `verify_chart.py` 与 `audit_source.py`，确认 fail=0。

## 失败处置速查（评分点「异常处理」逐项对应）

| 情况 | 检测 | 动作 |
|-|-|-|
| 材料/案例读不了 | 链 Step 1/2 | 保底已落，partial_reasons 点名文件与问题 |
| 关系引不出引文 | model_check `relation_no_evidence` | 砍掉或找到引文；绝不无引文画 |
| 方向未明 / 工艺描述歧义 | 抽取判断 | `unknown`（虚线 + `?`）+ uncertainty，绝不靠合理性猜 |
| 部件参数缺失 | 抽取判断 / model_check `entity_no_label` | 部件照画、缺失参数标 null 并进 uncertainty；不补造数值 |
| 接口信息冲突 | 两处描述/两条引文打架 | 画更具体引文支撑的版本，双方进 uncertainty |
| 数据缺列/空值 | chart_check / 读源 | 显式跳过并记 uncertainty；不补造 |
| 量级异常 | 读图回看 | 与源表核对，标注疑点；不静默"修正" |
| 图例与系列错配 | verify_chart `legend_bijection` | 修 spec 重渲染 |
| 误差/显著性语义不清 | Agent 判断 | `error_kind` + 图注写清；缺 n 标 warn |
| 字体缺失 | check_env.py `cjk_font=null` | 记 uncertainty；SVG 主源文字仍正确、PNG/PDF 可能方框，不谎报嵌入 |
| 中文乱码/方框 | verify_chart `glyph_encoding` | check_env.py 查字体；缺 CJK 字体记 uncertainty |
| 画布溢出/内容超宽 | make_schematic `canvas_expanded` warn | 已自动加宽加高，绝不裁剪；或调大 canvas_width |
| 标签溢出/遮挡 | verify_svg `text_fit` / 读图 | 缩短标签、换行、调布局重渲染 |
| 导出后端失败 | export 报告逐件记录 | 自动降级（cairosvg→matplotlib→PIL→stdlib PDF）；全挂则 PNG 兜底、PDF null + 原因、status partial |
| verify 过不了 | verify exit 1 | 修模型/spec 循环；材料矛盾保引文/数值子集，如实报 fails |

## 质量门与金标准自检

每个案例结束前跑一次内置金标准回归（不碰正式案例、不造分）：

```bash
python /skills/weekly-skill/scripts/self_test.py --out /app/work/self_test_report.json
```

`self_test.py` 依次跑 4 个内置示例的完整链路（A 链 model_check→make_schematic→
verify_svg；B 链 chart_check→make_chart→verify_chart→audit_source→update_chart
单格编辑→revision 局部性）并输出 pass/warn/fail 矩阵，fail=0 才通过。它既是
**回归基线**（改动后重跑证明没退化），也是**增益可验证性**与**金标准/题集**的机器
可读证据。创新点与证据见 `INNOVATION.md`。

## 适用边界

适用：源数据表 → 数据图表（数值映射、样式、标注、导出）的生成与编辑；材料 → 机制图/
通路链/流程图/装置结构/技术路线/结构包含的生成；已有 SVG 的 source-preserving 编辑。
不适用：统计方法选择与显著性检验本身的成立（由数据分析方向负责）、海报/封面版式设计、
艺术插画美化；**不代画源材料里不存在的数值或关系**——无来源拒画是特性不是失败。

## 最小调用示例

- 数据图表：`examples/source-value-chart/`（`chart_spec.json` + `data.csv` +
  `material.txt`，走 B 链完整调用，标注为示例、非正式案例结果）。
- 示意图（机制/通路）：`examples/wnt-canonical/`（`material.txt` + `model.json` +
  `figure.svg`，走 A 链，每条关系带逐字引文 + 定位）。
- 示意图（生物拓扑 + 区室）：`examples/rtk-mapk/`（膜受体到核内转录的区室布局）。
- 示意图（技术路线）：`examples/technical-route/`（阶段组 + 里程碑 + `precedes`，
  含中文标签，演示 CJK 字体探测）。
