# 导出合规检查清单（期刊投稿口径）

本文件定义"目标导出件合规"的可操作判据，供 export_svg.py 与 Step 6/7 核对。
脚本自动查得到就自动查，查不到就如实写 `unknown`——**不编造检查结果**。

## 1. 格式与分辨率

| 项目 | 判据 | 检查方式 |
|-|-|-|
| PNG 分辨率 | ≥ 300 dpi（目标宽度 = svg 宽 × 300/96） | 读 PNG 像素宽高与物理尺寸 |
| PNG 背景 | 白底（四角像素 RGB 均 ≥ 250） | 读像素 |
| PNG 色彩 | RGB / RGBA（无 CMYK） | 读 mode |
| PDF 头 | `%PDF-` 开头 | 读文件头 |
| PDF 页面 | 含 `/MediaBox`，宽高比与 SVG 一致 | 读 PDF 文本 |

## 2. 字体

- **矢量 PDF 文字嵌入/可复制**：`/FontFile*` 存在 = 嵌入；matplotlib 后端
  （fonttype=42）文字可复制，cairosvg 后端可能转轮廓。两者都合规，但要如实报告
  是"嵌入可复制"还是"转轮廓不可复制"。
- **SVG 文字可编辑**：标签必须是 `<text>` 元素，不是 path 轮廓。这是可编辑性的
  硬判据，也是本技能选 SVG 作主源的原因。
- **中文字形（CJK）**：`export_svg.py` 检测图内是否含 CJK，含则自动在已安装字体里
  找（Noto Sans CJK / Source Han Sans / WenQuanYi / Microsoft YaHei / SimHei …）并
  写入 export 报告的 `font.family`；找到则 matplotlib `fonttype=42` 嵌入可复制。
  找不到则报告 `font.cjk_text=true` + `family=null` + note，PNG/PDF 可能出方框，
  但 **SVG 主源始终保存正确 UTF-8 文字**（仍是可编辑源）。
- 字体缺失 → 记入 uncertainty；导出后端失败才影响 status，字体缺失不影响。

## 3. 线宽与色彩空间

| 项目 | 默认 | 说明 |
|-|-|-|
| 边线宽 | 2 svg 单位 | 打印缩小后仍可辨 |
| 节点描边 | 1.5 | 与边区分 |
| 深墨色 | `#1f2937` | 灰度打印不丢信息 |
| 语义 | 全在边上（箭头/杠/虚线） | 颜色只作装饰分组，色盲/灰度安全 |

## 4. 尺寸与画布

- 画布内容超宽/超高时自动加宽加高，**绝不裁剪**，并给 `canvas_expanded` 警告。
- 目标期刊有物理尺寸要求时，用 `physical_width_mm` 把 SVG 宽高写成毫米单位，
  并在导出报告注明物理尺寸。

## 4b. 数据图表导出补充

- 数据图表由 make_chart.py 直接产出 SVG（`svg.fonttype=none`，文字可编辑）+ PDF
  （`pdf.fonttype=42`，嵌入字体）+ PNG（样式 dpi，默认 300）。判据与上表相同。
- 热图额外检查色条（colorbar）存在且标有量纲；多面板检查各面板对齐、共享轴标注
  不重复。
- 若需在 make_chart 之后再转格式，用 export_svg.py（同一后端降级链）。

## 5. 后端降级链与诚实报告

`export_svg.py` 依次尝试 `cairosvg → matplotlib →（PIL 出 PNG / stdlib 出矢量
PDF）`，**每次失败都记入报告**（后端名 + 失败原因），成功用哪个后端、PNG 实际
分辨率、PDF 头/页面/字体检查结果逐件写进 `exported_artifacts`。

- cairosvg：真正的 SVG 导出（PNG + PDF），文字可能转轮廓。
- matplotlib：按 SVG 几何重绘，矢量 PDF 嵌入字体、文字可复制。
- **stdlib PDF 兜底（纯标准库）**：矢量 + Helvetica 标准字体（无需嵌入、文字可选），
  但 WinAnsi 之外的字符（希腊字母、箭头）会被**转写**（β→beta、→→->），并在报告
  注明；SVG 主源保留正确字符。这是"PDF 绝不 null"的兜底，转写是明示的降级。
- PIL：仅 PNG 兜底，无 PDF 能力。

- 三个后端全挂 → PNG 也无法产出 → status 至少 `partial`，PDF 为 null + 原因。
- 后端降级本身不算失败，但必须出现在 uncertainty 与 change_records 里。

## 附录：字体与中文标注（防乱码 / 防方框）

评分里明确点名"中文标注乱码或被替换成方框"是典型失败。本技能的策略：优先找到
系统里的 CJK 字体 → 配置 matplotlib 回退链 → 用 `<text>` 而非轮廓导出 SVG →
校验输出无替换字符。

## 1. 检测与配置

- `fig_common.find_cjk_font()` 按优先级查找：Noto Sans CJK SC → Noto Sans SC →
  Source Han Sans SC → WenQuanYi Micro Hei → Microsoft YaHei → SimHei →
  PingFang SC → …，取第一个已安装者。
- `fig_common.setup_matplotlib()` 把找到的 CJK 字体放到 `font.sans-serif` 链
  首位，`DejaVu Sans` 兜底，并设 `axes.unicode_minus=False`。
- `scripts/check_env.py` 报告 `cjk_font` 是否为 null；为 null 时中文可能显示为
  方框，必须写进 `uncertainty`（不编造"已支持中文"）。

## 2. 可编辑性与字体嵌入

| 目标 | 设置 | 为什么 |
|-|-|-|
| SVG | `svg.fonttype = "none"` | 文字保持 `<text>` 元素，Illustrator/Inkscape 可直接改；转 path 后文字不可编辑 |
| PDF | `pdf.fonttype = 42` | 嵌入 TrueType 子集，文字可选择/复制；`/FontFile*` 存在即通过 |
| PNG | 300 dpi | 投稿分辨率 |

- `verify_chart.py` 会扫描 SVG 文本里的 `\ufffd`（替换字符）与 `□`/`▯`（方框），
  命中即 fail——这是乱码的硬检测。
- SVG 打开时字体可能被渲染端替换：若目标端无同名字体，仍按 font-family 回退；
  这是字体环境问题，如实报告，不声称"已嵌入"。

## 3. 兜底

- 容器没有 CJK 字体：中文照常写进 SVG `<text>`（文本内容本身不丢），但渲染预览
  可能缺字 → 在 `uncertainty` 记录，并建议评审端安装 Noto Sans CJK SC。
- 全挂时图表数值与英文标签仍完整；只有中文渲染受影响。
