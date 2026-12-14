---
name: graphical-abstract
description: Turn a case's real material (paper PDF/text, figure legend, data table CSV/TSV/XLSX, or an existing generated SVG) into ONE page that reads question -> method -> core results -> conclusion, delivered as a layered editable SVG plus 300-dpi PNG and vector PDF where every entity, arrow direction, number and legend item carries a verbatim quote and a file locator. One command does parse -> normalise spec -> render -> read-back verify -> six-aspect coverage -> export -> compliance -> result.json. Use when the task is "draw/repair a graphical abstract, mechanism figure, pathway diagram or data chart from this paper or data table", when traceability of every drawn element matters, or when the deliverable must stay editable. Do NOT use for statistics (p-values, model fitting), poster/cover art, or illustrations the source material does not support.
---

# 图形摘要：一条命令，从材料到可编辑成图

本技能把「研究问题 Q → 方法 M → 核心结果 R → 结论 C」压进**单页**，并保证图里
每个实体、每条箭头方向、每个数字、每个图例项都能追回来源材料的一句原文 + 定位。
脚本负责全部确定性工作；**你只做一件需要判断的事：写 spec**。

## 何时用

- 材料是论文/图注/实验记录 → 要机制图或 Q/M/R/C 图形摘要（`panels` + `entities` + `relations`）。
- 材料是数据表（csv/tsv/xlsx）→ 要柱/折线/散点图，数值必须来自表格单元格（`chart`）。
- 材料里有**本技能产出的**分层 SVG → 要改图但保留未改动元素（`edits`）。
- 一个案例可同时要多种：spec 里同时写 `panels` 和 `chart`，会一起产出。

## 你要做的三件事

1. 读 `/input/case.json` + `task.md` + 材料（**读真实文件，不要按标签猜内容**）。
2. 写 `/app/work/spec.json`（唯一需要判断的一步，格式见下）。
3. 跑一条命令，然后核对结果：

```bash
# <SKILL_DIR> = 本 SKILL.md 所在目录。挂载名不确定时先 ls /skills，
# 找到含 run_pipeline.py 的那一层；脚本自身解析相对路径，从任意 cwd 调用都行。
python <SKILL_DIR>/run_pipeline.py --case /input/case.json --out /app/output
```

一条命令内部依次完成：解析材料 → 规范化 spec（补 id/颜色/面板/坐标标签并记录每处
修补）→ 画前模型校验 → 渲染分层 SVG → **回读核对**（面板/要点/实体/关系/箭头方向/
数值单调性/篡改/画布越界/字号）→ 六要素覆盖 → 300dpi PNG + 矢量 PDF → 磁盘文件
合规复核 → 写 `result.json`。退出码 0 = 全部通过，1 = 已交付但有未通过项（看
`result.json` 的 `uncertainty`），2 = 用法错误。

**材料读不透或时间不够时的保底动作**：直接跑上面这条命令。缺 spec 时管线会对材料做
保守抽取（句子→要点、显式动宾→关系、显式数字→数据编码），产出一张**带逐字引文**的
成图并在 `uncertainty` 里标明「自动抽取，需人工确认」。先有可交付图，再补 spec 重跑。

## Step 1 — 读输入（不落盘也可以，但别跳过）

确认三件事：`case_id`、材料清单（`materials` 字段可能叫别的名字，直接在
`/input` 下 `ls` 更可靠）、`output_contract`。契约是 dict / list（字符串或
`{name:...}`）/ 不存在；管线会自动逐字段镜像，认不出的字段给 `null` + 原因。

## Step 2 — 写 spec（唯一需要判断的一步）

spec 越短越好，字段全部可省，管线会补并记录。**最小可用 spec 只有 `panels`**。
按案例类型套模板（可复制后填）：机制图 `templates/mechanism-spec.template.json`、
数据图表 `templates/chart-spec.template.json`、保源编辑 `templates/edit-spec.template.json`。

```json
{
  "title": "Paneth-cell Wnt3a sustains Lgr5+ stem cells",
  "panels": [
    {"id": "question", "title": "Research Question",
     "points": [{"text": "How is the stem-cell pool kept constant?",
                 "q": "yet how Wnt signalling keeps the stem-cell pool size constant remains unclear"}]},
    {"id": "method", "title": "Method", "points": ["..."]},
    {"id": "results", "title": "Core Results", "points": ["..."],
     "caption_only": ["p-values, n, catalogue numbers -> caption, never the figure"]},
    {"id": "conclusion", "title": "Conclusion", "points": ["..."]}
  ],
  "entities": ["Wnt3a|ligand", "Frizzled|receptor", "beta-catenin|effector"],
  "relations": [
    {"from": "Wnt3a", "to": "Frizzled", "type": "binds", "q": "Wnt3a binds Frizzled receptors"},
    {"from": "Frizzled", "to": "beta-catenin", "type": "inhibits", "q": "Ligand binding inhibits ..."}
  ],
  "data": [{"channel": "bar", "unit": "%", "panel": "results",
            "rows": [["0 days", 100.0, "100.0%", "from 100.0% at 0 days"],
                     ["7 days", 11.8, "11.8%", "11.8% at 7 days"]]}]
}
```

抽取规则（照做即可，别自由发挥）：

| 要素 | 从哪取 |
|-|-|
| **Q** | 摘要/引言里明确的研究问题或假设（"We asked whether…"、"…remains unclear"） |
| **M** | 方法段的「样本—处理—测量—分析」链；protocol 细节进 `caption_only` |
| **R** | 结果段的核心发现**连同数字**；只有"升高/降低"没有数字 = 丢了可核验性 |
| **C** | 结论句（"Taken together…"、"…demonstrate that…"） |
| **实体** | 源文印刷名（β-catenin 就用 β-catenin，不要换成 CTNNB1）；`label|role` 的 role 决定配色 |
| **关系** | 每个相互作用的**主语→客体**：源文说 "A inhibits B" 就写 `from: A, to: B, type: inhibits` |
| **数字** | `value` 只用于几何比例，`value_label` 逐字照抄源串（"3.3–10.4%"），不四舍五入 |

关系 `type` 可用：`activates / inhibits / binds / modifies / transports / precedes`（顺序，脚本自动在
节点角标 ①②③）、`split`（一分为多）、`merge`（多合为一）、`recycle`（反馈回路）、`contains`、
`parallels`、`indirect`。
写不出逐字引文、但关系确实隐含时，用 `"inferred": true, "basis": "<转述>"` 而不是删掉它：

```json
{"from": "Wnt3a", "to": "Paneth cell", "type": "activates",
 "inferred": true, "basis": "the paper's model figures imply Wnt3a sustains Paneth cells"}
```

四条红线（脚本强制，写错会被拒或被标 fail）：

1. **关系必须有依据**：优先逐字引文（`q`）；找不到逐字句但关系确实隐含时写
   `"inferred": true, "basis": "<转述或最近原句>"`，脚本画成**灰虚线**、图例标
   `inferred`、`uncertainty` 里如实记录。**既无 `q` 也无 `inferred` = 拒画**。
2. **`from`/`to` 编码语义，不是版式**。方向反了，回读核对会报 `marker_geometry` fail。
3. **方向不明就写 `"direction": "unknown"`**（虚线 + `?`），绝不按"合理性"猜。
4. **`caption_only` 绝不出现图上**；`keypoints` 必须上图。两者分开放。

## 完整度要求（宁可标注推断，不要画薄）

评审最看重**图有多完整**。抽取时照做：

1. **实体全收**：材料里出现的每个实体都进 `entities`（写 `label|role`）；拿不准角色的写
   `|complex` 或只写 `label`。
2. **关系全收**：每对相互作用都进 `relations`。有逐字句写 `q`，只有隐含写 `inferred`，
   **不要因为没引文就删掉这条关系**——删一条就少一个可核验的图元。
3. **数字全收**：结果段每个数字都进 `data`；数据表每个单元格都画（`chart` 自动读）。
4. **要点要厚**：Q/M/R/C 每段写 2–4 个要点；方法段把「样本→处理→测量→分析」都列出来，
   protocol 细节进 `caption_only`。
5. **阶段写出来**：机制/流程/路线类材料写 `stages`（按时间顺序的阶段名），脚本会画阶段带。

数据图表用 `chart`（数值由管线从表格单元格读出，不用手抄）：

```json
{"chart": {"kind": "bar", "title": "Cell viability (% of untreated)", "unit": "%",
           "y_axis": {"label": "Cell viability", "unit": "%", "baseline": 0},
           "data": {"file": "viability.csv", "x": "Treatment", "y": "Viability_pct",
                    "series": "Group", "error": "SD"}}}
```

`series` 是长表分组列（可选）；`y` 可给列表画多系列。每个点自动生成引文
`"Treatment=1 uM; Viability_pct=58.2" @ "viability.csv row 4"`，所以图上的数一定等于
表里的数。显著性只搬材料里**已有**的标记（`significance`），不代算 p 值。

## Step 3 — 跑命令

```bash
python <SKILL_DIR>/run_pipeline.py --case /input/case.json --out /app/output
```

常用变体：`--spec <path>`（spec 不在默认位置）、`--materials a.pdf b.csv`（材料没写进
case.json）、`--no-pdf`（只要 PNG）、`--quiet`。中间产物在 `/app/work`
（`materials_index.json` / `spec.json` / `model.json` / `verify_*.json` /
`coverage.json` / `export_*.json` / `compliance_*.json`）。

## Step 4 — 核对（只看三点）

1. `result.json` 的 `status` 是否 `complete`；`verification_report.fail`、
   `compliance_report.fail` 是否为 0。
2. 抽查 3 条 `data-evidence-quote`（或 `evidence_table.rows`）：引文真的在材料里逐字出现吗？
   箭头方向语义与几何一致吗？
3. `coverage_report.checks` 六方面是否 pass；`uncertainty` 里的每一条是否真的可以接受。

任一不满足 → 改 spec 里那条 → 重跑（整条管线 ~2 秒，重跑比手改 SVG 便宜）。

## 编辑已有 SVG（保源编辑）

```bash
python <SKILL_DIR>/run_pipeline.py --inspect /app/work/figure.svg   # 先列元素 id
```

在 spec 里写 `edits`，每条带 `reason`：

```json
{"edits": [{"op": "relabel_node", "id": "node-beta-catenin", "label": "β-catenin (CTNNB1)",
            "reason": "match the printed gene name"},
           {"op": "change_edge_type", "id": "edge-Frizzled_inhibits_complex",
            "type": "inhibits", "reason": "keep inhibition semantics"}]}
```

可用 op：`relabel_node` `set_node_type` `recolor_node` `change_edge_type`
`change_edge_label` `change_title` `relabel_keypoint` `change_enc_value`
`delete_element`。id 匹配容错（大小写/下划线/前缀/近似），找不到会列出候选 id。

**案例给的图不是本技能产出的**（没有 `node-*`/`edge-*` id）：用 `match` 写你在图上
看到的文字，脚本会定位到那个标签所在的 `<g>`；`relabel_node`/`change_title` 也有
兜底（组内第一个 `<text>`、全图最大字号）。这种情况 `result.json` 的 `uncertainty`
会写明「来源属性不可复核」，这是诚实的边界，不是失败。

```json
{"edits": [{"op": "relabel_node", "match": "PD-L1", "label": "PD-L1 (CD274)",
            "reason": "use the printed gene name"}]}
```

**结构性改动被设计为拒绝**（增删实体、反转方向、加关系、改数值→通道映射）：改
spec 的 `panels`/`entities`/`relations` 重新渲染，不要手改 SVG。报告会写明未改动
元素是否逐属性一致（`preserved.untouched_elements`）。

## 失败处置速查

| 情况 | 检测点 | 动作 |
|-|-|-|
| 材料读不出文字（扫描版 PDF） | `uncertainty` 里 `no_text` | 不编内容；按 `caption_only` 处理，或换 txt/图注，缺口如实进 `uncertainty` |
| 关系提不出引文 | 不画（`autofix_dropped`） | 找回原句，或放弃这条关系 |
| 方向未明 | `unknown` 虚线 + `?` | 不猜；写进 `uncertainty` |
| 同义词/缩写指同一实体 | 抽取判断 | 合成一个实体，`label` 用源文印法，等价关系进 `uncertainty` |
| 引文冲突 | 两条引文矛盾 | 画更具体那条，双方都进 `uncertainty` |
| 标签溢出 / 画布过高 | 自动：面板加高、节点换行、画布纵向增长，绝不裁剪；`verify` 报 `no_clipping` | 无明显报错就不用管 |
| caption_only 上图 | `caption_only_on_figure` fail | 移到 `caption_only` 重跑 |
| 数值与图元矛盾 | `encoding_value_monotonic` fail | 修 `value`/`baseline` 重跑 |
| 导出后端缺失 | `export_*.json.backends_tried` / `failures` | 自动降级 cairosvg→pymupdf→pillow→stdlib PDF+pdftoppm；全缺才 PNG 为 null 并标 partial |
| PNG/PDF 不合规 | `compliance.fail` | 换后端或调 dpi；缺项如实进 `result.json` |

## 边界（不做什么）

不做统计推断（p 值、显著性代算、模型拟合）；不做海报/封面/插画美化；**不画材料里
没有的东西**——无引文拒画是特性，不是失败。材料只支持三要素时，第四面板留空并写明，
而不是编一句话填上。

## 交付物

`/app/output/`：`result.json`（契约字段 + 来源 + 不确定性 + 修改记录 + 可复现哈希）、
`figure.svg` / `chart.svg`（分层、文字可编辑、每个元素带 `data-evidence-*`）、
`*_300dpi.png`、`*.pdf`、`model.json`、`spec.json`。同一 spec + 同一材料重复运行
产出**逐字节相同**的 SVG（无时间戳、无随机、无绝对路径）。
