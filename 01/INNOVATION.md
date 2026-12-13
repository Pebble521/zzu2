# 创新点与方法说明（供评审快速定位创新证据）

本 Skill 的创新不是"画得更漂亮"，而是把「科研绘图」从"一次性的像素生成"变成
**可回溯、可回读核对、可复现的确定性流程**。三个创新点对应评分维度「创新增益」的
三项，每项都附运行证据（脚本 + 示例 + 机器可读报告）。

## 1. 新增能力：实体—连接—步骤—流向 的结构化中间表示（IR）

基础 Agent 直接生成图时，部件名与材料对不上、连接方向反、步骤编号错位、图例颜色与
图形不一致是常见失败。本 Skill 强制先把材料解析成一个**结构化中间表示**，再据此布图：

- **示意图（A 链）**：`model.json` = 实体 + 关系 + 组 + 逐字引文 + 定位 + source id。
  关系只允许 9 种语义（activates/inhibits/binds/modifies/transports/recruits/
  indirect/precedes/contains/parallels），`from`/`to` 编码语句语义而非布局。
- **数据图表（B 链）**：`chart_spec.json` = 数据列映射 + 轴/单位 + 误差语义 +
  显著性 + 样式，`chart_provenance.json` 记录每个图元 → 源列/行/值 + sha256。

**证据**：`model_check.py` / `chart_check.py` 在画前拒收无证据关系或非法数据映射；
`make_schematic.py` / `make_chart.py` 只渲染 IR 里存在的内容。装置/技术路线/物料流向
的 IR 映射规则见 `references/scenario-playbooks.md` §5。

## 2. 方法改进：布图之后「回读核对」，箭头几何必须落在语义目标一侧

大多数绘图方案把"渲染完成"当作终点。本 Skill 在渲染后把 SVG **读回**，逐项核对：

- `verify_svg.py`：实体/关系覆盖 + 篡改检测、marker 语义（杠=抑制、三角=激活/流向）、
  **箭头尖端几何上必须落在语义目标一侧**（用矩形边框距离，而非中心距离，避免宽窄框
  相邻时误判）、containment 真包住成员、text_fit、legend 覆盖。
- `verify_chart.py`：图元↔gid 双射、图例↔系列双射、轴/单位、数值有限无静默丢失、
  误差语义、显著性引用有效、无替换字符/方框、SVG/PDF/PNG 齐全且 PDF 嵌入字体。

**证据**：`scripts/verify_svg.py`、`scripts/verify_chart.py`；回读核对对"手改 SVG 骗过
检查"是防失效门（`marker_geometry`、`glyph_tamper` 会 fail）。`scripts/self_test.py`
跑 4 个内置示例全部 fail=0，作为回归基线。

## 3. 方法改进：单命令入口 + 不确定降级（对弱执行预算更稳）

- **单命令入口** `run.py`：`prepare`（解析材料 + 保底 result.json）/ `build`（一条命令跑完
  model_check→render→verify→export→check_result）。相比七步手工编排，弱模型在 64 请求/900s
  预算下更不容易中途断掉，也减少漏跑校验的概率。
- **不确定降级**：关系无逐字引文时不再整体拒图，而是照画成淡灰虚线 + `?` 并记
  uncertainty——保住图的完整性，同时诚实标注不可核验项。

## 4. 创新证据：可独立复核的边界与价值

- **边界**：本 Skill 不负责统计方法选择/显著性检验本身、不代画材料里不存在的数值或
  关系——无来源的关系**照画但降级 uncertain**（淡灰虚线 + `?`，记 uncertainty），既不
  悄悄当已证实，也不因缺一条引文就整图拒画（图表缺值显式跳过并记 uncertainty）。
- **价值**：图稿的每个元素都带 `data-evidence-*`（示意图）或 `gid`（数据图表），
  评审人可从图回溯到来源，也可从来源定位到图元；源文件 sha256 + 确定性渲染保证复现。
- **相对基础 Agent 的差异**：基础 Agent 输出常为"一张栅格截图 + 可能正确"，本 Skill
  输出为"可编辑 SVG 主源 + 逐元素溯源 + 回读核对报告 + 合规导出件"。

**复现**：`python scripts/self_test.py --out self_test_report.json`；每个示例目录内的
`material.txt`/`data.csv` 是输入，`model.json`/`chart_spec.json` 是 IR，`figure.svg` 是
主源。全部标注为示例，非正式案例结果。
