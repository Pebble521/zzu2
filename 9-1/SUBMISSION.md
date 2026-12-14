# SUBMISSION — 学术 PPT 模板与格式适配 Skill

## 好任务

科研汇报（组会、答辩、会议口头报告、项目评审）要把同一份论文或研究材料「翻译」成
一页一主张、页序可讲、证据可回溯、且能**真正套进指定模板**的幻灯片。通用 Agent
在这个环节的失败高度集中且不可见：论文原文被整段粘进默认模板，母版与版式没有真正
继承；文本框溢出页面后靠把字号压到不可读来硬塞；图表图片被拉伸变形，图号与正文
引用错位；只把封面和前三页修好，其余页面仍是旧模板；导出 PDF 后字体被替换、图片
丢失。结果「看起来像一份 PPT」，却进不了真实科研流程。

本作品解决这一条完整链路：**材料 → 主线四要素 → 页级主张（带证据强度）→ 模板
能力分析 → 真实版式/占位符装配 → 整册一致性扫描 → 导出渲染核对 → 可核验的
证据映射与版本记录**，把「模板真套用、页内对得上、整册可复跑」作为完成标准，
而非「生成了多少页、用了多少模板变量」。

## 好作品

一个可被 Agent 调用的 Skill（`SKILL.md` + 脚本 + 参考文档 + 示例），七步工作流：

1. **读输入 + 亲笔保底**：`init_result.py` 按 case 的 `output_contract`（dict /
   list / 缺失三种形状）写 result.json 脚手架（字段齐全、null + 原因、
   status=running），跑不了就亲笔写——保底不等脚本。
2. **解析材料 + 模板能力分析**：`parse_sources.py` 产出带 sha256 与定位的
   locator-indexed 索引（按页/段/行文本、图/表编号清单、公式行）；
   `extract_figures.py` 从 PDF 提取图（整页渲染稳在 + 内嵌位图 + **bbox 裁图**，
   工具缺失如实降级）；
   `analyze_template.py` 产出**模板能力清单**（版式/占位符/主题字体色板/字号阶梯/
   anomalies），这是「真实套用模板」的差异化的依据。
3. **主线四要素 + 内容→版式映射**（Agent 亲自）：按受众定叙事骨架（组会/答辩/评审），
   提炼 problem/method/results/limitations（带逐字引文），逐页决定角色与版式候选。
4. **页级大纲 + 版式指定 + 证据映射**（Agent 亲自）：写 `outline.json`——每页一句
   主张、≤5 条要点、显式版式（从 manifest 抄）、逐字证据（locator + quote +
   strength 四档）、分离的讲稿、问答预案（**≥3 条、≥3 类主题、每条带逐字 evidence**）、
   每页 `time_seconds`（与 `duration_minutes` 可用预算对账）。写完跑 `verify_outline.py`
   **画前校验 fail-stop**：quote 逐字回验、图号回验、数字单位反查源文、备注≠页面文字、
   主线四段覆盖、页数上限、**问答引文反编造、听众画像/时长/行动式标题**——exit 0 才
   进入装配，绝不靠编造引文「修复」。
5. **模板内装配**：`build_deck.py` 用 `safe_add_slide`（partname 碰撞防护）真实克隆
   版式；**零硬编码字体/RGB**（主题缺 `<a:ea>` 时保留主题 token、只记替换风险，不写
   替换字体）；容量阶梯（裁剪→缩字号有地板→needs_split，**绝不靠增删页解决密度**）；
   图片保纵横比（占位符 center-crop / 自由区域 native fit），缺图标 `[图缺失]` 不造假；
   **`--edit` 保源编辑**（仅起始 deck、无独立目标模板时按 slide_index/delete_slides
   改页/删页/加页，未触碰页零写入并逐页回读核验 unchanged）；**`migrate_deck.py` 迁移
   模式**（目标模板 + 起始 deck 同时给定时）：标题/副标题/正文重绑定到目标版式占位符
   （保留目标 bodyPr/lstStyle 继承主题），图片/原生表格/图表/自定义形状深拷贝 + 唯一
   `p:cNvPr/@id` 重赋值 + 连线/关系重映射 + 尺寸变化时等比缩放——「内容来自起始 deck、
   版式来自目标模板」可逐部件对账。
6. **渲染 + 整册一致性扫描**：`render_preview.py` 走 soffice→pdftoppm 出 PDF/PNG，
   逐次记录后端失败，并做**像素级几何测量**（每页内容距边最小占比 / 内容面积占比，
   edge_bleed 与 sparse 页回修）；`check_deck.py` 全册逐页扫描 overflow / font floor /
   image distortion / font override / color override / missing notes / PDF 页数，
   每条带 fix 指引，error 级必须修；`audit_delivery.py` **独立重渲染审计**（每页
   slide→layout→master→theme 关系逐条解析 + 目标模板 master/layout/theme 部件逐字节
   比对 + 源文件
   sha256 重算 + 从最终 pptx 独立重渲染核对 PDF 页数与 PNG 非空白），exit 非 0 即回
   装配修复。
7. **契约输出 + 复核**：`check_result.py` 校验 result.json 契约字段齐全、产物路径
   存在；result.json 含 `template_inheritance`（layouts_used / theme_fonts /
   theme_colors / hardcoded_visual_overrides=0 / size_overrides_by_slide）与
   `consistency_scan`，使「母版、版式、占位符继承关系可查」成为可复核证据。

输入：`/input/case.json` + `task.md` + 论文材料 + 指定模板（可能含起始 deck）。
输出：`/app/output/deck.pptx`（可编辑源）+ `deck.pdf`/每页 PNG + `result.json` +
`page_evidence_map` + `outline.md`。

适用：给定模板 + 论文/材料 + 受众/时长/页数约束的学术汇报适配；换模板重跑产出
自动跟随主题。不适用：统计图表数值计算、科研绘图设计与美化、学术写作润色。
单依赖 `python-pptx`（缺失自动回退默认模板并记录），预览需 LibreOffice headless +
pdftoppm（缺失则如实降级并记录，或用平台 office-renderer）。

## 好效果

相对**基础 Agent**（无 Skill、直接让模型生成/改 PPT）的增益，由脚本强制而非自律：

| 维度 | 基础 Agent 常见结果 | 本 Skill 强制 |
|-|-|-|
| 模板套用 | 整段粘进默认模板，母版版式没继承 | `analyze_template` 出能力清单；`safe_add_slide` 真实克隆版式；`layout_usage` 逐页对账 |
| 版式约束 | 溢出后压字号硬塞 | 容量阶梯：裁剪→缩字号（有地板）→needs_split，全记录 |
| 字体颜色 | 覆盖主题字体/配色 | 零硬编码字体/RGB，主题经 master→layout→placeholder 继承；FONT/COLOR_OVERRIDE 扫描 |
| 图表适配 | 拉伸变形、图号错位 | 占位符 center-crop / 自由区域 native fit；IMAGE_DISTORTION 扫描；缺图标 [图缺失] |
| 批量一致性 | 只修封面和前三页 | check_deck 全册逐页扫描（溢出/字号地板/变形/继承违规/PDF 页数） |
| 导出渲染 | 字体被替换、图片丢失 | soffice→pdftoppm 出 PDF/PNG；PDF_PAGE_MISMATCH 核对；后端失败逐次记录 |
| 主线 | 按段落顺序搬运摘要/正文 | narrative 先抽问题/方法/结果/局限，按 section 组织页序 |
| 证据 | 无来源定位、数字被改写 | 每页 evidence 必带 locator + 逐字 quote；strength 四档；gap 绝不编造 |
| 备注 | 缺失或重抄页面 | 口语化讲稿 + 问答预案，notes≠slide 检查 |
| 可复核 | 只有最终文件 | result.json 契约字段 + 产物路径 + sha256 + 修改记录 + template_inheritance |

方法改进点：把「模板能力清单 + 真实版式克隆 + 容量阶梯 + 整册一致性扫描」四件事
做成**可独立复跑的脚本链**，替代「模型自觉」；`analyze_template`→`build_deck`→
`check_deck`→`check_result` 每个环节产出机器可读报告，使「母版/版式/占位符继承
关系可查、页内与源材料对得上、整册版式与导出可复跑」成为可核验证据，而非文字自述。

创新边界：本作品只负责「科研材料如何变成可讲、可核验、可编辑、模板合规的学术
汇报」，不负责论文精读结论本身、科研绘图美化与写作润色；「不代讲材料里没有的
结论」——引不出引文就砍掉，是特性不是失败。

（无基础 Agent 对照的运行耗时与人工改页数需由平台固定案例测得；本说明不自述未测
的基准分数。）
