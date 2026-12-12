# 最小调用示例

本目录演示一次从材料到可编辑 SVG 主源 + 300dpi PNG + 矢量 PDF 的完整调用。
**所有内容都是示意示例，不是正式案例结果**——关系引文来自 `material.txt` 的
逐字句子，便于独立复核溯源逻辑。

## 调用方式

```bash
SK=/skills/weekly-skill

# 1. 解析材料（生成 materials_index.json，带逐字文本与定位）
python $SK/scripts/parse_sources.py --input material.txt \
  --out /app/work/materials_index.json

# 2. Agent 亲自抽取实体/关系表 → model.json（本示例已给出结果文件）

# 3. 画前校验
python $SK/scripts/model_check.py model.json

# 4. 渲染分层 SVG
python $SK/scripts/make_schematic.py model.json \
  -o figure.svg --report layout.json

# 5. 回读核对
python $SK/scripts/verify_svg.py model.json figure.svg --out verify.json

# 6. 导出
python $SK/scripts/export_svg.py figure.svg -o . --pdf --report export_report.json
```

## 示意输出

- `model.json` — 实体/关系/组模型，每条关系带逐字 quote + locator。
- `figure.svg` — 分层可编辑 SVG 主源（`layer-groups` / `layer-edges` /
  `layer-nodes` / `layer-legend`），每个元素带 `data-evidence-*`。
- `figure_300dpi.png` — 300dpi 白底渲染预览。
- `figure.pdf` — 矢量 PDF 导出件。
- `verify.json` — 回读核对结果（pass/fail/warn）。

## 示例覆盖的符号语义

- `Wnt binds Frizzled / LRP5/6`：实线、无末端标记（无方向关联）。
- `destruction complex modifies β-catenin`（"P"）：实线 + 三角箭头。
- `Wnt inhibits destruction complex`：实线 + 末端垂直杠（杠落在被抑制目标）。
- `β-catenin activates TCF/LEF`：实线 + 三角箭头。
- `destruction complex`：嵌套框包含 APC / GSK-3β / Axin / CK1 四个成员。

> 说明：本示例为了演示"组作为边的端点"（Wnt 抑制、destruction complex 修饰），
> 用组 id 作 `from`/`to`；`contains` 关系在组已列 `members` 时可省略，容器关系由
> 组框表达。
