# 数据图表模式（chart_spec.json / data.csv / chart_provenance.json）

chart_spec.json 是数据图表的唯一事实源（对应示意图的 model.json）。Agent 从来源
材料抽取数据与图面约束后写 spec；脚本（chart_check / make_chart / verify_chart）
负责校验、渲染与回读核对。图上每个图元都带 `gid`，指向 chart_provenance.json 里
的源列、行号、行标签与数值——从图回溯到数据、从数据定位到图元。

## 1. 顶层字段

| 字段 | 类型 | 必需 | 含义 |
|-|-|-|-|
| `chart_type` | string | yes | `bar` / `line` / `scatter` / `box` / `heatmap` / `band` / `multi` |
| `title` | string | 建议 | 图标题 |
| `figure_label` | string | 可选 | 如 "Figure 2b" |
| `data` | object | yes | 见 §2 |
| `axes` | object | 建议 | `x_label`/`x_unit`/`y_label`/`y_unit`/`y_scale` |
| `style` | string/object | 可选 | `assets/styles.json` 的键（`journal` 等）、路径或内联覆盖 |
| `palette` | array | 可选 | 显式色值，覆盖样式的 palette |
| `error_kind` | string | 可选 | 误差棒语义标签：`sd`/`sem`/`ci`/`range`/`iqr`/`none` |
| `significance` | array | 可选 | `{x1,x2,y,label[,series]}`，x1/x2 必须是数据里的 x 分类 |
| `show_sample_size` | bool | 可选 | 要求展示样本量；需 data.columns.n 已映射 |
| `colormap` | string | 可选 | heatmap 用，如 `RdBu_r` |
| `colorbar` | object | 可选 | heatmap 色条 `{label}` |
| `vmin`/`vmax` | number | 可选 | heatmap 色阶范围 |
| `value_format` | string | 可选 | heatmap 单元格数字格式，如 `.2g` |
| `layout` / `panels` | object/array | multi 用 | `layout:{ncols,nrows}`，panels 为子 spec 数组 |

## 2. data（源数据映射）

```json
{
  "path": "data.csv",
  "format": "long",
  "columns": {"x": "处理", "series": "基因型", "y": "相对表达量",
              "err": "SEM", "n": "n"},
  "source_label": "Table 2"
}
```

- `path`：CSV/TSV/JSON/XLSX；相对路径按 spec 文件所在目录解析。也可用 `inline`
  直接内嵌行（仅示例/测试用，正式交付必须指向真实源文件）。
- `format`：
  - `long`：一列一个语义，`columns.x/series/y/err/n` 显式映射（推荐，最可溯源）。
  - `wide`：首列为 x，其余列为各系列值；`<series>_err/_sd/_sem/_se/_ci/_error`
    后缀列自动当作该系列误差列。
  - `matrix`（heatmap）：`columns.row_label` 为行标签列，其余列为列标签。
- `err` = 对称误差；`err_lower`/`err_upper` = 非对称误差（优先）。二者都给出时
  用非对称。
- `band` 图型额外用 `columns.y_low`/`columns.y_high` 两列作为包络下/上界（如置信区间
  或范围带）；缺这两列时 `band` 退化为普通折线，chart_check 给出 warn。
- `where`：可选对象，按列精确值在画前筛行，如 `"where": {"group": "drug"}`；匹配的是
  源单元格原始文本，行定位（row_index/row_id）仍指回原始源表行。
- 每个数据行生成一条 record，含 `row_index`（0 起）、`row_id`、`source_column`，
  全部写进 provenance；数值为空的记录被跳过（但不影响其它行）。

## 3. chart_provenance.json（make_chart.py 产出）

```json
{
  "chart_type": "bar",
  "sources": [{"path": ".../data.csv", "sha256": "...", "source_label": "Table 2"}],
  "axes": {"x_label": "处理", "y_label": "相对表达量（倍数）"},
  "series": ["野生型", "敲除型"],
  "x_levels": ["对照", "药物"],
  "glyphs": [
    {"gid": "p0_bar_野生型_对照", "kind": "bar", "series": "野生型", "x": "对照",
     "value": 1.0, "err": 0.1, "err_lo": 0.1, "err_hi": 0.1, "n": 6,
     "source_column": "相对表达量", "row_index": 0, "row_id": "row2"}
  ],
  "n_glyphs": 4,
  "font": {"cjk_font": "Noto Sans SC", "svg_fonttype": "none (text kept editable)",
            "pdf_fonttype": 42},
  "outputs": {"svg": "...", "pdf": "...", "png": "..."}
}
```

- 每个数据值对应一个 `kind: bar|point|scatter|box_point|heatmap_cell` 图元；误差棒
  的 gid 为 `{parent_gid}_err`（其来源与父图元同列同行，不再单列，避免冗余）。
- `sources[].sha256` 是源数据文件指纹，供复现与防篡改比对。
- 显著性括号为 `kind: significance`，`label` 逐字保留（如 `**`、`ns`）。

## 4. 校验判据

- chart_check.py（画前）：未知 chart_type、缺 data、缺 y 列、数据文件不存在、
  significance 缺 x、multi 缺 panels = error（拒画）；缺误差列、缺 n、缺单位、
  缺标题 = warn（如实带出）。
- verify_chart.py（回读）：图元 ↔ SVG gid 双射（含篡改检测）、图例与系列双射、
  轴标签/单位存在、数值有限且无静默丢失、误差棒语义、significance 引用有效、
  SVG 文本无替换字符/方框、SVG/PDF/PNG 齐全且 PDF 嵌入字体。

详见 `chart-checklist.md`。
