---
name: graphical-abstract
description: Generate or edit a single-page scientific graphical abstract — research question, method, core results and conclusion compressed into ONE page with a fixed reading order — as traceable, editable SVG with verified semantics and data encoding. Routes by case type: schematic (Q/M/R/C panels via make_abstract.py), data chart (bar/line/scatter from real source tables via render_data_chart.py), or source-preserving SVG edit (edit_svg.py). Parses source materials into a locator-indexed inventory (PDF/text/Office docx-pptx-xlsx/CSV), gates the model against the six rubric aspects (coverage_gate.py), renders layered traceable SVG, reads it back to verify panel coverage, arrow direction, data-magnitude monotonicity and tamper detection (verify_abstract.py), exports 300-dpi PNG and vector PDF with an independent compliance re-check (compliance.py), and ships a run_self_test.py proving the whole pipeline executes. Use when the task is "draw a graphical abstract / mechanism / data chart of this paper, case description or data table" and scientific correctness of the sections, entities, arrow directions, numeric values and legend mapping matters. Do NOT use for statistical-method selection or significance computation, poster/cover layout design, or artistic illustration.
---

# 图形摘要：问题→方法→结果→结论的单页视觉摘要（可编辑 + 可核验）

目标：画一张**单页**图形摘要，把研究问题（Q）、方法路线（M）、核心结果（R）、
结论（C）按 Q→M→R→C 阅读顺序压缩成一套自洽的视觉语言，同时让图中每个实体、
箭头方向、数值、图例项都能追回来源材料，并交付可编辑 SVG 主源 + 合规导出件
（300dpi PNG + 矢量 PDF）。判断（要点取舍、关系方向、数值→通道映射）由 Agent
解析后**亲自完成**；脚本只做解析、校验、渲染、回读、导出。全程在 `/app/work`
工作，最终产物进 `/app/output`。先读 `/input/case.json` 与 `task.md`，**以真实
文件为准，不要按记忆或标签假设材料内容**。

## 红线（脚本强制，非自律）

1. **四段齐全**：Q/M/R/C 四 panel 缺一段 = 不是图形摘要。`model_check` 只认
   `panels` 数组；`verify_abstract` 逐 panel 核对。
2. **要点分层**：`keypoints`（必须上图）与 `caption_only`（只能进图注）分开放；
   verifier 把误上图的 caption_only 判 fail。
3. **引文逐字**：无逐字引文的关系拒画（`relation_no_evidence` error）；要点/实体/
   数据项无引文是 warn，如实上报。
4. **`from`/`to` 编码语句语义而非布局**："A inhibits B" ⇒ `from: A, to: B, type:
   inhibits`；几何由渲染器决定，回读核对检查箭头尖端真的落在语义目标一侧。
5. **方向未明画成未明**：`direction: "unknown"`（虚线 + `?`），绝不靠合理性猜。
6. **数值零基线 + 逐字保真**：长度/面积通道按 `value / max_abs_value` 编码（基线
   0），`value_label` 显示逐字源串（"3.3–10.4%"）；最小值不塌缩、不四舍五入。
7. **图上不得出现 model.json 之外的实体/数值/要点**：回读核对逐项覆盖 + 篡改检测。

进度自检清单（走一步勾一步）：

```
- [ ] Step 0 探测输入类型，选路由（机制图 / 数据图表 / 编辑已有 SVG）
- [ ] Step 1 读输入 + 亲笔保底 result.json
- [ ] Step 2 解析材料（脚本）
- [ ] Step 3 Q/M/R/C 面板→要点 + 实体关系 + 数据编码 / 图表 spec（Agent 亲自）
- [ ] Step 4 model.json / chart-spec.json + 画前校验 + 六要素覆盖闸门
- [ ] Step 5 渲染分层 SVG / 数据图表 SVG
- [ ] Step 6 回读核对 + 导出 + 合规复核
- [ ] Step 7 契约输出 + 校验
```

## Step 0 — 探测输入，选路由

先跑探测，别想当然地当成"画机制图"或"改图"：

```bash
python /skills/weekly-skill/scripts/env_and_input_probe.py \
  --input <材料文件或目录> --out /app/work/probe.json
```

读回 `probe.json` 的 `recommended_route` 与 `backends`，按三选一：

| 路由 | 判断依据 | 走哪条流程 |
|-|-|-|
| **机制图 / 图形摘要** | 材料是论文/描述文本（pdf/txt/docx），任务要 Q/M/R/C 单页摘要或机制图 | Step 3→4 的 `model.json` + `make_abstract.py` |
| **数据图表** | 材料是数据表（csv/tsv/xlsx），任务要柱/折线/散点图 | Step 3.5 的 `chart-spec.json` + `render_data_chart.py` |
| **编辑已有 SVG** | 材料含本技能产出的分层 SVG（有 `data-*` 属性） | 「编辑已有 SVG」小节 |

同一案例可能"摘要 + 图表"都要：先出摘要 model 渲染，再出 chart-spec 渲染，两个 SVG
都进 `/app/output`，图表作为 results panel 的数据编码证据。**三选一是路由，不是排他。**

## Step 1 — 读输入，亲笔保底

1. 读 `/input/case.json` 与 `task.md`。确认：`case_id`、材料路径（PDF/文本/已有
   SVG）、图面约束（格式/尺寸/风格）、`output_contract`（**dict、list（字符串或
   `{name}` 对象）、可能不存在**）。若环境提供 `environment/resources.yaml`，先读它
   确认预装工具与脚本解释器。
2. **立刻亲笔写** `/app/output/result.json` 保底版：`case_id` + 契约全部字段
   （有契约逐字段镜像——dict 用其键、list 用每项的字符串或 `name`；无契约用
   `references/output-schema.md` §3 默认契约）+ 每字段 `null` +
   `null_reasons: {"字段": "Step N 产出"}` + `status: "running"`。之后每个 Step
   只增强、不删除已填字段。（`scripts/init_result.py --case /input/case.json
   --output /app/output` 可一键生成同款脚手架；跑不了就亲笔写，保底不等脚本。）
3. 脚本一律绝对路径调用（`/skills/weekly-skill/scripts/`）。

**异常处置**：case.json 读不了 → result.json 写 `status: "failed_input"` + 原因；
材料路径不存在 → 记入 `uncertainty`，按存在的材料继续（保底优先于完美）。

## Step 2 — 解析材料（脚本）

```bash
python /skills/weekly-skill/scripts/parse_sources.py --input <材料文件或目录> \
  --out /app/work/materials_index.json
```

读回 `materials_index.json`：各文件 sha256 与状态、章节/页文本（已按段落索引）、
`figures_tables`（图表清单与行号）、公式行。**引文从解析文本逐字复制**（只修 PDF
换行），定位（文件 + 页/节/行）随之确定——没有定位的引文不算证据。

**异常处置**：PDF 文字极少（扫描件）→ 记 `uncertainty`，容器有 ocr 工具就 OCR 后
重跑解析；某文件 `status: "error"` → 不编造其内容，缺口进 `uncertainty`。

## Step 3 — 面板→要点 + 实体关系 + 数据编码（Agent 亲自）

这是 agent-in-the-loop 的核心步骤——**不要交给脚本**。基于 Step 2 索引逐句过
材料，写 `/app/work/relation_table.json`（panel 表 + 实体表 + 关系表 + 数据编码表，
形状见 `references/output-schema.md` §2 与 `references/model-schema.md`）：

- **Panel 表**：Q/M/R/C 四段，每段 `title` + `keypoints`（必须上图的要点，逐字
  引文）+ `caption_only`（只能进图注的细节：p 值、n、货号、软件版本）。
- **实体表**：每个科学角色一条——`label`（源文印刷名）+ `type`（功能角色副标）+
  逐字引文 + 定位 + source id（DOI/文件名）+ 可选 `panel`（放进哪个 panel）。
- **关系表**：每条陈述的相互作用一条——`from`/`to`（语义主体/客体）+ `type`
  （9 种）+ `direction`（A_to_B/B_to_A/bidirectional/unknown）+ 逐字引文 + 定位 +
  source id。
- **数据编码表**：核心结果的数值映射——`channel`（color/bar_height/length/area/
  size）+ `entries[]`（`label` + `value` 数值 + `value_label` 逐字串 + `color` +
  逐字引文）+ `title`/`unit`/`baseline`。

硬 case 规则（照做）：

- **Q 从哪取**：摘要/引言末句的研究问题或假设（"Does X…?"、"We asked whether…"、
  "The role of X remains unclear"）。
- **M 从哪取**：方法段的"样本—处理—测量—分析"链；有清晰时序用 `precedes` 排一
  排，只写关键手段，protocol 细节进 caption_only。
- **R 从哪取**：结果段的核心发现 + 数值；**有数值就映射进 data_encoding**，
  只写"升高/降低"而无数值 = 丢了可核验性。
- **C 从哪取**：结论句（"…demonstrates that…"、"Taken together, …"）。
- **同义词/缩写**（"β-catenin" vs "CTNNB1"）：一个实体，label 用源文印法，等价
  关系记 `uncertainty`。
- **方向未明**：`direction: "unknown"`；不靠合理性消歧。
- **间接证据**（"X leads to Y via Z"）：优先拆链 X→Z→Y（每跳都要有引文）；拆
  不了才用 `indirect` 虚线。
- **数值/单位**：`value_label` 逐字保真（如 "3.3–10.4%"）；`value` 只用于几何比例。
- **无引文的关系** → 不进表（画时会被拒）。
- 案例要**统计图表/图表编辑**（数值轴/误差棒/显著性）→ 数值计算与统计方法选择
  超出本技能核心，但"图例↔数据映射一致"与"数值→视觉通道一致"在本课题范围内：用
  `scripts/legend_check.py` 读数据表分类与图例项，产出逐项映射 + 差异 + 可编辑
  图例条 SVG（详见 `references/panel-playbooks.md` §3）；统计推断部分标
  partial + 原因。

深挖抽取判据与场景（生成/编辑/混合材料）时读 `references/panel-playbooks.md`。

## Step 3.5 — 数据图表（chart-spec，路由 B）

当 Step 0 判定为**数据图表**（或摘要里要嵌一张图表）时，把来源表（csv/tsv/xlsx）的
每个数值抽成 `chart-spec.json`（结构见 `templates/chart-spec.template.json`）：

- `kind`：`bar`（多系列=分组柱）/ `line`（折线+点）/ `scatter`（散点）。
- `x_axis.categories`：横轴分组（源表行/列名，逐字）。
- `series[].points[]`：每个点 `x`（分类）+ `value`（数值）+ `value_label`（逐字源串，
  如 "58.2%"）+ 可选 `error`（误差棒）+ `evidence.quote`（**该数值的逐字引文，必填**）。
- `y_axis`：`label`/`unit`/`baseline`（默认 0，零基线）。
- `significance[]`：显著性标记（`x0`/`x1`/`label`），**只画源表/材料里明确标注的显著
  性，不代算 p 值**（统计推断超出本技能，标记部分如实标 partial + 原因）。

渲染 + 自检：

```bash
python /skills/weekly-skill/scripts/render_data_chart.py /app/work/chart-spec.json \
  -o /app/work/chart.svg --report /app/work/chart_report.json
```

`render_data_chart` 内建回读自检：柱高随 `value` 单调不减、不同值不塌缩（写进
`chart_report.json` 的 `checks`），任一 fail 即退出码 1。图表 SVG 同样分层
（`layer-axes` / `layer-series` / `layer-legend` / `layer-significance`），每个
bar/点带 `data-value` + `data-evidence-*`。然后走 Step 6 导出、Step 7 契约输出。

## Step 4 — model.json（单页摘要模型）

把 Step 3 的表装进 `/app/work/model.json`（结构按 `references/model-schema.md`——
panel/实体/关系/组 + data_encoding/annotations + evidence）：

- 关系的 `evidence.quote` **必填**（无引文 = error）；实体/要点/数据项的 quote 强烈
  建议（缺了是 warn，如实上报）。
- `reading_order` 默认 Q→M→R→C；面板按此从上到下堆叠，面板间画向下流箭头。

画前校验：

```bash
python /skills/weekly-skill/scripts/model_check.py /app/work/model.json
```

exit 0 = 干净（警告允许）。错误必须修（渲染器反正拒收）；警告
（`entity_no_evidence`、`keypoint_no_evidence`、`direction_uncertain`、
`cycle_in_rank_graph` 等）是合法的科学状态：保留并带进 result.json，不许靠编造
"修复"。

再跑六要素覆盖闸门（补全度，不是格式）：

```bash
python /skills/weekly-skill/scripts/coverage_gate.py /app/work/model.json \
  --out /app/work/coverage.json
```

`coverage_gate` 按评分六方面逐一打分：科学实体 / 空间关系 / 数据编码 / 图例标注 /
可编辑源文件 / 导出格式。任一 `fail`（如"无实体"）先补模型再渲染；`warn`（如"有实体
无数值编码"）是如实上报的科学状态。图表路由时加 `--chart /app/work/chart-spec.json`
让图表承担数据编码与图例两个方面。

## Step 5 — 渲染分层 SVG（脚本）

```bash
python /skills/weekly-skill/scripts/make_abstract.py /app/work/model.json \
  -o /app/work/figure.svg --report /app/work/layout.json
```

产物：`layer-panels` / `layer-flow` / `layer-nodes` / `layer-edges` /
`layer-keypoints` / `layer-encoding` / `layer-annotations` / `layer-legend` 分层，
每个元素带 `data-evidence-quote/-locator/-source`。布局确定性：面板从上到下按
`reading_order` 堆叠；内容超宽/超高时画布自动加高，**绝不裁剪**。符号语义
（实线=直接/虚线=间接、三角箭头=激活、钝端杠线=抑制、横条长/圆面积=数值量级）
统一从 `symbols/symbols.json` 读取，约定见 `references/symbol-conventions.md`。

## Step 6 — 回读核对 + 导出

```bash
python /skills/weekly-skill/scripts/verify_abstract.py /app/work/model.json \
  /app/work/figure.svg --out /app/work/verify.json
```

核心防失效门，逐项产出 pass/fail/warn 行：

| 检查 | 抓什么 |
|-|-|
| panel_coverage | 每个声明的 panel 都画了且按阅读顺序；图上没有模型外 panel |
| keypoint_coverage / keypoint_caption_only | 必须上图的要点都画了；caption_only 要点绝不出现 |
| entity / relation_coverage | 模型的实体/关系都画了且属性一致；图上没有模型外元素（篡改检测） |
| marker_semantics | 钝端杠=抑制、三角=激活、虚线=间接/未明，按符号库核对 |
| marker_geometry | **箭头尖端几何上必须落在语义目标一侧**——手改方向、渲染反向都 fail |
| encoding_coverage / encoding_value_monotonic | 每个数据项都画了；渲染出的条宽/圆面积随源数值单调不减，不同数值不塌缩 |
| annotation_coverage | 比例尺/条件标签都画了 |

失败处置：修**模型或编辑** → 重渲染 → 重核对（两轮迭代正常）；**绝不手补 SVG
骗过检查**。材料自相矛盾 → 保引文更强/更具体的那版图，双方引文进 `uncertainty`。

核对通过后导出：

```bash
python /skills/weekly-skill/scripts/export_svg.py /app/work/figure.svg \
  -o /app/output --pdf --report /app/work/export_report.json
```

写 `<name>_300dpi.png` + `<name>.pdf`，后端降级链 cairosvg → matplotlib →（PIL 出
PNG / stdlib 出矢量 PDF），**每次后端失败都记入报告**（含 PNG 分辨率/白底检查、
PDF 头/页面宽高比/文字嵌入检查，判据见 `references/export-compliance.md`）。stdlib
PDF 兜底用 Helvetica/WinAnsi，希腊字母与箭头会被转写并在报告注明（SVG 主源保留
正确字符）。把 figure.svg 和 model.json 拷进 `/app/output` 作为可编辑主源；导出的
PNG 即渲染预览。

导出后跑独立合规复核（不轻信导出脚本自己的报告，直接查磁盘文件）：

```bash
python /skills/weekly-skill/scripts/compliance.py /app/work/figure.svg \
  --dir /app/output --out /app/work/compliance.json
```

`compliance.py` 逐项查：SVG 主源仍在且有真实 `<text>`（可编辑、无栅格 `<image>`）、
PNG 是合法 PNG 且 pHYs 块 ≥300dpi、PDF 头合法且字体字典非空（字体已嵌入）。任一
fail 视为导出未达标：回 Step 6 重导出或换后端；`warn`/缺失项如实进 result.json。

## Step 7 — 契约输出与复核

1. 把 `/app/output/result.json` 补成终稿：契约字段按 `references/output-schema.md`
   §3 的映射填充——`editable_source`（SVG + model 路径与说明）、`exported_artifacts`
   （导出报告逐件：格式/dpi/后端/检查）、`rendered_preview`（PNG 路径）、
   `entity_relation_table`（panel/实体/关系/数据编码计数或 model.json 路径）、
   `verification_report`（verify 摘要：pass/fail/warn 计数 + verify.json 路径）、
   `sources`（来源文档/DOI + sha256）；未产出的字段保持 `null` + 原因；`status` 只有
   verify 通过（fail=0）且导出全成才 `complete`，否则 `partial` + 残留项说明。
   `uncertainty` 列实体歧义、unknown 方向、材料冲突、被砍要点；`change_records`
   讲清生成/编辑轨迹。
2. 校验直到退出码为 0：

   ```bash
   python /skills/weekly-skill/scripts/check_result.py \
     --result /app/output/result.json --case /input/case.json
   ```

3. 完成前三问：每条画出的关系/要点/数值都能在材料里找到逐字引文吗（抽查 3 条
   `data-evidence-quote`）？箭头方向语义与几何都对吗？Q/M/R/C 四段都齐且
   caption_only 没上图吗？任何一问答"否"→ 回对应 Step 修复。

## 编辑已有 SVG（source-preserving）

案例给的是改图而不是画图时：

1. 读 SVG，定位 `panel-*` / `kp-*` / `node-*` / `edge-*` / `enc-*` / `ann-*` 分组
   和 `data-*` 属性（本技能产出的图完全自描述）。
2. **局部改动**（改标签/颜色/边类型/标题/数值标签、删无依赖元素）→ 写 edits JSON
   跑 `python /skills/weekly-skill/scripts/edit_svg.py figure.svg edits.json -o
   figure_edited.svg`。每个 op 带 reason；报告证明未动元素逐属性不变
   （`preserved`）。**若改动触及语义（如 change_edge_type、改 value），同步把
   model.json 里对应字段改为一致值**，保持"图 ↔ 模型"不漂移。然后对（更新后的
   model, 编辑后的 SVG）重跑 verify_abstract，再重导出（Step 6 导出段）。
3. **结构改动**（加删 panel/要点/实体/关系、翻转方向、改数值→通道映射）→
   edit_svg **设计上拒绝**。从 SVG 的 data 属性重建/扩展 model.json，改模型重渲染
   重核对。
4. **外来 SVG**（无 data 属性）→ 从源材料重建模型重渲染，不手改；记 change_records。

## 失败处置速查

| 情况 | 检测 | 动作 |
|-|-|-|
| 材料/案例读不了 | Step 1 / Step 2 | 保底已落，null_reasons 点名文件与问题 |
| 关系引不出引文 | model_check `relation_no_evidence` | 砍掉或找到引文；绝不无引文画 |
| 方向未明 | 抽取判断 | `unknown`（虚线 + `?`）+ uncertainty |
| 同义词/缩写实体 | 抽取判断 | 单实体 + 等价说明进 uncertainty |
| 数值缺/单位缺失 | 抽取判断 | `value_label` 缺单位→如实缺，不补编；进 uncertainty |
| 引文冲突 | 两条引文打架 | 画更具体引文支撑的版本，双方进 uncertainty |
| 标签溢出/画布不够 | verify warn / canvas_expanded | 已自动加宽加高；或缩短标签重渲染 |
| caption_only 误上图 | verify `keypoint_caption_only` fail | 移到 caption_only，重渲染 |
| 数值与图元不符 | verify `encoding_value_monotonic` fail | 修 value 或 baseline，重渲染 |
| 图表点无数值/无引文 | `render_data_chart` spec 校验 error | 补 value/value_label/evidence.quote，重渲染 |
| 图表柱高与数值矛盾 | `chart_report` `chart_value_monotonic` fail | 修 value 或 baseline，重渲染 |
| 导出后端失败 | export 报告逐项记录 | 自动降级（cairosvg→matplotlib→PIL）；全挂则 PIL 兜底 PNG、PDF null + 原因、status partial |
| 导出合规不过 | compliance `png_dpi`/`pdf_fonts` fail | 重导出或换后端，缺失项如实进 result.json |

## 适用边界

适用：材料 → 单页图形摘要（Q/M/R/C）的**生成**；来源数据表 → 柱/折线/散点**数据图表
的生成**；已有 SVG 的 **source-preserving 编辑**；数值→颜色/长度/面积的数据编码与
图例一致。不适用：统计图表的**数值计算与统计方法选择**（p 值、显著性推断只标来源
已有的标记，不代算）、海报/封面版式设计、艺术插画美化；**不代画材料里不存在的
关系或数值**——无引文拒画是特性不是失败。

## 最小调用示例

- 机制/摘要路由：`examples/wnt-abstract/`（`material.txt` + `model.json` +
  `figure.svg`），每条关系/要点/数值带逐字引文 + 定位。
- 数据图表路由：`examples/data-chart/`（`data.csv` + `chart-spec.json` → 柱状图）。
- 一键自测：`python /skills/weekly-skill/tests/run_self_test.py` 跑通两条路由并断言
  gate 全绿，产出 `tests/selftest-report.json`。

三者均明确标注为示例、非正式案例结果。
