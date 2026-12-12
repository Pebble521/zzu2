# Graphical abstract model schema (model.json)

A graphical abstract compresses the research question (Q), method (M), core
results (R) and conclusion (C) into ONE page with a fixed reading order. The
model is the single source of truth: every keypoint, entity, relation, data
encoding and annotation carries a verbatim evidence quote, so any element in
the final figure can be traced back to the source sentence. Nothing is drawn
that is not in the model, and nothing in the model lacks a locator.

## Top-level fields

| field | type | required | meaning |
|-|-|-|-|
| `title` | string | recommended | figure title (wrapped to multiple lines) |
| `figure_label` | string | optional | e.g. "Graphical Abstract" |
| `canvas_width` | number | optional | svg width (default 1200); canvas grows vertically, never clips |
| `reading_order` | array of panel ids | optional | explicit panel order (default: question → method → results → conclusion, then any remaining panels) |
| `panels` | array | yes | the Q/M/R/C sections; see below |
| `entities` | array | optional | the mechanism/workflow nodes (each can carry a `panel`) |
| `relations` | array | optional | edges between entities (each can carry a `panel`) |
| `groups` | array | optional | containment boxes (relationship-schematic style; usually unnecessary for a graphical abstract, where a complex is one node) |
| `data_encoding` | array | optional | value → visual-channel mappings with legend |
| `annotations` | array | optional | scale bars and condition labels |

## Panel

```json
{
  "id": "results",
  "title": "Core Results",
  "keypoints": [
    {"id": "r1", "text": "beta-catenin levels increased over time relative to control",
     "evidence": {"quote": "...", "locator": "paper.pdf p.3 Results", "source": "doi:..."}}
  ],
  "caption_only": [
    {"id": "r1c", "text": "exact p-value and n per group", "evidence": {"...": "..."}}
  ]
}
```

- `id` — stable token, referenced by `reading_order`, and by the `panel`
  field of entities/relations/data_encoding/annotations.
- `title` — the panel header drawn at the top-left (e.g. "Research Question",
  "Method", "Core Results", "Conclusion").
- `keypoints` — the "要点" that MUST appear on the figure. Each keypoint has a
  verbatim `text` (source sentence, wrapped) and `evidence`.
- `caption_only` — the "要点" that belong in the caption, NOT the figure. These
  are never drawn; the verifier FAILS if one appears on the figure. This is the
  machine-enforced form of the "哪些信息必须上图、哪些只能进图注" mapping.

Rules:
- A keypoint without `text` is an error; a keypoint without a verbatim quote is
  a warning (drawn but flagged unverifiable).
- The reading order is Q → M → R → C. Do not reorder unless the source demands
  it and you record the reason in `uncertainty`.

## Entity

Same as the relationship-schematic entity, plus an optional `panel`:

```json
{
  "id": "bcat", "label": "β-catenin", "type": "effector", "panel": "method",
  "evidence": {"quote": "...", "locator": "...", "source": "..."}
}
```

- `id` — stable token used by relations and SVG element ids.
- `label` — what is drawn inside the node (wraps to multiple lines).
- `type` — small subtitle (ligand, receptor, complex, effector…); decorative,
  drives node colour only.
- `panel` — which panel the node appears in. Absent = the "mechanism" panel if
  one is declared, otherwise the node is unplaced (warning).
- `evidence` — mandatory in spirit; a missing quote is `entity_no_evidence`
  (warn). For a graphical abstract, entities often come from the method or
  results panel text.

## Relation

Same as the relationship-schematic relation: `from`/`to` encode statement
semantics ("A inhibits B" ⇒ from=A, to=B, type=inhibits), NOT layout. The
renderer decides geometry; the verifier checks the arrow tip lands on the
semantic target.

Types: `activates` `inhibits` `binds` `modifies` `transports` `indirect`
`precedes` `contains` `parallels`. Directions: `A_to_B` `B_to_A`
`bidirectional` `unknown`.

- A relation without a verbatim quote is a refuse-to-draw ERROR.
- `unknown` direction is drawn dashed with `?`, never guessed.
- In a graphical abstract, most relations live inside ONE panel (e.g. the
  method workflow or the results mechanism). A relation whose endpoints are in
  different panels is supported by geometry but should be rare; prefer to keep
  the mechanism inside one panel.

## Data encoding (value → visual channel)

```json
{
  "id": "enc1", "channel": "bar_height", "panel": "results",
  "title": "beta-catenin protein level (% of control)", "unit": "%",
  "baseline": 0,
  "entries": [
    {"id": "e0", "label": "0 h", "value": 3.3, "value_label": "3.3%",
     "color": "#dbeafe", "evidence": {"...": "..."}}
  ]
}
```

- `channel` — `color` | `bar_height` | `length` | `area` | `size`.
  - `color`: swatches; `value` is the category, colour is the visual channel.
  - `bar_height`/`length`: horizontal bar, length ∝ `value` / max magnitude.
  - `area`/`size`: circle, area ∝ `value` / max magnitude.
- `baseline` — the zero of the scale (default 0). Length/area are proportional
  to `value - baseline`, so a small positive value draws a small-but-visible
  mark, never a collapsed zero. The min-value-collapse mistake is structural.
- `entries[].value` — the numeric magnitude (for the visual channel).
- `entries[].value_label` — the verbatim source string (e.g. "3.3–10.4%"). It
  is drawn as the displayed number; the numeric `value` is only for geometry.
  **Values are never rounded or re-derived** — copy the source string verbatim.
- `entries[].label` — the category/condition name.
- `entries[].color` — optional; for `color` channel it is required.
- `entries[].evidence` — mandatory in spirit (warn if missing).

Rules:
- The legend must be bijective with the data: one entry per source category,
  one colour/magnitude per entry, no collision. `legend_check.py` enforces this
  for table-driven cases; the verifier checks the rendered magnitude is
  monotonic non-decreasing with the source value.
- Negative values are an error for length/area channels (a bar cannot have
  negative length).

## Annotation (scale bar / condition label)

```json
{"id": "scale1", "kind": "scale_bar", "panel": "results",
 "label": "100 μm", "length": 80, "evidence": {"...": "..."}},
{"id": "cond1", "kind": "condition", "panel": "results",
 "text": "n = 3, mean ± SD", "evidence": {"...": "..."}}
```

- `scale_bar` — a labelled scale bar (length in svg units); `label` keeps the
  unit verbatim (μm, nm, %, …).
- `condition` — a condition/statistics label (sample size, mean±SD, temperature…).
- Both carry `evidence` so the unit/sample size is traceable.

## Validation findings (model_check.py)

Errors (refuse to draw): `entity_missing_id`, `duplicate_entity_id`,
`dangling_relation_endpoint`, `unknown_relation_type`, `invalid_direction`,
`relation_no_evidence`, `panel_missing_id`, `panel_no_title`,
`keypoint_no_text`, `reading_order_unknown_panel`, `unknown_data_channel`,
`data_encoding_no_entries`, `encoding_entry_no_label`,
`encoding_entry_no_color` (colour channel), `encoding_entry_no_value` (numeric
channel), `data_encoding_negative_value`, `unknown_annotation_kind`,
`scale_bar_no_label`, `scale_bar_invalid_length`, `condition_no_text`,
`contains_without_group`, and the graph-consistency errors inherited from the
relationship schematic.

Warnings (draw, but flag honestly): `entity_no_evidence`,
`keypoint_no_evidence`, `encoding_entry_no_evidence`, `direction_uncertain`,
`self_loop`, `cycle_in_rank_graph`, `empty_group`, `id_needs_sanitising`.
