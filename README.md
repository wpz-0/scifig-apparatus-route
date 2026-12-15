# scifig — 实验装置图 / 流程图 / 技术路线图 Skill

**English** · An Agent skill that turns scientific materials (methods text, apparatus lists, process descriptions, data tables, or an existing SVG/PPTX) into editable, verifiable experimental-setup diagrams, flowcharts, technical-route diagrams and data charts. A compact `.scifig` description is compiled into a structured IR, rendered deterministically to layered SVG / 300-DPI PNG / font-embedded PDF / editable PPTX, checked automatically, and summarized into `result.json` with an element-by-element provenance table. Ships with chemistry **and** biology/omics glyphs, multi-figure work orders, source-preserving edits, and an SVG that embeds its own IR for re-rendering.

> 本目录是 Agentic Science Playground 题目「实验装置图与技术路线图」的参赛作品（Skill 本体）。`examples/` 内的实体、数据和来源文件均为虚构，仅用于演示接口，不是任何正式案例的答案。

## 为什么需要它

Agent 直接“手写 SVG”常见问题：图元位置靠猜、箭头方向与材料不一致、来源说不清、PNG/PDF 不是 300 DPI 或字体没嵌入、改一处就重建整张图。本 Skill 把这些变成可重复的工程步骤：

1. **材料 → 精简描述**：`material.py` 从 PDF/CSV 抽出带页码/行号的文本并按关键词定位，定位结果直接写进 `.scifig` 的 `src`。
2. **精简描述 → IR**：`build_ir.py` 把 15–40 行描述编译成完整 IR（补齐 id、默认尺寸、来源继承），比手写几百行 JSON 省 token、少出错。
3. **IR → 图**：`scifig.py` 确定性渲染分层 SVG、300 DPI PNG、TrueType 嵌入 PDF、可编辑 PPTX；SVG 内嵌完整 IR（`--from-svg` 可还原再渲染），每个节点/连线带 `data-node-id` / `data-edge-id` / `data-source`。
4. **自检**：`validate_ir.py` 查来源/编号/流向/图例，`check_export.py` 查图层/可追溯/DPI/字体嵌入/PPTX 结构/对比度，`layout_check` 查重叠与出界。
5. **交付**：`run_case.py` 一条命令跑完多图工单（装置图 + 路线图 + 数据图 + 编辑操作），生成 `traceability.md/json`（逐元素 → 来源 → 是否已绘制）和映射 `output_contract` 的 `result.json`。

## 快速开始

```bash
SKILL_DIR=/skills/weekly-skill; WORK=/app/work; OUT=/app/output; mkdir -p "$WORK" "$OUT"

python3 "$SKILL_DIR/scripts/material.py" case /input/case.json
python3 "$SKILL_DIR/scripts/material.py" extract /input/paper.pdf --out "$WORK/material.txt"
python3 "$SKILL_DIR/scripts/material.py" find "$WORK/material.txt" "回流" --json

cat > "$WORK/route.scifig" <<'EOF'
case demo-01
type route
title "单细胞转录组测序技术路线"
canvas 1800x1000 dpi=300
grid auto
default_src "paper.pdf#p.2" "细胞经消化后接种于培养瓶"
phase p1 "样本制备" rank 0 ; phase p2 "建库测序" rank 1-3 ; phase p3 "数据分析" rank 4-7
node n1 cellflask "细胞培养" rank 0 step 1 ; src "paper.pdf#p.2 L5" "细胞经消化后接种于培养瓶"
node n2 centrifuge "离心收集" rank 1 step 2 ; attr "300 g, 5 min"
node n3 sequencer "上机测序" rank 4 step 3 ; attr "PE150"
edge e1 n1 n2 flow "细胞悬液" ; edge e2 n2 n3 data "文库"
step 1 n1 "接种与培养" ; step 2 n2 "离心收集" ; step 3 n3 "上机测序"
legend flow "样本/试剂流转" ; data "数据流转"
EOF

python3 "$SKILL_DIR/scripts/run_case.py" --case /input/case.json --work "$WORK" --out "$OUT" --specs "$WORK/route.scifig"
```

输出：`route.svg|png|pdf|pptx`、`ir.json`、`traceability.md|json`、`result.json`。多图工单把多个 `.scifig` 传给 `--specs`；修改已有源图传 `--edits ops.json`。

完整工作流、预算控制与异常处置见 [`SKILL.md`](SKILL.md)；语法见 [`references/scifig_dsl.md`](references/scifig_dsl.md)。

## 目录

```
SKILL.md                      工作流程（Agent 读这个）
scripts/run_case.py           一条命令跑完案例（编译→校验→渲染→体检→溯源表→result.json）
scripts/build_ir.py           .scifig / .scifig.txt -> IR；规范化已有 IR
scripts/material.py           case 摘要；PDF/CSV 抽文本；关键词定位
scripts/scifig.py             IR -> SVG/PNG/PDF/PPTX（布局、图元库、字体探测、SVG 内嵌 IR）
scripts/validate_ir.py        IR 结构与语义校验
scripts/check_export.py       导出件体检
scripts/make_result.py        修改记录 + result.json（output_contract 逐字段映射）
scripts/edit_source.py        保留源文件的 SVG/PPTX 局部编辑
scripts/preview_svg.py        任意 SVG -> PNG/PDF 预览（多渲染器回退，失败如实报告）
references/                   DSL、IR 规范、工单指南、图面规范、失败清单
examples/                     虚构示例：装置图 / 流程 / 路线 / 数据图 / 生物路线 / 编辑 ops
                              （描述文件以 .scifig.txt 结尾——平台只接受常见文本扩展名；运行时写 <stem>.scifig 即可）
CHANGELOG.md                  版本记录
LICENSE                       MIT
```

> 仓库根目录为当前提交版本（v2.0.1）。`weekly-skill-v2/` 是同一题目的另一版实现，保留作参考，不参与本版本的安装与评测。

## 设计要点

- **来源强制**：每个节点/连线/步骤必须带 `source{file, locator, quote}`，校验器把缺来源当错误；材料缺失用 `missing` + `uncertainties` 显式登记，不补造。
- **可核验**：SVG 图元带 `data-node-id`/`data-edge-id`/`data-step`，`traceability.md` 逐元素核对“是否已绘制”；`result.json` 登记每个产物的 sha256 与运行库版本。
- **可编辑**：SVG 分层（canvas/grid/apparatus/flows/labels/legend/title/annotations）并内嵌 IR；PPTX 形状按 `层:节点id` 命名；`edit_source.py` 只改命中元素，其余原样保留并记录每条 op 的命中数。
- **多图工单**：一个案例要求多张图时，一次 `run_case.py` 全部生成，`output_contract_result` 按字段名中的图名/类型（`route_svg`、`chart_png`）映射到对应文件。
- **生物场景**：内置培养瓶、离心管、移液器、离心机、培养箱、显微镜、生物反应器、摇床、冰箱、水浴、凝胶、测序仪、电脑等图元；泳道按 rank 区间自动分区。
- **诚实降级**：缺 matplotlib/python-pptx/中文字体/SVG 渲染器时保留 SVG 并在 `result.json` 写明，`status` 自动为 `partial`。

## 本地验证（v2）

在 Windows + Python 3.12（matplotlib、python-pptx、Pillow、pymupdf）上对虚构示例执行三图工单 + 一次编辑：

| 检查 | 结果 |
|-|-|
| `validate_ir` errors | 0（三张图） |
| 布局重叠/出界 | 0 |
| 导出体检 errors | 0；SVG 内嵌 IR、PNG 300 DPI、PDF 字体嵌入、PPTX 可编辑 |
| 溯源表 | 25/25、3/3、21/21 元素在 SVG 中找到 |
| 编辑 + 预览 | `set_text`/`add_text` 命中，`preview_svg.py` 用无头 Chrome 生成 PNG |
| SVG 往返 | `--from-svg` 还原 IR 后重新渲染 SVG/PNG/PDF 成功 |
| `output_contract` | 7 个字段全部映射（含多图按名映射与溯源表） |

示例中的实体、数据与来源均为虚构，仅用于验证接口；正式案例以平台提供的材料为准。

## 已知限制

- 自动布局是分层正交/网格布局，不是通用力导向布局；极长标签需人工调整 `w/h` 或缩短文字。
- 图元为示意符号，不是工程制图；复杂设备用 `generic` + 标签表达。
- PNG/PDF 由 matplotlib 渲染，依赖系统中文字体；缺失时位图中的中文可能为方框（SVG 不受影响，脚本会如实记录）。
- 数据图只支持柱状/折线（含误差棒），不做统计推断。

## 许可

MIT
