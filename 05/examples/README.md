# 最小调用示例（示例，不是正式案例结果）

两组示例都只含**文本**资源（材料 + spec）。运行后会在你指定的目录里生成
SVG / PNG / PDF —— 那是运行产物，不在本仓库里。

## 1. 机制图 / 图形摘要示例

```bash
python run_pipeline.py --case examples/mechanism-example/case.json \
  --out /tmp/out-mech --work /tmp/work-mech
```

- `material.txt`：一段带 Q/M/R/C 与 Figure 3 图注的示例材料（示意用，非真实论文）。
- `spec.json`：紧凑写法（`points[].q` 引文、`"label|role"` 实体、`rows` 位置化数据行）。

预期：4 个面板（question/method/results/conclusion）、7 个实体、6 条关系（含 1 条
inhibition）、1 个 `bar_height` 数据编码 + 1 条条件标注；`figure.svg` +
`figure_300dpi.png` + `figure.pdf`；`result.json.status = "complete"`。

## 2. 数据图表示例

```bash
python run_pipeline.py --case examples/data-chart-example/case.json \
  --out /tmp/out-chart --work /tmp/work-chart
```

- `data.csv`：6 行真实单元格（2 组 × 3 个剂量，含 SD）。
- `spec.json`：`chart.data` 只声明「文件 + 列名」，数值由管线从 CSV 单元格读出。

预期：分组柱状图（2 系列 × 3 类别 + 误差棒 + 数值标签）、`chart.svg` +
`chart_300dpi.png` + `chart.pdf`；每个点带 `"Treatment=1 uM; Viability_pct=58.2"`
式引文与 `data.csv row 4` 定位。

## 3. 保源编辑示例

取上一步产出的 `figure.svg`，写一个 `edits` spec：

```json
{"edits": [{"op": "relabel_node", "id": "node-Wnt3a", "label": "Wnt3a (ligand)",
            "reason": "make the role explicit in the label"}]}
```

```bash
python run_pipeline.py --inspect /tmp/out-mech/figure.svg     # 列出可编辑元素 id
python run_pipeline.py --case examples/mechanism-example/case.json \
  --spec my-edits.json --materials /tmp/out-mech/figure.svg \
  --out /tmp/out-edit --work /tmp/work-edit
```

预期：`figure_edited.svg` 中只有目标元素变化，`edit_report.json` 里
`preserved.unexpectedly_changed` 为空。

> 以上均为**示意输出**，用于说明接口与完整流程，不代表任何正式案例的评分结果。
