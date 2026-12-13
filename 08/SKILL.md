---
name: academic-presentation
description: Organize a paper or research material into an audience- and time-appropriate, evidence-traceable, template-compliant academic presentation. First fixes the report goal and audience profile (background ratio, terminology scope, evidence depth), then builds a narrative backbone (question→method→results→conclusion→limitations) with one page-level claim per slide, evidence-strength annotation, figure/table evidence, separated speaker notes and anticipated Q&A (mechanism/data/control/limitation/method); renders an editable PPTX honoring a provided template or adapting a starting deck, plus PDF/PNG previews; and writes a page-level evidence map with verbatim quotes and locators. Use when the task is to turn research material into a slide deck for a specific audience and time budget and the result must be editable, reviewer-verifiable and Q&A-ready. Do NOT use for statistical computation, scientific figure design/beautification, or academic prose writing.
---

# 学术汇报内容组织：目标 → 听众 → 主线 → 页级主张 → 问答 → 渲染 → 导出

目标：把论文/研究材料组织成**服务于指定听众与时长的可讲汇报**——主线成立、
页序可讲、证据可回溯、结论强度与证据匹配、模板可套、打开可编辑，且**被追问
时有准备**。判断（目标、听众、主线、页级主张、问答）由 Agent 读材料后**亲自
完成**；脚本只做解析、校验、渲染、导出。全程在 `/app/work` 工作，最终产物进
`/app/output`。先读 `/input/case.json` 与 `task.md`，**以真实文件为准，不要按
记忆或标签假设材料内容**。

## 红线（脚本强制，非自律）

1. **目标先行（强烈建议）**：先写 `meta.report_goal`（可检验目标）与
   `meta.audience`（听众画像），据此决定背景比例、术语范围、证据深度与取舍；
   缺失是 warn（强烈建议补齐，但不阻断交付）。
2. **主线先行**：先写 `narrative`（问题/方法/结果/结论/局限），再按 `section`
   组织页序；不按段落顺序搬运。主线四段缺失是 **fail**。
3. **时长算术**：`usable_seconds = 时长×60 − 60`（留问答/换场缓冲），
   `每页秒数 = usable_seconds / 页数`；每页写 `time_seconds`，加总须接近可用
   秒数（偏离 >15% 是 warn）。页数与讲述时长不得脱节。
4. **一页一主张 + 行动式标题**：每页一个 `claim`（一句话）+ `strength`（证据
   强度）；`title` 用**含发现的完整句**，不用 Methods/Results/Background 等
   裸章节词（裸词是 warn）。`bullets` ≤ 5 条、每条 ≤ 90 字符；标题 ≤ 60 字。
5. **图表必须对上真图真表**：`figure_refs[].ref` 要在材料图/表编号里找到；
   `kind` 区分 `data`（实验数据图）与 `schematic/conceptual`（示意图），**示意
   图不得当数据展示**。对不上是 **fail**。
6. **证据必带逐字引文 + 定位**：`evidence[].quote` 与解析文本匹配不上是 **fail**。
   数值/单位逐字搬运，不四舍五入、不换算。
7. **备注与页面分离**：`speaker_notes` 写过渡/强调/备答，不重抄 bullet；重抄
   是 **fail**。
8. **问答预判（强烈建议）**：`qna.anticipated_questions` 建议 ≥ 3 条（机制/
   数据/对照/局限/方法至少覆盖三类），每条带回答要点 + 逐字证据 + 指向页，
   **并含两个「敌意追问」：混杂变量与泛化性**；不足是 warn（证据引文不匹配
   仍是 fail）。
9. **模板不得被覆盖**：`--template` 用其母版/主题，`--adapt` 清空重填但保留
   母版/配色/页脚；标题、页脚、配色不另画。

进度自检清单（走一步勾一步）：

```
- [ ] Step 1 读输入 + 亲笔保底 result.json
- [ ] Step 2 解析材料（脚本）
- [ ] Step 3 报告目标 + 听众画像（Agent 亲自）
- [ ] Step 4 主线 + 时长 + 页级结构 + 问答 + 编辑取舍（Agent 亲自）
- [ ] Step 5 deck.json + 画前校验
- [ ] Step 6 渲染可编辑 PPTX
- [ ] Step 7 导出预览 + 成品结构审计（deckcheck）+ 回读
- [ ] Step 8 契约输出 + 校验
```

## Step 1 — 读输入，亲笔保底

1. 读 `/input/case.json` 与 `task.md`。确认：`case_id`、材料路径（论文 PDF /
   数据表 / 起始 deck）、模板路径（若给）、观众/时长/页数上限（case 的
   `constraints` 或 task.md 描述）、`output_contract`（dict / list / 可能不存在）。
   若环境提供 `environment/resources.yaml`，先读它确认预装工具（python-pptx、
   LibreOffice/soffice、pdftoppm、office-renderer、font-discovery）与脚本解释器。
2. **立刻亲笔写** `/app/output/result.json` 保底版：`case_id` + 契约全部字段
   （有契约逐字段镜像；无契约用 `references/output-schema.md` §1 默认契约）+
   每字段 `null` + `null_reasons` + `status: "running"`。之后每个 Step 只增强、
   不删除已填字段。（`scripts/init_result.py --case /input/case.json --output
   /app/output` 一键生成同款脚手架；跑不了就亲笔写，保底不等脚本。）
3. 脚本一律绝对路径调用（`/skills/weekly-skill/scripts/`）。

**异常处置**：case.json 读不了 → `status: "failed_input"` + 原因；材料路径
不存在 → 记入 `uncertainty`，按存在的材料继续（保底优先于完美）。

## Step 2 — 解析材料（脚本）

```bash
python /skills/weekly-skill/scripts/parse_sources.py --input <材料文件或目录> \
  --out /app/work/materials_index.json
```

读回 `materials_index.json`：各文件 sha256/状态、章节/页文本（已按段落索引）、
`figures_tables`（图/表编号清单）、公式行；`.pptx` 起始 deck 会额外给出页数
与每页文本/备注。**引文从解析文本逐字复制**（只修 PDF 换行），定位（文件 +
页/节/行）随之确定——没有定位的引文不算证据。

**异常处置**：PDF 文字极少（扫描件）→ 记 `uncertainty`，有 OCR 就 OCR 重跑；
某文件 `status: "error"` → 不编造其内容，缺口进 `uncertainty`。

## Step 3 — 报告目标 + 听众画像（Agent 亲自，先于主线）

这是本技能区别于「把段落贴页」的第一步，**不要交给脚本**。基于 case.json 的
`constraints`（观众/时长/页数）与 task.md 的场景描述，写 deck.json 的
`meta.report_goal` 与 `meta.audience`（结构见 `references/deck-schema.md`）：

- **report_goal**：把「这次汇报要达成什么」写成可检验目标（`objective` +
  `checkable_outcomes` + `success_criteria`）。场景识别：组会讲方法与进度、
  答辩讲创新点与边界、评审讲结论与证据强度、会议讲一个主结论、合作讲进度风险。
- **audience**：写清 `prior_knowledge`（决定背景铺垫比例）、`concerns`/
  `anticipated_challenges`（决定证据深度与结果取舍）、并落成三个显式字段
  `background_ratio`（low/medium/high）、`terminology_scope`、`evidence_depth`。
  三字段必须与场景一致。

判据与联动规则读 `references/audience-qa-playbook.md` §1–§2。**换了听众，这三
个字段必须跟着变**——这是听众适配是否真实发生的可查证据。

## Step 4 — 主线 + 时长算术 + 页级结构 + 问答准备（Agent 亲自）

基于 Step 2 索引与 Step 3 的目标/听众，通读写 `/app/work/deck.json`（结构见
`references/deck-schema.md`）：

- **时长算术（先做）**：`usable_seconds = time_limit_minutes × 60 − 60`（留问答
  与换场缓冲）；`seconds_per_slide = usable_seconds / slide_limit`。给每页分配
  `time_seconds`（结果页可多、背景/过渡页可少），所有页加总须接近
  `usable_seconds`。12 分钟 12 页是 55 秒/页，不是 60 秒/页。
- **narrative**：`research_question`（一句话）、`gap`、`method`、`key_results`
  （claim + 逐字 value/unit + `strength` + locator + quote）、`conclusion`
  （+`conclusion_strength`）、`limitations`（可为空）。
- **qna**：预判建议 ≥ 3 条追问（`topic` ∈ mechanism/data/control/limitation/
  method/general，至少覆盖三类），每条 `answer_points` + 逐字 `evidence` +
  `reference_page` + `on_stage`。**必含两个「敌意追问」：混杂变量（confound）
  与泛化性（generalisation）**。判据见 `references/audience-qa-playbook.md` §5。
- **slides[]**：按 `section` 组织（title → background → question → method →
  results（可多页）→ discussion → conclusion → references → appendix）。每页：
  `title`（**含发现的完整句，不用裸章节词**）、`claim`（一页一主张）+ `strength`
  （证据强度）、`time_seconds`、`bullets`（短语）、`figure_refs`/`table_refs`
  （对上真图真表 + `kind` + 图注逐字）、`speaker_notes`（过渡/强调/备答）、`qa`
  （本页关联的追问 id）、`evidence`（locator + 逐字 quote + strength）。
- **editorial_decisions（编辑取舍）**：记「哪些内容上页、哪些砍掉 + 理由」，
  `included`/`excluded` 各列，至少一条 `excluded`；每条 slides 主张须能追溯到
  一条 `included` 决策（结构见 `references/deck-schema.md`）。这是「取舍可复核」
  的显式证据。

硬 case 规则（照做）：

- **主结论 vs 支撑细节**：results 页放主结论与关键证据；方法细节、次要对照
  放进 notes 备答、appendix 备用页或 qna，不上 results 主图。
- **数据图 vs 示意图**：`kind: "data"` 只用于论文真实数值图（有轴/误差棒/数值）；
  模型示意、机制草图用 `schematic`/`conceptual`，绝不当实验数据讲。
- **数值/单位**：逐字搬运（如 "3.3–10.4%", "P < 0.05"），不四舍五入、不换
  单位、不合并来源。
- **他人结果 vs 本文结果**：综述/引用他人工作的数值不写成本文 `key_results`；
  要讲就标 `strength: "context"` + 引文出处。
- **结论强度**：`strength` 与证据匹配；讨论里的「可能/提示」标 `hypothesis`，
  不写成 `established`。`conclusion_strength` 与 `key_results` 一致。
- **图表引用**：只引用材料里真实存在的图/表编号（"Fig. 3a" 等子图也要对上
  图注）；材料没有图就 `kind: "none"`，不虚构。
- **同义/缩写**：保持源文印法；等价关系记 `uncertainty`。
- **页数**：不超过 `slide_limit`；超了先并页、删支撑细节，不删主结论页。

深挖抽取判据与场景（标准生成/改版起始 deck/混合材料）时读
`references/scenario-playbooks.md` 与 `references/evidence-mapping.md`。

## Step 5 — deck.json + 画前校验

校验（fail 必须修，warn 是合法科学状态、保留并带进 result.json）：

```bash
python /skills/weekly-skill/scripts/verify_deck.py /app/work/deck.json \
  --materials /app/work/materials_index.json \
  --out /app/work/verify_report.json
```

核心检查（fail 必须修，warn 合法但带进 result.json）：主线四段、一页一主张、
长度上限、figure/table ref 对真图真表、evidence 引文逐字匹配、备注 ≠ 页面文字、
数值带单位反查、**关键数字必须出现在某页可见文本**、**编辑取舍（included/
excluded）**、时长加总、行动式标题、问答建议 ≥3 条 ≥3 类、证据强度合法、页数
上限。exit 0 = 干净（warn 允许）。

失败处置：砍掉无引文的主张/引用或补上引文；**绝不靠编造「修复」**。材料自相
矛盾 → 保引文更强/更具体的那版，双方进 `uncertainty`。

## Step 6 — 渲染可编辑 PPTX

```bash
python /skills/weekly-skill/scripts/make_deck.py /app/work/deck.json \
  -o /app/output/deck.pptx [--template <模板.pptx> | --adapt <起始deck.pptx>] \
  [--style /app/work/style.json] --report /app/work/build_report.json
```

产物：可编辑 `deck.pptx`（标题页含报告目标/听众，正文页 title 占位符 + claim 加粗
+ bullets + 证据脚注「图/表编号 · 定位」+ notesSlide 讲稿含备答/关联追问）。
有模板用 `--template`，改版起始 deck 用 `--adapt`（清空重填、保留母版/主题/页脚），
详见 `references/template-compliance.md`。`--style` 可覆盖字号/字体；中文内容缺
CJK 字体时按 template-compliance.md 设置。

异常处置：python-pptx 缺失 → 脚本自动 pip 安装；仍失败则 `deck.json` +
`deck.md`（deck 的可读渲染）作为可编辑中间件，`render_record` 里 `pptx=null`
+ 原因、`status: "partial"`，不冒充已出 pptx。

## Step 7 — 回读核对 + 导出预览 + 成品结构审计

1. **导出预览**：若环境提供平台 `office-renderer` 工具，优先用它把 PPTX 渲染成
   PDF（工具接口调用）；否则跑脚本（脚本会先试 `office-renderer` CLI，再回退
   LibreOffice/soffice → pdftoppm 出每页 PNG）：

   ```bash
   python /skills/weekly-skill/scripts/export_deck.py /app/output/deck.pptx \
     -o /app/output --report /app/work/export_report.json
   ```

   渲染前用 `font-discovery` 查可用的中文字体，中文内容缺 CJK 字体就换字体再导，
   不带着「变方框」风险交付。**每次后端失败都记入报告**（缺 soffice/pdftoppm、
   坏 PDF 头等），绝不静默跳过。

2. **成品结构审计（读真实 PPTX，不是预览图）**：

   ```bash
   python /skills/weekly-skill/scripts/deckcheck.py /app/output/deck.pptx \
     /app/output
   ```

   检查：画布溢出（形状跑出页面）、字号 < 8 pt、图片拉伸 > 5%（长宽比失真）、
   标题占位符、页码、母版/版式计数（模板继承）。**硬缺陷必须修**（回 Step 6），
   软警告带进 result.json。产出 `deck-audit.json` 作为「导出链路可复核」的证据。

3. **回读核对（抽查 3 页）**：PPTX 每页 title/bullets/脚注与 deck.json 一致吗？
   notesSlide 有讲稿且 ≠ 页面文字吗？图/表编号对得上论文吗？任何一条否 → 回
   对应 Step 修。

## Step 8 — 契约输出与复核

1. 把 `/app/output/result.json` 补成终稿（映射见 `references/output-schema.md`
   §3）：`editable_deck`（pptx 路径/页数/模板/后端）、`page_evidence_map`
   （每页 page_id/claim/strength/refs/locator/quote，落 `page_evidence_map.json`
   + 计数）、`render_record`（preview_pdf/preview_pngs/fonts/template/changes）、
   `report_plan`（报告目标 + 听众画像 + 叙事顺序，供评审独立核验）、`qna`
   （问答准备全文）、`sources`（材料路径 + sha256）；未产出的字段保持 `null` +
   原因。`status` 只有 verify 通过（fail=0）且 PPTX/预览产出成功才 `complete`，
   否则 `partial` + 残留项。`uncertainty` 列引用缺失、字体风险、材料冲突；
   `change_records` 讲清生成/改版轨迹。
2. 校验直到退出码为 0：

   ```bash
   python /skills/weekly-skill/scripts/check_result.py \
     --result /app/output/result.json --case /input/case.json
   ```

3. 完成前三问：每页主张能在论文里找到逐字引文吗（抽查 3 条）？图/表编号对
   得上真图真表、示意图没当数据吗？报告目标/听众/问答与场景一致、未答字段全部
   null + 原因了吗？任一「否」→ 回对应 Step 修复。

## 失败处置速查

| 情况 | 检测 | 动作 |
|-|-|-|
| 材料/案例读不了 | Step 1/2 | 保底已落，`partial_reasons` 点名文件与问题 |
| 报告目标/听众缺失 | verify `report_goal/audience` warn | 建议补写；不阻断交付 |
| 问答不足 3 条/3 类 | verify `qna` warn | 建议补机制/数据/对照/局限/方法追问 |
| 时长加总偏离 | verify `time` warn | 调整每页 time_seconds 或并页/拆页 |
| 裸章节词标题 | verify action-title warn | 改成含发现的完整句 |
| 编辑取舍缺失 | verify `editorial_decisions` warn | 补 included/excluded + 理由 |
| 关键数字未上页 | verify key-number warn | 把数字写进该页可见文本 |
| 画布溢出/字号<8pt/图片拉伸 | deckcheck hard | 修排版：缩框、提字号、还原长宽比 |
| 标题槽/页码缺失 | deckcheck warn | 补标题占位符与页码 |
| 主张引不出引文 | verify `evidence quote not found` | 砍掉或找到引文；绝不无引文写 |
| 图/表引用对不上 | verify `ref not found` | 改对编号或 `kind: "none"` + uncertainty |
| 示意图当数据 | 抽取判断 | `kind` 改 `schematic/conceptual` |
| 结论强度不匹配 | 抽取判断 | `strength` 改 `hypothesis/preliminary` |
| 备注重抄页面 | verify `notes duplicate` | 重写过渡/强调/备答 |
| 页数超限 | verify slide count | 并页、删支撑细节 |
| 文本溢出风险 | verify 长度 warn | 缩短标题/bullet，不缩字号硬塞 |
| 字体缺失 | 导出中文变方框 | 换 CJK 字体重导出；记录 fonts 风险 |
| 导出后端失败 | export 报告逐项记录 | 记入 render_record；PDF null + 原因、status partial |
| python-pptx 缺失 | make_deck 报错 | 自动安装；仍失败 deck.json+deck.md 兜底、status partial |

## 适用边界

适用：论文/研究材料 → 按**指定听众与时长**组织的主线化、可讲解、证据可回溯、
模板合规的学术汇报（生成与起始 deck 改版）。不适用：统计图表的数值计算与方法
选择、科研绘图本身的设计与美化、学术写作润色；**不代讲材料里没有的结论**——
引不出引文就砍掉，是特性不是失败。

## 最小调用示例

见 `examples/README.md`（`paper.txt` + `deck.json` + `make_deck.py` 出
`deck.pptx`），每页 claim/strength/refs/notes/qa/evidence 齐全，明确标注为示例、
非正式案例结果。端到端金标准自测跑 `python scripts/self_test.py`。
