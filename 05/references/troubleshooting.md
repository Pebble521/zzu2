# 排错与降级手册

先看 `/app/output/result.json` 的 `status`，再按下面顺序定位：`run_log.steps`（哪一步
失败）→ `run_log.warnings` → `verification.checks` / `coverage.checks` /
`compliance.checks` 里 `status != "pass"` 的条目。每条检查都点名具体元素 id。

## 一、材料层

| 现象 | 判据 | 处理 |
|-|-|-|
| PDF 无文字层（扫描件） | `materials_index.json` → `status: "no_text"` | 不做 OCR 就不许编内容。把该文件的结论降级为 `caption_only` 或不用；在 `uncertainty` 写明「扫描件，未 OCR」 |
| 文件解析报错 | `status: "error"` + `note` | 换解析器（poppler → pymupdf → pypdf → zip-xml），仍失败则在 `uncertainty` 点名文件 |
| case.json 里材料路径不存在 | `discover_materials` 记 `case references a missing file` | 直接在 `/input` 下 `ls`，用 `--materials` 显式给 |
| 材料里有多个同名前缀文件 | 目录扫描取全部 | 用 `--materials` 精确指定，避免把旧产物当输入 |
| 表格里数值带单位（"58.2 %"） | `_num` 正则提取数字 | 正常；`value_label` 保留单元格原文 |
| 表格是宽表（每列一个系列） | `data.y` 给列表 | `{"y": ["Control","Treated"]}`，x 取第一列 |

## 二、抽取层（spec）

| 现象 | 判据 | 处理 |
|-|-|-|
| 关系被丢弃 | `audit.repairs` → `autofix_dropped: relation_without_quote` | 回材料找原句；找不到就承认没有这条关系 |
| 引文未定位 | `uncertainty` → `quote could not be located` | 引文可能跨行/被改写。回到 `materials_index.json` 逐字复制（PDF 断词已处理） |
| 实体被拒绝 | `audit.repairs` → `entity_declared_from_relation` | 正常：关系两端自动补实体；确认 label 是否等于源文印法 |
| 面板标题是默认值 | `audit.repairs` → `panel_title_defaulted` | 自己写 `title`，别依赖默认 |
| 长度通道出现负值 | `warning` + `negative_or_missing_value_on_length` | 负值不能编码成长度。改用 `color` 通道，或换 `baseline` |
| 数值标签被合成 | `audit.repairs` → `value_label_synthesised` | 说明源文没有逐字串；确认是否该保留该数值 |

## 三、渲染层

| 现象 | 判据 | 处理 |
|-|-|-|
| 文字与节点重叠 | 视觉检查（不会报错） | 加长 `text` 会被自动折行；面板高度按内容算，若仍挤，缩短要点文字 |
| 画布过高 | `run_log.warnings` → `canvas_tall` | 不是错误（绝不裁剪）。可减少要点或拆成两个案例 |
| 节点一行放不下 | 自动换行（`layout_nodes`） | 无需处理 |
| 箭头方向看着不对 | `verification` → `marker_geometry` fail | 改 spec 的 `from`/`to`（语义），不要手改 SVG |
| 抑制画成了箭头 | `marker_semantics` fail | `type` 写成了 `activates`；改成 `inhibits` |
| 方向不明却画了箭头 | `direction_unknown_dashed` fail | `direction: "unknown"` 会自动虚线无箭头，别手动加箭头 |

## 四、导出台

后端顺序（`export_*.json.backends_tried` 记录实际走过哪些）：

1. `cairosvg`（若装了）→ PNG + PDF
2. `pymupdf`（MuPDF，原生解析 SVG）→ PNG(300dpi) + 矢量 PDF，字体内嵌
3. `pillow` → 仅 PNG（文本用系统字体）
4. `stdlib_pdf` → 纯标准库矢量 PDF（Helvetica/WinAnsi，希腊字母与箭头转写，
   报告里注明「SVG 主源保留正确字符」）→ `pdftoppm` / `mutool` 栅格成 PNG

| 现象 | 判据 | 处理 |
|-|-|-|
| PNG 无 pHYs | `compliance` → `png_dpi` warn | 管线自动补写 pHYs（`_inject_phys`），无需处理 |
| PNG dpi < 300 | `png_dpi` fail | 检查后端是否降到低分辨率；重跑或指定 `--no-pdf` 换后端 |
| PDF 字体未嵌入 | `pdf_fonts` warn | stdlib 兜底时正常（Helvetica 基础字体）；要真嵌入就用 pymupdf 后端 |
| 完全没有 PNG | `export.png.reason` | 环境里没有任何栅格后端；`status=partial` 并写明，SVG 仍是可交付主源 |
| 导出慢/超时 | `run_log.elapsed_s` | PNG 由 1200pt 画布按 300dpi ≈ 5000px 渲染，属正常；`--no-pdf` 可省 PDF |

## 五、契约与状态

| 现象 | 判据 | 处理 |
|-|-|-|
| `status=partial` 但图看着没问题 | `verification.fail` 或 `compliance.fail` > 0 | 看具体 fail 行；修 spec 重跑（~2 秒） |
| `null_reasons` 里有字段 | 契约字段名认不出 | 把该字段名告诉 `result.CONTRACT_MAP` 加关键词，或手动在该字段写等价内容 |
| `contract_errors` 警告 | `result.validate` 返回非空 | 检查契约字段是否全部出现在顶层、null 是否都有原因、路径是否真实存在 |

## 六、确定性自查

同一 `spec + 材料` 重复运行应当**逐字节相同**。快速验证：

```bash
python run_pipeline.py --case c.json --out o1 --work w1 --quiet
python run_pipeline.py --case c.json --out o2 --work w2 --quiet
# 比较 result.json 里的 reproducibility.svg_sha256 两次是否一致
```

若不一致，检查是否改了材料（`sources[].sha256` 会变）或 spec。SVG 里没有时间戳、
随机数、绝对路径，因此正常情况下哈希稳定。
