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
| `figure_type` | string | recommended | `apparatus` / `process` / `route` / `mechanism`（决定装置语义、步骤编号、阶段×泳道或区室布局） |
| `canvas_width` | number | optional | 请求宽度（svg 单位，默认 900）；内容超宽时自动加宽并给 `canvas_expanded` 警告，绝不裁剪 |
| `physical_width_mm` | number | optional | 若设置，导出按物理毫米尺寸 |
| `entities` | array | yes | 见下 |
| `relations` | array | yes | 见下 |
| `groups` | array | optional | 包含框；见下 |
| `compartments` | array | optional | 生物区室带（细胞外/膜/胞质/核…）；见下 |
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
- `compartment` — 生物区室 id（如 `extracellular`/`plasma_membrane`/`cytoplasm`/
  `nucleus`）。缺省按 `type` 从 `symbols.json` 的 `compartment_inference` 推导
  （受体→膜、转录因子/基因→核、配体→细胞外、其余→胞质）。有 `compartments` 时
  才生效；`compartment` 必须是已声明区室 id。
- `label_style` — 可选 `"italic"`（基因/RNA 名斜体）；缺省按 `type` 在
  `symbols.json` 的 `bio_entity_types` 里判断（`gene`/`mrna` 自动斜体）。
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
- `type` — `symbols/symbols.json` 里的 10 种关系之一：`activates` `inhibits`
  `binds` `modifies` `transports` `recruits` `indirect` `precedes` `contains`
  `parallels`。
- `direction` — `A_to_B`（陈述读作 from→to）、`B_to_A`（陈述读作 to→from，箭头
  从 to 指向 from）、`bidirectional`、`unknown`。unknown 画成虚线 + `?`，标记
  `direction_uncertain`——绝不靠合理性猜。
- `label` — 边上的可选文字（如 `"Ub"` 泛素化、modifies 缺省 `"P"`）。
- `direct` — false ⇒ 即使 activating 也画虚线（来源只支持间接效应）。
- `evidence` — **应必填**：无逐字引文的关系 = warn（`relation_unverified`），**照画但降级
  uncertain**（淡灰虚线 + `?`），并在 result.json 记 uncertainty。只有连定位（source/locator）
  都没有的关系才需警惕是否凭空捏造——但仍照画标 uncertain，不整体拒图。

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

## Compartment (biological topology)

```json
{
  "id": "plasma_membrane",
  "label": "Plasma membrane",
  "membrane": true,
  "tint": "#ffffff"
}
```

- `compartments` 是**可选**顶层数组；出现时渲染器改为"区室带"布局：区室按列表
  顺序自上而下排（`extracellular → plasma_membrane → cytoplasm → nucleus`），每个
  区室内的实体按因果 rank 自左向右排。
- `membrane: true`（或 id 在 `symbols.json` 的 `compartments.membrane_compartments`
  里）的区室画成一条膜线（双线）；跨膜受体/通道落在膜线上，绝不画进胞质或细胞外。
- 实体 `compartment` 引用区室 id；`entity_unknown_compartment` 是 error。
- 回读核对新增 `compartment_coverage`（模型区室都画了、无多余区室）与
  `compartment_membership`（每个实体节点中心落在其区室带内）——受体画错区室会 fail。

## figure_type 专属字段（装置 / 流程 / 路线）

> 渲染器统一用「实体框 + 关系箭头 + groups 嵌套框 + compartments 区室带 + precedes 步骤序」出图。
> 下面的 `kind`/`qty`/`side`/`offset`/`flow`/`step` 字段**只作语义记录与溯源**，**不改变绘制样式**——
> 当前未实现装置端口锚点、废料/回流专属线型等按 `figure_type` 区分的图元。装置/流程/路线请用
> 实体+关系+groups+precedes 建模，产出的是通用关系示意图。

- **apparatus（装置结构）**：实体可带
  - `kind` ∈ {`source`,`pump`,`meter`,`valve`,`reactor`,`heater`,`cooler`,`sensor`,`analyzer`,`controller`,`junction`,`outlet`}（部件类型，决定图元样式）；
  - `qty`（相同件计数，供清单核对）、`sub`（只写原文给出的规格/单位，缺失留空进 uncertainty）；
  - `side` + `offset`（接口落在部件哪一侧、沿边的偏移，接口必须对到部件边界）。
  - 关系可带 `flow` ∈ {`material`,`energy`,`information`,`recycle`,`waste`,`feedback`,`mechanical`}；废料/回流必须显式标 `waste`/`recycle`，不得用普通 material 混过去。
- **process（步骤流程）**：实体带 `step`（源编号保真：1,2,2a…，按源顺序）；`kind:"decision"` 只在源给出明确判定条件时用；关系带 `flow:"loop"` 表示回流/循环，分支边带条件标签。
- **route（技术路线）**：`groups` 用 `stage`/`lane`（阶段×泳道）；实体 `kind` ∈ {`io`,`method`,`milestone`}；关系 `flow` ∈ {`sequence`,`dependency`,`loop`}；里程碑写目标、输入输出与依赖。

## Validation findings（model_check / make_schematic 拒收表）

errors（拒绝出图）：`entity_missing_id`、`duplicate_entity_id`、`group_missing_id`、
`duplicate_group_id`、`dangling_group_member`、`group_self_containment`、
`relation_missing_id`、`duplicate_relation_id`、`dangling_relation_endpoint`、
`unknown_relation_type`、`invalid_direction`、
`contains_without_group`、`compartments_not_a_list`、`compartment_missing_id`、
`duplicate_compartment_id`、`entity_unknown_compartment`。

warns（画出但标记）：`entity_no_evidence`、`relation_unverified`（无逐字引文，画淡灰虚线+`?`）、
`id_needs_sanitising`、`empty_group`、`direction_uncertain`、`self_loop`、
`cycle_in_rank_graph`、`canvas_expanded`、`cycle_broken_for_layout`、
`group_member_not_laid_out`、`edge_endpoint_missing`、`compartment_no_label`、
`compartment_membrane`。
