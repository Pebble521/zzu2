# 证据映射规则与典型失败

本课题判断对错的三个可检验点：主线是否与论文贡献一致（而非按段落搬运）；
每页能否回溯到论文的图/表/章节/数据；成品能否在目标模板与软件版本中正常
打开、播放、编辑并复跑出同一版式。本节把前两点写成强制规则，第三点见
`template-compliance.md`。

## 红线（脚本强制）

1. **每页必有 evidence**：没有 `locator + 逐字 quote` 的页是 warn；quote 与
   解析文本匹配不上是 **fail**（`verify_deck` 归一化子串匹配）。
2. **图表引用必须对上真图/真表**：`figure_refs[].ref` 要在材料的图/表编号里
   找到（`verify_deck` 强制）；讲「不存在的图」是 fail。
3. **示意图 ≠ 实验数据**：`kind` 区分 `data`（数值图）与 `schematic`/
   `conceptual`（概念图）。把机制示意当数据结果展示、把他人结果当本文结果，
   都记入 `uncertainty` 或直接改 `kind`。
4. **数值/单位逐字搬运**：不四舍五入、不换算单位、不合并来源。`verify_deck`
   对页面里带单位的数字做反查，源文找不到就 warn（可能是合法推导，须自查）。
5. **备注与页面文字分离**：notes 写过渡/强调/备答，不重抄 bullet；重抄是 fail。
6. **证据强度标注（strength）**：claim / key_results / evidence 都带
   `strength`（`established | supported | preliminary | hypothesis | context`），
   与证据匹配；`hypothesis` 不得当 `established` 讲。取值语义见
   `deck-schema.md` §「证据强度」。

## 定位与引文的写法

- 定位格式统一为 `文件名 | page N | 章节`（PDF 有页码；纯文本用 line N）。
- 引文从 `parse_sources.py` 产出的 `materials_index.json` **逐字复制**，只修
  PDF 断行（把换行合并成一个空格）。没有定位的引文不算证据。
- 一条证据只支撑一条主张；一个主张可用多条证据（quote 各给一条）。

## 结论强度与证据的匹配（防「表述超出原材料」）

| 论文措辞/证据形态 | 应标 strength |
|-|-|
| 本文实验数据（有轴/误差棒/统计）| `supported` |
| 领域公认/多次验证的定论 | `established` |
| 单次实验、小样本、探索性 | `preliminary` |
| 讨论里的「可能/提示/推测」 | `hypothesis` |
| 引言引用的他人工作/背景 | `context` |

`conclusion_strength` 不得高于 `key_results` 里最强证据的 strength：全是
`preliminary` 的结论不能写成 `established`。这是「结论强度与证据匹配」的强制
语义。

## 图表引用消歧

- 同义写法（"Fig. 3" / "Figure 3" / "图 3"）归一到一个 `ref`；`verify_deck`
  只认材料里出现的编号 token。
- 子图（"Fig. 3a"）与总图（"Fig. 3"）都要能对上图注；引用到不存在的子图是
  fail。
- 引用的是图注还是正文段落要分清楚：`caption_quote` 填图注逐字，`evidence` 填
  正文逐字，二者不混。

## 典型失败对照

| 失败形态 | 本技能如何防止 |
|-|-|
| 摘要/段落按顺序贴页、主线丢失 | `narrative` 先行抽取问题/方法/结果/结论；slides 按 `section` 组织，不按段落顺序 |
| 图表编号与引用错位、引用不存在的图 | `figure_refs` 必须对材料图/表编号；`verify_deck` 强制匹配 |
| 示意图当实验数据 | `kind` 强制标注；`data` 与 `schematic` 分列 |
| 数值单位被改写 | 逐字搬运 + 页面数字反查 |
| 备注缺失或重抄页面文字 | `speaker_notes` 三段结构 + notes≠slide 检查 |
| 无来源定位 | `evidence[].locator + quote` 必填并匹配 |
| 结论讲过头（hypothesis 当 established）| `strength` 强制标注 + conclusion_strength 上限 |
| 被追问无准备 | `qna` ≥3 条且覆盖 ≥3 类，每条带证据与指向页 |

## 无法判定时

- 材料缺失图/表：该页 `figure_refs` 用 `kind: "none"` 并写明「材料无对应图」，
  记 `uncertainty`。
- 引文冲突（两条打架）：保更具体/更强的那条，双方进 `uncertainty`。
- 扫描版 PDF 无文字：`parse_sources` 标 `scanned_or_binary`；有 OCR 就 OCR 重跑，
  没有就如实 `partial` + 原因，不编造页面文字。
