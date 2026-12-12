# 示例（synthetic illustrative example，非正式案例结果）

本目录给出一组**合成示例**，演示完整接口与流程。`paper.txt` 是虚构的短材料
（不是任何真实论文），`deck.json` 是据此写出的页级结构与证据映射。**它不代表
组织方三个固定案例，也不冒充正式测评结果。**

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

打开 `deck.pptx`：8 页，标题 + 加粗 claim + bullets + 每页底部"证据: Fig/Table
· locator"脚注 + notesSlide 讲稿。

## 示例演示了什么

- **主线**：`narrative` 先抽取 问题→方法→关键结果→结论→局限，slides 按
  `section` 组织，而非按段落顺序。
- **一页一主张**：每页 `claim` 一句话（如"IC50 为 1.2 μM，对正常细胞 18.5 μM"）。
- **图表对上真图真表**：`figure_refs` 引用 `Figure 1/2`、`table_refs` 引用
  `Table 1`，`kind` 标 `data`（数据图）区分于示意图。
- **证据逐字**：每个 `evidence.quote` 都能在 `paper.txt` 里找到原文。
- **备注分离**：`speaker_notes` 写过渡/强调/备答，不重抄 bullet。
- **图表插入（示例未含，因材料为纯文本无真实图）**：真实论文 PDF 场景下先跑
  `extract_figures.py`，再把 `figure_refs[].image` 指向提取出的 PNG，
  `make_deck.py` 会按比例把图放在页面右侧；本示例材料没有真实图，故只演示
  "引用不插图"模式（`image` 留空，不放占位图）。

## 如何换成你自己的论文

1. 把论文 PDF/文本放进一个目录，跑 `parse_sources.py`；论文 PDF 再跑
   `extract_figures.py` 提取可用图。
2. 通读 `materials_index.json`，逐页写 `deck.json`（schema 见
   `../references/deck-schema.md`），引文从索引逐字复制；真实图把
   `figure_refs[].image` 指到提取出的 PNG。
3. `verify_deck.py` 通过后 `make_deck.py` 出 pptx，`export_deck.py` 出预览。

## 一键回归自测

```bash
python ../scripts/self_test.py
```

把本示例跑通 parse → verify → make → check 全链路并回读 PPTX（应 8 页），
退出码 0 为通过。任何脚本改动后重跑一次，确认没有回归。
