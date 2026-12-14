---
name: biological-mechanism-pathway
description: Create or edit publication-ready biological mechanism and pathway diagrams as traceable, editable SVG with verified semantics, plus 300-dpi PNG and vector PDF. Extracts biological entities (genes, proteins, complexes, cell types, subcellular compartments), interactions (activation, inhibition, binding, phosphorylation, ubiquitination, recruitment, transport), pathway direction and topology (receptor–membrane–cytoplasm–nucleus, branches, feedback loops), and data encodings (node color/size, line width → expression, significance, confidence, timepoint) into an evidence-quoted model.json; renders layered SVG; reads the drawing back to verify arrow direction, bar=inhibition, compartment placement, gene/protein italics, legend consistency and data encodings; exports editable SVG + 300-dpi PNG + embedded-font PDF. Use when the task is to draw or edit a biological mechanism, signaling pathway, regulatory network, or a figure whose color/size/line-width encode biological data, and scientific correctness of entity names, interaction types, direction, compartments, legend and editability matters. Do NOT use for statistical method selection or significance computation itself, poster/cover layout, or artistic illustration.
---

# 生物机制图与通路图：可溯源、可编辑、可复核

目标：交付一张机制陈述可被逐条核验的生物图——实体类别画对（基因/蛋白/复合物/
细胞类型/区室），相互作用语义画准（激活/抑制/结合/修饰/转运），方向与区室层级正确，
颜色/大小/线宽编码的数据有图例且回溯到源；同时交付可编辑 SVG 主源 + 300dpi PNG +
嵌入字体 PDF。判断（实体、关系、方向、区室、数据映射）由你**读材料后亲自完成**；
其余确定性工作全部由 `scripts/run_pipeline.py` 一条命令完成。

评测 Agent 只有 **64 次请求 / 900 秒** 预算。因此本 Skill 是**单一路径、四步**，
无分叉、无多路由：你只做「读材料 → 写 spec → 跑一次 → 核对」，不手动编排脚本。

先读 `/input/case.json` 与 `task.md`，**以真实文件为准，不要按记忆或标签假设材料内容**。

## 唯一流程（四步）

### Step 1 读输入，确认交付物

读 `/input/case.json`（`case_id`、`materials`、`constraints.figure_format`、
`output_contract`）与 `task.md`。判断本案例交付的是**机制/通路图**还是**数据图表**，
以及 `output_contract` 要求哪些字段。保底 `result.json` 由入口脚本自动写，不必手动。

### Step 2 解析材料（带定位原文 + 渲染页面供看图）

材料含 PDF 或表格时，先解析出带页/行定位的文本索引，**并把 PDF 页面渲染成 PNG**：

```bash
python /skills/weekly-skill/scripts/run_pipeline.py \
  --case /input/case.json --work /app/work --output /app/output \
  --materials <材料文件或目录>
```

产出 `/app/work/materials_index.json`（每文件 sha256 + 分页/分节段落 + 图表题注 +
`rendered_pages` 渲染页清单）与 `/app/work/rendered_pages/*.png`，并落好保底
`result.json`。引文**逐字复制**（只修 PDF 换行），定位 = 文件 + 页/节/行。

**必须视觉审图（关键）**：图注只能定位图，**不能**确定箭头方向、区室、支路、反馈环。
对机制来源的 PDF/图片，打开 `rendered_pages/*.png` 逐页看：配体/受体/胞内/核的层级、
每条箭头的真实方向与端点（激活/抑制/结合/修饰/转运）、是否分叉、有无回弧。把你看到
的写进 model.json 的 `visual_review`（每项：`page`、`figure`、`findings`、`quote`）。
正文与图冲突时以图为准（图是机制图的直接依据），冲突记 `uncertainty`。

### Step 3 写 spec（你唯一需要判断的步骤）

在 `/app/work` 写**一个** spec 文件（二选一，不是分叉流程）：

- **机制/通路图 → `model.json`**：实体 + 关系 + 区室 + 数据编码，规则见下方「抽取规则」。
- **数据图表 → `chart_spec.json`**：`data.columns` 列映射（x/series/y/err/n）、`axes`
  标签+单位、`error_kind` 误差语义、`significance` 只标真实比较、`n` 样本量。
  数值只来自源表（CSV/TSV/JSON/XLSX，或 `parse_tables.py` 从 PDF 提表），不补造、
  不四舍五入、不换算单位。

**预算兜底（可选）**：`draft_spec.py` 从已解析语料保守挖掘实体/关系草稿（全带逐字
引文 + `_draft` 标记）。用它**必须逐条审校**（删错边、修实体类型/区室、补主线）后才
交付；预算耗尽时它可作为「如实声明为未审校草稿」的兜底，不是静默成功。

```bash
python /skills/weekly-skill/scripts/draft_spec.py \
  --parsed /app/work/materials_index.json --out /app/work/model_draft.json
```

### Step 4 跑一次，核对

```bash
python /skills/weekly-skill/scripts/run_pipeline.py \
  --case /input/case.json --work /app/work --output /app/output
```

一条命令自动完成：**画前校验 → 渲染分层 SVG → 回读核对 → 导出 PNG+PDF →
可编辑性回路证明 → 拼 result.json → check_result**。看打印的 `summary`：

- `status=complete` 且 `verify fail=0` → 成功，交付 `/app/output`。
- 否则按「失败处置」表修 spec 重跑（脚本幂等，可反复跑）。
- 案例要求**编辑已有 SVG**：改写 model.json / chart_spec.json 重渲染即可（见「编辑」）。
- `editability_proof.json`：在副本上「改标签+改填充→再导出→像素差」的回路证明，
  佐证 SVG 是真实 `<text>` + 可再导出（对应红线「不交栅格冒充可编辑」）。

## 抽取规则（写 model.json 的硬判据）

**实体**：`id`（`[A-Za-z0-9_-]{1,64}`）、`label`（源文印刷名）、`type`（功能副标）、
`compartment`（区室 id）、`evidence`（`quote` 逐字 + `locator` + `source`）。
基因/RNA `type:"gene"/"mrna"`（渲染自动斜体），蛋白正体；受体 `type:"receptor"`
（落膜上）、转录因子 `type:"transcription_factor"`（核）、配体 `type:"ligand"`
（细胞外）；复合物 = `groups` + `contains` 关系，家族成员源文未区分不擅自拆；
细胞类型 `type:"cell_type"` 不与蛋白同色混用。同义词/缩写合并为单实体（等价进
`uncertainty`）。

**关系**：`from`/`to` 编码**语句语义**（"A inhibits B" ⇒ from=A, to=B），非布局提示；
`type` 10 种（`activates`/`inhibits`/`binds`/`modifies`/`transports`/`recruits`/
`indirect`/`precedes`/`contains`/`parallels`）；`direction` ∈ `A_to_B`/`B_to_A`/
`bidirectional`/`unknown`；`evidence.quote` **必填**（缺 = 拒画）。促进=`activates`、
抑制=`inhibits`、结合=`binds`、磷酸化=`modifies`(label `P`)、泛素化=`modifies`(label
`Ub`)、募集=`recruits`、转运/易位=`transports`、时序=`precedes`。方向未明 = `unknown`
（虚线 + `?`），**绝不靠合理性猜**。

**区室与拓扑**：有区室写 `compartments`（`extracellular`/`plasma_membrane`/
`cytoplasm`/`nucleus`…）；跨膜受体 `compartment:"plasma_membrane"`（画在膜线上，绝不
画进胞质/胞外）；转录因子与基因在核；转运箭头自然跨区室；反馈环用指回上游的关系表达
（`cycle_in_rank_graph` 如实带出，不静默）。

**数据编码**：颜色/大小/线宽编码数据时，写 `size_encoding`、`entity.size_value`、
`entity.color`、`relation.stroke_width` 与 `legend_extra`（每条说明编码含义）。数值
只来自源表/源文；图例、图面、源数据三者必须一致（`verify_svg` 的
`data_encoding_consistency` 硬校验）。

## 红线（脚本强制，非自律）

1. 关系无逐字引文拒画（`model_check` error `relation_no_evidence`）。
2. `from`/`to` 编码语义而非布局；方向未明 = `unknown`，不猜。
3. 实体类别不混用：基因/RNA 斜体、蛋白正体、复合物 groups+contains、区室不串位。
4. 图上不得出现 model.json / chart_spec.json 之外的实体、数值（篡改检测）。
5. 数据编码必须有图例，且图例↔图面↔数据一致。
6. 数值只来自源表/源文，不补造、不四舍五入、不换算单位。

## 编辑已有 SVG（source-preserving）

局部改（标签/颜色/边类型/删无依赖元素）→ 写 edits JSON 跑 `edit_svg.py`（每 op 带
reason，报告证明未动元素逐属性不变）；改边类型同步 model.json 的 `type` 再重跑
verify+导出。结构改动（加删实体/关系、翻转方向）→ 改 model.json 重渲染，不手改 SVG。
外来 SVG（无 data 属性）→ 从源材料重建 model 重渲染。图表单格编辑 → `update_chart.py`
改一格重渲染，产出 `revision_check.json` 证明只有该格挂接的图元动了。

## 失败处置速查

| 情况 | 检测 | 动作 |
|-|-|-|
| 材料/案例读不了 | Step 1/2 | 保底已落，`null_reasons`/`uncertainty` 点名文件 |
| 关系无引文 | model_check `relation_no_evidence` | 砍掉或找到引文，绝不无引文画 |
| 方向未明 | 抽取判断 | `unknown` + uncertainty，不猜 |
| 同名基因/蛋白歧义 | 抽取判断 | 按源文语境定归属；定不了记 uncertainty |
| 输入数据与图矛盾 | verify `data_encoding_consistency` | 以源表为准重渲染，矛盾进 uncertainty |
| 字体缺失 | check_env `cjk_font=null` | 记 uncertainty；SVG 文字仍正确，不谎报嵌入 |
| 图例不一致 | verify `legend_extra_coverage` | 补 `legend_extra` 重渲染 |
| 导出失败 | export 报告 | 自动降级 cairosvg→matplotlib→PIL；全挂则 PNG 兜底、PDF null + 原因 |
| verify 不过 | verify exit 1 | 修 spec 循环；如实报 fails，不手补 SVG 骗过检查 |

## 金标准自检（每案例结束前，可选）

```bash
python /skills/weekly-skill/scripts/self_test.py --out /app/work/self_test_report.json
```

跑 5 个内置示例完整链路（生物拓扑 + 区室 + 反馈环 + 数据编码 + 图表单格编辑）+
可编辑性回路证明，fail=0 才算过。它既是回归基线，也是增益可验证性与题集的机器可读
证据。**评分维度 → 实现证据的逐格映射、基础 Agent 高频失败模式与硬对策见
`RUBRIC_MAPPING.md`**。

## 适用边界与示例

适用：材料 → 生物机制/信号通路/调控网络/流程图（区室层级、反馈环、分支、数据编码）
的生成与编辑；源数据表 → 图表；已有 SVG 的 source-preserving 编辑。不适用：统计方法
选择与显著性检验本身、实验方案、论文写作与版式美化；**不代画源材料里不存在的实体、
关系或数值**——无来源拒画是特性不是失败。

最小调用示例（均标注为示例，非正式案例结果）：`examples/wnt-canonical/`（区室+反馈环）、
`examples/rtk-mapk/`（受体跨膜通路）、`examples/data-encoding/`（节点大小=表达量、颜色=
上/下调、线宽=强度）、`examples/source-value-chart/`（数据图表）、
`examples/technical-route/`（阶段组 + precedes）。
