# 学术 PPT 模板与格式适配 Skill

一个面向「给定模板 + 论文/研究材料 + 受众/时长/页数约束」的 Agent Skill，把研究材料
组织成**结构清楚、证据可追溯、可编辑、且真正继承指定模板母版/版式/主题**的学术
汇报，并交付可被复核的结果。

核心原则：判断（主线取舍、页级主张、图表取舍、版式选择、修复决策）由 Agent 读材料
后亲自完成；脚本只做解析、装配、扫描、渲染。**零硬编码字体/RGB**，主题经
master→layout→placeholder 链继承，换模板重跑产出自动跟随。

## 目录

```
SKILL.md                    Skill 入口：七步工作流 + 硬规则 + 异常处理
references/
  output-schema.md          outline.json / result.json / case 输入期望
  template-adaptation.md    内容→版式映射、容量阶梯、图片、字体颜色、回退
  scenario-playbooks.md     组会 / 答辩 / 评审三场景判据 + 证据强度
  exceptions.md             异常码字典与处置路径
scripts/
  tmpl_common.py            共享库（几何/主题/容量估算/角色映射/动态页码）
  parse_sources.py          源材料解析（sha256 + 定位索引 + 图/表清单）
  extract_figures.py        PDF 图提取（整页渲染 + 内嵌位图，可降级）
  analyze_template.py       模板能力清单（版式/占位符/主题/异常）
  verify_outline.py         画前校验 fail-stop（证据逐字回验 + 图号 + 数字反查）
  build_deck.py             模板内装配（从零建册 + 容量阶梯 + 动态页码 + --edit 保源编辑）
  migrate_deck.py           起始 deck → 目标模板迁移（占位符重绑定 + 部件克隆 + 关系重映射）
  audit_delivery.py         独立重渲染审计（OOXML 继承链 + 模板字节保真 + 源哈希）
  render_preview.py         PDF 渲染 + 往返校验
  check_deck.py             整册一致性审计（溢出/字号地板/变形/继承违规）
  check_result.py           result.json 契约校验
  init_result.py            result.json 保底脚手架
examples/                   最小调用示例（paper.txt + outline.example.json）
SUBMISSION.md               赛题提交说明
```

## 依赖

- `python-pptx >= 1.0`（1.0.2 实测）、`Pillow`、`lxml`；
- `pypdf`（可选，用于 PDF 页数核对）；
- 渲染预览需 LibreOffice headless（`render_preview.py` 自动发现，缺失时如实记录
  `render_gap`，不冒充已出 PDF）。

## 快速开始

完整调用步骤见 `SKILL.md` 与 `examples/README.md`。最小流程：

```bash
python scripts/parse_sources.py --input <材料> --out work/materials_index.json
python scripts/analyze_template.py <模板.pptx> --out work/manifest.json
# Agent 读回两个 JSON，亲自写 work/outline.json（结构见 references/output-schema.md）
python scripts/build_deck.py --outline work/outline.json --template <模板.pptx> \
  --out output/deck.pptx --report work/build_report.json
python scripts/render_preview.py --pptx output/deck.pptx --outdir output/previews
python scripts/check_deck.py output/deck.pptx --out work/check_report.json \
  --pdf output/previews/deck.pdf
python scripts/check_result.py --result output/result.json --case /input/case.json
```

## 许可

待定（建议 MIT）。
