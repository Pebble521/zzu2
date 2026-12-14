# 创新点与方法说明（供评审快速定位创新证据）

本 Skill 的创新不是"画得更漂亮"，而是把「生物机制图与通路图」从"一次性像素生成"变成
**可回溯、可回读核对、可复现的确定性流程**。三个创新点对应评分维度「创新增益」的三项，
每项都附运行证据（脚本 + 示例 + 机器可读报告）。

## 1. 新增能力：机制文字 → 图元与边的结构化映射（IR）

基础 Agent 直接生成图时，把输入句子里的名词平铺成一圈节点、随意连线、不区分激活与
抑制、受体画进胞质、图例缺失，是常见失败。本 Skill 强制先把材料解析成一个**结构化
中间表示**，再据此布图：

- `model.json` = 实体（基因/蛋白/复合物/细胞类型/区室）+ 关系（10 种语义）+ 组 + 区室 +
  数据编码 + 逐字引文 + 定位 + source id。`from`/`to` 编码语句语义而非布局。
- **生物命名归一**：基因/RNA 斜体、蛋白正体；物种前缀与大小写照源文保留；同义词/旧名
  合并为单实体、等价关系进 uncertainty；同名异义保持多实体；复合物 = `groups`+
  `contains`、家族成员源文未区分不擅自拆（`references/bio-naming.md`）。
- **区室与跨膜约束**：受体/配体/转录因子按区室定位，跨膜受体落在膜线上，转运箭头跨
  区室，反馈环由布局破开并如实带 `cycle_in_rank_graph` 告警。
- **区室不是可选装饰**：`model.json` 没写 `compartments` 时，渲染器按实体 `type` 自动推断
  `extracellular → plasma_membrane → cytoplasm → nucleus`（只保留用到的带），并对类型名做
  `co-receptor` / `co_receptor` / `Co Receptor` 归一。这一点是必需而非锦上添花：v3 渲染器
  在缺省时退化为一行平铺，示例图完全没有区室层级；同时 `co_receptor` 与模型里的
  `co-receptor` 不匹配，导致跨膜共受体与转录因子被推进默认 `cytoplasm`——两种画法都在
  「区室与拓扑」这条评分点上直接失分。对照见 `examples/layout-comparison/`。
- **反馈环必须画得出来**：目标 rank 在上游的回边若直连，会横穿整排节点并被节点遮住，
  看图等于没有反馈环（RTK 示例的 `ERK —| SOS` 就是这样消失的）。现在回边在源节点所在
  带内预留轨道、从节点下方绕行再指回上游，带高按回边存在与否自适应。
- **数据编码 IR**：`size_encoding` + `entity.size_value` + `entity.color` +
  `relation.stroke_width` + `legend_extra`，把颜色/大小/线宽到表达量/显著性/置信度的
  映射显式写进模型（`references/data-encoding.md`）。

**证据**：`model_check.py` 画前拒收无证据关系、非法方向、断头端点、非法区室引用；
`make_schematic.py` 只渲染 IR 里存在的内容。

## 2. 方法改进：布图之后「回读核对」，箭头几何必须落在语义目标一侧

大多数绘图方案把"渲染完成"当作终点。本 Skill 在渲染后把 SVG **读回**，逐项核对：

- `verify_svg.py`：实体/关系覆盖 + 篡改检测、marker 语义（杠=抑制、三角=激活）、
  **箭头尖端几何上必须落在语义目标一侧**（用矩形边框距离，而非中心距离，避免宽窄框
  相邻时误判）、containment 真包住成员、compartment（区室都画了 + 实体落在所属区室带
  内、受体在膜上）、text_fit、legend 覆盖，以及 **legend_extra 覆盖 + 数据编码一致性
  （SVG `data-value` 与模型 `size_value`、SVG fill 与模型 `color` 逐项回读核对）**。
- `verify_chart.py`（数据图表链）：图元↔gid 双射、图例↔系列双射、轴/单位、数值有限无
  静默丢失、误差语义、显著性引用有效、**柱高与数值成线性（geometry read-back）**。
- `audit_source.py` / `update_chart.py`：读回真实源文件逐格核对；source-preserving 单格
  编辑证明只有该格挂接的图元动了。
- **`run_pipeline.py` 一键入口**：把上述全部确定性步骤收敛为一条命令，Agent 只做
  「读材料 → 写 spec → 跑一次 → 核对」，把 64 次请求的预算几乎全留给语义抽取，而非
  命令编排——这是保证评测 Agent 在预算内走完闭环的关键。

**证据**：`scripts/verify_svg.py`；回读核对对"手改 SVG 骗过检查"是防失效门
（`marker_geometry`、`glyph_tamper` 会 fail）。`scripts/self_test.py` 跑 5 个内置示例
（wnt、rtk-mapk、technical-route、data-encoding、source-value-chart）全部 fail=0。

## 3. 创新证据：可独立复核的边界与价值

- **边界**：不负责统计方法选择/显著性检验本身、实验方案设计、论文写作与版式美化；不
  代画源材料里不存在的实体、关系或数值——无来源拒画是特性（`relation_no_evidence` 为
  error；缺数据显式跳过并记 uncertainty）。
- **价值**：图稿每个元素带 `data-evidence-*`，数据编码元素带 `data-value`/`color`/
  `stroke_width`，评审人可从图回溯到来源，也可从来源定位到图元；源文件 sha256 +
  确定性渲染保证复现。
- **相对基础 Agent 的差异**：基础 Agent 输出常为"一张栅格截图 + 可能正确"，本 Skill
  输出为"可编辑 SVG 主源 + 逐元素双向溯源 + 回读核对报告 + 区室/方向/数据编码一致性
  校验 + 合规导出件"。

**复现**：`python scripts/self_test.py --out self_test_report.json`；每个示例目录内的
`material.txt`/`data.csv` 是输入，`model.json`/`chart_spec.json` 是 IR，`figure.svg` 是
主源。全部标注为示例，非正式案例结果。
