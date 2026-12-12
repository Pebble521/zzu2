---
name: academic-ppt-editing
description: Generate and edit a main-line-driven, evidence-traceable, template-compliant academic slide deck. Extracts the research question, method, key results, conclusion and limitations into a narrative backbone; designs one page-level claim per slide with figure/table references and separated speaker notes; renders an editable PPTX (honoring a provided master/layout template, or adapting and editing an existing deck with page-level diff and rollback) plus PDF/PNG previews; and writes a page-level evidence map tying every slide back to a figure, table, section or page with verbatim quotes. Use when the task is to generate or edit an academic presentation deck from paper or case material and the deck must be editable, template-faithful, and reviewer-verifiable. Do NOT use for statistical-chart numerical computation, scientific figure design/beautification, or academic prose writing.
---

# 学术 PPT 生成与编辑：主线抽取 → 页级结构 → 证据映射 → 渲染 → 导出 → 改版

目标：把论文变成**主线成立、页序可讲、证据可回溯、模板可套、打开可编辑**的
学术汇报，而不是把摘要段落切块贴页。判断（主线、主张、图表取舍、备注）由
Agent 读材料后**亲自完成**；脚本只做解析、校验、渲染、导出。全程在
`/app/work` 工作，最终产物进 `/app/output`。先读 `/input/case.json` 与
`task.md`，**以真实文件为准，不要按记忆或标签假设材料内容**。

## 红线（脚本强制，非自律）

1. **主线先行**：先写 `narrative`（问题/方法/结果/结论/局限），再按 `section`
   组织页序；不按段落顺序搬运。
2. **一页一主张**：每页一个 `claim`（一句话），`bullets` ≤ 5 条、每条 ≤ 90
   字符；标题 ≤ 60 字。超限是 warn/fail。
3. **图表必须对上真图真表**：`figure_refs[].ref` 要在材料图/表编号里找到；
   `kind` 区分 `data`（实验数据图）与 `schematic/conceptual`（示意图），**示意
   图不得当数据展示**。
4. **证据必带逐字引文 + 定位**：`evidence[].quote` 与解析文本匹配不上是 fail。
   数值/单位逐字搬运，不四舍五入、不换算。
5. **备注与页面分离**：`speaker_notes` 写过渡/强调/备答，不重抄 bullet；重抄
   是 fail。
6. **模板不得被覆盖**：`--template` 用其母版/主题，`--adapt` 清空重填但保留
   母版/配色/页脚；标题、页脚、配色不另画。

进度自检清单（走一步勾一步）：

```
- [ ] Step 1 读输入 + 亲笔保底 result.json
- [ ] Step 2 解析材料（脚本）
- [ ] Step 3 主线 + 页级结构（Agent 亲自）
- [ ] Step 4 deck.json + 画前校验
- [ ] Step 5 渲染可编辑 PPTX
- [ ] Step 6 回读核对 + 导出预览
- [ ] Step 7 契约输出 + 校验
```

## Step 1 — 读输入，亲笔保底

1. 读 `/input/case.json` 与 `task.md`。确认：`case_id`、材料路径（论文 PDF /
   数据表 / 起始 deck）、模板路径（若给）、观众/时长/页数上限、`output_contract`
   （dict / list / 可能不存在）。若环境提供 `environment/resources.yaml`，先读它
   确认预装工具（python-pptx、LibreOffice/soffice、pdftoppm）与脚本解释器。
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

材料含论文 PDF 时，同步提取可用图（给后续"图表插入"用，不重画、不美化）：

```bash
python /skills/weekly-skill/scripts/extract_figures.py --pdf <论文.pdf> \
  --outdir /app/work/figures --report /app/work/figures_report.json
```

读回 `materials_index.json`：各文件 sha256/状态、章节/页文本（已按段落索引）、
`figures_tables`（图/表编号清单）、公式行；`.pptx` 起始 deck 会额外给出页数
与每页文本/备注。读回 `figures_report.json`：整页 PNG（按页号）与内嵌图片
（按页/序号）。**引文从解析文本逐字复制**（只修 PDF 换行），定位（文件 +
页/节/行）随之确定——没有定位的引文不算证据。

**异常处置**：PDF 文字极少（扫描件）→ 记 `uncertainty`，有 OCR 就 OCR 重跑；
某文件 `status: "error"` → 不编造其内容，缺口进 `uncertainty`。

## Step 3 — 主线 + 页级结构（Agent 亲自）

这是 agent-in-the-loop 的核心步骤——**不要交给脚本**。基于 Step 2 索引通读
材料，写 `/app/work/deck.json`（结构见 `references/deck-schema.md`）：

- **narrative**：`research_question`（一句话）、`gap`、`method`、`key_results`
  （claim + 逐字 value/unit + locator + quote）、`conclusion`、`limitations`
  （可为空）。
- **numbers（数字账本）**：页面每个带单位的数字都要能回到原文——要么进
  `narrative.key_results`，要么登记进顶层 `numbers[]`（value/unit/locator/
  quote/origin）。`verify_deck` 反查源文与账本，找不到就 fail，逼你**逐字搬运**
  或砍掉，不靠"看着差不多"写数。
- **slides[]**：按 `section` 组织（title → background → question → method →
  results（可多页）→ discussion → conclusion → references）。每页：
  `title`（短）、`claim`（一页一主张）、`bullets`（短语）、`figure_refs`/
  `table_refs`（对上真图真表 + `kind` + 图注逐字）、`speaker_notes`（过渡/
  强调/备答）、`evidence`（locator + 逐字 quote）。

硬 case 规则（照做）：

- **主结论 vs 支撑细节**：results 页放主结论与关键证据；方法细节、次要对照
  放进 notes 备答或 discussion 页，不上 results 主图。
- **数据图 vs 示意图**：`kind: "data"` 只用于论文真实数值图（有轴/误差棒/数值）；
  模型示意、机制草图用 `schematic`/`conceptual`，绝不当实验数据讲。
- **数值/单位**：逐字搬运（如 "3.3–10.4%", "P < 0.05"），不四舍五入、不换
  单位、不合并来源。
- **他人结果 vs 本文结果**：综述/引用他人工作的数值不写成本文 `key_results`；
  要讲就标 `kind: "context"` + 引文出处。
- **图表引用**：只引用材料里真实存在的图/表编号（"Fig. 3a" 等子图也要对上
  图注）；材料没有图就 `kind: "none"`，不虚构。
- **图表插入**：有真实图时，把 `figure_refs[].image` 填成提取出的图片路径
  （整页 PNG 或内嵌图），`make_deck.py` 会在页面右侧按比例放置、正文自动收窄，
  不重叠。图必须能对到论文真图（`caption_quote` 逐字锁定）；**提取不到就只
  引用不插图**（`image` 留空），不重画、不放占位图。示意/概念图（`kind:
  schematic/conceptual`）优先放原图，不自行重绘成"数据图"。
- **同义/缩写**：保持源文印法；等价关系记 `uncertainty`。
- **页数**：不超过 `slide_limit`；超了先并页、删支撑细节，不删主结论页。

深挖抽取判据与场景（标准生成/改版起始 deck/混合材料）时读
`references/scenario-playbooks.md` 与 `references/evidence-mapping.md`。

## Step 4 — deck.json + 画前校验

校验（fail 必须修，warn 是合法科学状态、保留并带进 result.json）：

```bash
python /skills/weekly-skill/scripts/verify_deck.py /app/work/deck.json \
  --materials /app/work/materials_index.json \
  --out /app/work/verify_report.json
```

核心检查：一页一主张（claim 非空、多句 warn）、长度上限、figure/table ref 对
真图真表（caption_quote 逐字不匹配也 fail）、evidence 引文逐字匹配、备注 ≠
页面文字、**数值带单位反查（源文/账本都没有 = fail）**、主线四段覆盖、页数
上限。exit 0 = 干净（warn 允许，但数字编造、图注错配是 fail，必须修）。

失败处置：砍掉无引文的主张/引用或补上引文；**绝不靠编造"修复"**。材料自相
矛盾 → 保引文更强/更具体的那版，双方进 `uncertainty`。

## Step 5 — 渲染可编辑 PPTX

```bash
python /skills/weekly-skill/scripts/make_deck.py /app/work/deck.json \
  -o /app/output/deck.pptx [--template <模板.pptx> | --adapt <起始deck.pptx>] \
  [--style /app/work/style.json] --report /app/work/build_report.json
```

产物：可编辑 `deck.pptx`（每页 title 占位符 + claim 加粗 + bullets + 证据脚注
"图/表编号 · 定位" + notesSlide 讲稿）。有模板用 `--template`，改版起始 deck 用
`--adapt`（清空重填、保留母版/主题/页脚），详见
`references/template-compliance.md`。`--style` 可覆盖字号/字体；中文内容缺
CJK 字体时按 template-compliance.md 设置。

`build_report.json` 记录**模板继承关系**（`mode`、`template`、`slide_size`、
`masters[]` 的母版名与版式清单、每页 `layout/title_ph/body_ph`），使"母版、
版式、占位符继承关系可查"成为可复核证据，而非口头声明。每页脚注/后备文本框
位置按**实际画布宽高比例**计算，4:3、16:9、A4 等不同模板不溢出。

异常处置：python-pptx 缺失 → 脚本自动 pip 安装；仍失败则 `deck.json` +
`deck.md`（deck 的可读渲染）作为可编辑中间件，`render_record` 里 `pptx=null`
+ 原因、`status: "partial"`，不冒充已出 pptx。

## Step 6 — 回读核对 + 导出预览

```bash
python /skills/weekly-skill/scripts/export_deck.py /app/output/deck.pptx \
  -o /app/output --report /app/work/export_report.json
```

链：pptx →（LibreOffice headless）→ PDF →（pdftoppm）→ 每页 PNG。**每次后端
失败都记入报告**（缺 soffice/pdftoppm、坏 PDF 头等），绝不跳过。把 `deck.json`
与 `deck.pptx` 一起留在 `/app/output` 作为可编辑主源与机读证据映射；PDF/PNG 即
渲染预览。

回读核对（人工/Agent 抽查 3 页）：PPTX 打开后每页 title/bullets/脚注与
deck.json 一致吗？notesSlide 有讲稿且 ≠ 页面文字吗？图/表编号对得上论文吗？
字体有中文变方框风险吗？任何一条否 → 回 Step 3/4/5 修。

## Step 7 — 契约输出与复核

1. 把 `/app/output/result.json` 补成终稿（映射见 `references/output-schema.md`
   §3）：`editable_deck`（pptx 路径/页数/模板/后端）、`page_evidence_map`
   （每页 page_id/claim/refs/locator/quote，落 `page_evidence_map.json` + 计数）、
   `render_record`（preview_pdf/preview_pngs/fonts/template/changes）、`sources`
   （材料路径 + sha256）；未产出的字段保持 `null` + 原因。`status` 只有
   verify 通过（fail=0）且 PPTX/预览产出成功才 `complete`，否则 `partial` +
   残留项。`uncertainty` 列引用缺失、字体风险、材料冲突；`change_records`
   讲清生成/改版轨迹。

   多轮迭代：改版前把上一版 `deck.json` 另存为 `deck.vN.json`（N 递增），
   改完跑 `scripts/diff_deck.py deck.vN.json deck.json --out
   /app/work/diff_vN.json`，把逐页"增/删/改/不变 + 字段级 before/after"写进
   `render_record.changes`，改坏时用上一版 deck.json 重跑 `make_deck.py` 回退。
   不回退改坏渲染文件，回退到 deck.json（单一事实来源）再重渲染。

2. 校验直到退出码为 0：

   ```bash
   python /skills/weekly-skill/scripts/check_result.py \
     --result /app/output/result.json --case /input/case.json
   ```

3. 完成前三问：每页主张能在论文里找到逐字引文吗（抽查 3 条）？图/表编号对
   得上真图真表、示意图没当数据吗？未答字段全部 null + 原因了吗？任一"否"→
   回对应 Step 修复。

## 失败处置速查

| 情况 | 检测 | 动作 |
|-|-|-|
| 材料/案例读不了 | Step 1/2 | 保底已落，`partial_reasons` 点名文件与问题 |
| 主张引不出引文 | verify `evidence quote not found` | 砍掉或找到引文；绝不无引文写 |
| 数字源文/账本都找不到 | verify `number/unit ... not found` | 逐字搬运或砍掉该数；登记进 `numbers[]` 带 locator+quote |
| 图注对不上 | verify `caption_quote ... not found` | 改对图注逐字引文或改 `ref` |
| 示意图当数据 | 抽取判断 | `kind` 改 `schematic/conceptual` |
| 备注重抄页面 | verify `notes duplicate` | 重写过渡/强调/备答 |
| 页数超限 | verify slide count | 并页、删支撑细节 |
| 文本溢出风险 | verify 长度 warn | 缩短标题/bullet，不缩字号硬塞 |
| 字体缺失 | 导出中文变方框 | 换 CJK 字体重导出；记录 fonts 风险 |
| 导出后端失败 | export 报告逐项记录 | 记入 render_record；PDF null + 原因、status partial |
| python-pptx 缺失 | make_deck 报错 | 自动安装；仍失败 deck.json+deck.md 兜底、status partial |

## 适用边界

适用：论文/研究材料 → 主线化、可讲解、可编辑、模板合规的学术汇报 PPT 的
**生成**与**起始 deck 改版**。不适用：统计图表的数值计算与方法选择、科研
绘图本身的设计与美化、学术写作润色；**不代讲材料里没有的结论**——引不出
引文就砍掉，是特性不是失败。

## 最小调用示例

见 `examples/README.md`（`paper.txt` + `deck.json` + `make_deck.py` 出
`deck.pptx`），每页 claim/refs/notes/evidence 齐全，明确标注为示例、非正式
案例结果。
