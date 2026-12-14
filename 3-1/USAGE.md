# 使用与方法说明（biological-mechanism-pathway Skill）

本 Skill 让 Agent 从**真实来源材料**出发，可靠地生成或编辑可进论文/报告的生物机制图与
通路图（信号通路/调控网络/流程图，含区室层级、反馈环、分支、数据编码），并保留数据
图表（柱状/折线/散点/箱线/热图/多面板）能力。核心不是"画得漂亮"，而是"画得准、可回溯、
可编辑、可复核"。

## 1. 适用场景与触发

- 触发：任务要求从论文材料/机制段落/源数据表生成或编辑生物机制图、通路图、流程图，
  或要求用颜色/大小/线宽编码表达量、显著性、置信度、时间点等数据。
- 不触发：统计方法选择与显著性检验本身是否成立（由数据分析方向负责）、实验方案设计、
  论文写作与版式美化、海报/封面版式、艺术插画；不代画来源里不存在的实体、关系或数值。

## 2. 依赖与环境

- Python 3，`numpy`、`matplotlib` 必需（数据图表与 PDF/PNG 导出）。
- 可选：`Pillow`（PNG 检查/兜底）、`cairosvg`（SVG 直出 PDF）、`pypdf`/`PyPDF2`/
  `fitz`（PDF 文本抽取）、`openpyxl`（Excel）、`pdftotext`（PDF 表格抽取，最可靠）。
- 中文：自动查找系统 CJK 字体（Noto Sans CJK SC / Source Han Sans / WenQuanYi /
  Microsoft YaHei 等）；缺字体时中文渲染可能出方框，会写进 uncertainty，不静默。
- 自查：`python scripts/check_env.py --out env_report.json`。

## 3. 目录结构与文件

```
SKILL.md                 Skill 本体：单一路径（四步）+ 抽取规则 + 红线 + 失败处置
USAGE.md                 本文件（使用与方法说明）
INNOVATION.md            创新点与证据（结构化中间表示 / 回读自检 / 边界与价值）
GITHUB_URL.txt           作品公开链接（第一行），提交前替换为真实链接
symbols/symbols.json     示意图符号语法（关系类型/方向/色板/字号）
assets/styles.json       数据图表样式预设（journal/single_column/double_column/minimal）
scripts/
  run_pipeline.py        ★ 一键入口：spec → 校验 → 渲染 → 回读核对 → 导出 PNG+PDF →
                         可编辑性回路证明 → 拼 result.json → check_result
  parse_sources.py       材料 → 逐字文本索引（含定位/sha256）+ PDF 页面渲染供视觉审图
  parse_tables.py        材料中的表格 → 干净 CSV + 单元格 provenance（PDF/Excel/文本）
  draft_spec.py          预算兜底：从语料保守挖掘实体/关系草稿（带 _draft 标记，须审校）
  model_check.py         示意图画前校验（model.json，含生物区室/关系校验）
  make_schematic.py      model.json → 分层可编辑 SVG（带 data-evidence-*；含区室带
                         布局、跨膜受体落膜线、基因名斜体）
  verify_svg.py          示意图回读核对（语义/几何/覆盖/区室归属/篡改检测）
  edit_svg.py            已有 SVG 的 source-preserving 局部编辑
  prove_editability.py   可编辑性回路证明（改标签+改填充→再导出→像素差）
  export_svg.py          SVG → 300dpi PNG + 矢量 PDF（后端降级链 + 合规检查）
  fig_common.py          数据图表共享库（字体/样式/色板/id/路径解析）
  chart_check.py         数据图表画前校验（chart_spec.json）
  make_chart.py          chart_spec.json → SVG+PDF+PNG+chart_provenance.json（双向索引
                         cell_to_marks/mark_to_cells + SVG data-* 溯源属性）
  verify_chart.py        数据图表回读核对（图元双射/图例/单位/误差/显著性/乱码/导出/
                         柱高几何 read-back/PNG·PDF 尺寸纵横比/双向索引一致性）
  audit_source.py        读回真实源文件，逐格核对 sha256 与图元列/行/raw/value
  update_chart.py        数据图表 source-preserving 单格编辑 + revision 局部性证明
  legend_check.py        数据表分类 ↔ 图例项逐项 diff
  check_env.py           运行环境/依赖/字体诊断
  check_result.py        result.json 契约校验
  self_test.py           金标准回归：跑 5 个内置示例完整链路，输出 pass/warn/fail 矩阵
references/              模式与清单（model-schema / output-schema / symbol-conventions /
                         export-compliance / fonts / scenario-playbooks / bio-naming /
                         data-encoding / chart-schema / chart-checklist）
RUBRIC_MAPPING.md        评分维度 → 实现证据逐格映射 + 基础 Agent 失败模式与硬对策
examples/                最小调用示例（wnt-canonical / rtk-mapk / data-encoding /
                         technical-route / source-value-chart）
```

## 4. 完整调用流程（单一路径，四步）

1. **读输入**：读 `/input/case.json` + `task.md`，确认 case_id、材料、`figure_format`、
   `output_contract`。
2. **解析材料**（含 PDF/表格时）：
   `python scripts/run_pipeline.py --case /input/case.json --work /app/work
   --output /app/output --materials <材料>` → 生成 `materials_index.json`（含
   `rendered_pages` 渲染页）+ 保底 `result.json`。**打开渲染页看图**（箭头方向/区室/
   支路/反馈环），写入 model.json 的 `visual_review`。
3. **写 spec（Agent 唯一判断步骤）**：在 `/app/work` 写 `model.json`（机制/通路图）或
   `chart_spec.json`（数据图表），抽取规则见 SKILL.md「抽取规则」。
4. **跑一次 + 核对**：`python scripts/run_pipeline.py --case /input/case.json
   --work /app/work --output /app/output` → 自动完成校验、渲染、回读核对、导出、
   result.json、check_result；看 `summary` 判断成功与否，失败按 SKILL.md 失败表修 spec
   重跑（幂等）。

图表单格改数走 `update_chart.py`（source-preserving）；数据在 PDF/文本表格里先
`parse_tables.py` 提取成 CSV。

## 5. 关键方法

- **图元→来源双向映射**：数据图表每个图元带 gid，`chart_provenance.json` 记录
  源列/行/值 + 源文件 sha256；示意图每个元素带 `data-evidence-quote/-locator/-source`。
  评审人可从图回溯到数据/引文，也可从数据定位到图元。
- **回读核对**：渲染后把 SVG 读回，逐项检查（图元双射、图例双射、误差语义、显著性
  引用、箭头几何落在语义目标一侧、无乱码/方框），fail=0 才交付——防"画得像但不准"。
- **样式规则化**：样式是 `assets/styles.json` 的命名预设，不是一次性手工调整；换期刊
  模板 = 改 `style` 键重渲染。
- **可编辑源 + 合规导出**：SVG 文字保持 `<text>`（`svg.fonttype=none`），PDF 嵌入
  TrueType（`fonttype=42`），PNG ≥300dpi 白底 RGB。
- **生物机制/通路专用**：`compartments` 表达区室带（细胞外/膜/胞质/核），跨膜受体
  落在膜线上；`recruits`（募集）、`modifies`（P/Ub 磷酸化/泛素化）、`transports`
  （转运/易位跨区室）区分调控语义；基因名斜体、蛋白名正体（`bio-naming.md`）。
- **图例与数据编码**：颜色/大小/线宽编码数据时写 `size_encoding`、`entity.size_value`、
  `entity.color`、`relation.stroke_width` 与 `legend_extra`；渲染写 `data-value` 等溯源
  属性，`verify_svg.py` 回读核对图例、图面、数据三者一致（`data-encoding.md`）。

## 6. 适用边界与失败处理

- 数值/关系只来自来源材料；无来源拒画（示意图 `relation_no_evidence`）或不补造
  （图表数据缺值显式跳过并记 uncertainty）。
- 材料读不了 / 依赖缺失 / 导出后端全挂 → result.json 标 `partial`/`failed_*` + 原因，
  保底 result.json 先落盘，绝不编造软件状态或科学数据。
- 失败处置速查见 SKILL.md 末尾表格。

## 7. 复现与核验

- 每个案例返回结构化 `result.json`（case_id + 契约字段 + status + sources +
  uncertainty + change_records + null_reasons）。
- 他人/Agent 按本文件 + `examples/` 的输入可独立重跑出同一张图；源数据 sha256 与
  脚本确定性的渲染保证可复现。
- **金标准自检**：`python scripts/self_test.py --out self_test_report.json` 跑全部
  5 个内置示例的完整链路，fail=0 才通过；这是回归基线，也是"改动没退化"的机器可读证据。
