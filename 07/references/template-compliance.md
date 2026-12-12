# 模板约束与版面适配

题目固定"master/layout-based editable template"与"starting deck where
edit/adapt requires one"。版面合规是评分点之一，也是"换机打开不崩版"的前提。

## 三种输入情形

| 情形 | 识别 | 动作 |
|-|-|-|
| 给了模板 .pptx/.potx | case.json 材料里有模板路径 | `make_deck.py --template`：用模板的 slide master/layouts/theme 从零生成 |
| 给了起始 deck .pptx | 要求"edit/adapt" | `make_deck.py --adapt`：清空幻灯片重填，保留母版/主题/配色/页脚 |
| 都没给 | — | python-pptx 默认模板，16:9，保守样式 |

`--adapt` 的"清空重填"是刻意的：它保证**母版、主题色、页脚规则不被覆盖**，
同时避免在原页面上逐形状"挖补"导致占位符错位。改版轨迹写进 `change_records`。

## 占位符与层级

- 标题用 `title` 占位符（idx 0），正文用 `content/body` 占位符（idx 1）；
  缺正文占位符时加文本框，但**优先用模板占位符**（模板的自动缩放/页脚/配色
  靠占位符继承）。
- 字号层级：标题 ≤ 28pt、正文 18pt、证据脚注 10pt（`--style` 可覆盖）。
- 不覆盖模板的标题/页脚/配色：模板有页脚占位符就留空不写，不另画。
- 证据脚注与后备文本框的位置按**实际画布宽高比例**计算（`make_deck.py` 的
  `_rel_rect`），4:3、16:9、A4 等不同模板尺寸都不溢出；`build_report.json`
  记录 `slide_size / masters[] / 每页 layout+title_ph+body_ph`，使母版、版式、
  占位符继承关系可被复核。

## 文字适配（防溢出）

- 生成端硬约束（`verify_deck` 检查）：标题 ≤ 60 字、bullet ≤ 5 条且每条 ≤ 90
  字符；`make_deck.py` 记录每页长度估计。
- 渲染端：`word_wrap = True`，`auto_size = OFF`（**绝不自动缩到看不清**）。
  溢出风险靠"缩短文字"解决，不靠缩小字号硬塞。
- 长标题：截断/改短，把完整表述放进 claim 或 notes，不塞进标题占位符。
- 大表格：不整表贴页。提炼"表的结论 + 关键行/列"，原始表在 evidence 里给
  locator，讲稿备答里给完整数值。

## 字体与换机

- 默认继承模板主题字体；中文内容需 CJK 字体时用 `--style '{"font": "Noto
  Sans CJK SC"}'`（或目标机已安装的等价字体）。`make_deck.py` 会同时设置
  latin 与 eastAsia 字体，降低中文变方框风险。
- 无法确认字体是否安装时，**如实**把风险写进 `render_record.fonts` 或
  `uncertainty`，不假装已解决。
- 导出用 LibreOffice headless 渲染 PDF/PNG，逐次记录后端失败；PDF 头部/页面
  尺寸检查见 `export_deck.py`。

## 页数与时长的换算

- `slide_limit` 是硬上限；`time_limit_minutes` 用于控制信息密度（约 1 分钟/
  页，结果页可多）。超限先并页、删支撑性细节，不删主结论页。
- 必保页：标题页、问题、方法、结果（可多页）、结论、局限/讨论。共约
  7–12 页。
