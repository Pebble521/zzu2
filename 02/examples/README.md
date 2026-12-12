# 最小调用示例

本目录演示两类完整调用：数据图表（`source-value-chart/`）与示意图
（`wnt-canonical/`、`rtk-mapk/`、`technical-route/`）。**所有内容都是示意示例，
不是正式案例结果**——数据与引文来自各自的 `material.txt`，便于独立复核溯源逻辑。

## 1. 数据图表（source_value_chart）

见 `source-value-chart/README.md`。一次从 `data.csv` 到可编辑 SVG + 300dpi PNG +
矢量 PDF 的完整调用（柱状图 + 误差棒 + 显著性 + 样本量 + 中文标签）。

`chart-case/band_spec.json` 演示 `band` 图型（置信/包络区间，`y_low`/`y_high`）+ 
`data.where` 按列精确值筛行的最小调用。

## 2. 示意图（schematic）

两个示意示例，均走同一条 A 链（材料 → model.json → 分层 SVG → 300dpi PNG + 矢量 PDF）：

- `wnt-canonical/`：机制/通路基础——激活/抑制/结合/修饰 + 复合物包含。
- `rtk-mapk/`：机制/通路进阶——区室带（细胞外/质膜/胞质/核）、跨膜受体落在膜线上、
  `recruits` 募集、`transports` 转运跨区室、反馈环、基因名斜体 vs 蛋白名正体。

一次从材料到可编辑分层 SVG 主源 + 300dpi PNG + 矢量 PDF 的完整调用：

```bash
SK=/skills/weekly-skill

# 1. 解析材料（生成 materials_index.json，带逐字文本与定位）
python $SK/scripts/parse_sources.py --input material.txt \
  --out /app/work/materials_index.json

# 2. Agent 亲自抽取实体/关系表 → model.json（本示例已给出结果文件）

# 3. 画前校验
python $SK/scripts/model_check.py model.json

# 4. 渲染分层 SVG
python $SK/scripts/make_schematic.py model.json \
  -o figure.svg --report layout.json

# 5. 回读核对
python $SK/scripts/verify_svg.py model.json figure.svg --out verify.json

# 6. 导出
python $SK/scripts/export_svg.py figure.svg -o . --pdf --report export_report.json
```

## 示意输出

- `figure.svg` — 分层可编辑 SVG 主源，每个元素带 `data-evidence-*`（示意图）或
  `gid`（数据图表）。
- `figure_300dpi.png` / `figure_<dpi>dpi.png` — 渲染预览。
- `figure.pdf` — 矢量 PDF 导出件。
- `verify.json` / `verify_chart.json` — 回读核对结果（pass/fail/warn）。
- `chart_provenance.json` — 数据图表图元 → 源列/行/值的映射。
