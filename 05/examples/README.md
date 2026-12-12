# 最小调用示例

本目录演示两条路由的完整调用：**机制图/图形摘要**（`wnt-abstract/`）与**数据图表**
（`data-chart/`）。**所有内容都是示意示例，不是正式案例结果**——要点/关系/数值的
引文来自各示例材料的逐字句子，便于独立复核溯源逻辑。

## 路由 A：机制图 / 图形摘要（wnt-abstract）

```bash
SK=/skills/weekly-skill
cd wnt-abstract

# 0. 探测输入类型，选路由
python $SK/scripts/env_and_input_probe.py --input material.txt --out probe.json

# 1. 解析材料（生成 materials_index.json，带逐字文本与定位）
python $SK/scripts/parse_sources.py --input material.txt --out materials_index.json

# 2. Agent 亲自抽取 Q/M/R/C 面板→要点 + 实体/关系 + 数据编码 → model.json
#    （本示例已给出结果文件）

# 3. 画前校验（格式）+ 六要素覆盖闸门（补全度）
python $SK/scripts/model_check.py model.json
python $SK/scripts/coverage_gate.py model.json --out coverage.json

# 4. 渲染分层 SVG
python $SK/scripts/make_abstract.py model.json -o figure.svg --report layout.json

# 5. 回读核对（panel 覆盖 + 箭头方向 + 数据单调性 + 篡改检测）
python $SK/scripts/verify_abstract.py model.json figure.svg --out verify.json

# 6. 导出 + 合规复核
python $SK/scripts/export_svg.py figure.svg -o . --pdf --report export_report.json
python $SK/scripts/compliance.py figure.svg --dir . --out compliance.json
```

## 路由 B：数据图表（data-chart）

```bash
SK=/skills/weekly-skill
cd data-chart

# 0. 探测（识别 data_table）
python $SK/scripts/env_and_input_probe.py --input data.csv --out probe.json

# 1. 解析数据表（产出 table_rows，供 Agent 逐行取逐字引文）
python $SK/scripts/parse_sources.py --input data.csv --out materials_index.json

# 2. Agent 亲自抽取每个点的 value + value_label + evidence.quote → chart-spec.json
#    （本示例已给出结果文件；结构见 templates/chart-spec.template.json）

# 3. 渲染 + 内建单调性自检
python $SK/scripts/render_data_chart.py chart-spec.json \
  -o chart.svg --report chart_report.json

# 4. 导出 + 合规复核
python $SK/scripts/export_svg.py chart.svg -o . --pdf --report export_report.json
python $SK/scripts/compliance.py chart.svg --dir . --out compliance.json
```

## 一键自测

```bash
python /skills/weekly-skill/tests/run_self_test.py
```

跑通两条路由并断言所有 gate 全绿，产出 `tests/selftest-report.json`。自测用的是
真实脚本（非重实现），通过即证明脚本在本运行环境可执行。

## 示意输出

- `wnt-abstract/model.json` — Q/M/R/C 四 panel + 实体/关系 + bar_height 数据编码
  模型，每条带逐字 quote + locator。
- `wnt-abstract/figure.svg` — 分层可编辑 SVG 主源（`layer-panels` / `layer-flow` /
  `layer-nodes` / `layer-edges` / `layer-keypoints` / `layer-encoding` /
  `layer-annotations` / `layer-legend`），每个元素带 `data-evidence-*`。
- `wnt-abstract/verify.json` — 回读核对结果（pass/fail/warn）。
- `data-chart/chart-spec.json` — 柱状图规格（3 分类 1 系列，带误差棒与显著性）。
- `data-chart/` 运行后生成 `chart.svg` + `chart_report.json`（含柱高单调性自检）。
- `figure_300dpi.png` 与 `figure.pdf`、`chart_300dpi.png` 与 `chart.pdf` 是运行
  `export_svg.py` 后**生成**的导出件，不在 Skill 资源中提交（Skill 资源仅限
  UTF-8 文本文件）；提交时按需本地生成。

## 示例覆盖的图形摘要要素

- **Q/M/R/C 四段**：Research Question → Method → Core Results → Conclusion，
  从上到下按阅读顺序堆叠，面板间有向下流箭头。
- **要点分层**：每段一个 `keypoints`（逐字引文上句）；示例未用 `caption_only`
  （真实案例应把 p 值、n、货号等细节放这里，验证器会拒绝误上图）。
- **机制图**：Wnt3a binds Frizzled / LRP5/6（实线无标记）；Wnt3a inhibits
  destruction complex（实线 + 末端垂直杠）；destruction complex modifies
  β-catenin（"P" + 三角箭头）；β-catenin activates TCF/LEF（三角箭头）。
- **数据编码**：β-catenin 蛋白水平按 `bar_height` 通道编码，0/6/24 h 的横条长
  度与 3.3% / 58.2% / 104.6% 单调一致，`value_label` 保留逐字百分号。
- **数据图表**：`data-chart` 的 viability 三分类柱状图，柱高随 12.6% / 58.2% /
  100.0% 单调一致，误差棒 + 显著性括号带引文。
- **条件标签**：`n = 3, mean; HEK293T cells` 作为 annotation 画出，带引文。

## 数据图例映射（图表案例的范围内部分）

本技能不负责统计图表的数值计算（p 值、显著性推断只标来源已有的标记），但"图例↔
数据映射一致"在范围内。用 `legend_check.py` 检测数据表分类与图例项是否逐项对应：

```bash
python /skills/weekly-skill/scripts/legend_check.py \
  --data data.csv --legend legend.json \
  --out /app/work/legend_mapping.json --svg-out /app/output/legend_strip.svg \
  --title "Response by treatment (illustrative)"
```

示意输出 `legend_mapping.json` 的 `missing_in_legend` / `extra_in_legend` /
`color_collisions` 逐项列出差异；同时仍产出可编辑图例条 SVG。数据表更新后重跑
即重绘图例。
