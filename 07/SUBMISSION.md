# SUBMISSION — 论文转学术 PPT

## 好任务

科研汇报（组会、答辩、会议口头报告）需要把一篇连续叙述的论文改写成一页一
主张、页序可讲、证据可回溯、且能套进单位/会议模板的幻灯片。通用 Agent 的
失败高度集中且不可见：把摘要和正文段落按顺序贴页导致主线丢失；引用了论文里
不存在的图表编号；把机制示意图当成实验数据展示；数值和单位在搬运中被改写；
长句塞进文本框后溢出或自动缩成看不清的字号；覆盖模板的标题/页脚/配色；备注
缺失或只是重抄页面文字。这些错误让产物"看起来像 PPT、却进不了真实科研流程"，
且难以被复核。

本作品解决这一条完整链路：**论文 → 主线 → 页级结构 → 可编辑且模板合规的
PPTX → 可核验的证据映射与渲染预览**，把"能讲、能核、能改、能复跑"作为完成
标准，而非"生成了多少页"。

## 好作品

一个可被 Agent 调用的 Skill（`SKILL.md` + 脚本 + 参考文档 + 示例），工作流为：

1. **解析材料**：`parse_sources.py` 把论文 PDF/文本/数据表/起始 deck 变成
   locator-indexed 索引（sha256、按页/段文本、图/表编号清单）；论文 PDF 再经
   `extract_figures.py` 提取整页 PNG 与内嵌图，供后面"图表插入"。
2. **亲笔保底**：`init_result.py` 按 case 的 `output_contract` 写 result.json
   脚手架（字段齐全、null + 原因、status=running）。
3. **主线 + 页级结构**：Agent 读材料写 `deck.json`——`narrative`（问题/缺口/
   方法/关键结果/结论/局限）+ `numbers[]`（数字账本：每个带单位数字登记
   value/unit/locator/quote/origin）+ 有序 `slides[]`（每页一句 `claim`、短语
   `bullets`、对上真图真表的 `figure_refs`、分离的 `speaker_notes`、逐字
   `evidence.quote` + locator）。
4. **画前 fail-stop**：`verify_deck.py` 强制"图表编号对上真图真表（图注逐字
   也 fail）、证据引文逐字匹配、备注 ≠ 页面文字、**带单位数字反查源文+账本**
   （都没有 = fail，不编造）、一页一主张、页数上限"。
5. **模板合规渲染 + 图表插入**：`make_deck.py` 用 `--template`（套母版/主题）
   或 `--adapt`（清空重填起始 deck、保留母版/配色/页脚）生成可编辑 PPTX，每页
   带证据脚注与 notesSlide 讲稿；`figure_refs[].image` 指向真实图时按比例放
   在页面右侧、正文自动收窄，提取不到则只引用不插图（不放占位图、不重绘）。
6. **导出预览**：`export_deck.py` 走 soffice → pdftoppm 出 PDF + 每页 PNG，
   逐次记录后端失败。
7. **契约复核**：`check_result.py` 校验 result.json 契约字段齐全、产物路径
   存在。
8. **回归自测**：`self_test.py` 把内置示例跑通
   parse → verify → make → check 全链路并回读 PPTX，作为"改完还能复跑"的
   增益可验证基线（不与官方三个固定案例混用）。

输入：`/input/case.json` + `task.md` + 论文材料（可含模板/起始 deck）。
输出：`/app/output/deck.pptx`（可编辑源）+ `deck.json`（机读证据映射）+
`page_evidence_map.json` + `deck.pdf`/每页 PNG + `result.json`。

适用：论文/研究材料 → 学术汇报 PPT 的生成与起始 deck 改版。不适用：统计图表
数值计算、科研绘图设计与美化、学术写作润色。单依赖 `python-pptx`（缺失自动
安装），预览需 LibreOffice headless + pdftoppm（缺失则如实降级并记录）。

## 好效果

相对**基础 Agent**（无 Skill、直接让模型生成 PPT）的增益，由脚本强制而非自律：

| 维度 | 基础 Agent 常见结果 | 本 Skill 强制 |
|-|-|-|
| 主线 | 按段落顺序搬运摘要/正文 | `narrative` 先抽取问题/方法/结果/结论，按 `section` 组织页序 |
| 图表 | 引用不存在的编号、示意图当数据、放占位图 | `figure_refs` 必须对材料真实图/表编号，`kind` 区分 data/schematic；`image` 只放论文真图，提取不到就只引用不插图 |
| 数值 | 搬运中被改写 | 逐字搬运 + 页面数字带单位反查源文 |
| 证据 | 无来源定位 | 每页 `evidence` 必带 locator + 逐字 quote，脚本做子串匹配 |
| 备注 | 缺失或重抄页面 | 三段式过渡/强调/备答 + notes≠slide 检查 |
| 模板 | 覆盖标题/页脚/配色 | `--template` 用母版/主题，`--adapt` 保留母版/配色/页脚 |
| 版面 | 溢出或自动缩字 | 长度上限 + word_wrap、auto_size off、证据脚注 |
| 可复核 | 只有最终文件 | result.json 契约字段 + 产物路径 + sha256 + 修改记录 |

方法改进点：以 `deck.json` 作为**单一事实来源**，把"主张—图表—证据—备注"四
类信息显式建模，PPTX 永远从 deck.json 生成、校验通过才渲染；用**脚本门禁**
（verify_deck 的逐字引文匹配、图表编号匹配、数字反查）替代"模型自觉"，使
正确性可被独立复跑；多轮修改用 `diff_deck.py` 做**逐页/字段级 diff**，
改坏时回退 deck.json 重渲染，而非在二进制 PPTX 上盲改。创新边界：本作品只
负责"论文内容如何变成可讲、可核验、可编辑的学术 PPT"，不负责论文精读结论
本身、科研绘图美化与写作润色。

（无基础 Agent 对照的运行耗时与人工改页数需由平台固定案例测得；本说明不自述
未测的基准分数。）
