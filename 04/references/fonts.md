# 字体与中文标注（防乱码 / 防方框）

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
