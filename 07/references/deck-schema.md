# deck.json 结构（deck-v1）

`deck.json` 是论文 → PPT 转换的**单一事实来源（中间表示）**。Agent 先把论文主线
和页级结构写成 deck.json，经 `verify_deck.py` 校验通过后，再由 `make_deck.py`
渲染成可编辑 PPTX。PPTX 永远从 deck.json 生成，不手写 OOXML；deck.json 同时是
页级证据映射的载体。

## 顶层

| 字段 | 类型 | 必填 | 说明 |
|-|-|-|-|
| `schema` | string | 是 | `"deck-v1"` |
| `meta` | object | 是 | 输入约束与任务上下文 |
| `narrative` | object | 是 | 论文主线（问题/方法/结果/结论/局限） |
| `numbers` | list | 否 | 关键数字来源登记（可选软工具，见下；不是通过门槛） |
| `slides` | list | 是 | 有序页级结构，一张 slide 一个主张 |

## meta

```json
{
  "case_id": "…",
  "paper_title": "…",
  "source_files": ["…"],
  "audience": "组会 | 答辩 | 期刊口头报告 | …",
  "time_limit_minutes": 10,
  "slide_limit": 12,
  "template": null,
  "presenter": "",
  "context": "",
  "mode": "new | adapt"
}
```

- `slide_limit` / `time_limit_minutes`：组织方固定的观众/时长/页数上限，**必须**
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
    {"claim": "主结论要点", "value": "3.3", "unit": "%", 
     "locator": "paper.pdf | p.7 | Results", "quote": "逐字引文"}
  ],
  "conclusion": "结论（一句话）",
  "limitations": ["局限1", "局限2"]
}
```

- `key_results[*].value/unit/quote` 必须**逐字**来自材料，不四舍五入、不换单位、
  不合并来源。数值/单位在搬运中不得改写。
- `limitations` 允许为空数组（论文没写就不编），但字段要存在。

## numbers（可选：关键数字来源登记，软工具）

页面上的带单位数字，`verify_deck.py` 只做 **warn** 级反查（不会 fail，不会卡流程）。
为了让他人能独立复核"数字没被抄错/取整"，推荐把关键数字额外登记进顶层
`numbers[]`，作为可追溯证据（属"结果可核验性"，非通过门槛）：

```json
[
  {"value": "12.4", "unit": "%",
   "locator": "paper.txt | line 34 | 3.2",
   "quote": "降至处理组的 12.4% ± 2.1%",
   "origin": "copied"}
]
```

- `value`/`unit` 逐字来自材料；`quote` 含该数字的逐字引文；`locator` 定位到
  文件+页/节；`origin` 标 `copied`（原文抄录）或 `derived`（由原文算得）。
- 登记是**加分项**，不登记不影响 verify 通过；不登记时不编造来源。

## slides（页级结构）

```json
{
  "id": "s03",
  "section": "results",
  "title": "短标题（≤60 字）",
  "claim": "本页唯一主张，一句话",
  "bullets": ["支撑短语1", "支撑短语2"],
  "figure_refs": [
    {"ref": "Fig. 3", "kind": "data", "caption_quote": "逐字图注",
     "image": "/app/work/figures/page-3.png"}
  ],
  "table_refs": [],
  "speaker_notes": {
    "transition": "与上一页的衔接",
    "emphasis": "本页口头强调什么",
    "backup": "被问到时补充的证据/数值/出处"
  },
  "evidence": [
    {"locator": "paper.pdf | p.7 | Results", 
     "quote": "支撑本页主张的逐字引文", "kind": "claim"}
  ]
}
```

字段规则：

- `section` ∈ `title | background | question | method | results | discussion |
  conclusion | references`。必须覆盖 `question / method / results / conclusion`
  四段主线；`background` 与 `discussion` 按需。
- `claim` 一页一句：是本页要传达的**主张**，不是摘要段落。可以用一句完整句，
  但要点唯一、可对论文核验。一个句号以内的多个分句可接受；两句话起判 warn。
- `bullets` ≤ 5 条，每条 ≤ 90 字符，写**可讲述的短语**而非长段落；信息密度
  由 `claim`（要记）与 `bullets`（要展开）分层。
- `figure_refs[].kind`：
  - `data` — 论文里的**实验数据图**（数字、轴、误差棒）；
  - `schematic` / `conceptual` — 概念示意/模型图（**不得当实验数据展示**）；
  - `table` — 数据表（也可放 `table_refs`）；
  - `equation` — 关键公式；
  - `none` — 本页不配图（明确写"无图"）。
  `ref` 必须能在材料的图/表编号里对上（`verify_deck` 强制）；`caption_quote`
  建议给逐字图注以锁定对应关系。
- `figure_refs[].image`（可选）：从论文提取出的真实图片路径（PNG/JPG）。
  `make_deck.py` 会把图按原始比例放在页面右侧、正文自动收窄，不重叠。提取
  不到就留空——只引用不插图，**不放占位图、不自行重绘成数据图**。整页 PNG
  由 `extract_figures.py` 生成，引用时用该页的图注锁定对应关系。
- `speaker_notes` 三段：**过渡**（怎么从上一页接过来）、**强调**（口头突出的
  点，区别于页面文字）、**备答**（被追问时的补充证据）。不得把页面文字重抄
  一遍（`verify_deck` 会检查 notes ≠ slide 文本）。
- `evidence[].quote` 必须是材料里的**逐字引文**，`locator` 定位到 文件+页/节。
  `verify_deck` 会把 quote 与解析文本做归一化子串匹配，匹配不上判 fail——这是
  "证据可回溯"的强制门。
