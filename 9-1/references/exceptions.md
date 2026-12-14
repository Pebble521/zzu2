# 异常码字典与处置路径

原则：**能自动补偿的补偿并记录，不能的显式标注，绝不静默吞掉。**
所有码出现在 build_report.json / check_report.json / render_report.json 的
warnings/findings 里，最终汇入 result.json 的 uncertainty/limitations。

## 环境降级（评测容器只有标准库时）

核心链路 `parse_sources.py → analyze_template.py → verify_outline.py →
build_deck.py → check_result.py` 只用标准库（zipfile/xml.etree），**不依赖
python-pptx**。`check_deck.py / migrate_deck.py / render_preview.py` 依赖
python-pptx：容器里若出现 `ModuleNotFoundError: No module named 'pptx'`（或
`ImportError`），按本表处置、记录 degradation、跳过该脚本，**不阻断 build_deck
主路径**；build_deck.py 已用「空 spPr 继承版式几何 + 模板母版/版式/主题逐字节
保真」产出可编辑 deck。

| 码 | 含义 | 自动处置 | Agent 后续动作 |
|-|-|-|-|
| ImportError: pptx / lxml | 容器无 python-pptx/lxml | 跳过该脚本 | result.json 记 degradation=stdlib_no_pptx；check_deck 缺失则用 audit_delivery.py（纯 stdlib）做继承链+字节保真审计；migrate 缺失则走 5a 从 outline 重建；render 缺失则记 render_gap |

## 解析/分析期（parse_sources.py / analyze_template.py）

| 码 | 含义 | 自动处置 | Agent 后续动作 |
|-|-|-|-|
| parse.status:"error" | 单文件解析失败（缺后端/损坏） | 跳过该文件并计数 | 不编造其内容，缺口进 uncertainty |
| 疑似扫描件（PDF 文字极少） | 文字极少 | 标记 | 记 uncertainty；有 OCR 工具就 OCR 后重跑 |
| UNREADABLE_PPTX: | analyze_template 打不开模板 | 终止，exit 2 | 换别的 pptx 或在 result.json 标注 failed + 原因 |

## 构建期（build_deck.py）

| 码 | 含义 | 自动处置 | Agent 后续动作 |
|-|-|-|-|
| OUTLINE_NOT_FOUND / OUTLINE_UNREADABLE | outline.json 不存在/解析失败 | 终止，exit 2 | 核对路径/修 JSON |
| TEMPLATE_MISSING / TEMPLATE_UNREADABLE | 模板缺失/不可读 | 回退默认模板并记录 | 修路径重跑，或 result.json 如实说明 |
| LAYOUT_NOT_FOUND | 显式 layout 名/索引找不到 | 回退角色映射 | 从 manifest 抄正确 layout 值 |
| NO_LAYOUT_FOR_ROLE | 角色无匹配版式 | 回退第一个带标题版式/版式 0 | 换角色或显式指定 layout |
| NO_TITLE_PLACEHOLDER | 版式无标题占位符 | 标题写入文本框 | 接受或换版式 |
| NO_BODY_PLACEHOLDER | 版式无正文占位符 | 要点写入文本框（不丢弃） | 接受或换版式 |
| NEEDS_SPLIT | 地板字号仍装不下 | 报告标记 | Agent 拆成两页重跑 |
| IMAGE_FILE_MISSING / IMAGE_UNREADABLE | 图文件缺失/不可读 | 画 `[图缺失]` 标记框 | 补图或接受标注 |

## 一致性扫描（check_deck.py）

| 码 | 严重级 | 自动处置 | Agent 后续动作 |
|-|-|-|-|
| OVERFLOW_EST | error | 报告 | 改 outline（删 bullet/降层级/拆页/换版式）重跑 |
| FONT_SIZE_FLOOR | error | 报告 | 提回地板或砍内容 |
| IMAGE_DISTORTION | error | 报告 | 重放图片保纵横比 |
| PDF_PAGE_MISMATCH | error | 报告 | 重导出 PDF |
| FONT_OVERRIDE | warn | 报告 | 删 run 级字体名或说明 |
| COLOR_OVERRIDE | warn | 报告 | 用主题色或说明 |
| MISSING_TITLE / TITLE_TOO_LONG | warn | 报告 | 补标题/缩短标题 |
| MISSING_NOTES | info | 报告 | 补讲稿（交付物要求） |

## 渲染期（render_preview.py）

| 码 | 含义 | 处置 |
|-|-|-|
| render.status:"unavailable" | 无 soffice/LibreOffice | result.json render_record 写 status:"unavailable" + render_gap，不冒充已出 PDF |
| render.status:"error" | 转换超时/失败 | 同上，如实记录 stderr 摘要 |

修复循环最多 2 轮；仍剩 error 就在 result.json 里如实标注 `partial` + 残留项，
绝不静默吞掉。
