# result.json 契约与映射

## 1. 保底与契约镜像

`scripts/init_result.py --case /input/case.json --output /app/output` 读
case.json 的 `case_id` 与 `output_contract`（dict / list / 缺省），写出
result.json 保底版：每个契约字段为 `null` + `null_reasons` 说明产出步骤，
`status: "running"`。后续步骤只增强、不删除已填字段。

`report_plan`、`qna`、`sources` 是本题的核心/必需交付，**无论契约是否列出**
都会写进 result.json（作为额外字段）；`sources` 同时是 runtime contract 要求的
标准字段。

默认契约（case.json 没有 `output_contract` 时）：

```json
["editable_deck", "page_evidence_map", "render_record", "report_plan", "qna", "sources"]
```

## 2. 默认契约字段的含义

| 字段 | 类型 | 内容 | 完成标准 |
|-|-|-|-|
| `editable_deck` | object | `{file, page_count, template, mode, layout_backend}` | 可打开、可逐页编辑、可套版式 |
| `page_evidence_map` | list | 每页一条 `{page_id, title, claim, strength, figure_refs, table_refs, locator, quote}` | 每页能回溯到论文图/表/章节/页 |
| `render_record` | object | `{preview_pdf, preview_pngs, fonts, template, changes}` | 有可核验的导出件与版本记录 |
| `report_plan` | object | 报告目标 + 听众画像 + 叙事顺序（见 deck.json 的 meta/narrative） | 目标/听众/叙事闭环可核验 |
| `qna` | object | 问答准备（预判追问 + 答案 + 证据 + 指向页） | ≥3 条且覆盖 ≥3 类 |
| `sources` | list | `[{path, sha256, status}]` | 输入材料可定位、可复现 |

## 3. 各契约字段 → 产物映射

### editable_deck

```json
{
  "file": "/app/output/deck.pptx",
  "page_count": 8,
  "template": "/input/template.pptx",
  "mode": "adapt",
  "layout_backend": "python-pptx",
  "notes": "每页 speaker notes 已写入 notesSlide（含备答与关联追问）"
}
```

- `deck.pptx` 是可编辑源文件（不是导出件）；`deck.json` 一并拷进
  `/app/output` 作为页级结构与证据映射的机读主源。

### page_evidence_map

由 `deck.json` 的 `slides[]` 直接映射，每页一条：

```json
{
  "page_id": "s03",
  "title": "…",
  "claim": "…",
  "strength": "supported",
  "figure_refs": ["Fig. 3 [data]"],
  "table_refs": [],
  "locator": "paper.pdf | p.7 | Results",
  "quote": "逐字引文"
}
```

完整映射写入 `/app/output/page_evidence_map.json`，result.json 里放该文件路径
与页数计数即可（避免 result.json 膨胀）。

### render_record

```json
{
  "preview_pdf": "/app/output/deck.pdf",
  "preview_pngs": ["/app/output/deck_page-1.png", "…"],
  "fonts": ["未显式指定，继承模板主题字体"],
  "template": "/input/template.pptx",
  "changes": [{"what": "clear all slides, keep master/theme", "why": "adapt 模式"}]
}
```

- 导出后端与每次失败都要记录（soffice → pdftoppm；缺哪个记哪个）。
- 字体被替换/缺失风险写进 `fonts` 或 `uncertainty`。

### report_plan

从 deck.json 的 `meta.report_goal` + `meta.audience` + `narrative` 直接取：

```json
{
  "report_goal": {"goal_type": "答辩", "objective": "…", "checkable_outcomes": ["…"]},
  "audience": {"audience": "…", "prior_knowledge": "…", "background_ratio": "low",
               "terminology_scope": "…", "evidence_depth": "…"},
  "narrative_order": ["title", "background", "question", "method", "results",
                       "results", "results", "conclusion"]
}
```

- 让评审不挖 deck.json 也能核验「目标/听众/叙事是否形成闭环」。

### qna

从 deck.json 的 `qna` 直接取全文，落 `qna` 字段；同时可写
`/app/output/qna.json`。每条 `{id, question, topic, answer_points, evidence,
reference_page, on_stage}`。

### sources

```json
[
  {"path": "/input/paper.pdf", "sha256": "…", "status": "ok"},
  {"path": "/input/template.pptx", "sha256": "…", "status": "ok"}
]
```

## 4. status 语义

| status | 条件 |
|-|-|
| `complete` | verify_deck 通过（fail=0）且 PPTX/PDF 预览产出成功 |
| `partial` | 有产出但存在残留问题（缺图、缺字体、导出后端降级等） |
| `failed_input` | case/材料读不了 |
| `failed_render` | 渲染/导出整体失败 |

## 5. 校验

```bash
python scripts/check_result.py --result /app/output/result.json --case /input/case.json
```

退出码 0 = 通过。检查：case_id 一致、契约字段齐全（null 必有 null_reasons）、
状态合法、引用的产物路径存在。
