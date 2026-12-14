# METHOD — 使用与方法说明

## 这个 Skill 做什么

把一份真实科研材料（论文 PDF/文本、图注、数据表 CSV/TSV/XLSX，或一张本技能产出的分层 SVG）压成
**单页「研究问题 Q → 方法 M → 核心结果 R → 结论 C」图形摘要**，交付**可继续编辑的分层 SVG 主源 +
300dpi PNG + 矢量 PDF**，并保证图上每个实体、每条箭头方向、每个数字、每个图例项都带**来源证据**
（逐字引文 + 文件定位），或显式标注为 **inferred（推断，灰虚线）** 并写入 `uncertainty`。

## 设计原则

1. **一条命令**：`python <SKILL_DIR>/run_pipeline.py --case /input/case.json --out /app/output` 完成全部确定性工作。
2. **Agent 只做一件事——写 spec**：读材料、抽取语义、写 `spec.json`；脚本负责解析/规范化/校验/渲染/回读/导出/合规/result.json。
3. **诚实边界**：有依据就画（逐字引文或显式 inferred），无依据拒画；缺口写进 `uncertainty`，不编内容。
4. **可复核**：每个 SVG 元素带 `data-evidence-*` 属性；同一 spec + 同一材料重复运行产出**逐字节相同**的 SVG。

## 使用流程（Agent 侧）

1. 读 `/input/case.json` + `task.md` + 材料（读真实文件，不按标签猜）。
2. 写 `/app/work/spec.json`（`panels`/`entities`/`relations`/`data` 或 `chart` 或 `edits`）。
3. 跑 `run_pipeline.py` 一条命令。
4. 核对：`status==complete`、`verification_report.fail==0`、`compliance_report.fail==0`、
   `coverage_report` 六方面 pass、抽查 3 条引文确实逐字出现在材料里。

## 管线内部（脚本自动完成，Agent 不干预）

| 阶段 | 模块 | 产物 |
|-|-|-|
| 材料解析 | `ga/sources.py` | `materials_index.json`（PDF/txt/md/csv/tsv/xlsx/docx/pptx/svg，含扫描版无文本层的诚实降级） |
| spec 规范化 | `ga/spec.py` | `model.json`（补 id/颜色/面板/数值标签，每处修补记 `repairs`） |
| 画前校验 | `ga/gates.py:model_check` | 红线：Q/M/R/C 齐全、关系有依据（引文或 inferred）、端点解析、数值非负 |
| 渲染 | `ga/render.py` | 分层 SVG：panels/flow/nodes/edges/keypoints/encoding/annotations/legend |
| 回读核对 | `ga/gates.py:verify` | 面板/要点/实体/关系/箭头方向几何/数值单调/篡改/越界/字号 |
| 六要素覆盖 | `ga/gates.py:coverage` | 实体/关系/数据编码/图例标注/可编辑源/导出格式 |
| 导出 | `ga/export.py` | 300dpi PNG + 矢量 PDF（cairosvg→pymupdf→pillow→stdlib 降级链） |
| 合规复核 | `ga/gates.py:compliance` | 读磁盘文件：SVG 可编辑 `<text>`、PNG pHYs≥300dpi、PDF %PDF+字体嵌入 |
| 结果装配 | `ga/result.py` | `result.json`：契约镜像 + 来源 + 不确定性 + 修改记录 + 可复现哈希 |

## 证据模型

- **强证据**：`{"q": "<逐字原句>", "locator": "<文件:段落>"}` —— 脚本在材料里定位原句，找不到标 `unresolved` 并进 `uncertainty`。
- **弱证据**：`{"inferred": true, "basis": "<转述或最近原句>"}` —— 画成**灰虚线**，图例标 `inferred (weak evidence)`，`uncertainty` 如实记录。
- 红线：既无 `q` 也无 `inferred` 的关系拒画（`autofix_dropped`）。

## 关系类型（语义，非版式）

`activates` `inhibits` `binds` `modifies` `transports` `precedes`(顺序) `split`(一分为多)
`merge`(多合为一) `recycle`(反馈回路) `contains` `parallels` `indirect`。
`from`/`to` 编码语义主语→客体，方向不明写 `direction:"unknown"`（虚线+?），绝不按合理性猜。

## 可复现性

渲染无时间戳、无随机、无绝对路径；同一 spec + 材料 → 逐字节相同 SVG（`result.json:reproducibility` 含三个 sha256）。

## 边界（不做什么）

不做统计推断（p 值、显著性代算、模型拟合）；不做海报/封面/插画美化；不画材料里没有的东西。
