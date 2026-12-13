# 模板适配规则细节

本 Skill 的核心差异化：**真正继承指定模板的母版/版式/主题**，而不是把内容硬编码进
一个默认 PPT。所有规则由脚本强制，不是自律。

## 1. 内容→版式映射

`analyze_template.py` 对每个版式计算能力向量（has_title / has_center_title /
has_subtitle / body_count / picture_count），六个内容角色按表选版式（高分优先）：

| role | 最佳特征 | 典型命中 |
|-|-|-|
| title | center_title + subtitle | Title Slide |
| section | center_title | Section Header / Title Slide |
| content | title + 1 个正文占位符 | Title and Content |
| two_content | title + ≥2 正文占位符 | Two Content / Comparison |
| picture | title + 图片占位符 + 正文 | Picture with Caption |
| closing | center_title + subtitle | Title Slide / Section Header |

- OOXML 模板的正文占位符既有 `<p:ph>` 也有 `type="obj"`，两者都算正文
  （python-pptx 里分别是 BODY 和 OBJECT 枚举）。
- 映射失败回退到第一个带标题的版式，再回退版式 0，记 `NO_LAYOUT_FOR_ROLE` 警告。
- **显式版式优先**：outline 页的 `layout` 字段（版式名或索引，取自 manifest.json）
  总是优先于角色映射；找不到则回退并记 `LAYOUT_NOT_FOUND`——所以 layout 值必须
  从 manifest 抄，不凭记忆写。
- `two_column` 等价 `two_content`；`backup` 页按 content 角色选版式并给标题加
  「备用 |」前缀。

## 2. 容量阶梯（字号与溢出）

正文超出占位符时的处理顺序，每一步写进 build_report 的 `trims`/`fit`：

1. **裁剪**：先删最深层（level≥2）bullet，再删尾部 level-0 bullet，保底 4 条；
2. **缩字号**：各级字号按 `avail/est` 比例缩小，**永不低于地板**
   （默认 title 20pt / body 14pt / caption 10pt，命令行可调）；
3. **needs_split**：仍装不下 → 报告标记，由 Agent 把内容拆成两页。

标题超 2 行时按 0.85 缩一次（不低于 title 地板），仍超则记 `TITLE_TOO_LONG`
警告，由 Agent 改写标题。

估算模型是 CJK 感知的（中文字宽 ~0.98em，拉丁 ~0.52em，行高 1.18，段间距 0.40）：
它快但有误差，**导出 PDF 才是溢出的最终裁判**（check_deck 用占位符真实高度复核，
比装配期估算更严——两处不一致时以 check_deck 与 PDF 为准）。

## 3. 图片与 caption

- 有图片占位符的版式：`placeholder.insert_picture(path)` —— 按占位符 center-crop
  填充，纵横比保持；返回 `PlaceholderPicture`。注意：插入后原占位符对象即失效
  （元素被替换），其 idx 等属性要在插入前捕获。
- 无图片占位符：正文右侧或页面下部自由区域，按原纵横比 fit（多图横向均分槽位）。
- **caption 挂在返回的 PlaceholderPicture 正下方**（左对齐、同宽、间距 0.06in）；
  若与任何占位符重叠，回退到页面底部条带，保证永不重叠。
- 图片文件缺失/不可读 → 画 `[图缺失]` 标记框，绝不造假图、绝不放占位图。

## 4. 字体与颜色

- **从不写 run 级字体名或 srgbClr** —— 主题字体/颜色经 master→layout→placeholder
  链继承。换模板，产出自动跟随。
- 字号阶梯是唯一显式排版属性，全部记录在 build_report 供审计。
- **唯一受审计的字体例外**：模板主题缺 `<a:ea>` 字体时，对含 CJK 的 run 补写
  `Noto Sans CJK SC`（`a:latin` + `a:ea` typeface），写进 `build_report.font_overrides`
  （font/runs/reason），保证中文不塌回系统默认；主题有 `a:ea` 时不写，仍零硬编码。
- 字体缺失场景：交给导出端的 font-discovery 工具核对渲染结果；检查器只报告
  「谁覆盖了主题字体」（FONT_OVERRIDE），不擅自替换。

## 5. 保底回退（诚实契约）

- 模板缺失/不可读 → build_deck 回退默认 python-pptx 模板，记 `TEMPLATE_MISSING`/
  `TEMPLATE_UNREADABLE` 警告，result.json 如实说明；
- 版式无标题占位符 → 标题写入文本框（不跟随版式样式），记 `NO_TITLE_PLACEHOLDER`；
- 版式无正文占位符 → 要点写入文本框（内容绝不静默丢弃），记 `NO_BODY_PLACEHOLDER`；
- 页数超预算 → 按 P3→P2 把整页降级为 backup 附录（标题加「备用 |」前缀），
  绝不静默删除。

## 6. add_slide 的 partname 陷阱（已内置防护）

python-pptx 1.0.2 的 `Slides.add_slide` 用 `len(sldIdLst)+1` 推导新 partname：
删除中间页后追加，会与尾部现存页撞名（zip 内重复 `ppt/slides/slideN.xml` →
PowerPoint 修复提示/丢页）。本包的 `safe_add_slide` 改用包内真实 partname 集合
分配，杜绝碰撞。

## 7. 批量一致性（整册扫描）

`check_deck.py` 对整册做逐页扫描，每项 finding 带 slide/shape/code/severity/
message/fix。error 级必须修：OVERFLOW_EST、FONT_SIZE_FLOOR、IMAGE_DISTORTION、
PDF_PAGE_MISMATCH。warn 级说明或修：FONT_OVERRIDE、COLOR_OVERRIDE、MISSING_TITLE、
TITLE_TOO_LONG。MISSING_NOTES 是 info（讲稿是交付物，但缺失不算版式崩坏）。
