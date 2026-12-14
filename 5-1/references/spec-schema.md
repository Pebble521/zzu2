# spec / model / result 字段规范

三层数据，脚本之间只认这三层：

1. **spec.json**（你写，可以很松）→ 2. **model.json**（管线规范化后的唯一真源）→
3. **result.json**（交付契约）。

## 1. spec.json（你写的）

所有字段可省。管线接受短键、位置化数组、字符串简写，并在 `model.json.audit.repairs`
里逐条记录每次修补。

| 顶层键 | 别名 | 说明 |
|-|-|-|
| `title` | `name` | 图标题（缺省取 case.json 的 title） |
| `figure_label` | `label` | 例如 "Graphical Abstract" |
| `canvas_width` | `width` | 画布宽，默认 1200；高度自动增长，绝不裁剪 |
| `panels` | `sections` | Q/M/R/C 面板数组 |
| `entities` | `nodes` | 实体；字符串 `"β-catenin"` 或 `"β-catenin|effector"` |
| `relations` | `edges` | 关系；dict 或 `["A","B","inhibits","quote"]` |
| `data` | `data_encoding` / `encodings` | 数值→视觉通道（手写数值时） |
| `annotations` | | 比例尺 `scale_bar` / 条件标签 `condition` |
| `chart` | `data_chart` | 数据表绑定图（数值从表格单元格读） |
| `edits` | | 保源编辑指令 |
| `reading_order` | | 默认 question→method→results→conclusion |

### panel

```json
{"id": "results", "title": "Core Results",
 "points": [{"text": "显示文本", "q": "逐字引文", "id": "r1"}],
 "caption_only": [{"text": "只进图注", "q": "逐字引文"}]}
```

- `points` 可写 `"keypoints"`/`"bullets"`/`"items"`/`"text"`，元素可以是纯字符串。
- `text` 会按面板宽度自动折行；`q` 是**逐字引文**，管线用它反查 locator
  （文件 + 页码/段号/行号）。找不到时 `resolved:false` 并进 `uncertainty`。
- `caption_only` 与 `keypoints` 严格分离：前者上图 = `caption_only_on_figure` fail。

### entity

`"label"` / `{"label","type","panel","q"}`。`type` 的**角色词**决定配色
（ligand/receptor/complex/effector/transcription factor/target cell/inhibitor…），
同一角色在不同图里颜色一致；未知角色落到中性调色板。

### relation

```json
{"from": "A", "to": "B", "type": "inhibits", "direction": "A_to_B",
 "label": "P", "panel": "method", "q": "逐字引文"}
```

- `type` ∈ `activates inhibits binds modifies transports indirect precedes`
  （别名：activate/promote/suppress/phosphorylate/translocate… 自动归一）。
- `direction` ∈ `A_to_B`（默认）`B_to_A` `bidirectional` `unknown`。
- 语义约定：**`from` 是主语，`to` 是客体**。"A inhibits B" ⇒ `from:A, to:B`。
  几何由渲染器决定，回读核对检查箭头尖端是否真的落在语义目标一侧。
- 无 `q` 的关系会被 `autofix` 丢弃并记录，不会画。

### data（手写数值）

```json
{"channel": "bar", "panel": "results", "title": "...", "unit": "%", "baseline": 0,
 "rows": [["0 h", 3.3, "3.3%", "逐字引文"], ["24 h", 104.6, "104.6%"]]}
```

- `channel` ∈ `color bar(len) area(size) length`（别名自动归一）。
- `rows` 位置化：`[label, value, value_label, quote]`；也可写 dict。
- 长度/面积按 `(value - baseline) / max|value - baseline|` 编码——**零基线**，
  最小值不会塌缩成 0；`value_label` 逐字显示，不四舍五入。
- 长度通道出现负值 = 拒画（`autofix` 丢弃并记录）。

### chart（数据表绑定）

```json
{"kind": "bar|line|scatter", "title": "...", "unit": "%",
 "x_axis": {"label": "...", "categories": ["..."], "order": ["..."]},
 "y_axis": {"label": "...", "unit": "%", "baseline": 0},
 "data": {"file": "t.csv", "x": "Treatment", "y": "Viability", "series": "Group",
          "error": "SD", "sheet": "Sheet1"},
 "significance": [{"x0": "ctrl", "x1": "drug", "label": "p<0.01", "q": "逐字引文"}]}
```

- `data.x/y/error/series` 给**列名**即可，数值由 CSV/TSV/XLSX 单元格读出。
- 每个点自动生成引文 `"Treatment=1 uM; Viability_pct=58.2; SD=2.7"`，定位
  `"t.csv row 4"`——所以图上数字必然等于表里数字。
- `significance` 只搬材料里已有的标记，**不代算 p 值**。

### edits（保源编辑）

`{"op": "...", "id": "<元素 id>", "reason": "为什么改", ...}`；
op 见 SKILL.md。结构性改动（增删实体/反转方向/改数值映射）被设计为拒绝。

## 2. model.json（管线产出，唯一真源）

在 spec 之上补全：`id`、颜色、面板归属、`evidence.locator/source/sha256`、
`reading_order`，并附 `audit`：

```json
{"audit": {"spec_source": "/app/work/spec.json",
           "repairs": [{"code": "panel_title_defaulted", "detail": "..."}],
           "model_check": {"errors": [], "warnings": []},
           "renderer": "ga/3.0.0"}}
```

`audit.repairs` 是**诚实清单**：哪些是脚本补的（默认面板标题、颜色、`value_label`、
从图表回填数据编码…），审稿人可以直接看到。

## 3. result.json（交付契约）

固定键：

| 键 | 内容 |
|-|-|
| `case_id` / `status` | `complete`（全部 gate 通过）/ `partial` / `failed` |
| `editable_source` | `svg`、`model`、`spec` 路径 + 图层清单 + 怎么继续编辑 |
| `exported_artifacts` | 每个文件的 `format/path/backend/width/height` |
| `rendered_preview` | PNG 预览路径 |
| `entity_relation_table` | 面板/实体/关系/编码的完整清单 |
| `verification` | `pass/fail/warn` 计数 + 明细文件 |
| `coverage` | 六要素逐项结论 |
| `compliance` | 磁盘文件级检查（PNG dpi / PDF 字体 / SVG 可编辑） |
| `evidence_table` | 逐元素 `quote / locator / source` |
| `sources` | 每个材料的 `sha256`、解析状态、段数 |
| `uncertainty` | 实体歧义、unknown 方向、引文冲突、后端降级、自动抽取… |
| `null_reasons` | 契约字段答不了的原因 |
| `change_records` | 生成/编辑轨迹 |
| `reproducibility` | `spec/model/svg` 的 sha256 + "无时间戳、无随机"说明 |
| `run_log` | 每步耗时、`warnings` |

契约字段（`output_contract`）逐字段镜像在**顶层**：按字段名的关键词映射到上表
（`svg|editable|source` → `editable_source`，`png|preview` → `rendered_preview`，
`pdf` → `pdf_artifact`，`verif|check` → `verification_report`，
`evidence|trace|source_map` → `evidence_table`，`change|log` → `change_records` …），
映射不到的给 `null` 并在 `null_reasons` 里写原因。
