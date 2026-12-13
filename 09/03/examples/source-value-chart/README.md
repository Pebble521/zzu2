# 数据图表最小调用示例（source_value_chart）

本示例演示从真实源数据表到可编辑 SVG + 300dpi PNG + 矢量 PDF 的完整链路。
**这是示意示例，不是正式案例结果**：数据来自 `data.csv`，来源说明见 `material.txt`。

## 调用方式

```bash
SK=/skills/weekly-skill
cd /app/work   # 或任何工作目录

# 1. 画前校验
python $SK/scripts/chart_check.py /path/to/chart_spec.json

# 2. 渲染（SVG + PDF + PNG + 图元→源数据 provenance）
python $SK/scripts/make_chart.py /path/to/chart_spec.json \
  -o /app/output --name figure --report /app/output/chart_provenance.json

# 3. 回读核对（fail=0 才算通过）
python $SK/scripts/verify_chart.py \
  --spec /path/to/chart_spec.json \
  --provenance /app/output/chart_provenance.json \
  --svg /app/output/figure.svg --out /app/work/verify_chart.json
```

`chart_spec.json` 里的 `data.path` 是相对路径，会按 spec 文件所在目录解析，所以上例
`cd` 到别处也能跑。

## 示例内容

- `data.csv` — 长表：处理 × 基因型 × 相对表达量 ± SEM，n = 6。
- `chart_spec.json` — 柱状图：`columns` 显式映射 x/series/y/err/n，`error_kind:"sem"`，
  显著性比较（对照 vs 药物，`**`），中文轴标签。
- `material.txt` — 数据来源说明（表 1），供溯源。

## 示意输出（运行后生成，均为示例）

- `figure.svg` — 可编辑 SVG（`<text>` 保留，每个柱子/误差棒/显著性括号带 `gid`）。
- `figure.pdf` — 矢量 PDF（嵌入字体）。
- `figure_300dpi.png` — 300 dpi 白底预览。
- `chart_provenance.json` — 每个图元 gid → 源列（`相对表达量`/`SEM`）、行号、值的映射。
- `verify_chart.json` — 回读核对（图元双射、图例双射、单位、误差棒、显著性、乱码、
  导出件）。

## 检查点覆盖

- 数据→图元：柱高 = `相对表达量` 列数值，误差棒 = `SEM` 列。
- 图例↔系列：野生型 / 敲除型 与数据系列双射。
- 轴标签 + 单位：`相对表达量（倍数）`。
- 误差语义：`error_kind:"sem"`；样本量 `n=6`。
- 中文标注：依赖系统 CJK 字体（无则记 uncertainty，见 `references/fonts.md`）。
