# 最小调用示例

本目录演示两类完整调用：生物机制/通路图（`wnt-canonical/`、`rtk-mapk/`、
`data-encoding/`、`technical-route/`）与数据图表（`source-value-chart/`）。**所有内容
都是示意示例，不是正式案例结果**——数据与引文来自各自的 `material.txt`，便于独立复核
溯源逻辑。

## 一次完整调用（单一入口）

每个示例都只需**写一个 spec**，然后一条命令跑完「校验 → 渲染 → 回读核对 → 导出
PNG+PDF → 拼 result.json」：

```bash
SK=/skills/weekly-skill

# 机制/通路图：spec = model.json
python $SK/scripts/run_pipeline.py --case case.json --work /app/work \
  --output /app/output --materials material.txt

# 数据图表：spec = chart_spec.json（data.csv 与 spec 同目录，chart_spec 内 data.path 指向它）
python $SK/scripts/run_pipeline.py --case case.json --work /app/work \
  --output /app/output
```

`run_pipeline.py` 自动检测 work 目录里的 `model.json`（机制图）或 `chart_spec.json`
（图表），随后依次调用 `model_check`/`chart_check`、`make_schematic`/`make_chart`、
`verify_svg`/`verify_chart`、`audit_source`、`export_svg`、`check_result`，无需手动编排。

## 示例清单

- `wnt-canonical/`：机制基础——激活/抑制/结合/修饰 + 复合物包含（`material.txt` +
  `model.json`）。
- `rtk-mapk/`：机制进阶——区室带（细胞外/质膜/胞质/核）、跨膜受体落膜线、`recruits`
  募集、`transports` 跨区室、反馈环、基因名斜体 vs 蛋白名正体。
- `data-encoding/`：机制 + 数据编码——节点大小=表达量（`size_encoding` +
  `entity.size_value`）、颜色=上/下调（`entity.color`）、线宽=强度（`relation.stroke_width`）、
  `legend_extra` 图例逐条说明。
- `technical-route/`：技术路线——阶段组 + 里程碑 + `precedes`（含中文标签）。
- `source-value-chart/`：数据图表——柱状图 + 误差棒 + 显著性 + 样本量 + 中文标签，
  含 `chart_spec.json` + `data.csv`，见其 README。

## 示意输出

- `figure.svg` — 分层可编辑 SVG 主源，每个元素带 `data-evidence-*`（机制图）或 `gid`
  （数据图表）；带数据编码的节点另带 `data-value`。
- `figure_300dpi.png` — 300dpi 渲染预览。
- `figure.pdf` — 矢量 PDF 导出件（嵌入字体）。
- `verify.json` / `verify_chart.json` — 回读核对结果（pass/fail/warn）。
- `chart_provenance.json` — 数据图表图元 → 源列/行/值的双向映射。
- `result.json` — 镜像 output_contract 的最终结构化结果。
