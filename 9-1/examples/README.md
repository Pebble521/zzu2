# 最小调用示例

本目录提供一组**示意**输入，用于说明 Skill 的接口与完整使用流程。所有内容
（论文文本、大纲、输出）都是**示例**，不是正式案例结果，也不冒充官方三个
固定案例的任何产物。

## 输入

- `paper.txt` — 一段示意研究材料（标题、问题、方法、结果、局限）。
- `outline.example.json` — Agent 按 references/output-schema.md 写好的页级大纲
  （含 narrative、pages、evidence、notes、qa、cut_log）。

## 调用方式（在评测环境内的等价路径）

```bash
# 1. 解析材料
python /skills/weekly-skill/scripts/parse_sources.py --input examples/paper.txt \
  --out /app/work/materials_index.json

# 2. 分析模板（需要真实 template.pptx；此处仅示意）
python /skills/weekly-skill/scripts/analyze_template.py <template.pptx> \
  --out /app/work/manifest.json

# 3. 装配（Agent 亲自写 outline.example.json 后执行）
python /skills/weekly-skill/scripts/build_deck.py \
  --outline examples/outline.example.json \
  --template <template.pptx> --out /app/output/deck.pptx \
  --report /app/work/build_report.json

# 4. 渲染 + 一致性扫描
python /skills/weekly-skill/scripts/render_preview.py \
  --pptx /app/output/deck.pptx --outdir /app/output/previews
python /skills/weekly-skill/scripts/check_deck.py \
  /app/output/deck.pptx --out /app/work/check_report.json \
  --pdf /app/output/previews/deck.pdf

# 5. 契约校验
python /skills/weekly-skill/scripts/check_result.py \
  --result /app/output/result.json --case /input/case.json
```

## 示意输出

- `deck.pptx`：可编辑演示文件，每页真实继承模板版式（title/正文占位符），
  讲稿写入 notesSlide，证据脚注在页底。
- `build_report.json`：每页 `layout_usage`（版式选择方式）、`fit`（容量阶梯）、
  `trims`、`figure_status`、`warnings`。
- `check_report.json`：整册一致性扫描结果（overflow / font floor / image
  distortion / font override / color override / missing notes / PDF 页数）。
- `result.json`：契约字段镜像 + `template_inheritance` + `consistency_scan` +
  `page_evidence_map` + `render_record` + `sources` + `uncertainty` +
  `change_records`。

## 本示例的完整字段说明

`outline.example.json` 展示一个 5 页的最小汇报：封面（title）、背景（content）、
方法（content）、结果（picture + content）、结论（closing）。每页带：
- 唯一主张（title）；
- 要点（bullets，level 0-1）；
- 证据（locator + 逐字 quote + strength）；
- 讲稿（notes，不复读页面文字）；
- 问答预案（qa）。
