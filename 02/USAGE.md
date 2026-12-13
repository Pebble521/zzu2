# 使用与方法说明（scientific-figure Skill）

本 Skill 让 Agent 从**真实来源材料**出发，可靠地生成或编辑可进论文/报告的科学图稿：
数据图表（柱状图/折线图/散点图/箱线图/热图/多面板）与示意图（机制图/通路链/流程图/
装置结构/技术路线/结构包含）。核心不是"画得漂亮"，而是"画得准、可回溯、可编辑、可复核"。

## 1. 适用场景与触发

- 触发：任务要求从源数据表/统计结果/论文材料生成或编辑上述图稿。
- 不触发：统计方法选择与显著性检验本身是否成立（由数据分析方向负责）、海报/封面版式、
  艺术插画；不代画来源里不存在的数值或关系。

## 2. 依赖与环境

- Python 3，`numpy`、`matplotlib` 必需（数据图表与 PDF/PNG 导出）。
- 可选：`Pillow`（PNG 检查/兜底）、`cairosvg`（SVG 直出 PDF）、`pypdf`/`PyPDF2`/
  `fitz`（PDF 文本抽取）、`openpyxl`（Excel）、`pdftotext`（PDF 表格抽取，最可靠）。
- 中文：自动查找系统 CJK 字体（Noto Sans CJK SC / Source Han Sans / WenQuanYi /
  Microsoft YaHei 等）；缺字体时中文渲染可能出方框，会写进 uncertainty，不静默。
- 自查：`python scripts/check_env.py --out env_report.json`。

## 3. 目录结构与文件

```
SKILL.md                 Skill 本体：分链路由 + 全流程 + 红线 + 失败处置
USAGE.md                 本文件（使用与方法说明）
INNOVATION.md            创新点与证据（结构化中间表示 / 回读自检 / 边界与价值）
GITHUB_URL.txt           作品公开链接（第一行），提交前替换为真实链接
symbols/symbols.json     示意图符号语法（关系类型/方向/色板/字号）
assets/styles.json       数据图表样式预设（journal/single_column/double_column/minimal）
run.py                   单命令入口：prepare / build / lookup 三个子命令串起确定性链路
scripts/
  parse_sources.py       材料 → 逐字文本索引（含定位/sha256）
  parse_tables.py        材料中的表格 → 干净 CSV + 单元格 provenance（PDF/Excel/文本）
  model_check.py         示意图画前校验（model.json，含生物区室/关系校验）
  make_schematic.py      model.json → 分层可编辑 SVG（带 data-evidence-*；含区室带
                         布局、跨膜受体落膜线、基因名斜体）
  verify_svg.py          示意图回读核对（语义/几何/覆盖/区室归属/篡改检测）
  edit_svg.py            已有 SVG 的 source-preserving 局部编辑
  export_svg.py          SVG → 300dpi PNG + 矢量 PDF（后端降级链 + 合规检查）
  fig_common.py          数据图表共享库（字体/样式/色板/id/路径解析）
  chart_check.py         数据图表画前校验（chart_spec.json）
  make_chart.py          chart_spec.json → SVG+PDF+PNG+chart_provenance.json（双向索引
                         cell_to_marks/mark_to_cells + SVG data-* 溯源属性 + 自包含
                         可重跑包 plot_chart.py/fig_common.py/chart_spec.json/数据）
  verify_chart.py        数据图表回读核对（图元双射/图例/单位/误差/显著性/乱码/导出/
                         柱高+误差棒 stem 几何 read-back/PNG·PDF 尺寸纵横比/双向索引
                         一致性/design audit/确定性重渲染）
  audit_source.py        读回真实源文件，逐格核对 sha256 与图元列/行/raw/value
  update_chart.py        数据图表 source-preserving 单格编辑 + revision 局部性证明
  legend_check.py        数据表分类 ↔ 图例项逐项 diff
  check_env.py           运行环境/依赖/字体诊断
  init_result.py         result.json 保底脚手架
  check_result.py        result.json 契约校验
  self_test.py           金标准回归：跑 4 个内置示例完整链路，输出 pass/warn/fail 矩阵
references/              模式与清单（chart-schema / chart-checklist / model-schema /
                         output-schema / symbol-conventions / export-compliance /
                         fonts / scenario-playbooks / bio-naming）
examples/                最小调用示例（source-value-chart / wnt-canonical / rtk-mapk /
                         technical-route / chart-case）
```

## 4. 完整调用流程

### 数据图表（B 链）

快捷：`run.py prepare …` + `run.py build --chart …` 一条命令串起下面 1–4 步。
手动：1. `chart_check.py chart_spec.json` → 2. `make_chart.py chart_spec.json -o /app/output
   --report chart_provenance.json` → 3. `verify_chart.py --spec … --provenance … --svg …`
   → 4. `audit_source.py --spec … --provenance …`（读回源文件逐格核对）→ 5. 读 PNG 用
   眼睛核对六类检查点（`references/chart-checklist.md`）。单格改数走 `update_chart.py`
   （source-preserving + 字面格式拒绝）。数据在 PDF/文本表格里先 `parse_tables.py` 提取
   成 CSV。

### 示意图（A 链）

1. `parse_sources.py` → 2. Agent 写 relation_table/model.json → 3. `model_check.py`
   → 4. `make_schematic.py` → 5. `verify_svg.py` → 6. `export_svg.py --pdf`
   → 7. `check_result.py`。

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
  内置示例的完整链路，fail=0 才通过；这是回归基线，也是"改动没退化"的机器可读证据。
