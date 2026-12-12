# Figure model schema (model.json)

model.json 是示意图的唯一事实源。Agent 从来源材料抽取；下游脚本
（make_schematic / model_check / verify_svg / export_svg / edit_svg）都读它。
不在模型里的东西不会被画出来；模型里的一切都带逐字证据引文，因此最终图里
的每个元素都能溯源到来源文本。

## Top-level fields

| field | type | required | meaning |
|-|-|-|-|
| `title` | string | recommended | 图标题（画在图顶部） |
| `figure_label` | string | optional | 如 "Figure 3a"，画在标题上方 |
| `canvas_width` | number | optional | 请求宽度（svg 单位，默认 900）；内容超宽时自动加宽并给 `canvas_expanded` 警告，绝不裁剪 |
| `physical_width_mm` | number | optional | 若设置，导出按物理毫米尺寸 |
| `entities` | array | yes | 见下 |
| `relations` | array | yes | 见下 |
| `groups` | array | optional | 包含框；见下 |
| `legend_extra` | array | optional | 额外图例项 `{key, meaning}`（如颜色语义） |

## Entity

```json
{
  "id": "APC",
  "label": "APC",
  "type": "protein",
  "evidence": {
    "quote": "the degradation complexes consisting of adenomatous polyposis coli (APC)…",
    "locator": "Background, paragraph 1",
    "source": "Wang et al. 2021, doi:10.1186/s40364-021-00323-7"
  }
}
```

- `id` — 稳定 token，被 relations/groups 引用，并用作 SVG 元素 id。
- `label` — 画在节点内的文字（可多行）。
- `type` — label 下的小副标（如 "ligand"、"receptor"、"complex"），不承载语义。
- `evidence` — **精神上必填**：缺 quote 触发 `entity_no_evidence`（warn）——实体
  照画，但在 result.json 标记为不可核验。
- `color` — 可选显式 `#rrggbb`；缺省按 `type` 从固定调色板推导。

## Relation

```json
{
  "id": "r1",
  "from": "Wnt",
  "to": "Frizzled",
  "type": "binds",
  "direction": "A_to_B",
  "label": "",
  "direct": true,
  "evidence": {
    "quote": "Wnt … the ligands of the frizzled family",
    "locator": "Table 1, row Wnt",
    "source": "Wang et al. 2021, doi:10.1186/s40364-021-00323-7"
  }
}
```

- `from` / `to` — 实体或组 id。**`from` 是陈述的语义主体**（"A inhibits B" ⇒
  from=A, to=B, type=inhibits），不是绘图提示；几何由渲染器决定。
- `type` — `symbols/symbols.json` 里的 9 种关系之一。
- `direction` — `A_to_B`（陈述读作 from→to）、`B_to_A`（陈述读作 to→from，箭头
  从 to 指向 from）、`bidirectional`、`unknown`。unknown 画成虚线 + `?`，标记
  `direction_uncertain`——绝不靠合理性猜。
- `label` — 边上的可选文字（如 `"Ub"` 泛素化、modifies 缺省 `"P"`）。
- `direct` — false ⇒ 即使 activating 也画虚线（来源只支持间接效应）。
- `evidence` — **必填**：无逐字引文的关系是 ERROR，模型被拒收。引不出引文的
  关系不得被画出。

## Group (containment)

```json
{
  "id": "destruction_complex",
  "label": "β-catenin destruction complex",
  "members": ["APC", "GSK3B", "Axin", "CK1", "BTRCP"],
  "evidence": { "quote": "…", "locator": "…", "source": "…" }
}
```

- 组可嵌套（member 可以是另一个组 id）。
- 包含画成嵌套圆角框，绝不画成边或并列节点。`contains` 关系的目标不在任何组里
  会 fail（`contains_without_group` / `relation_coverage`）。
- `parallels` 关系表示并列共现但无相互作用：按相邻布局呈现，边校验刻意跳过它。

## Validation findings（model_check / make_schematic 拒收表）

errors（拒绝出图）：`entity_missing_id`、`duplicate_entity_id`、`group_missing_id`、
`duplicate_group_id`、`dangling_group_member`、`group_self_containment`、
`relation_missing_id`、`duplicate_relation_id`、`dangling_relation_endpoint`、
`unknown_relation_type`、`invalid_direction`、`relation_no_evidence`、
`contains_without_group`。

warns（画出但标记）：`entity_no_evidence`、`id_needs_sanitising`、`empty_group`、
`direction_uncertain`、`self_loop`、`cycle_in_rank_graph`、`canvas_expanded`、
`cycle_broken_for_layout`、`group_member_not_laid_out`、`edge_endpoint_missing`。
