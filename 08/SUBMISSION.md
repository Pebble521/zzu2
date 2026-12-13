# SUBMISSION — 按听众与时长组织学术汇报的 Skill

## 好任务

同一份研究，组会要讲清方法与进度、答辩要讲清创新点与边界、评审要讲清结论与
证据强度；听众、时长、页数共同约束「哪些内容上页、按什么顺序讲、每页留一句
什么话」。通用 Agent 在这个环节的失败高度集中且不可见：把摘要和正文段落按顺序
贴页导致主线丢失；引用了论文里不存在的图表编号；把机制示意图当成实验数据；
数值和单位在搬运中被改写；把讨论里的「可能/提示」讲成定论；不区分组会/答辩/
评审，同一套页面应付所有听众；讲解备注缺失或只是重抄页面文字；被追问时没有
任何准备。

本作品解决这条完整链路：**科研材料 → 报告目标/听众画像 → 主线 → 页级主张（带
证据强度）→ 问答准备 → 可编辑且模板合规的 PPTX → 可核验的证据映射与渲染预览**，
把「能讲、能核、能改、能答、能复跑」作为完成标准，而非「生成了多少页」。

## 好作品

一个可被 Agent 调用的 Skill（`SKILL.md` + 脚本 + 参考文档 + 示例），工作流为：

1. **解析材料**：`parse_sources.py` 把论文 PDF/文本/数据表/起始 deck 变成
   locator-indexed 索引（sha256、按页/段文本、图/表编号清单）。
2. **亲笔保底**：`init_result.py` 按 case 的 `output_contract` 写 result.json
   脚手架（字段齐全、null + 原因、status=running；`report_plan`/`qna`/`sources`
   额外必填）。
3. **报告目标 + 听众画像**（先于主线）：Agent 写 `meta.report_goal`（可检验
   目标）与 `meta.audience`（prior_knowledge → background_ratio /
   terminology_scope / evidence_depth 三字段联动），据此决定取舍。
4. **主线 + 时长算术 + 页级结构 + 问答 + 编辑取舍**：Agent 写 `narrative`（问题/
   缺口/方法/关键结果/结论/局限，带 `strength`）+ 每页 `time_seconds`（加总须接近
   `时长×60−60`）+ `qna`（预判 mechanism/data/control/limitation/method 追问，
   建议 ≥3 条且 ≥3 类，必含混杂变量与泛化性两个敌意追问）+ `slides[]`（每页
   一句 `claim` + `strength`、行动式标题、短语 `bullets`、对上真图真表的
   `figure_refs`、分离的 `speaker_notes`、逐字 `evidence.quote` + locator、`qa`
   关联）+ `editorial_decisions`（included/excluded 各列 + 理由，至少一条 excluded，
   使「从材料到成稿的取舍」可复核）。
5. **画前门禁（分级）**：`verify_deck.py` **fail** 强制「图表编号对上真图真表、
   证据引文逐字匹配、备注 ≠ 页面文字、主线四段覆盖、证据强度合法、页数上限」；
   **warn** 提示「报告目标/听众画像偏薄、问答 <3 条或 <3 类、时长加总偏离、
   裸章节词标题、编辑取舍缺失、关键数字未出现在页可见文本」，不阻断交付但带进
   result.json。
6. **模板合规渲染**：`make_deck.py` 用 `--template`（套母版/主题）或
   `--adapt`（清空重填起始 deck、保留母版/配色/页脚）生成可编辑 PPTX，标题页
   含报告目标/听众，正文页带证据脚注与 notesSlide 讲稿（含备答与关联追问）。
7. **导出预览 + 成品结构审计**：`export_deck.py` 优先平台 office-renderer、
   回退 soffice → pdftoppm 出 PDF + 每页 PNG，逐次记录后端失败；`deckcheck.py`
   读真实 PPTX 检查画布溢出、字号 <8 pt、图片拉伸 >5%、标题槽、页码、母版/
   版式继承，硬缺陷必须修，产出 `deck-audit.json` 作为导出链路可复核证据。
8. **契约复核**：`check_result.py` 校验 result.json 契约字段齐全、产物路径
   存在。

输入：`/input/case.json` + `task.md` + 论文材料（可含模板/起始 deck；case 的
`constraints` 给听众/时长/页数）。
输出：`/app/output/deck.pptx`（可编辑源）+ `deck.json`（机读证据映射）+
`page_evidence_map.json` + `qna.json` + `deck.pdf`/每页 PNG + `result.json`。

适用：论文/研究材料 → 按指定听众与时长组织的学术汇报（生成与起始 deck 改版）。
不适用：统计图表数值计算、科研绘图设计与美化、学术写作润色。单依赖
`python-pptx`（缺失自动安装），预览需 LibreOffice headless + pdftoppm（缺失则
如实降级并记录，或用平台 office-renderer）。

## 好效果

相对**基础 Agent**（无 Skill、直接让模型生成 PPT）的增益，由脚本强制而非自律：

| 维度 | 基础 Agent 常见结果 | 本 Skill 强制 |
|-|-|-|
| 目标/听众 | 一套页面应付所有听众 | `report_goal` + `audience`（背景/术语/证据深度三联动）强烈建议 |
| 时长 | 页数与讲述时长脱节 | `time_seconds` 逐页分配 + 加总须接近 `时长×60−60` |
| 标题 | Methods/Results 裸章节词 | 行动式标题：每页标题=一句含发现的完整句 |
| 主线 | 按段落顺序搬运摘要/正文 | `narrative` 先抽取问题/方法/结果/结论，按 `section` 组织页序 |
| 结论强度 | 假设讲成定论 | `strength` 标注 + `conclusion_strength` 上限 |
| 图表 | 引用不存在的编号、示意图当数据 | `figure_refs` 必须对材料真实图/表编号，`kind` 区分 data/schematic |
| 数值 | 搬运中被改写 | 逐字搬运 + 页面数字带单位反查源文 |
| 证据 | 无来源定位 | 每页 `evidence` 必带 locator + 逐字 quote，脚本做子串匹配 |
| 备注 | 缺失或重抄页面 | 三段式过渡/强调/备答 + notes≠slide 检查 |
| 问答 | 被追问无准备 | `qna` 建议 ≥3 条且 ≥3 类，含混杂变量+泛化性两个敌意追问，每条带口径 + 逐字证据 + 指向页 |
| 模板 | 覆盖标题/页脚/配色 | `--template` 用母版/主题，`--adapt` 保留母版/配色/页脚 |
| 版面 | 溢出或自动缩字 | 长度上限 + word_wrap、auto_size off、证据脚注 |
| 可复核 | 只有最终文件 | result.json 契约字段 + 产物路径 + sha256 + 修改记录 + 金标准自测 |

方法改进点：以 `deck.json` 作为**单一事实来源**，把「目标—听众—主张—图表—证据
—强度—问答」显式建模，PPTX 永远从 deck.json 生成、校验通过才渲染；用**脚本门禁**
（verify_deck 的逐字引文匹配、图表编号匹配、数字反查、问答覆盖、强度合法性）
替代「模型自觉」，使正确性可被独立复跑。`self_test.py` 提供金标准自测与回归
基线，构成增益可验证性的证据。

创新边界：本作品只负责「科研材料如何变成可讲、可核验、可编辑、可答问的学术
汇报」，不负责论文精读结论本身、科研绘图美化与写作润色；「不代讲材料里没有的
结论」——引不出引文就砍掉，是特性不是失败。

（无基础 Agent 对照的运行耗时与人工改页数需由平台固定案例测得；本说明不自述
未测的基准分数。）
