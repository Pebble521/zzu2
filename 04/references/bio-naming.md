# 生物实体命名与消歧规范（biological entity naming）

本文件是「生物机制图与通路图」方向的第一优先级规则：把源文里的基因、蛋白、复合物、
家族成员、物种前缀、同义名与旧名准确落到图上，避免同名异义与异名同义。规则与
`symbols/symbols.json` 的 `bio_entity_types` / `compartment_inference` 一致。

## 1. 基因 vs 蛋白（斜体 vs 正体）

- **基因 / mRNA 名斜体**：实体 `type:"gene"` 或 `type:"mrna"`（或显式
  `label_style:"italic"`）时，节点 label 用 `font-style="italic"` 渲染。
- **蛋白名正体**：`type:"protein"` 或任意蛋白/配体/受体/激酶等功能角色，label 正体。
- 源文语境决定归属：同一个符号（如 "β-catenin" / "CTNNB1"）在指基因时斜体、指蛋白
  时正体。**以源文句意判断**；判断不了就 label 用源文印法、`type` 记功能角色，并把
  "基因/蛋白归属未定"写进 `uncertainty`，不在图上强行区分。
- 渲染器只负责"按 `type`/`label_style` 斜体或正体"，不做生物学判断；判断是 Agent
  的职责，判断依据逐条进 evidence/uncertainty。

## 2. 物种前缀与大小写

- 物种前缀（人 h、鼠 m、大鼠 r、斑马鱼 z/dr 等）与大小写**照源文保留**，不擅自
  改写。人基因惯用全大写（如 `FOS`）、鼠基因惯用首字母大写其余小写（如 `Fos`）——
  但若源文用别的大小写，以源文为准，不"纠正"。
- 图上 label 用源文印刷名；物种来源写进 `source` 或 `uncertainty`（如 "人源 FOS"）。

## 3. 同义词 / 旧名 / 缩写（同名异义 vs 异名同义）

- **异名同义**（"β-catenin" = "CTNNB1" = "CTNNB"）：合并为**一个实体**，label 用源文
  印法（首选正文最常用名），等价关系写进 `uncertainty`（"β-catenin 与 CTNNB1 合并"）。
- **同名异义**（同一缩写指不同实体，如不同物种或不同蛋白）：保持**多个实体**，用不同
  id + 带物种/上下文区分的 label（"FOS（人）" / "fos（鼠）"），区分依据进 uncertainty。
- **家族成员**：源文只给家族名（"RAS"、"SMAD"）未区分到具体成员时，画家族节点，不
  擅自拆成 HRAS/KRAS/NRAS；源文明示成员时再拆。复合物与家族成员的区别：复合物是
  多亚基装配 = `groups` + `contains`；家族是多个同源蛋白 = 独立实体。

## 4. 复合物 vs 家族成员 vs 细胞类型

| 源文形态 | 建模 |
|-|-|
| "X complex consists of A, B, C" | `groups` + `contains`（嵌套框），成员 A/B/C |
| "X family members X1, X2, X3" | 三个独立实体（若源文区分），或一个家族节点（未区分） |
| "T cells / macrophages / fibroblasts" | `type:"cell_type"`，是细胞不是分子，不得与蛋白节点同色混用 |

## 5. 实体 ID 与来源标注

- 每个实体带 `evidence.quote`（源文逐字）+ `locator`（文件/页/行）+ `source`（DOI/文件
  sha256）。quote 缺失触发 `entity_no_evidence`（warn，如实上报）；关系 quote 缺失触发
  `relation_unverified`（warn，照画成淡灰虚线 + `?` 并记 uncertainty），不再整体拒画。
- 等价/歧义/物种归属等判断全部进 `uncertainty`，附双方引文，让审稿人能复核每个决定。

## 6. 命名自查清单（抽取时逐项过）

- [ ] 基因名斜体、蛋白名正体吗？基因/蛋白归属有源文依据吗？
- [ ] 物种前缀与大小写照源文保留了吗？没擅自"纠正"大小写吗？
- [ ] 同义词合并成单实体了吗？等价关系进 uncertainty 了吗？
- [ ] 同名异义保持多实体并带区分标签了吗？
- [ ] 复合物用 `groups`+`contains`、家族成员没擅自拆分吗？
- [ ] 每个实体的 quote + locator + source 齐全、可独立复核吗？
