# CHANGELOG

## v2.0.1

- 随 Skill 分发的三个示例描述文件改为 `.scifig.txt`（`example_apparatus_quick` / `example_bio_route` / `example_chart_data`）：平台只接受常见文本扩展名，自定义后缀会被预检拒绝。运行时仍可写 `$WORK/<stem>.scifig`，`run_case.py` 与 `build_ir.py` 同时识别两种后缀。
- SKILL.md / README / `scifig_dsl.md` 同步说明这一约定。
- `run_case.py`：`.scifig.txt` 的输出 stem 去掉完整后缀（`example_route.scifig.txt` → `example_route.svg`）；子脚本抛异常（如编辑操作的输入文件不存在）时记录为失败并继续，不再中断整条工单。

## v2.0.0

- 新增 `scripts/run_case.py`：一条命令完成多图工单（编译 → 校验 → 渲染 → 体检 → 溯源表 → result.json），支持 `--specs` 多张图与 `--edits` 编辑操作。
- 新增 `scripts/build_ir.py` 与精简描述语言 `.scifig`（`references/scifig_dsl.md`）：15–40 行描述替代数百行 JSON IR；支持 `default_src` 来源继承、`grid auto`、`phase rank a-b`、多组 `legend`。
- 新增 `scripts/material.py`：case 摘要、PDF/CSV 抽文本（pymupdf → pdftotext 回退）、关键词检索并返回 `{file, locator, quote}`。
- 新增 `scripts/preview_svg.py`：任意 SVG → PNG/PDF 预览（cairosvg → rsvg-convert → inkscape → 无头浏览器 → ImageMagick），失败如实报告。
- 渲染器：新增 13 个生物/组学/数据图元；`grid auto` 自动分配；横向流程的阶段泳道改为纵向分区并支持 rank 区间；图例从底部向上换行；南向连线起点自动避开节点下方标签；SVG 内嵌完整 IR（`--from-svg` 可还原再渲染）并带 `data-source`。
- 校验与体检：`check_export.py` 新增连线/步骤可追溯计数与 IR 元数据检查；数据图不再误报画布宽度。
- 结果文件：`make_result.py` 支持多图工单 `--figures`，`output_contract` 字段按图名/类型映射到对应文件；新增 `traceability`、`figures`；角色命名更清晰。
- 文档：SKILL.md 改为“快速路径”优先并给出请求预算；新增 DSL 参考、生物图元表、失败条目 C9–C12 / D8–D9；README 增加英文摘要与本地验证表。
- 示例：新增 `example_bio_route.scifig`、`example_chart_data.scifig`、`example_apparatus_quick.scifig`、`example_edit_ops.json`、`case_demo.json` 及虚构材料文件。

## v1.0.0

- 首个版本：IR → 分层 SVG / PNG / PDF / PPTX 渲染器，`validate_ir.py`、`check_export.py`、`make_result.py`、`edit_source.py`，四份参考文档与四个 JSON 示例。
