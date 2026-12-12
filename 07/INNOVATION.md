# 创新点与方法说明（供评审快速定位创新证据）

本 Skill 的创新不是"生成了更多页 PPT"，而是把「论文→学术 PPT」从"一次性的
段落贴页"变成**可回读核对、可逐页回溯、可复现的确定性流程**。三个创新点对应
评分维度「创新增益」的三项，每项都附运行证据（脚本 + 示例 + 机器可读报告）。

## 1. 新增能力：主线—主张—图表—证据—数字 的结构化中间表示（deck.json）

基础 Agent 直接生成 PPT 时，常见失败是把摘要/正文按段落顺序贴页（主线丢失）、
引用论文里不存在的图表编号、把示意图当实验数据、数值单位在搬运中被改写。本
Skill 强制先把论文写成一个**结构化中间表示**，再据此渲染：

- `narrative`：`research_question / gap / method / key_results / conclusion /
  limitations`，先抽取"问题—方法—结果—结论"主线，而不是按段落顺序搬运；
- `numbers[]`（数字账本）：页面每个带单位的数字都要登记 `value / unit /
  locator / quote / origin`，`verify_deck` 反查源文与账本，找不到就 fail——
  数字编造在渲染前被拦下，而不是打开 PPT 后才发现；
- `slides[]`：每页一句 `claim`（一页一主张）、短语 `bullets`、对上真图真表的
  `figure_refs`/`table_refs`（含 `kind` 区分 data/schematic + 逐字 `caption_quote`）、
  分离的 `speaker_notes`、以及 `evidence[]`（locator + 逐字 quote）；
- `figure_refs[].image`（可选）指向从论文 PDF 提取出的真实图片，`make_deck.py`
  按原始比例放在页面右侧、正文自动收窄；提取不到则只引用不插图，不放占位图、
  不自行重绘。
- `key_results[*].value/unit/quote` 与 `evidence[*].quote` 必须**逐字**来自材料，
  不四舍五入、不换单位、不合并来源。

**证据**：`references/deck-schema.md` 定义 schema；`verify_deck.py` 在渲染前拒收
无证据主张、对不上真图真表的引用、无 locator/quote 的证据、源文找不到的数字。
`make_deck.py` 只渲染 deck.json 里存在的内容。

## 2. 方法改进：渲染前 fail-stop 门禁 + 模板继承关系的可复核记录

大多数 PPT 生成方案把"渲染完成"当作终点，错误在打开后才被发现。本 Skill 在
渲染前用**脚本门禁**（而非模型自觉）拦截硬伤，并在渲染后回读核对：

- `verify_deck.py`：证据引文与解析文本做**归一化子串匹配**（匹配不上 = fail）；
  `figure_refs[].ref` 必须在材料图/表编号清单里找到，`caption_quote` 逐字
  不匹配也 fail；**带单位数字反查源文 + 数字账本，两者都没有 = fail**（不是
  warn）；备注 ≠ 页面文字；一页一主张；页数上限。
- `make_deck.py`：`--template` 用模板母版/版式/主题，`--adapt` 清空重填起始
  deck 但保留母版/配色/页脚；`word_wrap=on`、`auto_size=off`（绝不自动缩到
  看不清）；`build_report.json` 记录 `mode / template / slide_size / masters[]`
  与每页 `layout / title_ph / body_ph`，使"母版、版式、占位符继承关系可查"；
  脚注/后备文本框位置按**实际画布宽高比例**计算，4:3/16:9/A4 模板不溢出。
- `extract_figures.py`：论文 PDF → 整页 PNG（pdftoppm）+ 内嵌图（pypdf），并对
  内嵌图**自动去白边**（保留 `_full.png` 原件），让图在页面上真正占满主图区；
  `export_deck.py`：pptx→PDF→PNG 预览链**逐次记录后端失败**，不静默跳过；
  `diff_deck.py`：两个 deck.json 版本做**逐页/字段级 diff**（增/删/改/不变 +
  before/after），改坏时回退 deck.json 重渲染；`check_result.py`：result.json
  与 case 契约逐字段核对，退出码 0 才收尾。

**证据**：`scripts/verify_deck.py`、`make_deck.py`、`extract_figures.py`、
`export_deck.py`、`diff_deck.py`、`check_result.py`；`self_test.py` 把内置示例
跑通 parse→verify→make→check 并回读 PPTX，作为回归基线。

## 3. 创新证据：可独立复核的边界与价值

- **边界**：本 Skill 只负责"论文内容如何变成可讲、可核验、可编辑的学术 PPT"；
  不负责论文精读结论本身、统计图表的数值计算与方法选择、科研绘图的设计与美化、
  学术写作润色。**不代讲材料里没有的结论**——引不出引文就砍掉，是特性不是失败。
- **价值**：每页底部保留"证据: 图/表编号 · 定位"脚注，notesSlide 写讲稿；
  `page_evidence_map.json` 把每页主张映射回论文图/表/章节/页；数字账本 +
  源文件 sha256 + 修改记录保证他人可独立复跑、逐页核对。
- **相对基础 Agent 的差异**：基础 Agent 输出常为"一份能打开但可能张冠李戴的
  PPT"，本 Skill 输出为"可编辑 PPTX 主源 + 机读证据映射 + 数字账本 + 回读
  核对报告 + 渲染预览 + 契约化 result.json"。

**复现**：`examples/README.md` 给出完整最小调用（parse → extract → verify →
make → export），示例全部标注为 synthetic、非正式案例结果。
