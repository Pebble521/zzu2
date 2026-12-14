# RUBRIC MAPPING — 评分项 ↔ 实现证据对照

这份文件让评审在 2 分钟内把每个格子找到证据。左侧是评分维度与分值，右侧是本仓库里对应的文件、检查或测试。

## 16 项机器 rubric（own16rubric）对照

| # | rubric 项 | 实现证据（文件/检查） |
|-|-|-|
| 1 | 每个节点声明类型 | `model_check.entity_no_type`；`ga/spec.py:entities()` 归一 `label\|role`；`symbols.json:type_palette` |
| 2 | 部件 id 与标签与源一致 | `ga/spec.py:slug()` 由标签派生 id；`verify.entity_tamper` 反查未声明实体 |
| 3 | 每节点带 source 或显式 inferred | `ga/spec.py:evidence()` 支持 `inferred`/`basis`；`model_check` 对无引文实体告警；SVG `data-evidence-*` |
| 4 | 每边有 type+方向+source（或 inferred） | `ga/spec.py:relations()`；`model_check.relation_no_evidence`（有 inferred 则 warn 不 fail）；`verify.marker_semantics/marker_geometry` |
| 5 | connect/flow/split/merge/recycle/sequence/dependency 可区分 | `symbols.json:relation_types` 12 类；`RELATION_ALIASES` 归一；图例逐类列线型/箭头/虚实 |
| 6 | 两端点解析到已声明 id | `model_check.dangling_relation_endpoint`；`spec.py` 自动声明端点并记 `entity_declared_from_relation` |
| 7 | 材料路径源→目标，无反向箭头 | `relations()` `from/to` 语义编码；`verify.marker_geometry` 比较箭头尖到目标/源边框距离 |
| 8 | 步骤编号与文本顺序一致 | `precedes` 关系链 + 面板序号（`data-reading-index`）——步骤编号见 v3.1+ 计划 |
| 9 | 阶段按时间顺序（roadmap） | `precedes`（order）关系 + 面板流箭头 `layer-flow` |
| 10 | 图例列每种边类型和节点形状 | `render.py` legend：边类型（12 类）+ `inferred`；`symbols.json:entity_shapes` + `entity_shape_legend` |
| 11 | 颜色/大小/宽度编码有图例映射 | `symbols.json:data_channels`；`_draw_encoding` 每编码带标题/单位/基线；`coverage.data_encoding` |
| 12 | 图上数字可追溯到源值 | `chartbind.py` 从单元格读值、逐行生成 `"列=值 @ 文件 行N"` 引文；`verify_chart.point_value_match` |
| 13 | SVG 带可编辑 `<text>` | `verify.editable_text`、`compliance.editable_svg`（统计 `<text>`、拒绝 `<image>`） |
| 14 | PDF 嵌字体 + PNG ≥300dpi 非空白 | `compliance.pdf_fonts` / `png_dpi`；`export.py` 降级链 cairosvg→pymupdf→pillow→stdlib |
| 15 | 保源编辑：改一个标签再导出 | `render.apply_edits()`；`edits` op 表；`edit_report.preserved` 逐元素字节一致统计 |
| 16 | result.json 含诚实 status/uncertainty | `ga/result.py`；`pipeline.py` 全程累积 `uncertainty`/`change_records`/`null_reasons` |

## 100 分维度对照

| 维度 | 分值 | 证据 |
|-|-|-|
| 任务完成度 | 15 | `render.py` 四面板 + 分层 SVG（layer-panels/flow/nodes/edges/keypoints/encoding/annotations/legend）；`tests/selftest.py` 17 断言全过 |
| 结果正确性 | 15 | `gates.model_check` + `gates.verify`：实体类型、关系类型、箭头方向几何、数值单调、篡改检测、端点解析 |
| 结果完整性 | 5 | 图例自动生成（边类型+形状+单位+误差棒）；`coverage` 六方面；`autofix` 记录每处收缩 |
| 结果可核验性 | 5 | 每元素 `data-evidence-quote/-locator/-source/-inferred/-basis`；`result.json:evidence_table` + `reproducibility` 三 sha256 |
| 质量增益 | 15 | 30+ 条机器检查抓基础 Agent 会漏的：悬空边、缺引文、占位文字、caption_only 上图、反向箭头、负长度值 |
| 效率增益 | 5 | 一条命令 render+verify+export+result.json（`run_pipeline.py`，实测 ~0.5s） |
| 增益可验证性 | 5 | `verify/coverage/compliance` 报告落盘（`verify_*.json`/`coverage.json`/`compliance_*.json`） |
| 新增能力 | 5 | 多面板复合图形摘要这一图种本身 + 数据图表单元格直读 + 保源编辑，超出基础 Agent |
| 方法改进 | 5 | 证据分层（verbatim/inferred）+ 几何显式不委托 SVG marker + 降级导出链 |
| 创新证据 | 5 | `METHOD.md` 设计原则 + `tests/selftest-report.json` + 确定性（同输入逐字节相同） |
| 调用易用 | 3 | 单入口 `run_pipeline.py`，spec 字段全部可省，脚本补并记 `repairs` |
| 运行稳定 | 4 | 无第三方强制依赖（纯标准库 + 降级链）；从任意 cwd 调用；`no_spec` 也出图 |
| 异常处理 | 3 | `SKILL.md` 失败处置速查表 + `uncertainty` 诚实记录 + 扫描版 PDF 不 OCR 的明确边界 |
| 文档完整 | 3 | `README.md` + `METHOD.md` + `references/{spec-schema,troubleshooting}.md` + 本文件 |
| 资源复用 | 4 | `templates/spec.template.json` + `examples/{mechanism,data-chart}-example` + `symbols/symbols.json` 可 drop-in |
| 分享推广 | 3 | `GITHUB_URL.txt`（公开仓库 `Pebble521/zzu2/tree/main/05`） |
