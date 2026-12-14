# graphical-abstract — 图形摘要 Skill

把一个案例的真实材料（论文 PDF / 正文段落 / 图注 / 数据表 CSV–XLSX / 已有的分层 SVG）
做成**单页**图形摘要或数据图表，交付**可编辑分层 SVG + 300dpi PNG + 矢量 PDF**，并且
图上每个实体、每条箭头方向、每个数字、每个图例项都带着**逐字引文 + 文件定位**。

Agent 只写 spec（唯一需要判断的一步）；其余全部确定性工作由一条命令完成。

```bash
# 评测/容器环境（<SKILL_DIR> 换成 run_pipeline.py 实际所在目录）
python <SKILL_DIR>/run_pipeline.py --case /input/case.json --out /app/output
# 本地（就在本目录）
python run_pipeline.py --case examples/mechanism-example/case.json --out out --work work
```

## 为什么不会画错

通用绘图模型最容易翻车的六处，每处都有一道闸门挡着：

| 失败模式 | 对应机制 |
|-|-|
| 把「抑制」画成激活、上下游画反 | `from`/`to` 编码**语义**而非版式；回读核对用「箭头尖端到目标框的距离」判方向，反了直接 fail |
| 图里出现材料中不存在的实体或数值 | 每个实体/关系/要点/数值都要逐字引文 + 文件定位 + sha256；无引文的关系拒绝绘制 |
| 数值越大条越短、最小值塌缩 | 长度/面积按 `value / max_abs_value` 从零基线编码；回读量出的长度必须与数值单调一致 |
| 图例与数据表对不上 | 图表数值直接读 CSV/XLSX 单元格，逐点生成 `列=值` 引文，不经手抄 |
| 正文里的 p 值、样本量漏进画面 | `keypoints` 必上图、`caption_only` 只进图注，泄漏即 fail |
| 交付是位图，改一个字要重画 | 主源是分层 SVG（每元素带 `data-evidence-*`），PNG/PDF 只是导出件 |

## 目录

| 路径 | 作用 |
|-|-|
| `SKILL.md` | Agent 读的入口：何时用、写 spec 的规则、跑命令、核对三点、失败处置 |
| `run_pipeline.py` | 唯一入口脚本（CLI）。参数见 `--help` |
| `ga/pipeline.py` | 编排：解析材料 → 规范化 → 画前校验 → 渲染 → 回读核对 → 导出 → 合规 → `result.json` |
| `ga/sources.py` | 材料解析与引文定位（PDF / txt / md / csv / xlsx / docx / pptx / svg），含无 spec 时的保守抽取 |
| `ga/spec.py` | 把紧凑 spec 规范化为 `model.json`，每处自动修补写入 `_repairs` |
| `ga/chartbind.py` | 图表数值直接读表格单元格，逐点生成 `列=值` 引文 |
| `ga/render.py` | 分层 SVG 渲染（四面板 + 实体/关系 + 数据编码）、图表渲染、保源编辑 |
| `ga/gates.py` | 回读核对（覆盖/箭头方向/数值单调/越界/字体）、六要素覆盖、磁盘文件合规复核 |
| `ga/export.py` | 300dpi PNG + 矢量 PDF，四级后端降级链 |
| `ga/result.py` | 契约字段镜像与 `result.json` 校验 |
| `symbols/symbols.json` | 实体角色配色与符号语法 |
| `templates/spec.template.json` | spec 全字段模板（带注释） |
| `references/spec-schema.md` | spec / model / result 三层字段规范 |
| `references/troubleshooting.md` | 按层排错手册 |
| `examples/` | 两组**文本**示例（机制图、数据图表）+ 保源编辑示例，非正式案例结果 |
| `tests/selftest.py` | 端到端自测：5 组合成案例，17 条断言，全本地、无网络 |

## 依赖

- Python ≥ 3.9，只用标准库即可跑通解析、规范化、渲染、核对、`result.json`。
- 导出后端按能力自动降级，**任何一个可用就能出件**：
  `cairosvg` → `pymupdf` → `Pillow` → 纯标准库矢量 PDF + `pdftoppm`/`mutool` 栅格。
- PDF 文本：`pdftotext` → `pymupdf`/`fitz` → `pypdf`。扫描版 PDF（无文本层）不 OCR，
  缺口写进 `uncertainty`，不编内容。
- 字体：SVG 用通用字族栈（Helvetica/Arial/sans-serif），不依赖本机特定字体文件。

## 输出（`/app/output`）

`result.json`（契约字段 + 来源 + 不确定性 + 修改记录 + 可复现哈希）、`figure.svg`、
`chart.svg`、`*_300dpi.png`、`*.pdf`、`model.json`、`spec.json`。中间产物在 `/app/work`。

同一 spec + 同一材料重复运行，SVG **逐字节相同**（无时间戳、无随机、无绝对路径）。

## 自查

```bash
python tests/selftest.py            # 17 条断言，退出码 0 = 全过
python run_pipeline.py --inspect /app/work/figure.svg    # 列出可编辑元素 id
```

两组示例都能直接跑，打开 `out/figure_300dpi.png` 看图、`out/result.json` 看每个元素的
来源与各闸门结论：

```bash
python run_pipeline.py --case examples/mechanism-example/case.json --out out-mech --work w-mech
python run_pipeline.py --case examples/data-chart-example/case.json --out out-chart --work w-chart
```

## 边界

不做统计推断（p 值、显著性代算、模型拟合）；不做海报/封面美化；不画材料里没有的东西。
无引文拒画、方向不明画虚线加 `?`、扫描件不编文字——这些是设计的特性，不是失败。

## 版本

`ga/pipeline.py` 的 `VERSION` 为唯一版本号（当前 3.0.3），`result.json.reproducibility.renderer`
会写出它，便于对齐「说明与提交版本一致」。
