# apparatus-route-diagram

面向科研材料的**实验装置图 / 流程图 / 技术路线图 / 数据图表** Skill。输入 PDF、DOCX、XLSX、CSV、Markdown 或已有 SVG，输出分层可编辑 SVG、矢量 PDF、300 dpi PNG、数据映射 CSV，以及逐元素的来源与导出检查记录。

- 入口与调用说明：[`SKILL.md`](SKILL.md)
- 场景字段：[`references/scene-schema.md`](references/scene-schema.md)、[`scripts/scene.schema.json`](scripts/scene.schema.json)
- 提取协议：[`references/extraction-protocol.md`](references/extraction-protocol.md)
- 图种规则：[`references/diagram-rules.md`](references/diagram-rules.md)
- 图表规则：[`references/chart-rules.md`](references/chart-rules.md)
- 编辑规则：[`references/edit-rules.md`](references/edit-rules.md)
- 导出检查：[`references/export-checks.md`](references/export-checks.md)
- 失败处置：[`references/failure-modes.md`](references/failure-modes.md)
- 最小示例：[`examples/minimal/`](examples/minimal/)

## 快速开始

```sh
python /skills/weekly-skill/scripts/scidiag.py probe --out /app/work/probe.json
python /skills/weekly-skill/scripts/scidiag.py validate --scene /app/work/scene.json --out /app/work/validation.json
python /skills/weekly-skill/scripts/scidiag.py render --scene /app/work/scene.json --out /app/output --formats svg,pdf,png --dpi 300 --name demo
python /skills/weekly-skill/scripts/scidiag.py verify --scene /app/work/scene.json --out /app/output --validation /app/work/validation.json
python /skills/weekly-skill/scripts/scidiag.py result --case /input/case.json --scene /app/work/scene.json --out /app/output
```

依赖：Python 3.9+、matplotlib、PyMuPDF（`fitz`）、Pillow、lxml、fontTools；中文字体（Noto Sans CJK SC / Source Han Sans SC / Microsoft YaHei / SimHei 任一）。缺少 matplotlib 时脚本回退到 PyMuPDF 从 SVG 导出，并在结果中记录限制。

## 设计要点

1. **场景与渲染分离**：Agent 只写 `scene.json`（实体、端口、连接、步骤、阶段、数据系列及来源），脚本负责布局、SVG/PDF/PNG 导出与复核。
2. **逐元素可追溯**：关键元素必须写 `source.material + source.locator`；SVG 中每个节点/边组带 `data-source`，图表附 `*_data.csv`。
3. **冲突不静默**：材料矛盾用橙色虚线 `?` 并列 `alternatives`；未说明的连接用灰色点线 `?`，不按常识补接。
4. **导出后复核**：重新打开 SVG/PDF/PNG，检查图层与 ID、字体嵌入、中文可提取、尺寸/DPI、PDF 与 PNG 结构一致性。
5. **最小编辑**：对本 Skill 生成的 SVG 用 `scene_ops` 重渲染；对外部 SVG 用对象级 XML 操作并做逐元素 diff，`unexpected_changes` 必须为空。

## 目录

```
SKILL.md                     入口（YAML frontmatter + 调用流程）
scripts/scidiag.py           CLI：probe/validate/render/verify/run/edit/result/check-result/example
scripts/sd_common.py         环境探测、字体、文本测量、几何
scripts/sd_layout.py         场景归一化、rank 布局、边路由、图表布局
scripts/sd_validate.py       结构/来源/方向/步骤/数据校验
scripts/sd_svg.py            分层 SVG 生成
scripts/sd_mpl.py            PDF/PNG 渲染（matplotlib）
scripts/sd_verify.py         导出后复核
scripts/sd_edit.py           场景编辑与 XML 最小编辑
scripts/sd_result.py         result.json 合约映射与检查
scripts/scene.schema.json    JSON Schema（draft-07）
references/                  提取、图种、图表、编辑、导出、失败处置文档
examples/minimal/            最小示例（明确标注为示例）
```

## 说明

本仓库只包含 Skill 与文本资源，不包含平台固定案例、白板、正式测试结果或预生成的答案。示例中的材料与数值均为演示用途。
