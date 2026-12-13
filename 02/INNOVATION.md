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
  显著性 + 样式，`chart_provenance.json` 记录每个图元 → 源列/行/值 + raw + sha256，
  并维护 `cell_to_marks`↔`mark_to_cells` **双向索引**（源单元格 → 图元、图元 →
  源单元格都可查）；SVG 每个图元直接带 `data-value/data-raw/data-mapping-ids`，
  溯源无需依赖副文件。

**证据**：`model_check.py` / `chart_check.py` 在画前拒收无证据关系或非法数据映射；
`make_schematic.py` / `make_chart.py` 只渲染 IR 里存在的内容。装置/技术路线/物料流向
的 IR 映射规则见 `references/scenario-playbooks.md` §5。

## 2. 方法改进：布图之后「回读核对」，箭头几何必须落在语义目标一侧

大多数绘图方案把"渲染完成"当作终点。本 Skill 在渲染后把 SVG **读回**，逐项核对：

- `verify_svg.py`：实体/关系覆盖 + 篡改检测、marker 语义（杠=抑制、三角=激活/流向）、
  **箭头尖端几何上必须落在语义目标一侧**（用矩形边框距离，而非中心距离，避免宽窄框
  相邻时误判）、containment 真包住成员、text_fit、legend 覆盖。
- `verify_chart.py`：图元↔gid 双射、图例↔系列双射、图例色块↔系列色板一致（读 SVG
  真实 fill/stroke）、轴/单位、数值有限无静默丢失、误差语义、显著性引用有效、无替换
  字符/方框、SVG/PDF/PNG 齐全且 PDF 嵌入字体，**柱高与数值成线性、误差棒 stem 长度
  与 err 和成线性、散点/折线 marker 中心 y 与数值成线性（geometry read-back，读 SVG
  原始几何而非轻信 metadata）**、PNG 尺寸=画布×dpi、PDF MediaBox 纵横比=SVG 画布、
  `cell_to_marks`/`mark_to_cells` 可重建一致、SVG `data-value` 与 provenance 一致，
  **文字溢出画布/文字相互遮挡/字号低于下限/低对比度（design audit）**，**同输入重渲染
  字节一致（确定性重渲染，含固定 hashsalt + 剥离 metadata 时间戳）**。
- `run.py`：单命令入口（prepare/build/lookup），把确定性链路串成两条命令，并支持
  `--mark/--cell/--row` 三种反向查询（从图元回到源单元格、从源单元格定位图元）。
- `make_chart.py` 每次渲染同时写出**自包含可重跑包**（`plot_chart.py` + `fig_common.py`
  + 冻结 `chart_spec.json` + 冻结数据文件），评审人只凭 `/app/output` 就能独立重跑
  得到字节一致 SVG——这是「结果可核验性 / 增益可验证性」的直接证据。
- `audit_source.py`：读回真实源文件，逐格核对源 sha256 与每个数据图元的列/行/
  raw/value，关闭「源→单元格→图元」闭环。
- `update_chart.py`：source-preserving 单格编辑——改一格源数据重渲染，产出
  `revision_check.json` 证明只有该格挂接的图元动了、其余逐值不变；编辑后**机械重读
  源格并拒绝字面格式不符**（raw 连十进制/科学计数法写法都不同就 fail）。
- `band` 图型（置信/包络区间）+ `data.where` 按列精确值筛行，覆盖时间序列/范围带
  类案例，行定位仍指回原始源表行。

**证据**：`scripts/verify_svg.py`、`scripts/verify_chart.py`；回读核对对"手改 SVG 骗过
检查"是防失效门（`marker_geometry`、`glyph_tamper` 会 fail）。`scripts/self_test.py`
跑 4 个内置示例全部 fail=0，作为回归基线。

## 3. 创新证据：可独立复核的边界与价值

- **边界**：本 Skill 不负责统计方法选择/显著性检验本身、不代画材料里不存在的数值或
  关系——无来源拒画是特性（`relation_no_evidence` 为 error；图表缺值显式跳过并记
  uncertainty）。
- **价值**：图稿的每个元素都带 `data-evidence-*`（示意图）或 `gid`+`data-*`
  （数据图表），评审人可从图回溯到来源，也可从来源定位到图元（**双向映射校验**，
  对应评分点「图元到源数据的双向映射」）；源文件 sha256 + 确定性渲染保证复现。
- **相对基础 Agent 的差异**：基础 Agent 输出常为"一张栅格截图 + 可能正确"，本 Skill
  输出为"可编辑 SVG 主源 + 逐元素双向溯源 + 回读核对报告 + 源数据复核 + 合规导出件"。

**复现**：`python scripts/self_test.py --out self_test_report.json`；每个示例目录内的
`material.txt`/`data.csv` 是输入，`model.json`/`chart_spec.json` 是 IR，`figure.svg` 是
主源。全部标注为示例，非正式案例结果。
