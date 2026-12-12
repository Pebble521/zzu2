# deck.json 结构（deck-v2）

`deck.json` 是「科研材料 → 学术汇报」转换的**单一事实来源（中间表示）**。Agent 先
按**报告目标 + 听众画像**抽取主线、规划页级结构与问答准备，写成 deck.json，经
`verify_deck.py` 校验通过后，再由 `make_deck.py` 渲染成可编辑 PPTX。PPTX 永远从
deck.json 生成，不手写 OOXML；deck.json 同时是页级证据映射与问答准备的载体。

## 顶层

| 字段 | 类型 | 必填 | 说明 |
|-|-|-|-|
| `schema` | string | 是 | `"deck-v2"` |
| `meta` | object | 是 | 报告目标、听众画像与输入约束 |
| `narrative` | object | 是 | 论文主线（问题/缺口/方法/结果/结论/局限） |
| `qna` | object | 是 | 问答准备（预判追问 + 回答要点 + 证据 + 指向页） |
| `slides` | list | 是 | 有序页级结构，一张 slide 一个主张 |

## meta

```json
{
  "case_id": "…",
  "paper_title": "…",
  "source_files": ["…"],
  "report_goal": {
    "goal_type": "组会 | 答辩 | 评审 | 会议口头报告 | 合作沟通",
    "objective": "这次汇报要达成什么（一句话，可检验）",
    "checkable_outcomes": ["评委认可方法新颖性", "合作者理解进度风险"],
    "success_criteria": ["听众能复述主结论", "听众能指出创新点边界"]
  },
  "audience": {
    "audience": "答辩委员会 | 组会成员 | 领域评审 | 跨领域合作者",
    "prior_knowledge": "听众已知什么（决定背景铺垫比例）",
    "concerns": ["听众关注点1", "关注点2"],
    "anticipated_challenges": ["可能质疑1", "质疑2"],
    "background_ratio": "low | medium | high",
    "terminology_scope": "全部解释 | 只解释专业术语 | 不解释",
    "evidence_depth": "只讲主结论 | 主结论+关键图 | 完整数据"
  },
  "time_limit_minutes": 10,
  "slide_limit": 12,
  "template": null,
  "presenter": "",
  "context": "",
  "mode": "new | adapt"
}
```

- `report_goal.objective` 必须**可检验**：把「这次汇报要达成什么」写成可检查的
  目标（如「让评委认可方法新颖性」而不是「讲完论文」）。据此决定结论强度与取舍。
- `audience` 决定三件事：`background_ratio`（背景铺垫比例）、`terminology_scope`
  （术语解释范围）、`evidence_depth`（证据展示深度）。同组会/答辩/评审必须不同。
- `slide_limit` / `time_limit_minutes`：组织方固定的听众/时长/页数上限，**必须**
  遵守；deck 页数不得超过 `slide_limit`。
- `mode`：`new`（用模板从零生成）或 `adapt`（在组织方给的起始 deck 上改版，
  保留母版/配色/页脚）。`make_deck.py --template` / `--adapt` 与之对应。

## narrative（论文主线）

```json
{
  "research_question": "论文要解决的问题（一句话）",
  "gap": "现有工作的缺口/为什么值得做",
  "method": "核心做法（技术路线一句话）",
  "key_results": [
    {"claim": "主结论要点", "value": "3.3", "unit": "%", "strength": "supported",
     "locator": "paper.pdf | p.7 | Results", "quote": "逐字引文"}
  ],
  "conclusion": "结论（一句话）",
  "conclusion_strength": "supported | preliminary | …",
  "limitations": ["局限1", "局限2"]
}
```

- `key_results[*].value/unit/quote` 必须**逐字**来自材料，不四舍五入、不换单位、
  不合并来源。数值/单位在搬运中不得改写。
- `strength`（结论/证据强度）标注与证据匹配程度，见下节「证据强度」。
- `limitations` 允许为空数组（论文没写就不编），但字段要存在。

## 证据强度（strength）

`strength` 标注一条主张/结果与证据的匹配程度，防止把假设讲成结论、把他人结果
讲成本文结果。取值：

| 值 | 含义 | 示例 |
|-|-|-|
| `established` | 领域公认/多次验证的定论 | 背景里的机制共识 |
| `supported` | 本文实验数据直接支持 | 本文 IC50、显著性结果 |
| `preliminary` | 本文初步/探索性证据 | 单次实验、小样本 |
| `hypothesis` | 假设/推测/讨论中的解释 | 讨论里「可能/提示」 |
| `context` | 背景知识或他人工作（非本文结论） | 引言引用的他人数值 |

## qna（问答准备）

预判针对**机制、数据、对照、局限、方法**的追问，准备可引用的页面、备用页与口径
一致的答案。`qna.anticipated_questions` 至少 3 条（`verify_deck` 强制）。

```json
{
  "anticipated_questions": [
    {
      "id": "q1",
      "question": "可能的追问（听众会怎么问）",
      "topic": "mechanism | data | control | limitation | method | general",
      "answer_points": ["回答要点1（口径一致）", "要点2"],
      "evidence": {"locator": "paper.pdf | p.9 | Discussion",
                   "quote": "逐字引文（支撑回答的证据）"},
      "reference_page": "s07",
      "on_stage": false
    }
  ]
}
```

- `topic` 限 6 类：`mechanism` `data` `control` `limitation` `method` `general`。
- `reference_page` 指向 slides 里的 `id`（主页面）或 `appendix` 备用页。
- `on_stage: true` 表示主动在台上讲；`false` 表示作为被追问时的备用（不放正文页，
  写进 notes 备答或 appendix 备用页）。这是「台上 vs 答问备用」的显式取舍。

## slides（页级结构）

```json
{
  "id": "s03",
  "section": "results",
  "title": "短标题（≤60 字）",
  "claim": "本页唯一主张，一句话",
  "strength": "supported",
  "bullets": ["支撑短语1", "支撑短语2"],
  "figure_refs": [
    {"ref": "Fig. 3", "kind": "data", "caption_quote": "逐字图注"}
  ],
  "table_refs": [],
  "speaker_notes": {
    "transition": "与上一页的衔接",
    "emphasis": "本页口头强调什么",
    "backup": "被问到时补充的证据/数值/出处"
  },
  "qa": ["q1", "q2"],
  "evidence": [
    {"locator": "paper.pdf | p.7 | Results",
     "quote": "支撑本页主张的逐字引文", "strength": "supported", "kind": "claim"}
  ]
}
```

字段规则：

- `section` ∈ `title | background | question | method | results | discussion |
  conclusion | references | appendix`。必须覆盖 `question / method / results /
  conclusion` 四段主线；`background` 与 `discussion` 按需；`appendix` 是**备用页**
  （不放正文主线，供答问引用）。
- `claim` 一页一句：是本页要传达的**主张**，不是摘要段落。一个句号以内的多个分句
  可接受；两句话起判 warn。`strength` 标注该主张的证据强度。
- `bullets` ≤ 5 条，每条 ≤ 90 字符，写**可讲述的短语**而非长段落。
- `figure_refs[].kind`：
  - `data` — 论文里的**实验数据图**（数字、轴、误差棒）；
  - `schematic` / `conceptual` — 概念示意/模型图（**不得当实验数据展示**）；
  - `table` — 数据表（也可放 `table_refs`）；
  - `equation` — 关键公式；
  - `none` — 本页不配图（明确写「无图」）。
  `ref` 必须能在材料的图/表编号里对上（`verify_deck` 强制）；`caption_quote`
  建议给逐字图注以锁定对应关系。
- `visual`（可选）：**原生可编辑图表**。当本页要把论文里的结构化数据做成可编辑
  图表（而非贴论文原图）时使用，`kind` 只能为 `chart`：

  ```json
  "visual": {
    "kind": "chart",
    "figure": "Fig. 2A",
    "pdf_page": 7,
    "x_title": "分组",
    "y_title": "球体形成率 (%)",
    "categories": ["对照", "HX-9"],
    "series": [
      {"name": "MDA-MB-231 球体形成率", "unit": "%", "values": [58.7, 12.4]}
    ],
    "source_quote": "MDA-MB-231 肿瘤球体形成率由对照的 58.7% ± 6.3% 降至 HX-9 处理组的 12.4% ± 2.1%（P < 0.01，Figure 2A）"
  }
  ```

  规则（`verify_deck` 与 `make_deck` **双重强制**）：

  - `series[].values` 长度必须等于 `categories` 长度；数值按 `Decimal` 精确匹配，
    不四舍五入、不换单位；
  - 所有 `series[].unit` 必须**同一单位**；
  - `source_quote` 必须是包含全部图表数值的**逐字引文**，且每个数值都要能在引文
    /解析材料文本中找到——图表数字不得凭空捏造；
  - `make_deck.py` 据此生成**原生可编辑图表**（非位图），并在保存后**回读已保存
    的 chart**，逐项核对 categories / series / values / 轴标题 / 图表标题与源一致，
    不一致即 fail-stop。
- `speaker_notes` 三段：**过渡**（怎么从上一页接过来）、**强调**（口头突出的
  点，区别于页面文字）、**备答**（被追问时的补充证据）。不得把页面文字重抄
  一遍（`verify_deck` 会检查 notes ≠ slide 文本）。
- `qa`：本页关联的 `qna.anticipated_questions[].id`（可空）。让「哪一页会招来
  哪类追问」显式可查。
- `evidence[].quote` 必须是材料里的**逐字引文**，`locator` 定位到 文件+页/节。
  `verify_deck` 会把 quote 与解析文本做归一化子串匹配，匹配不上判 fail——这是
  「证据可回溯」的强制门。
