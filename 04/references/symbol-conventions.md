# Symbol conventions (semantic drawing grammar)

图里每个视觉符号恰好承载**一个**含义，渲染器、回读核对器和读者三方共享。
机器可读定义在 `symbols/symbols.json`；本文件是人类可读契约与依据——每条约定
都对应通用图像生成的一个实测失败形态。

## Edge tokens

| token | meaning | drawn as |
|-|-|-|
| solid line | 直接支撑的相互作用 | 无 `stroke-dasharray` |
| dashed line (`7 5`) | 间接 / 推测 / 方向未明 | `stroke-dasharray="7 5"` |
| 末端实心三角箭头 | 激活、促进、因果、流程顺序、转运方向——**从源指向目标** | `marker-end="url(#mk-arrow)"` |
| 末端垂直杠 | 抑制 / 阻断——**杠落在被抑制目标一侧** | `marker-end="url(#mk-bar)"` |
| 无末端标记 | 无方向关联（binds） | — |
| 两端标记 | 双向相互作用 | `marker-start` + `marker-end` |

### 为什么用这些约定

| 经典失败形态 | 防它的约定 | 如何强制 |
|-|-|-|
| 抑制画成激活 | 抑制 = 杠，绝不三角 | verify_svg 的 `marker_semantics` |
| 上下游颠倒 | 箭头尖端必须几何落在语义目标一侧 | `marker_geometry` 比较箭头尖端与两端节点框 |
| 间接证据画成直接 | 虚线 = 未直接证明 | `direct: false` ⇒ 虚线；`direction: unknown` ⇒ 虚线 + `?` |
| 包含画成并列 | 包含 = 嵌套框 | `containment` 检查：成员框须在组框内 |
| 并列误读为相互作用 | 共列条目不画边 | `parallels` 按相邻呈现，校验器刻意跳过 |
| 无来源的关系 | 每条关系尽量逐字引文；引不出则照画但标 uncertain | `relation_unverified` = warn：淡灰虚线 + `?` |

## Relation type → 视觉映射

| relation type | line | end marker | default edge label |
|-|-|-|-|
| `activates` | solid | arrow | — |
| `inhibits` | solid | bar | — |
| `binds` | solid | none | — |
| `modifies` | solid | arrow | `P`（磷酸化，除非覆盖） |
| `transports` | solid | arrow | 货物名经 `label`（转运/易位） |
| `recruits` | solid | arrow | `recruits`（募集） |
| `indirect` | dashed | arrow | — |
| `precedes` | solid | arrow | 步号经 `label` |
| `contains` | — | — | 嵌套框（无边） |
| `parallels` | — | — | 相邻（无边） |

### 物料 / 能量 / 信息流与装置图（复用上表，不加新符号）

- 物料、能量、信息流**统一用 `transports`**（实线 + 三角箭头），流股/货物名经
  `label`（"蒸汽"、"冷凝水"、"控制信号"），流类别经实体 `type`。分流 = 一个源多条
  `transports`；合流 = 多源汇入同一目标；回流 = 指回上游（环由布局破开，告警如实
  带出）；废料出口 = `transports` 指向 `type:"waste outlet"` 节点。
- 装置结构**用 `groups` + `contains`**（嵌套框）表示部件装配；纯结构接触无介质 =
  `binds`（无箭头）；有介质流动 = `transports`。
- 技术路线**阶段 = `groups`**，阶段推进 = `precedes`（阶段组作端点），里程碑 = 实体
  `type:"milestone"`。
- 以上都不引入新视觉符号：箭头/杠/虚线/嵌套框的语义契约不变，回读核对照常覆盖。

## Node and canvas tokens

- 节点填充色来自固定 10 色柔和调色板，按实体 `type` 键控；描边永远是同一深墨色。
  颜色只是装饰性分组，不是语义声明——语义在边上，所以灰度打印不丢失任何信息。
- **基因名斜体、蛋白名正体**：实体 `type:"gene"`/`"mrna"` 或 `label_style:"italic"`
  时，节点 label 用 `font-style="italic"` 渲染；蛋白保持正体。这是"基因 vs 蛋白"
  的书写区分，缺失会误导读者。
- 组（包含）框：成员身后的浅灰圆角矩形，标签在左上角。
- 每个图例项由实际画出的关系类型生成：没有图例项对应未画出的类型，也没有画出的
  类型缺图例项（`legend_coverage` 检查）。

## 生物区室 tokens（compartment / topology）

模型有 `compartments` 时，渲染器改画区室带（背景层 `layer-compartments`）：

- 区室按 `compartments` 数组顺序自上而下排：细胞外 → 质膜 → 胞质 → 核（或材料
  声明的其他区室）。区室带背景淡色，标签在左上角。
- `membrane: true` 的区室画成一条**双线膜**；跨膜受体/通道节点**落在膜线上**，
  绝不落入胞质或细胞外带。
- `transports` 箭头（转运/易位）自然跨越区室边界（如胞质 → 核），视觉即语义。
- 每个 `compartment-*` 组带 `data-compartment-id` / `data-y-top` / `data-y-bottom`
  / `data-membrane`；每个 `node-*` 组带 `data-compartment`。回读核对据此做
  `compartment_membership` 几何检查（节点中心必须在所属区室带内）。

## Traceability tokens（机器可读）

SVG 里每个 `<g>` 带 `id` 加 `data-*` 属性：

- `node-*`：`data-entity-id`、`data-label`、`data-type`、
  `data-evidence-quote`、`data-evidence-locator`、`data-evidence-source`
- `edge-*`：`data-relation-id`、`data-from`、`data-to`、`data-type`、
  `data-direction`，加同样三个 `data-evidence-*`；一条不可见
  `data-role="edge-axis"` path 记录直线轴（起点→箭头尖端），供几何方向检查
- `group-*`：`data-group-id`、`data-label`、`data-evidence-*`

这样评审人（人或 LLM judge）可读出图中任意元素，并恢复来源里为它提供依据的那句
原文——SVG 是主源，导出件都从它派生。

## Editing rules (source-preserving)

- 允许的局部编辑（edit_svg.py）：改节点标签、改节点颜色、改边的关系类型、改边
  标签、改标题、删无关联元素。每个 op 要 `reason`；未动元素逐属性比对并报告
  `preserved`。
- 设计上拒绝：原地翻转边的方向（箭头几何由布局派生，只翻属性会画出一条撒谎的
  箭头——改 model 重渲染）、删除仍连着边的节点。
