# 场景 Playbook

## 场景 0：听众/目标/时长适配（先于一切场景）

组会/答辩/评审/会议面对不同听众，同一篇论文应有不同讲述重点。先读 case.json 的
`constraints`（audience/time/slide_count）与 task.md 的场景描述，写
`meta.report_goal` + `meta.audience`（详见 `audience-qa-playbook.md`）：

| 场景 | goal_type | 内容取舍 |
|-|-|-|
| 组会 | 组会 | 方法/进度放大，结果讲趋势，背景低 |
| 答辩 | 答辩 | 创新点/边界前置，局限主动讲，证据深 |
| 评审/编辑 | 评审 | 结论强度逐条标注，对照/局限上页 |
| 会议口头报告 | 会议口头报告 | 只留一个主结论 + 一个方法亮点 |
| 合作沟通 | 合作沟通 | 风险/依赖/时间线上页 |

`slide_limit` 硬上限、`time_limit_minutes` 控制信息密度（约 1 分钟/页）。适配
完成后进入下面 1–4 的生成/改版流程。

## 场景 1：标准生成（有论文 + 模板，无起始 deck）

1. `parse_sources.py` 解析论文 → `materials_index.json`。
2. Agent 读材料，写 `meta.report_goal` + `meta.audience`（场景 0），再写
   `narrative`（问题/缺口/方法/关键结果/结论/局限）+ `qna`（≥3 条）+ `slides[]`
   （一页一主张 + 强度 + 图表引用 + 备注 + 证据）。
3. `verify_deck.py deck.json --materials materials_index.json` 直到 fail=0。
4. `make_deck.py deck.json -o deck.pptx --template <template>`。
5. `export_deck.py deck.pptx -o /app/output` 出 PDF/PNG 预览。
6. 填 result.json，`check_result.py` 校验。

## 场景 2：改版起始 deck（edit/adapt）

1. `parse_sources.py` 把起始 deck .pptx 一并解析（读出现有页与备注），判断
   哪些页是"要保留的结构"、哪些是"要替换的内容"。
2. `deck.json.meta.mode = "adapt"`；主线仍从论文抽取，不抄起始 deck 的旧文字。
3. `make_deck.py --adapt <起始deck> -o deck.pptx`：清空重填，保留母版/主题/
   页脚。
4. `change_records` 写清"清空 N 页、保留 master/theme/colors/footer、重填 M 页"。
5. 后续同场景 1。

## 场景 3：无模板

- 用默认 16:9 模板，`--style` 指定字号/字体；`render_record.template = null`
  并写明"无组织方模板，采用内置保守样式"。

## 场景 4：混合材料（论文 PDF + 数据表 + 已有图）

- 数据表/图都进 `parse_sources.py`；数值进 slides 时逐字复制、定位到表名/行。
- 已有图作为 `figure_refs` 的 `ref` 直接引用，不重画；重画超出本技能范围。

## 异常处置速查

| 情况 | 检测 | 动作 |
|-|-|-|
| PDF 是扫描件 | parse_sources `scanned_or_binary` | OCR（若有）重跑；否则 partial + 原因 |
| 图表无法提取 | 图注对不上 ref | `kind: "none"` + uncertainty；或改用正文引文 |
| 公式是图片 | parse_sources 无公式文本 | 公式页用 `kind: "equation"` + locator，不转写符号 |
| 模板占位符不足 | make_deck 找不到 content 占位符 | 加文本框，记录"占位符缺失"进 changes |
| 字体缺失 | 导出 PDF 中文变方框 | 换 CJK 字体重导出；记录 fonts 风险 |
| 页数超限 | verify_deck slide count | 并页、删支撑细节，保主结论页 |
| 导出后端失败 | export_deck errors | 逐项记录；PDF null + 原因、status partial |

## 完成后自查三问

1. 每页主张都能在论文里找到逐字引文吗？（抽查 3 页 evidence.quote）
2. 每个 figure_ref 都对上了论文真实图/表编号吗？
3. 报告目标/听众/问答与场景一致、result.json 未答字段都 null + 原因了吗？
   `check_result.py` 退出码是 0 吗？
