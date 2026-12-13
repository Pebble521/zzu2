# 场景深度手册（生成 / 编辑 / 混合材料）

SKILL.md 正文内联了红线与硬 case 速查规则；本文件是展开版，只在需要深挖某一
场景时读。判据本身与速查规则一致：**先看速查定骨架，再按需来这里取细节**。

## 0. 通用硬规则（三场景共用）

1. **引文逐字**：从 Step 2 解析文本复制（只修 PDF 换行），`quote` 字段内绝不
   改写；定位 = 文件 + 页/节/行。没有定位的引文不算证据。
2. **方向不猜**：材料没说就 `direction: "unknown"`（虚线 + `?`）；材料说了就
   按语句语义定 `from`/`to`（"A inhibits B" ⇒ from=A, to=B）。
3. **数值保真**："3.3–10.4%" 原样进 label，带单位；四舍五入、补单位 = 编造。
4. **包含 = 嵌套组框**：`groups` + `contains`，绝不画成边或并列；无交互的并列
   共现用 `parallels`。
5. **判断留痕**：同义词合并、冲突取舍、砍掉的关系都进 `uncertainty`，附双方
   引文——审稿人能复核你的每个决定。

## 1. 生成场景（材料 → 新图）

**判据**：案例给材料（论文 PDF/文本/数据表）要求画机制图、通路链、流程图或
结构包含图。这是默认场景，走 SKILL.md Step 1–7 全链。

- **材料是 PDF**：必须先 parse_sources 再抽取（直接读 PDF 常把换行/表格错读）；
  引文带页码定位。
- **材料含数据表**：图例项、配色、标记形状与表列**逐项对应**（分类数目必须
  一致）；数值进 label 逐字保真。数据更新后图同步更新 = 改 model.json 重渲染，
  而不是手改 SVG。
- **机制图/通路图**：激活/抑制/结合/修饰/募集/转运六类相互作用 + 方向都要有逐字
  引文；有区室信息时加 `compartments`（见 §5.5）。
- **流程图**：步骤用 `precedes`，步号进 label；顺序必须来自材料，不靠常识补。
- **结构包含图**：复合体用 `groups` + `contains`；成员名逐字。
- **装置图 / 技术路线图 / 物料流向图**：判据与映射见本文件 §5，先看 §5 再抽取。

## 2. 编辑场景（已有 SVG，source-preserving）

**判据**：案例给的是改图而不是画图（提供已有 SVG/图稿 + 修改要求）。

1. 读 SVG，定位 `node-*` / `edge-*` / `group-*` 分组和 `data-*` 属性。
2. **局部改动**（改标签/颜色/边类型/标题、删无依赖元素）→ 写 edits JSON 跑
   `edit_svg.py`，每个 op 带 reason；报告证明未动元素逐属性不变（`preserved.ok`）。
   然后重导出。
3. **结构改动**（加删实体/关系、翻转方向）→ edit_svg **设计上拒绝**。从 SVG 的
   data 属性重建/扩展 model.json，改模型重渲染重核对。
4. **外来 SVG**（无 data 属性）→ 从源材料重建模型重渲染，不手改；记 change_records。

## 3. 混合材料（部分实体有来源、部分只能推断）

- 有引文的照画；只能推断的关系用 `indirect`（虚线）或 `direction: unknown`。
- 推断部分在 `uncertainty` 里写清"哪些是直接证据、哪些是推断"。
- 绝不把推断升级成实线箭头。

## 4. 数据图表（source_value_chart：数值轴/误差棒/显著性）

数据图表是完整支持的第一类案例，不再是"边界处理"。事实源是 **chart_spec.json**
（对应示意图的 model.json），脚本链是 **chart_check → make_chart → verify_chart**
（对应 model_check → make_schematic → verify_svg），导出与示意图共用 export_svg.py。

**判据**：案例要柱状图/折线图/散点图/箱线图/热图/多面板组合图，数值来自真实源表。

1. **读源数据**：CSV/TSV/JSON/XLSX 直接用 make_chart.py 读；数据在 PDF/文本表格里
   先用 `scripts/parse_tables.py --input … --out-dir /app/work` 提取成 CSV。提取结果
   标 `UNCERTAIN` 时必须逐格对照原表，不许照单全收；源表没有的数值一律不补造。
2. **写 chart_spec.json**（Agent 亲自）：`data.columns` 显式映射 x/series/y/err/n，
   `axes` 写清标签与单位，`error_kind` 写清误差线语义（sd/sem/ci/range/iqr/none），
   `significance` 只标真实比较过的组对，`show_sample_size` + n 列标明样本量。
3. **画前校验**：`chart_check.py chart_spec.json`，error 拒画、warn 如实带出。
4. **渲染**：`make_chart.py chart_spec.json -o /app/output --report
   /app/output/chart_provenance.json`，同产出 SVG + PDF + PNG。
5. **回读核对**：`verify_chart.py --spec … --provenance … --svg … --out …`，
   fail=0 才算通过（图元↔源字段双射、图例↔系列双射、轴/单位、误差棒、显著性、
   乱码、导出件）。
6. 图例↔数据映射的细粒度 diff 仍可用 `legend_check.py` 单独出
   `legend_mapping.json`（数据分类 vs 图例项逐项 diff、颜色冲突）。

**边界（不越界）**：数值计算与统计方法选择（该用 SD 还是 SEM、显著性检验本身是否
成立）不属于本技能——但"把给定统计结果画对、标注清、可回溯"是本技能核心。数据更新
后图同步更新 = 改 chart_spec.json 重渲染，绝不手改 SVG 里的数字。

## 5. 装置结构 / 技术路线 / 物料流向（本课题核心三场景）

三者共用 §0 硬规则（引文逐字、方向不猜、数值保真、包含=嵌套框、判断留痕），
差异只在"材料里找什么、装进哪些字段"。抽取前先定位材料形态。

### 5.1 装置结构（apparatus structure）

**判据**：材料是装置清单、装配说明或方法段落（"由 A、B、C 组成"、"B 与 C 通过
管路相连"、"X 安装在 Y 上方"）。

- 部件/单元/接口 = entity，`label` 用源文印刷名，`type` 记功能角色
  （reactor / pump / valve / column / interface / sensor …）。
- **同类部件区分**：源文若有"泵 1、泵 2"或"A/B 两支"，拆成两个实体、不同 id、
  label 保留原文（"泵 1"），`uncertainty` 记录区分依据；源文没区分就不得自行编号。
- **装配/接口/包含**：整体与部件 = `groups` + `contains`（嵌套框）；部件间"接/连/装"
  有介质流动 → `transports`，纯结构接触无介质 → `binds`；并列共现无连接 → `parallels`。
- **局部放大**：被要求放大的部位建一个组（组框已把部位框出），放大子图作为独立图
  或写进 `change_records`；本技能不自动做鱼眼放大，但保留可编辑源供他人继续编辑。
- **接口对齐**（端口/编号）：端口名进 entity `label` 或关系 `label`，逐字；
  "A 的出口 1 接 B 的入口 2"拆成 `transports` 且 `label` 带端口名。

### 5.2 步骤顺序（step sequence / flowchart）

**判据**：材料是工艺描述或实验步骤（"首先…然后…"、"Step 1…Step 2…"）。

- 每步一个 entity，label 带步号（"1. 称量"）；判定/终止条件也是 entity。
- **主序列** = `precedes` 链；**并行支路** = 多条 `precedes` 同源；**循环/回流** =
  指回先前节点的 `precedes`/`transports`（环被布局破开并如实告警，不静默）。
- **终止条件**：源文有"当 X 满足则结束/转出"→ 一个 `precedes`/`transports` 指向
  判定节点或出口节点，`label` 记条件原文。
- 步骤编号必须与正文逐条一致；正文没编号就按出现顺序给序号，并在 `uncertainty`
  说明"序号为按出现顺序补注"。

### 5.3 材料流向（material / energy / information flow）

**判据**：材料含"从 A 到 B"、"分流/合流"、"回流"、"废料排出"等流股描述。

- 流向 = `transports`（实线箭头，方向来自源文语义）；`label` 记流股/货物/能量/
  信息名（"蒸汽"、"冷凝水"、"控制信号"），`type` 可记流类别。
- **分流**：一个源节点 → 多条 `transports` 到不同目标；**合流**：多源 → 汇入同一
  目标节点。
- **回流/循环**：`transports` 指回上游节点；环如实带 `cycle_in_rank_graph` /
  `cycle_broken_for_layout` 告警，箭头方向仍由几何核对保证指向目标。
- **废料出口**：`transports` 指向 `type:"waste outlet"` 节点；没有明确废料去向就不
  画废料支路（宁缺毋补）。
- **避免反向/断头箭头**：方向未明用 `direction:"unknown"`（虚线 + `?`）；目标节点
  必须真实存在于材料（model_check 的 `dangling_relation_endpoint` 拒收断头）。

### 5.4 技术路线（technical route / roadmap）

**判据**：材料把研究内容分为阶段/里程碑（"分为三个阶段"、"里程碑：…"）。

- **阶段 = `groups`**（phase 框，label 用源文阶段名）；阶段推进 = `precedes`（阶段
  组作 from/to 端点，渲染器自动展开成员排序、画一条阶段间箭头）。
- **里程碑 = entity** `type:"milestone"`，落进所属阶段组；里程碑达成用
  `precedes`/`parallels` 表达，不用 activates。
- **方法/手段/输入输出** = 普通 entity，输入→方法→输出用 `precedes`/`transports`
  表达，不臆造因果关系。
- 阶段内多个里程碑并列无先后 = `parallels`；有先后 = `precedes`。

### 5.5 生物机制 / 通路图（biological mechanism / pathway）

**判据**：材料是机制段落或通路描述，含分子实体、区室与调控关系。本小节是课题
「生物机制图与通路图」的核心 playbook，抽取时先定区室再定关系。

1. **实体命名（基因 vs 蛋白）**：
   - 基因/RNA 名斜体（`type:"gene"`/`"mrna"` 或 `label_style:"italic"`），蛋白名
     正体。源文用基因名但语境指蛋白产物（如 "β-catenin" 作信号分子）时，label 用
     源文印法、`type` 记功能角色，`uncertainty` 记录基因/蛋白归属判断。
   - 物种前缀（h/m/r 等）与大小写（人基因全大写、鼠基因首字母大写其余小写）照源文
     保留，不擅自改写大小写。
   - 同义词/旧名（"β-catenin"="CTNNB1"）合并为单实体，label 用源文印法，等价关系
     进 `uncertainty`；源文明确区分的两个名字保持两个实体。
   - 复合物与家族成员：复合物用 `groups` + `contains`；家族成员若源文未区分到具体
     成员，不得擅自拆成员。
2. **相互作用语义**：促进=`activates`、抑制=`inhibits`、结合=`binds`、
   磷酸化=`modifies`（label `P`）、泛素化=`modifies`（label `Ub`）、募集=`recruits`、
   转运/易位=`transports`（label 记货物/去向）。证据强度用 `direct:false`（虚线）
   或 `direction:"unknown"`（虚线 + `?`）表达，不靠猜测升级为实线。
3. **区室与拓扑**：有区室信息就写 `compartments`（extracellular / plasma_membrane
   `membrane:true` / cytoplasm / nucleus …），实体带 `compartment`。跨膜受体/通道
   `compartment:"plasma_membrane"`（落在膜线上）；配体在细胞外；转录因子/基因在核。
   转运箭头自然跨区室（胞质 → 核）。反馈环用指回上游的关系表达，环由布局破开并
   如实带 `cycle_in_rank_graph` 告警，不静默。
4. **数据编码与图例**：表达量/显著性/置信度/时间点若进图，映射写进
   `legend_extra`（颜色/线宽/大小分别编码什么），图例、图面、数据三者一致；数值与
   单位逐字保真进 label。多分类用 `legend_check.py` 核对数据表 ↔ 图例逐项一致。
5. **导出**：跨膜受体、区室带、斜体基因名都要经 verify（`compartment_membership`、
   `marker_geometry`、`text_fit`）与导出合规检查；SVG 主源 + 300dpi PNG + 矢量 PDF
   三件齐备。
