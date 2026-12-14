---
name: academic-ppt-template-adaptation
description: Adapt a paper or research material into a GIVEN PowerPoint template and produce a template-compliant, evidence-traceable academic deck. Extracts the research question, method, results and limitations into a narrative spine; analyzes the template's real capabilities (layouts, placeholders, theme fonts/colors, text-size ladders, anomalies) into a manifest; maps each page's content role to a layout; builds fresh on the target template, or migrates an existing starting deck's native shapes/tables/charts/images/notes into a DIFFERENT target template (part cloning + id/connector/relationship remapping + uniform geometry scaling); extracts source PDF figures with whole-page render + embedded-bitmap + bbox cropping (normalized figure regions); assembles slides via real master/layout placeholders with a capacity ladder (trim bullets, then shrink sizes never below readability floors, then split); binds a dynamic slide-number field; renders a PDF preview; runs a whole-deck consistency scan (overflow, font-size floors, image distortion, theme-inheritance violations) in a fix loop; measures pixel-level geometry (edge-bleed/whitespace) on rendered slides; runs an independent re-render + OOXML inheritance/byte-fidelity audit; and returns a contract-complete result.json with page-level evidence mapping. Use when a task provides a template pptx plus paper/material and audience/duration/slide constraints and asks for academic slides that truly inherit the template, or provides a starting deck whose content must be carried into a target template. Do NOT use for statistical-chart computation, scientific figure design/beautification, or academic prose writing.
---

# 学术 PPT 模板与格式适配 Skill

目标：把研究材料适配进**指定模板**——产出真正继承其母版/版式/主题的可编辑演示：
版式选择有 manifest 依据、每页文字数字与源材料对得上、整册一致性可扫描、导出件
可复核。同时完成「组织页面 + 保留证据映射」：主线四要素、页级主张、图表引用、
讲解顺序、逐页证据定位。

判断（内容→版式映射、主线取舍、修复决策）由 Agent 解析后**亲自完成**；脚本只做
解析、装配、扫描、渲染。全程在 `/app/work` 工作，最终产物进 `/app/output`。
先读 `/input/case.json` 与 `task.md`，**以真实文件为准，不要按记忆或标签假设
材料内容**。

进度自检清单（走一步勾一步）：

```
- [ ] Step 1 读输入 + 亲笔保底 result.json
- [ ] Step 2 解析源材料 + 模板能力分析（脚本）
- [ ] Step 3 主线四要素 + 内容→版式映射决策（Agent 亲自）
- [ ] Step 4 页级大纲 + 版式指定 + 证据映射（Agent 亲自）
- [ ] Step 5 模板内装配 PPTX（脚本）
- [ ] Step 6 渲染预览 + 整册一致性扫描（脚本 → 你决策）
- [ ] Step 7 契约输出 + 复核
```

## 硬规则（违反即产物不合格）

1. **新页只用 `safe_add_slide(layout)`**（脚本内置）：真实克隆版式，绝不复制现有页，
   杜绝 partname 碰撞；
2. **零硬编码视觉**：不写字体名、不写 RGB 颜色；唯一显式排版是字号阶梯（记录在
   build_report）。主题缺 `<a:ea>` 时**保留主题 token、不写替换字体**，把替换风险记入
   `build_report.font_risks`，并在 Step 6 的 PNG 预览里核验 CJK/希腊/数学字形；
   check_deck 的 FONT_OVERRIDE/COLOR_OVERRIDE 为证；
3. **字号有下限**（默认 title≥20 / body≥14 / caption≥10pt）：装不下就走
   裁剪→缩字号→needs_split，绝不压到不可读；
4. **图片不变形**：占位符插入用 center-crop，自由区域用原纵横比 fit；缺图标
   `[图缺失]`，不造假图；
5. **主题色/字体全部继承模板**——换一个模板，产出自动跟随；
6. **每页有 evidence**：source/locator + 逐字 quote，未改写事实；
7. **每页一句主张**：标题写成可讲出口的判断句，不是名词标签。

## Step 1 — 读输入，先落保底产出

1. 读 `/input/case.json` 与 `task.md`。确认：`case_id`、`template.pptx` 路径
   （**必需**——母版/版式/主题的来源）、源材料路径、固定约束（受众/时长/页数）、
   `output_contract`（**dict 或 list；可能不存在**）。若环境提供
   `environment/resources.yaml`，先读它确认预装工具（python-pptx、LibreOffice/soffice、
   pdftotext、pdftoppm）。
   **同时判断输入形态**（决定 Step 5 用哪条装配命令，三者不可混用）：
   - **只有目标模板 + 材料** → `build_deck.py`（从零在目标模板上建册）；
   - **目标模板 + 起始 deck + 材料**（最常见，题面「需要编辑/适配时提供实际起始
     deck」）→ `migrate_deck.py`（把起始 deck 内容迁进目标模板）；
   - **只有起始 deck、无独立目标模板** → `build_deck.py --edit`（原地改，保留未触碰页）。
2. **立刻写** `/app/output/result.json` 保底版：`case_id` + 契约全部字段（有契约
   逐字段镜像——dict 用其键、list 用每项的 `name`；无契约用
   references/output-schema.md §3 默认契约）+ 每字段 `null` + `null_reasons` +
   `status: "running"`。之后每个 Step 只增强、不删除已填字段。
   一键生成：`python /skills/weekly-skill/scripts/init_result.py --case
   /input/case.json --output /app/output`；跑不了就**亲笔写**，保底不等脚本。
3. 脚本一律绝对路径调用（`/skills/weekly-skill/scripts/...`）。

**异常处置**：case.json 读不了 → result.json 写 `status: "failed_input"` + 原因，
停止并如实报告；模板路径不存在/不可读 → 记入 `uncertainty`，build_deck 会自动
回退默认模板并记录（保底优先于完美）。

## Step 2 — 解析源材料 + 模板能力分析（脚本）

```bash
python /skills/weekly-skill/scripts/parse_sources.py --input <材料文件或目录> \
  --out /app/work/materials_index.json
python /skills/weekly-skill/scripts/extract_figures.py --pdf <材料.pdf> \
  --out /app/work/figures --report /app/work/figures_report.json \
  [--bboxes /app/work/figure_bboxes.json]
python /skills/weekly-skill/scripts/analyze_template.py <模板.pptx> \
  --out /app/work/manifest.json
```

`extract_figures.py` 在材料为 PDF 且需要原图时运行：整页渲染（pdftoppm，150dpi，稳
在）+ 内嵌位图抽取（PyMuPDF 可用时）+ **bbox 裁图**；`figures_report.json` 给出每页/
每图/每裁图 PNG 路径与像素尺寸。矢量图不在此栅格化——按整页 PNG 引用并保留原 caption。
工具缺失时如实 `render_gap`，不编造图。

**bbox 裁图**（图能精确定位时用，比整页截图更聚焦、更贴合图注）：先渲染页码定位
图区，再写 `figure_bboxes.json`（`[{"name","page","x0","y0","x1","y1"}]`，归一化
0–1、左上角原点），跑 `extract_figures.py --bboxes` 得到 `crop-<name>.png`；outline
里 `figures[].path` 引用该裁图。**定不准就退回整页 PNG**——绝不裁错图。

读回两个 JSON：

- `materials_index.json`：各文件 sha256 与状态、按页/段/行索引的文本、
  `figures_tables`（图/表编号清单与定位）、公式行；
- `manifest.json` 四块（**模板能力清单是本 Skill 的核心差异化**）：
  - `suggested_role_mapping`：六个角色（title/section/content/two_content/picture/closing）
    → 版式候选及评分；
  - `themes`：主题色板与主题字体——后面一切视觉继承的来源；
  - `text_style_ladders_pt` + `readability_floors_pt`：字号阶梯与下限；
  - `anomalies`：无标题版式、超小正文占位符、无图片版式等——Step 3/4 映射时
    绕开或补偿。

**异常处置**：PDF 提示文字极少（扫描件）→ 记 `uncertainty`，可用容器 ocr-tool 就
OCR 后重跑解析；某文件 `status: "error"` → 不编造其内容；manifest 打不开
（UNREADABLE_PPTX）→ 换案例其他 pptx 或在 result.json 标注并走默认模板回退。

## Step 3 — 主线四要素 + 内容→版式映射决策（Agent 亲自）

先按受众定叙事骨架（组会讲方法与进度 / 答辩讲创新与边界 / 评审结论先行，判据与
页配比见 references/scenario-playbooks.md），再**亲自**从材料提炼主线四要素，写入
大纲文件的 `narrative` 节：

- **problem**：论文攻击什么问题，附逐字引文；
- **method**：核心思想一句话，附图表/章节指针；
- **results**：头条数字带单位和出处表；
- **limitations**：优先论文自己的 limitations 节；缺失就明说，presenter 推断的
  caveat 显式标注。

引文规则：从解析文本**逐字复制**（只修 PDF 换行）；保留定位；`quote` 字段内绝不改写。

再**亲自**逐页决定内容角色与版式——这一步不交给脚本。角色→版式判据（manifest 里
有评分依据）：

| 角色 | 最佳版式特征 | manifest 证据 |
|-|-|-|
| title | center_title + subtitle | suggested_role_mapping.title 最高分 |
| section | center_title | 同上（section 键） |
| content | title + 1 个正文占位符 | body_count==1 |
| two_content | title + ≥2 正文占位符 | body_count≥2 |
| picture | title + 图片占位符 + 正文 | picture_count≥1；无图片版式→图片走自由区域 |
| closing | center_title + subtitle | title 候选复用 |

配套硬判据（Step 4/5/6 都要用）：
- **每页一句主张**；**时长预算**约 60–75 秒/页，案例给 `slide_count` 以案例为准；
- **砍页优先级** P0→P1→P2→P3，从 P3 开始砍，砍掉的进 `cut_log`；
- **容量阶梯**：装不下时裁剪→缩字号（有地板）→拆页，绝不压到不可读；
- **anomalies 内化**：无标题版式只用于 backup；超小正文占位符（<0.8in）装不下多少
  字，选它就得砍内容；无图片版式的模板，图片页照样做，图片自动走自由区域。

产出 `/app/work/audience_plan.json`：`goal`、`scenario`、页配比决策、每页角色与版式
候选（对照 manifest 的 anomaly 处置）、依据。

## Step 4 — 页级大纲与版式指定（Agent 亲自）

按 references/output-schema.md §2 的 schema 写 `/app/work/outline.json`。每页：

- `type`（角色）+ `layout`（可选：**显式版式名或索引，必须从 manifest 抄写**，
  优先于角色映射；不凭记忆造名字）+ `priority`（P0–P3）+ `time_seconds`（本页
  讲演秒数，与 `duration_minutes` 的可用预算一致，见下方时长校验）；
- 唯一主张（title）+ ≤5 条要点（bullets，level 0-4）+ figures（图路径 + caption +
  status）；
- `evidence`（locator 文件+页/节、逐字引文 ≤40 词、strength 四档：direct/indirect/
  inferred/gap——gap 打 `[证据缺口]`，**绝不编造**）；
- `notes`（口语化讲稿：过渡句、数字读法、指图动作；不复读 bullets）；
- `qa`（预期追问，**全册合计 ≥3 条、覆盖 ≥3 类主题**）：每条 `q`/`a`（口径与页面
  一致）+ `topic`（mechanism/data/control/limitation/method/general 之一）+ `evidence`
  （`quote` 逐字引文 + `locator`，支撑该回答；引文逐字找不到会 fail）+ `page_ref`。

图表页规则：引用论文原图（解析产物里的图片文件）+ 原文 caption；`kind` 区分
data（实验数据图）与 schematic/conceptual（示意图），**示意图不得当数据展示**。
材料没图就 `kind: "none"`，不虚构。

**异常处置**：材料撑不起某关键页 → evidence 用 `gap` + 明确缺口描述；无逐字引文
支撑的数字 → 不上页或标 `inferred`；取舍全部进 `cut_log`。

**画前校验（fail-stop，渲染前必须过）**：写完整 outline 后立刻跑，把「证据是否真
能对上材料」变成脚本闸门，而不是靠自觉：

```bash
python /skills/weekly-skill/scripts/verify_outline.py \
  --outline /app/work/outline.json --materials /app/work/materials_index.json \
  --limit <案例页数> --out /app/work/verify_outline_report.json
```

exit 0 = 干净（warn 允许）。硬失败项：evidence 缺 locator/缺逐字 quote、quote 在材料
里**逐字找不到**、figure 标 available 但图注对不上材料且文件不存在、备注复读页面、
页数超上限、**qa 回答的 evidence.quote 逐字找不到**。**绝不靠编造引文「修复」**——
引不出引文就砍该主张或改 `inferred`。warn（合法但建议补）：`deck.audience`/`goal`/
`audience_prior` 缺失、qa <3 条或 <3 类主题、`time_seconds` 总时长偏离 `duration_minutes`
可用预算（分钟×60−60）>15%、裸章节词标题。

## Step 5 — 模板内装配 PPTX（脚本）

### 5a. 只有目标模板 + 材料 → 从零建册

```bash
python /skills/weekly-skill/scripts/build_deck.py --outline /app/work/outline.json \
  --template <模板.pptx> --out /app/output/deck.pptx \
  --max-slides <案例页数约束> --report /app/work/build_report.json
```

### 5b. 目标模板 + 起始 deck + 材料 → 迁移内容（**常见场景，别混用**）

起始 deck 的内容要**迁进目标模板**，而不是在起始 deck 上原地改、也不是把目标模板
当空白重写。用 `migrate_deck.py`：

```bash
python /skills/weekly-skill/scripts/migrate_deck.py \
  --outline /app/work/outline.json \
  --template <目标模板.pptx> --starting-deck <起始deck.pptx> \
  --out /app/output/deck.pptx --report /app/work/migrate_report.json
```

**stdlib 降级**：`migrate_deck.py` 依赖 python-pptx，容器里 ImportError 时**不阻断主路径**——
把起始 deck 的内容读进 outline（每页 `source_slide_index` 指认来源，`title/bullets/figures`
填迁移内容），再走 5a 从目标模板重建；「原生表格/图表/自定义形状的部件克隆」在 stdlib
降级下退化为「文本+图片重排」，需在 `template_inheritance` 记录 degradation 与
migrated_shape_types=[]。

outline 里每页用 `source_slide_index`（1 起）指名要迁移的起始 deck 页；页内
`title/bullets/figures/notes` 只覆盖你改动的部分，未指定的字段保留迁移来的内容。
脚本对标题/副标题/正文重绑定到目标版式占位符（保留目标 bodyPr/lstStyle 以继承
主题），对图片/原生表格/图表/自定义形状做深拷贝 + 唯一 `p:cNvPr/@id` 重赋值 +
连线 `stCxn/endCxn` 重映射 + `r:embed/id/link` 重映射（图片成为目标包内独立部件）
+ 尺寸变化时等比缩放，页脚/页码留给目标模板。迁移后把「迁移报告」并入 result.json
的 `template_inheritance`，使「内容来自起始 deck、版式来自目标模板」可查。

### 5c. 只有起始 deck、无独立目标模板 → 原地编辑（python-pptx 路径；stdlib 降级见下）

```bash
python /skills/weekly-skill/scripts/build_deck.py --outline /app/work/outline.json \
  --template <起始deck.pptx> --edit --out /app/output/deck.pptx \
  --report /app/work/build_report.json
```

**stdlib 降级**：`build_deck.py` 的标准库版不支持 `--edit`（无 python-pptx）。此时把起始
deck 的内容读进 outline（`title/bullets/figures/notes`），再走 5a 以 `--template <起始
deck.pptx>` 重建；「未触碰页保持原样」这一保证在 stdlib 降级下无法做到，需在 result.json
的 `template_inheritance` 中如实记录该降级（edits_faithful=false, reason=stdlib_no_pptx）。

outline 用三个字段表达编辑意图（schema 见 references/output-schema.md §2）：
`pages[].slide_index`（改起始 deck 的第 n 页；缺省=追加新页）、`pages[].bullets/notes`
（只覆盖指定的内容，未指定字段不动）、`outline.delete_slides`（删第 n 页）。脚本对
**未触碰页零写入**，并在 `build_report.edit` 记录 edited/added/deleted/untouched 与
`untouched_mismatches`（逐页文本回读比对，必须为空）。

读回 `build_report.json`：

- 每页 `fit`（est_h/avail_h/ratio、size_overrides_pt、needs_split、trimmed_count）
  与 `trims`（被阶梯裁掉的 bullet 明细）；
- `layout_usage`（每页实际版式与选择方式——模板继承对账依据）、`demotions`
  （超预算降级为 backup 的页）、`figure_status`、`adaptations`、`warnings`。

**needs_split 或 SLIDE_BUDGET_EXCEEDED 的页 → 回 Step 4 精简文字/重排/换更好的真实版式**
（**绝不靠增删页数解决密度**——固定页数是硬约束，改文字而非加页）。迭代 ≤2 轮，
变更记入 `change_records`。

## Step 6 — 渲染预览 + 整册一致性扫描（脚本 → 你决策）

> **stdlib 降级**：`render_preview.py` / `check_deck.py` 依赖 python-pptx。容器里
> ImportError 时跳过这两步，改跑 `audit_delivery.py`（纯 stdlib，见下 3）做
> OOXML 继承链 + 模板字节保真 + 源哈希审计，并在 result.json 记
> `degradation=stdlib_no_pptx`；build_deck.py 主路径不受影响。

```bash
python /skills/weekly-skill/scripts/render_preview.py \
  --pptx /app/output/deck.pptx --outdir /app/output/previews
python /skills/weekly-skill/scripts/check_deck.py \
  /app/output/deck.pptx --out /app/work/check_report.json \
  --pdf /app/output/previews/deck.pdf
```

1. render_report 审计：`slides_without_notes` 必须为 0（讲稿是交付物）；
   `gap_marker_count` 与 outline 里的 missing 图数量一致；无 LibreOffice →
   `render_gap` **如实**写进 result.json（status:"unavailable" + 原因）。
2. **像素级几何**（render_report 的 `pixel` 块）：每页 PNG 的 `min_edge_margin`
   （内容距边最小占比）与 `content_area_frac`。`edge_bleed`（贴边 <1%）或 `sparse`
   （内容占比 <15%）的页 → 回 Step 4/5 调边距/换版式/增内容，把「批量一致性」从
   印象变成数字。无 PNG（无 LibreOffice）时该块为空，不阻断。
2. check_deck findings 逐条读（**整册字体/字号/溢出/变形检查是本 Skill 的核心资产**，
   每条 finding 带 `fix` 指引），error 级必须处理：
   - `OVERFLOW_EST` → 改 outline（删 bullet/降层级/拆页/换版式），回 Step 5 重跑；
   - `FONT_SIZE_FLOOR` / `IMAGE_DISTORTION` → 按 fix 处置；
   - `PDF_PAGE_MISMATCH` → 重导出 PDF；
   - `FONT_OVERRIDE` / `COLOR_OVERRIDE`（warn）→ 说明或修正；本包装配本应零硬编码，
     出现即回查 outline/装配路径。

修复循环最多 2 轮；仍剩 error 就在 result.json 如实标注 `partial` + 残留项。

3. **独立重渲染审计**（把「能否复跑、模板是否真套用」从自觉变成脚本闸门）：

```bash
python /skills/weekly-skill/scripts/audit_delivery.py \
  --pptx /app/output/deck.pptx --outdir /app/output/previews \
  --template <目标模板.pptx> --sources <材料文件或目录> \
  --out /app/work/audit_report.json
```

audit_report 四项：`ooXML_chain`（每页 slide→layout→master→theme 关系逐条解析，
缺关系即 error）；`template_fidelity`（目标模板的 master/layout/theme 部件与最终 deck
**逐字节比对**，changed/missing 如实列出）；`source_hashes`（源文件 sha256 重算，防
篡改）；`rerender`（独立 soffice→pdftoppm 重渲染，PDF 页数=slide 数、PNG 非空白）。
`ooXML_chain` 有 error 或 `template_fidelity.ok=false` 即回 Step 5 修复；渲染工具缺失
则如实记 `render_gap`，不冒充已出 PDF。

## Step 7 — 完成契约输出与复核

1. 把 `/app/output/result.json` 补成终稿：契约字段全部填充；`editable_deck`、
   `page_evidence_map`（逐页 claim/locator/quote/strength）、`render_record`、
   `template_inheritance`（layouts_used 从 build_report 读回、主题字体/色板摘要、
   size_overrides 审计——`hardcoded_visual_overrides` 恒为 0）、`consistency_scan`
   （check_report 摘要 + fix_rounds）、`sources`（含 sha256）、`cut_log`、`qa_prep`、
   `uncertainty`、`change_records`；status 置 `complete`（或 `partial` + 原因）。
2. 另写人类可读的 `/app/output/outline.md`：大纲 + 版式映射决策表 + 取舍决策表 +
   问答清单（可编辑产物）。
3. 校验直到退出码为 0：

```bash
python /skills/weekly-skill/scripts/check_result.py \
  --result /app/output/result.json --case /input/case.json
```

4. 自查三问：每页版式真的来自模板（layout_usage 可对账）？每页文字数字与源材料
   逐字一致（evidence 可复核）？整册一致性（字号地板/图片不变形/零硬编码）扫描
   通过或如实标注？任何一问答"否"→ 回对应 Step 修复。

## 异常处理

所有失败路径带机器可读原因码，处置见 references/exceptions.md（TEMPLATE_MISSING /
LAYOUT_NOT_FOUND / NO_BODY_PLACEHOLDER / IMAGE_FILE_MISSING / NEEDS_SPLIT /
FONT_SIZE_FLOOR / IMAGE_DISTORTION / PDF_PAGE_MISMATCH 等）：能自动补偿的自动补偿并
记入报告，不能的显式落进 result.json 的 uncertainty/limitations，绝不静默吞掉。

## 适用边界

适用：给定模板 + 论文/材料 + 受众/时长/页数约束的学术汇报适配；换模板重跑产出
自动跟随主题。不适用：无模板的通用 PPT 生成、论文精读本身、科研绘图素材生产
（相邻课题职责）；不代答「材料里不存在的数据」——缺口如实标注是特性，不是失败。

## 文件

- `scripts/parse_sources.py` — 源材料解析（只读，带 sha256 与定位；纯 stdlib 文本回退）
- `scripts/extract_figures.py` — PDF 图提取（整页渲染 + 内嵌位图 + bbox 裁图，可降级）
- `scripts/analyze_template.py` — 模板能力清单（**纯 stdlib**；只读；核心差异化）
- `scripts/verify_outline.py` — 画前校验 fail-stop（**纯 stdlib**；证据逐字回验 + 图号 + 数字反查 + 备注去重）
- `scripts/build_deck.py` — 模板内装配（**纯 stdlib**；从零建册，空 spPr 继承版式几何；模板母版/版式/主题逐字节保真）
- `scripts/stdlib_pptx.py` — 纯 stdlib 的 PPTX 读写助手（zipfile + xml.etree）
- `scripts/migrate_deck.py` — 起始 deck → 目标模板迁移（需 python-pptx；占位符重绑定 + 部件克隆 + 关系重映射 + 等比缩放；缺包时降级到 5a）
- `scripts/audit_delivery.py` — 独立重渲染审计（OOXML 继承链 + 模板字节保真 + 源哈希 + 重渲染核对；纯 stdlib）
- `scripts/render_preview.py` — PDF 渲染 + 往返校验 + 像素级几何（edge_bleed/留白）
- `scripts/check_deck.py` — 整册一致性审计（fix 循环的输入；核心资产）
- `scripts/check_result.py` — result.json 契约校验
- `scripts/init_result.py` — result.json 保底脚手架
- `scripts/tmpl_common.py` — 共享库（几何/主题/容量估算/角色映射/动态页码）
- `references/output-schema.md` — outline.json / result.json 数据模式
- `references/template-adaptation.md` — 映射/阶梯/图片/颜色规则细节
- `references/scenario-playbooks.md` — 三场景判据
- `references/exceptions.md` — 异常码字典与处置路径
- `examples/` — 最小调用示例

依赖：**纯 Python 标准库**（zipfile / xml.etree / json / re），`analyze_template.py` 与
`build_deck.py` 在无第三方包的评测容器里也能产出可编辑 deck；无需 python-pptx。
PDF 预览用环境 LibreOffice（render_preview.py 自动发现，缺失时如实记录 render_gap）；
`check_deck.py` / `migrate_deck.py` / `render_preview.py` 依赖 python-pptx，容器里若
ImportError 则按 exceptions.md 记录 degradation 并跳过，**不阻断 build_deck.py 的主路径**。

## 最小调用示例

见 `examples/README.md`（`paper.txt` + `outline.example.json` + `build_deck.py`
出 `deck.pptx`），每页 claim/evidence/notes 齐全，明确标注为示例、非正式案例结果。
