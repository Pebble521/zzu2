# 图形摘要场景手册（问题→方法→结果→结论）

SKILL.md 正文内联了红线与硬 case 速查；本文件是展开版。判据与速查一致：
**先看速查定骨架，再按需来此取细节**。核心原则与关系示意图相同——引文逐字、
方向不猜、数值保真、判断留痕——图形摘要额外增加四条。

## 0. 图形摘要的四条独有硬规则

1. **四段齐全**：一页之内必须出现 Q（研究问题）、M（方法路线）、R（核心结果）、
   C（结论），并按 Q→M→R→C 的阅读顺序排布。缺一段 = 不是图形摘要，是局部示意图。
2. **要点分层**：每个 panel 的 `keypoints` 是"必须上图"的要点（逐字引文）；
   `caption_only` 是"只能进图注"的细节（p 值、n、试剂货号、软件版本）。这两类
   不能混——verifier 会把误上图的 caption_only 判 fail。
3. **数据编码零基线**：把数值映射到长度/面积时，基线是**真实零点**（或显式
   `baseline`），不是数据最小值。用 `(value-min)/range` 会让最小值塌缩成零长，
   这是经典造假点；渲染器已从结构上禁止，模型里只需如实给 `value` 与 `value_label`。
4. **单页可读**：内容超宽/超高时画布自动加宽加高、绝不裁剪，但要警惕"一页塞
   四十个要点"——那已不是摘要。取舍进 `uncertainty`，被砍的要点进 caption_only
   或 `change_records`。

## 1. 生成场景（材料 → 图形摘要）

**判据**：案例给论文 PDF/摘要/正文段落/数据表，要求产出单页图形摘要。走
SKILL.md Step 1–7 全链。

- **Q 从哪里取**：摘要或引言最后一句的研究问题/假设（"Does X …?"、"We asked
  whether …"、"The role of X in Y remains unclear"）。逐字引文。
- **M 从哪里取**：方法段的"样本—处理—测量—分析"链。若方法有清晰时序，用
  `precedes` 关系 + 实体排成一排；只写关键手段，不抄完整 protocol（protocol
  细节进 caption_only）。
- **R 从哪里取**：结果段的核心发现 + 数据。**有数值就把数值映射进
  `data_encoding`**（颜色/长度/面积），并保留 `value_label` 逐字串；只画"升高/
  降低"而无数值 = 丢失了可核验性。
- **C 从哪里取**：结论句（"…demonstrates that …"、"Taken together, …"）。逐字引文。
- **材料是 PDF**：必须先 parse_sources 再抽取（直接读 PDF 常把换行/表格错读，
  实测失败点）；引文带页码定位。
- **材料含数据表**：图例项、配色、标记与表列**逐项对应**（分类数目必须一致）；
  用 `legend_check.py` 产出逐项映射。数值进 `value_label` 逐字保真。

**完成标准**：verify exit 0（fail=0）+ Q/M/R/C 四 panel 齐全 + 抽查 3 条
`data-evidence-quote` 逐字命中材料 + 每个 data_encoding 的 magnitude 单调于数值。

## 2. 编辑场景（改已有 SVG/图）

同关系示意图：先判定改动类型。

| 改动类型 | 判别 | 处置 |
|-|-|-|
| 局部（改标签/颜色/数值标签/标题、删无依赖元素） | 语义结构不变 | `edit_svg.py` + edits JSON（每 op 带 reason）；`preserved.ok` 证明未动元素逐属性不变；重导出 |
| 结构（加删 panel/要点/实体/关系、翻转方向、改数值→通道映射） | 语义结构变了 | edit_svg **设计上拒绝**；从 SVG data 属性重建 model.json → 改模型 → 重渲染 → 重核对 |
| 外来 SVG（无 data 属性） | 无法寻址 | 从源材料重建模型重渲染，不手改；记 `change_records` |

**防篡改语义**：改完必须重跑 verify——几何方向检查会抓住任何 data 属性与实际
几何不符的手改（"ARROW POINTS THE WRONG WAY"）；单调性检查会抓住"把大值画成
短条"的手改。

## 3. 混合/困难场景

- **多来源**（论文 + 补充材料 + 案例文本）：每条 evidence 带 source id（DOI/
  文件名）；两来源冲突 → 保更具体/更晚出的引文，双方引文 + 冲突说明进
  `uncertainty`。
- **扫描件**：文字极少 → `uncertainty` + OCR 后重跑解析；OCR 不可用 → 只按
  可读部分画 + 声明缺口。
- **要统计图表**（数值轴/误差棒/显著性）：数值计算与统计方法选择超出本技能核心，
  但"图例↔数据映射一致"与"数值→视觉通道一致"在范围内：`legend_check.py` +
  `data_encoding` 做映射纪律；统计推断本身 null + 原因，status `partial`。
- **无契约 case**：用 output-schema.md §3 默认契约兜底。
- **机制密集（>40 关系）**：拆到多个 panel 或子图；长边不可避免时布局报告如实
  记录，不裁剪。

## 4. 失效模式对照（评分视角的自检）

| 评分视角的失效 | 本技能防线 |
|-|-|
| 缺 Q/M/R/C 之一 | 四 panel 结构 + verify `panel_coverage` |
| 要点该上图却只进图注 / 该进图注却上图 | `keypoints` vs `caption_only` 分离 + verify `keypoint_caption_only` |
| 抑制画成激活 | 符号语义库（钝端杠=抑制、三角=激活）+ verify `marker_semantics` |
| 上下游颠倒 | from/to 编码语句语义 + verify `marker_geometry`（尖端必须落在语义目标一侧） |
| 数值与图元不符（大值画短条） | 零基线 + verify `encoding_value_monotonic`（渲染 magnitude 单调于数值） |
| 图里出现材料没有的实体/数值 | 无引文关系拒画；实体/要点无引文 warn 如实上报；回读覆盖（篡改检测） |
| 图例与数据对不上 | `legend_check.py` 逐项映射 + 图例自动生成 |
| 只交付位图 | SVG 主源（元素 id + data-evidence-*）+ 300dpi PNG + 矢量 PDF + 导出合规检查 |
| 改一个标签整图重画 | edit_svg 源保留编辑 + preserved 证明 |

每一条都是脚本强制的检查项，不是自律承诺——这是"画得对"可以被独立核验的全部
机制。
