# 图形语法约定（machine-readable，见 symbols/symbols.json）

每个视觉符号只表达一个语义，渲染器、校验器、读者三方共用同一约定。机器可读
定义在 `symbols/symbols.json`；本文件是可读契约与理由。每条约定都存在，因为它的
违反正是通用图像生成的实测失败形态。

## 边符号（实体关系）

| 符号 | 含义 | 画法 |
|-|-|-|
| 实线 | 直接支持的作用 | 无 `stroke-dasharray` |
| 虚线 `7 5` | 间接/推测/未明方向 | `stroke-dasharray="7 5"` |
| 末端实心三角箭头 | 激活/促进/因果/时序/转运方向 | `marker-end="url(#mk-arrow)"` |
| 末端垂直杠 | 抑制/阻断，杠落在被抑制目标上 | `marker-end="url(#mk-bar)"` |
| 无末端标记 | 无方向关联（结合） | — |
| 两端标记 | 双向作用 | `marker-start` + `marker-end` |

关系类型 → 视觉映射：

| 类型 | 线 | 末端 | 默认边标签 |
|-|-|-|-|
| `activates` | 实线 | 箭头 | — |
| `inhibits` | 实线 | 杠 | — |
| `binds` | 实线 | 无 | — |
| `modifies` | 实线 | 箭头 | `P`（磷酸化，除非覆盖） |
| `transports` | 实线 | 箭头 | 货物名（`label`） |
| `indirect` | 虚线 | 箭头 | — |
| `precedes` | 实线 | 箭头 | 步骤号（`label`） |
| `contains` | — | — | 嵌套框（非边） |
| `parallels` | — | — | 相邻排布（非边） |

## 数据通道（数值 → 视觉通道）

| 通道 | 图元 | 量纲 | 用途 |
|-|-|-|-|
| `color` | 色块 | 离散类别 | 分组/条件 |
| `bar_height` | 横条 | 长度 ∝ value | 量级比较（基线=0） |
| `length` | 横条 | 长度 ∝ value | 区间/量级 |
| `area` | 圆 | 面积 ∝ value | 规模比较 |
| `size` | 圆 | 面积 ∝ value | 规模/丰度 |

**零基线纪律**：长度/面积通道的比例是 `value / max_abs_value`（默认基线 0），
**不是** `(value-min)/range`。后者让最小值塌缩成零，制造"最小值=无效应"的假象。
渲染器从结构上禁止这一错误；`verify_abstract.py` 的 `encoding_value_monotonic`
检查还会读回渲染出的条宽/圆面积，确认其随源数值单调不减、且不同数值不塌缩。

**数值保真**：显示在图上的是 `value_label`（逐字源串，如 "3.3–10.4%"）；`value`
只是几何比例用的数值。两者分离，杜绝四舍五入、补单位、编造。

## 面板与阅读顺序

- 面板按 `reading_order`（默认 Q→M→R→C）**从上到下**堆叠，面板之间画向下流箭头。
- 面板标题（"Research Question / Method / Core Results / Conclusion"）在面板左上角。
- 要点（keypoints）以圆点列表排布；caption_only 要点**绝不画在图面**（verifier
  硬 fail）。

## 节点与画布符号

- 节点填充色按实体 `type` 从 10 色 pastel 调色板取色；描边恒为深墨 `#1f2937`。
  颜色只作装饰分组，语义全在**边**上，灰度打印不丢信息。
- 面板底色 `#f8fafc`、描边 `#94a3b8`，与节点、边区分。
- 每个图例项从实际画出的关系类型自动生成：没有无图例的画出类型，也没有无
  画出类型的图例项（`legend_coverage`）。

## 可溯源性符号（机器可读）

SVG 中每个元素带 `id` + `data-*` 属性：

- `panel-*`：`data-panel-id`
- `kp-*`：`data-keypoint-id`、`data-panel` + `data-evidence-quote/-locator/-source`
- `node-*`：`data-entity-id`、`data-label`、`data-type`、`data-panel`、`data-cx/cy/w/h`
  + 三个 `data-evidence-*`
- `edge-*`：`data-relation-id`、`data-from`、`data-to`、`data-type`、`data-direction`、
  `data-axis` + 三个 `data-evidence-*`；不可见 `data-role="edge-axis"` 路径记录
  起点→箭头尖端的直轴，供几何方向检查
- `enc-*`：`data-encoding-id`、`data-entry-id`、`data-label`、`data-value`、
  `data-value-label`、`data-channel` + 三个 `data-evidence-*`
- `ann-*`：`data-annotation-id`、`data-panel`、`data-kind` + 三个 `data-evidence-*`

这意味着审稿人（人 or LLM judge）能读到图中任意元素，并还原出来源材料里
逐字对应的那句话。

## 编辑规则（source-preserving）

- 允许的局部编辑（edit_svg.py）：改标签/颜色/边类型/边标签/标题、删无依赖元素。
  每个 op 带 `reason`；未动元素逐属性不变并报告为 `preserved`。
- 设计上拒绝：原地翻转边方向（箭头几何由布局派生，只改属性 = 画撒谎箭头——
  改模型重渲染）、删带边的节点。
