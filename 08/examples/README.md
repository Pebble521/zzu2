# 示例（synthetic illustrative example，非正式案例结果）

本目录给出一组**合成示例**，演示完整接口与流程。`paper.txt` 是虚构的短材料
（不是任何真实论文），`deck.json` 是据此写出的报告目标/听众画像 + 页级结构 +
证据映射 + 问答准备。**它不代表组织方三个固定案例，也不冒充正式测评结果。**

## 跑一遍

```bash
# 1) 解析材料（示例是 .txt，直接产出索引）
python ../scripts/parse_sources.py --input paper.txt --out /tmp/materials_index.json

# 2) 画前校验：fail 必须为 0
python ../scripts/verify_deck.py deck.json --materials /tmp/materials_index.json

# 3) 渲染可编辑 PPTX
python ../scripts/make_deck.py deck.json -o deck.pptx

# 4) 导出 PDF/PNG 预览（需要 soffice + pdftoppm）
python ../scripts/export_deck.py deck.pptx -o . --report export_report.json
```

打开 `deck.pptx`：8 页，标题页含报告目标/听众，正文页标题 + 加粗 claim + bullets
+ 每页底部「证据: Fig/Table · locator」脚注 + notesSlide 讲稿（含备答与关联追问）。

## 示例演示了什么

- **报告目标 + 听众画像**：`meta.report_goal`（答辩：让评委认可创新点与边界）、
  `meta.audience`（肿瘤药理学专家：background_ratio=low、terminology=不解释、
  evidence_depth=主结论+关键图）。
- **主线**：`narrative` 先抽取 问题→方法→关键结果→结论→局限，slides 按
  `section` 组织，而非按段落顺序。
- **一页一主张 + 强度**：每页 `claim` 一句话 + `strength`（如 IC50 页
  `supported`、背景页 `context`、问题页 `hypothesis`）。
- **图表对上真图真表**：`figure_refs` 引用 `Figure 1/2`、`table_refs` 引用
  `Table 1`，`kind` 标 `data`（数据图）区分于示意图。
- **证据逐字**：每个 `evidence.quote` 都能在 `paper.txt` 里找到原文。
- **备注分离**：`speaker_notes` 写过渡/强调/备答，不重抄 bullet。
- **问答准备**：`qna.anticipated_questions` 4 条，覆盖 mechanism/data/
  control/limitation 四类，每条带 answer_points + 逐字证据 + reference_page，
  并标 `on_stage`（台上主动讲 vs 答问备用）。

## 如何换成你自己的论文

1. 把论文 PDF/文本放进一个目录，跑 `parse_sources.py`。
2. 读 case.json/task.md 确定听众/时长/页数，写 `meta.report_goal` +
   `meta.audience`（判据见 `../references/audience-qa-playbook.md`）。
3. 通读 `materials_index.json`，写 `narrative` + `qna` + `slides[]`
   （schema 见 `../references/deck-schema.md`），引文从索引逐字复制。
4. `verify_deck.py` 通过后 `make_deck.py` 出 pptx，`export_deck.py` 出预览。
