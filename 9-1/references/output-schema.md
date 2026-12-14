# 输出模式（outline.json / result.json / case 输入期望）

本文件是 SKILL.md 各步骤产出的数据模式说明。Agent 负责判断与填充，脚本负责校验与装配；
任何一方都不得改变字段名或值的形状。

## 1. case 输入期望（/input/case.json，实际形状以运行时读到的为准）

常见形状（**先读真实文件，不要按这里的描述假设**）：

```json
{
  "case_id": "…",
  "materials": ["…pdf/路径…"],
  "constraints": {
    "audience": "组会 | 答辩 | 评审 | 其他（读原文字段）",
    "duration_minutes": 10,
    "slide_count": 8,
    "template": "template.pptx"
  },
  "output_contract": { "字段名": "要求描述", "…": "…" }
}
```

- `output_contract` 可能是 dict、list，也可能不存在。存在时：result.json 必须逐字段镜像；
  答不了的字段保留键名、显式 `null`，并在 `null_reasons` 里写一句原因。
- 不存在时：使用 §3 的默认契约（`editable_deck` / `page_evidence_map` / `render_record`）。
- `template.pptx` 是本 Skill 的必需材料：一切版式/主题从它继承；缺失或不可读时
  build_deck.py 自动回退默认模板并记录（见 references/exceptions.md）。

## 2. outline.json（Step 4 产出，Step 5 装配输入）

```json
{
  "case_id": "与 case.json 一致",
  "deck": {"title": "汇报标题", "audience": "固定受众", "duration_minutes": 10,
           "slide_budget": "8-10 页", "language": "中文为主，术语保留英文"},
  "scenario": "group_meeting | defense | review | <实际受众>",
  "goal": "这次汇报要达成什么（可检查的一句话）",
  "audience_prior": "听众先验与关注点（一句）",
  "narrative": {
    "problem": {"claim": "一句话", "quote": "逐字引文", "locator": "…p.2"},
    "method":  {"claim": "一句话", "quote": "逐字引文", "locator": "…"},
    "results": {"claim": "一句话", "quote": "逐字引文", "locator": "…"},
    "limitations": {"claim": "一句话（可为空）", "quote": "逐字引文或空", "locator": "…"}
  },
  "pages": [
    {
      "page_no": 1,
      "type": "title | section | content | two_content | picture | closing | backup",
      "layout": "可选：显式版式名或索引（必须来自 manifest.json，不凭记忆造名字）",
      "priority": "P0 | P1 | P2 | P3",
      "time_seconds": 50,
      "title": "本页唯一主张（一句话，可讲出口）",
      "subtitle": "副标题（title/section 页可选）",
      "bullets": ["要点（≤5 条，每条 ≤2 行）", "  - 子要点（两空格开头=二级）",
                  {"level": 1, "text": "字典形式（level 0-4）同样接受"}],
      "evidence": [
        {"locator": "源定位：文件 + 页/节/行", "quote": "逐字引文（≤40 词）",
         "strength": "direct | indirect | inferred | gap"}
      ],
      "figures": [
        {"path": "图片文件路径（bbox 裁图时指向 crop-*.png）", "caption": "图题",
         "status": "available | missing", "locator": "源定位",
         "bbox": {"page": 5, "x0": 0.1, "y0": 0.2, "x1": 0.6, "y1": 0.7}}
      ],
      "notes": "完整讲稿（口语化，含过渡句与数字读法，不复读 bullets）",
      "qa": [{"q": "预期追问", "a": "回答要点（口径与页面一致）",
              "topic": "mechanism | data | control | limitation | method | general",
              "evidence": {"quote": "逐字引文（支撑回答）", "locator": "…"},
              "page_ref": 5}]
    }
  ],
  "cut_log": [
    {"content": "被砍掉的内容", "reason": "为什么", "where": "去向"}
  ]
}
```

字段约束（build_deck.py 会硬校验）：
- 顶层必须有 `case_id`、`pages`；每个 page 必须有 `title`。
- `type` 是内容角色；`two_column` 等价 `two_content`；`layout` 显式指定总是优先，
  找不到则回退角色映射并记 `LAYOUT_NOT_FOUND` 警告。
- `bullets` 两种写法都接受：字符串（前导空格/`- ` = 二级）或 `{"level","text","bold"}`。
- `evidence` 逐字引文与数字不得改写；`strength` 四档，`gap` 绝不编造。
- `priority`：P0=主张+核心证据；P1=背景/方法主干；P2=扩展结果/次要方法；P3=礼节/延伸。
  超页数预算时脚本按 P3→P2 把整页降级为 backup（追加到附录），绝不静默删除。

**编辑模式（`--edit`，起始 deck 保源适配）**——仅当 task 给了既有 pptx 要改/适配时使用：
- `pages[].slide_index`（1 起，可选）：编辑起始 deck 的第 n 页；缺省=在结尾追加新页。
  只覆盖 page 里写了的字段（title/subtitle/bullets/figures/notes），未写字段保持原样。
- 顶层 `delete_slides`: [3, 7]（1 起，可选）：删除起始 deck 的第 3、7 页。
- 与 `slide_index` 冲突的删除以删除为准并记警告；越界的 slide_index 改追加新页并记警告。
- 脚本对未触碰页零写入，`build_report.edit` 给出 edited/added/deleted/untouched 与
  `untouched_mismatches`（逐页文本回读比对，非空即回归 bug，必须处理）。

**迁移模式（`migrate_deck.py`，目标模板 + 起始 deck）**——把起始 deck 内容迁进目标模板：
- `pages[].source_slide_index`（1 起）：迁移起始 deck 的第 n 页；缺省=该页只用
  outline 内容建（记警告）。
- `pages[].title/subtitle/bullets/figures/notes`：**只覆盖你改动的字段**；未写字段
  保留迁移来的内容。`notes` 为空且起始页有备注时，自动继承起始页备注。
- 标题/副标题/正文重绑定到目标版式占位符（保留目标 bodyPr/lstStyle 继承主题）；图片/
  原生表格/图表/自定义形状深拷贝 + 唯一 `p:cNvPr/@id` + 连线/关系重映射 + 等比缩放；
  页脚/页码留给目标模板。
- `pages[].slide_number`（可选）：本页页码；缺省按成册顺序。写入原生 `a:fld type=
  'slidenum'`（动态页码，非硬编码数字），脚本不写任何字体/颜色。
- `migrate_report.json`：每页 `rebound_title/subtitle/bodies/pictures`、
  `cloned_shapes`、`source_slide_index`、`target_layout`——「内容来自起始 deck、版式
  来自目标模板」的对账依据。

## 2b. build_report.json 关键字段（Step 5 决策输入）

- `slides[i].fit.ratio`：估算文本高 / 可用高；>1.05 即危险。
- `slides[i].fit.size_overrides_pt`：该页写下去的字号覆盖（审计线索）。
- `slides[i].fit.needs_split`：true = 即使地板字号也装不下，必须由 Agent 拆页重跑。
- `slides[i].trims`：被容量阶梯裁掉的 bullet 明细（不是静默截断）。
- `layout_usage`：每页实际用的版式与选择方式（explicit / role match / append）——模板继承对账依据。
- `demotions` / `figure_status` / `adaptations` / `warnings`：降级、图片、回退与异常留痕。
- `edit`（仅 `--edit`）：`original_slides` / `edited_slides` / `added_pages` /
  `deleted_slides` / `untouched_slides` / `untouched_mismatches`（必须为空）——保源编辑证据。
- `font_overrides`：仅当显式 `--cjk-font` 时才非空；默认**不写字体名**。
- `font_risks`：主题缺 `<a:ea>` 时记录替换风险（保留主题 token，不写替换字体，Step 6 核验字形）。
- `SLIDE_BUDGET_EXCEEDED`（warnings）：页数超预算时**不再降级/追加 backup**——固定页数是硬约束，
  回 Step 4 精简文字/重排/换版式，绝不增删页。

### verify_outline_report.json（Step 4 画前校验，fail-stop）

`verify_outline.py` 在渲染前硬校验证据完整性，exit 0 = 干净（warn 允许）：
- `problems`（fail）：evidence 缺 locator / 缺逐字 quote、quote 在材料里逐字找不到、
  figure 标 available 但图注对不上且文件不存在、备注复读页面、页数超上限、
  **qa 回答的 evidence.quote 逐字找不到（反编造）**；
- `warns`（合法科学状态）：无 evidence 页、备注为空、标题 >60 字、bullet >90 字、
  数字/单位在源文中找不到（提示复核是否忠实抄写）、**deck.audience / goal /
  audience_prior 缺失、qa <3 条或 <3 类主题、time_seconds 总时长偏离时长预算、
  裸章节词标题（应改成完整句主张）**。

## 3. result.json（Step 7 终稿；Step 1 先写全 null 保底版）

```json
{
  "case_id": "…",
  "status": "running | complete | partial | failed_input | failed_render",
  "<output_contract 镜像字段>": "……（答不了= null + null_reasons）",
  "editable_deck": {"deck_path": "…pptx", "content_pages": 8, "backup_pages": 2,
                    "template": {"path": "…", "sha256": "…", "adaptations": []}},
  "page_evidence_map": [
    {"page": 1, "claim": "…", "locator": "…", "quote": "…", "strength": "direct"}
  ],
  "render_record": {"pdf": "…", "status": "ok | unavailable", "render_gap": "…",
                    "fonts": [], "changes": [], "pixel": {"n_edge_bleed": 0, "n_sparse": 0}},
  "template_inheritance": {
    "layouts_used": ["Title Slide", "Title and Content", "…"],
    "theme_fonts": {"major_latin": "…", "minor_latin": "…"},
    "theme_colors": {"accent1": "#…", "…": "…"},
    "hardcoded_visual_overrides": 0,
    "size_overrides_by_slide": {"5": {"0": 14.0}}
  },
  "consistency_scan": {"status": "pass | fail", "errors": 0, "warnings": 0,
                        "report": "…check_report.json", "fix_rounds": 1},
  "sources": [{"path": "…", "sha256": "…", "role": "paper | template | figure"}],
  "cut_log": "与 outline.json 一致",
  "qa_prep": [{"page": 3, "q": "…", "a": "…"}],
  "uncertainty": ["如实列出：证据缺口、渲染不可用、页数压缩等"],
  "null_reasons": {"字段名": "未答原因（一句）"},
  "change_records": [{"step": "…", "change": "…", "why": "…"}]
}
```

模板适配字段说明（`template_inheritance` / `consistency_scan`）：
- `layouts_used` 从成品 deck 的 build_report.layout_usage 读回，不凭记忆写；
- `hardcoded_visual_overrides` 恒为 0（零硬编码规则）——非 0 即不合格；
- `size_overrides_by_slide` 是唯一允许的显式排版（字号阶梯审计）；
- `consistency_scan` 摘自 check_deck.py 的 check_report（errors 必须处理完或如实标注 partial）。

校验：`python scripts/check_result.py --result result.json --case case.json`。退出码 0 才算通过。

## 4. 目录约定

- 工作区：`/app/work/`（materials_index.json、manifest.json、outline.json、build_report.json）
- 产物：`/app/output/`（result.json、deck.pptx、previews/、outline.md）
- Skill 根：`/skills/weekly-skill/`（脚本用 `python /skills/weekly-skill/scripts/<script>.py`）
