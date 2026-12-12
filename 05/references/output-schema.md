# 输出模式（relation_table.json / model.json / result.json / case 输入期望）

本文件是 SKILL.md 各步骤产出的数据模式说明。Agent 负责判断与填充，脚本负责
解析、校验与装配；任何一方都不得改变字段名或值的形状。

## 1. case 输入期望（/input/case.json，实际形状以运行时读到的为准）

常见形状（**先读真实文件，不要按这里的描述假设**）：

```json
{
  "case_id": "…",
  "materials": ["…pdf / 文本 / 已有 svg…"],
  "constraints": {
    "figure_format": "svg + png + pdf",
    "canvas": "…",
    "style": "…"
  },
  "output_contract": { "字段名": "要求描述", "…": "…" }
}
```

- `output_contract` 可能是 dict、list（字符串或 `{name: …}` 对象），也可能不存在。
  存在时：result.json 必须逐字段镜像；答不了的字段保留键名、显式 `null`，并在
  `null_reasons` 里写一句原因。
- 不存在时：使用本文件 §3 的默认契约。

## 2. 中间产出

- `relation_table.json`（Step 3，Agent 亲自抽取）：实体表 + 关系表 + 组，每条
  带逐字 quote + 定位 + source id。图形摘要额外增加 **panel 表**（Q/M/R/C 四段，
  每段的 `keypoints` 与 `caption_only`）。
- `model.json`（Step 4）：把实体/关系/组/panel/data_encoding/annotations 装进
  模型，结构见 `references/model-schema.md`。

## 3. result.json（Step 7 终稿；Step 1 先写全 null 保底版）

```json
{
  "case_id": "…",
  "status": "running | complete | partial | failed_input | failed_render",
  "output_contract 镜像字段": "……（存在契约时逐字段镜像；答不了 = null + null_reasons）",
  "editable_source": {"svg": "/app/output/figure.svg", "model": "/app/output/model.json",
                      "note": "分层 SVG；每个元素带 data-evidence-quote/-locator/-source"},
  "exported_artifacts": [{"path": "/app/output/figure_300dpi.png", "format": "png",
                          "dpi": 300, "backend": "…", "checks": ["白底", "分辨率"]},
                         {"path": "/app/output/figure.pdf", "format": "pdf", "…": "…"}],
  "rendered_preview": "/app/output/figure_300dpi.png",
  "entity_relation_table": "实体/关系/panel 计数 + 关键要素，或 model.json 路径",
  "verification_report": {"pass": 32, "fail": 0, "warn": 0, "detail": "/app/work/verify.json"},
  "sources": [{"path": "…", "sha256": "…", "role": "material", "quote_provenance": "…"}],
  "uncertainty": ["如实列出：实体歧义、unknown 方向、引文冲突、OCR 未做、导出后端降级等"],
  "null_reasons": {"字段名": "未答原因（一句）"},
  "change_records": [{"step": "…", "change": "…", "why": "…"}]
}
```

- 默认契约（case 无 `output_contract` 时）：`editable_source`、`exported_artifacts`、
  `rendered_preview`、`entity_relation_table`、`verification_report`、`sources`。
- `status` 置 `complete` 的条件：verify 通过（fail=0）且导出合规检查全过；
  否则 `partial` + 残留项说明。**部分结果必须写明自己的边界**。
- 校验：`python /skills/weekly-skill/scripts/check_result.py --result
  /app/output/result.json --case /input/case.json`。退出码 0 才算通过；错误信息
  逐条修复后重跑。

## 4. 目录约定

- 工作区：`/app/work/`（materials_index.json、relation_table.json、model.json、
  figure.svg、layout.json、verify.json、export_report.json）
- 产物：`/app/output/`（result.json、figure.svg、model.json、`*_300dpi.png`、`.pdf`）
- Skill 根：`/skills/weekly-skill/`（脚本用 `python /skills/weekly-skill/scripts/*.py`）
