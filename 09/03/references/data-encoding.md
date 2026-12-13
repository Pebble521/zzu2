# 图例与数据编码规范（color / size / line width → data）

本文件是「生物机制图与通路图」方向第四优先级规则：把颜色、节点大小、线宽与分组形状
到表达量、显著性、置信度、时间点的映射**显式写进模型**，并保证图例、图面、数据三者
一致。渲染器只按模型字段画；判断映射语义是 Agent 的职责，依据逐条进 evidence/
uncertainty，映射本身进 `legend_extra`。

## 1. 通用原则

- **一条编码一条图例**：凡是用颜色、大小、线宽、形状编码的数据，都必须在
  `legend_extra` 里写一条 `{key, meaning}`（可带 `color` 色块或 `value`）。
- **数值可回溯**：节点大小编码的值来自 `entity.size_value`，渲染时写入 SVG 的
  `data-value` 属性；图例在 `size_encoding` 写清 field/unit/scale。
- **图例与图面自洽**：`verify_svg.py` 的 `data_encoding_consistency` 回读 SVG，核对
  每个节点的 `data-value` 与模型 `size_value`、显式 `color` 与 SVG fill 一致；不一致
  是 fail。`legend_extra_coverage` 核对每条图例项都出现在图面文字里。
- **不得无来源编码**：数值只来自源表/源文；没有数据就画统一尺寸/颜色，不虚构梯度。

## 2. 节点大小 → 表达量 / 丰度 / 拷贝数

在 `model.json` 顶层写 `size_encoding`：

```json
{
  "size_encoding": {
    "field": "mRNA expression",
    "unit": "FPKM",
    "scale": "area",
    "meaning": "node area ∝ mRNA expression (FPKM)"
  }
}
```

- `field` / `unit` / `meaning` 是图例文字与溯源元数据；`scale` 取 `area`（默认，
  节点面积∝值）或 `linear`（线性尺寸∝值）。
- 每个实体带 `size_value`（数值）。渲染器以全图最小值 `vmin` 为基准：最小值的节点
  保持文本自然大小，其余按 `sqrt(value/vmin)`（area）放大，因子夹在 [1.0, 2.5]，
  保证标签不溢出。
- 数值同时以 `data-value` 写入 SVG 节点，并在节点内显示数值本身（单位在图例）。
- 值必须来自源表（列/行/值 + sha256 进 provenance 或 evidence）；多分类与图例逐项
  对照可用 `legend_check.py`。

## 3. 节点颜色 → 分组 / 上/下调 / 时间点

- 单个实体显式配色用 `entity.color`（`#rrggbb`）。颜色语义写进 `legend_extra`：
  `{"key":"node color","color":"#fee2e2","meaning":"up-regulated (red)"}`。
- 若颜色编码的是连续值（如 log2FC 热梯度），在 `legend_extra` 写最小/最大色与中间
  语义，并保证图上每个节点的 `color` 来自同一配色方案；`verify_svg.py` 回读 fill
  与模型 `color` 逐项核对。
- 细胞类型 / 蛋白 / 基因 / 复合物等**不同实体类别**用不同配色时，颜色本身不承载
  数据，属于分组语义，仍应在图例说明（`legend_extra` 或组框标签）。

## 4. 线宽 → 效应强度 / 置信度 / 显著性

- 边宽用 `relation.stroke_width`（默认 2.0，夹在 [0.5, 6.0]）。语义写进
  `legend_extra`：`{"key":"line width","meaning":"effect strength / confidence"}`。
- 证据强度/不确定性的默认编码仍是箭头类型与虚线：`direct:false` 或
  `direction:"unknown"` 画虚线，`indirect` 画虚线箭头；线宽编码是**额外**的数据
  通道，不与证据强度混用。两者同时存在时，图例分别说明。

## 5. 显著性 / 置信度标注

- 显著性只标真实比较过的组对；标注文字（如 `P<0.01`、`ns`）逐字来自源文，不自行
  计算显著性。比较关系在 model 里用 `legend_extra` 或边的 `label` 说明。
- 置信度/不确定性用 `direction:"unknown"`（虚线 + `?`）与 `uncertainty` 记录，不
  用颜色或线宽"暗示"已确认的结论。

## 6. 一致性自查清单

- [ ] 每种编码（颜色/大小/线宽/形状）都在 `legend_extra` 有一条图例吗？
- [ ] `size_encoding` 的 field/unit/scale 写清了吗？`size_value` 有源表/源文依据吗？
- [ ] 显式 `entity.color` 的语义在图例里有说明吗？
- [ ] `relation.stroke_width` 的语义在图例里有说明吗？
- [ ] `verify_svg.py` 的 `data_encoding_consistency` 与 `legend_extra_coverage`
      都是 pass（无 fail）吗？
- [ ] 图例、图面颜色/大小/线宽、源数据三者一致吗？
