---
name: scifig-apparatus-route
description: 把科研材料（论文方法段、装置清单、工艺描述、数据表或待修改的源图）转成可编辑、可核验的实验装置图、流程图、技术路线图或数据图表。当用户要求根据材料“画装置图 / 画流程图 / 画技术路线图 / 按数据画图 / 修改这张图并保留源文件”时使用。核心做法：用十几行描述把材料整理成“实体—连接—步骤—流向”的结构化中间表示（IR），再用脚本确定性渲染为分层 SVG / PNG / PDF / PPTX，并自动校验来源、顺序、箭头与导出规范；一条命令即可完成多图工单并生成逐元素溯源表。
---

# 科研装置图 / 流程图 / 技术路线图 Skill（scifig v2）

## 0. 原则（先读）

1. **材料是唯一事实来源**：图上每个部件、步骤、流向、数值都要能定位到输入文件的具体位置（页码 / 行 / 表格行）。材料没说的连接不补，没给的参数不编；拿不准就写进 `uncertainties`。
2. **先建 IR，再渲染**：不要手写 SVG，也不要凭记忆画。用 `build_ir.py` 把精简描述编译成 `ir.json`，由 `scifig.py` 确定性生成图；同一份 IR 永远渲染出同一张图，评审可以重跑。
3. **机器自检 + 人眼复核**：`validate_ir.py` 查结构与语义，`check_export.py` 查导出件，然后必须打开 PNG 看箭头方向、重叠和错字。
4. **诚实交付**：材料缺失、无法判断、导出失败分别写进 `result.json` 的 `status` / `uncertainties` / `checks`，不伪造成功。
5. **预算**：总预算 64 次模型请求、900 秒、单次响应 16384 token。用 §2 的“快速路径”可把请求数控制在 10 次左右；渲染-检查-修正最多 2 轮；第 5 分钟前先落一版可交付结果。

## 1. 目录

```
SKILL.md                      本文件：工作流程
scripts/run_case.py           一条命令跑完案例：编译→校验→渲染→体检→溯源表→result.json（推荐入口）
scripts/build_ir.py           精简描述(.scifig / .scifig.txt) -> IR JSON；也可规范化已有 JSON IR
scripts/material.py           读 case.json 摘要；PDF/CSV 抽文本；按关键词检索并给出页码/行号定位
scripts/scifig.py             IR -> 分层 SVG / PNG / PDF / PPTX（布局、图元库、字体探测；SVG 内嵌 IR）
scripts/validate_ir.py        IR 结构与语义校验（来源、编号、流向、图例、画布）
scripts/check_export.py       导出件体检（SVG 图层/可追溯、PNG DPI、PDF 字体嵌入、PPTX 结构、对比度）
scripts/make_result.py        记录修改 + 汇总 result.json（含 output_contract 逐字段映射）
scripts/edit_source.py        对输入 SVG/PPTX 做保留源文件的局部修改
scripts/preview_svg.py        把任意 SVG（含编辑后的）渲染成 PNG/PDF 预览，找不到渲染器时如实报告
references/scifig_dsl.md      精简描述语言语法（写 .scifig 时对照）
references/ir_schema.md       IR 字段规范（直接写 JSON 时对照）
references/workorder_guide.md 五类工单的解析清单与建模方法
references/style_spec.md      图元（含生物/组学）、配色、线型、编号、图例、字体与导出规范
references/failures.md        失败清单与处置
examples/                     最小调用示例（虚构数据，仅示意接口；示例描述文件以 .scifig.txt 结尾——
                              平台只接受常见文本扩展名；运行时写 $WORK/<stem>.scifig 即可，两种后缀脚本都识别）
README.md                     使用与方法说明（给人看的完整文档）
```

所有脚本只依赖 Python 3 标准库即可输出 SVG；`matplotlib`、`python-pptx`、`Pillow`、`pymupdf` 存在时增强导出与材料读取，缺失时降级并如实记录。运行时把 `SKILL_DIR` 设为本文件所在目录（平台通常装在 `/skills/weekly-skill`），命令都写成 `$SKILL_DIR/scripts/...`。

## 2. 快速路径（推荐，约 10 次请求）

```bash
SKILL_DIR=/skills/weekly-skill          # 若不同，以本文件实际所在目录为准
WORK=/app/work; OUT=/app/output; mkdir -p "$WORK" "$OUT"

# 0) 环境自检（1 次）：用虚构示例跑通“编译→渲染→体检”，确认 python、字体、导出库可用
python3 "$SKILL_DIR/scripts/run_case.py" --case "$SKILL_DIR/examples/case_demo.json" \
    --work /tmp/scifig-selftest/w --out /tmp/scifig-selftest/o \
    --specs "$SKILL_DIR/examples/example_apparatus_quick.scifig.txt" 2>&1 | head -60
#    看到 "status": "complete" 即环境可用；若报缺 matplotlib/pptx/字体，按 §4 处置并如实记录

# 1) 读案例与材料（2–4 次）：先看 case.json 摘要，再把 PDF/CSV 抽成带定位的文本并检索关键词
python3 "$SKILL_DIR/scripts/material.py" case /input/case.json
python3 "$SKILL_DIR/scripts/material.py" extract /input/paper.pdf --out "$WORK/material.txt"
python3 "$SKILL_DIR/scripts/material.py" find "$WORK/material.txt" "回流" --json
#    每条结果自带 {"file","locator","quote"}，直接复制进 .scifig 的 src

# 2) 写精简描述（1 次，约 15–40 行；语法见 references/scifig_dsl.md）
cat > "$WORK/apparatus.scifig" <<'EOF'
case demo-01
type apparatus
title "带回流冷凝的常压反应装置"
canvas 1600x1000 dpi=300
grid 5x3
default_src "paper.pdf#p.3"
node feed source "原料 A" at 0,1 rank 0 step 1 ; src "paper.pdf#p.3 L12" "原料 A 经计量泵加入反应瓶"
node pump pump "计量泵" at 1,1 rank 1 step 1
node vessel vessel "三口反应瓶" at 2,1 rank 2 step 2 ; attr "65 °C"
edge e1 feed pump flow ; src "paper.pdf#p.3 L12" "经计量泵加入"
edge e2 pump vessel flow "2 mL/min" ; src "paper.pdf#p.3 L13" "流速 2 mL/min"
step 1 feed "原料加入" ; step 2 vessel "回流反应"
legend flow "物料流向"
EOF

# 3) 一条命令完成：编译 → 校验 → 渲染四种格式 → 导出体检 → 溯源表 → result.json
python3 "$SKILL_DIR/scripts/run_case.py" --case /input/case.json --work "$WORK" --out "$OUT" \
    --specs "$WORK/apparatus.scifig"
#    多图工单（题目要求装置图 + 技术路线图 + 数据图时）：--specs a.scifig b.scifig c.scifig
#    需要修改已有 SVG：--edits "$WORK/edit_ops.json"（格式见 edit_source.py 顶部注释）

# 4) 人眼复核（1–2 次）：Read "$OUT/<stem>.png"，按 §4 第 5 步检查；有问题改 .scifig 后重跑第 3 步

# 5) 完成：result.json 已由 run_case.py 生成，status/reason/uncertainties 如实填写
```

直接写 JSON IR 的旧路径仍然可用：`validate_ir.py` → `scifig.py` → `check_export.py` → `make_result.py build`（参数见各脚本 `--help`）。`make_result.py build` 支持 `--figures work/figures.json` 把多图工单的每张图映射到 `output_contract` 的对应字段。

## 3. 工作流程（按顺序执行）

### 第 1 步：读取输入，登记来源
- 读 `/input/case.json` 与 `/input/task.md`，以及 case 指向的材料（PDF、CSV、SVG、PPTX 等）。**读实际文件**，不要按标签猜内容。
- PDF 用 `material.py extract`（内部优先 pymupdf，其次 `pdftotext -layout`）；CSV/TSV/TXT 同样抽成带行号的文本；扫描件用 OCR（若提供）。
- 从 case 中找出：任务说明、必须出现的实体/步骤、输出要求（格式、尺寸、语言）、`output_contract` 字段名（result.json 会逐字段回应）。
- 判定工单类型（判据见 `references/workorder_guide.md`）：`apparatus`（装置结构）、`flow`（步骤流程）、`route`（技术路线/阶段）、`chart`（数据图表）、`edit`（修改已有源图）。**一个案例可以同时包含多张图**（如“装置图 + 技术路线图”或“路线图 + 数据图”），每张图各写一个 `.scifig`，一次 `run_case.py` 全部完成。

### 第 2 步：抽取“实体—连接—步骤—流向”，写精简描述
按 `references/scifig_dsl.md` 写 `$WORK/<stem>.scifig`：
- `node <id> <type> "<标签>" [at 列,行] [rank n] [step n] [attr "参数"] [src "文件#定位" ["逐字摘录"]]`：`type` 用图元库类型（见 `references/style_spec.md`，含生物/组学图元），`label` 用材料原词，同类部件用编号/参数区分；`src` 的定位直接用 `material.py find` 的输出。
- `edge <id> <from> <to> [flow|data|control|reflux|link] ["标签"] [src ...]`：`from/to` 必须是已定义节点（外部进出用显式 `source`/`waste` 节点）；方向按材料写，不要“顺手”反过来。
- `step <n> <node> "文字"`：按正文顺序编号 1..n；并行支路加 `branch "A"`；循环/返工用 `kind reflux` 并写 `label`。
- `phase <id> "阶段名" rank a-b`：技术路线按 rank 区间划分泳道（横向流程自动画成纵向分区）。
- `chart`/`series`/`point`（仅 chart）：数据逐点照抄源数据，`series` 的 `src` 指到表格行；`sd` 有则填。
- 材料缺失或矛盾的项：`missing "..."` / `uncertain "..."` 并写 `uncertain "说明" node <id>`（校验器强制要求）。
- 多个节点共用来源时用 `default_src "文件#定位"` 减少重复；没写 `src` 的元素会自动继承它。
- 一次写完整个文件（通常 15–40 行），避免多次重写消耗请求。

### 第 3 步：一条命令校验、渲染、体检
运行 `run_case.py`（见 §2）。它会：编译 IR → `validate_ir.py`（errors 必须为 0）→ `scifig.py` 渲染 SVG/PNG/PDF/PPTX + 布局检查 → `check_export.py` 体检 → 生成 `traceability.md/json`（逐元素：图元 → 来源文件/定位/摘录 → 是否已绘制）→ `make_result.py build`。
- `svg` 始终生成并内嵌 IR（`<metadata id="scifig-ir">`），可用 `scifig.py figure.svg --from-svg --out ...` 还原再渲染，因此 SVG 自身就是可编辑源文件。
- `png`/`pdf` 需要 matplotlib，`pptx` 需要 python-pptx；缺失时报告里写明，保留 SVG 并在 result.json 记录降级。
- 布局问题看 JSON 里的 `layout_issues`；导出问题看 `check_errors`；两者为空且三种格式齐全时 status 自动为 `complete`。

### 第 4 步：人眼复核（必做）
用 Read 工具打开 `$OUT/<stem>.png`，逐项核对：
- 每个箭头方向与材料一致；没有断头箭头；回流/循环走线在图外侧。
- 步骤编号 1..n 与正文顺序一致，徽章在正确节点上。
- 标签不互相遮挡、不压在节点上；图例与线型颜色一致；中文不是方框。
- 发现问题：改 `.scifig`（优先 `at`/`grid auto`、`frac`、`port`、`w/h`、缩短 `label`），重跑第 3 步。**最多 2 轮**，然后把剩余问题写进 `uncertainties`。

### 第 5 步：确认 result.json
`run_case.py` 已生成 `$OUT/result.json`：`status`（complete/partial/failed）、`status_reason`、`artifacts`（含 sha256）、`sources`（逐元素来源）、`traceability`、`figures`（多图工单）、`checks`、`uncertainties`、`output_contract_result`（每个契约字段映射到实际文件；无法映射填 `null` 并列入 `unmapped_contract_fields`，**不要手工改成看似有值**）。
- 手工路径：`make_result.py log` 记录每次修改，再 `make_result.py build ... --status ... --reason ... --uncertainty ...`。
- `--status` 取值：`complete`（图、源文件、导出件、来源齐全且检查通过）/ `partial`（有产物但有明确缺口）/ `failed`（无法产出图）。

### 第 6 步（仅 `edit` 类型）：保留源文件的局部修改
若 case 提供的是待修改的 SVG/PPTX，而不是从零画图：
1. 先读源文件结构（SVG 的 `id`/`data-node-id`/文字，PPTX 的形状名/文字）。
2. 写 `$WORK/edit_ops.json`：`{"file": "...", "out": "...", "ops": [{"op":"set_text","id":"n5","tag":"text","text":"..."}]}`，只改需要改的元素，其余一律保留（全部 op 见 `edit_source.py` 顶部注释）。
3. `run_case.py --edits "$WORK/edit_ops.json"`（或单独 `edit_source.py edit --ops ... --out edit_report.json`）：输出编辑后的 SVG、修改记录，并用 `preview_svg.py` 生成 PNG 预览（依次尝试 cairosvg / rsvg-convert / inkscape / 无头浏览器 / ImageMagick；全部不可用时如实记录）。
4. 把 `edit_report.json` 的每条 op 通过 `make_result.py log` 写入 `changes`。

## 4. 异常处理

| 情况 | 处置 |
|-|-|
| `.scifig` 编译报错 | 读 `build_ir: 第 N 行: ...`，按提示改语法；常见是引号未闭合、`frac` 写法、`src` 缺定位 |
| PDF 无法解析 / 是扫描件 | 用 OCR（若提供）；仍失败则根据 case 文本字段尽力建 IR，`status=partial`，`uncertainties` 写明哪些实体无来源 |
| 材料内部矛盾（同一接口两种接法） | 两种都不要画成确定结论；画材料中更明确的一种，另一种写入 `uncertainties`，`status=partial` |
| 部件参数缺失 | `missing "..."` 并 `uncertain ... node <id>`；不要填默认值 |
| 步骤顺序歧义 | 按正文出现顺序编号；并行用 `branch`；无法判断的写 `uncertainties` |
| 没有中文字体 | 渲染报告 `font.path` 为 `null` 时，SVG 仍可生成；在 `uncertainties` 写“缺少中文字体，PNG/PDF 中文可能为方框”，`--font` 写 `not-found` |
| matplotlib / python-pptx 缺失 | 保留 SVG；`check_errors` 会报缺 PNG/PDF/PPTX；`status=partial`，`--reason` 写明 |
| 节点重叠 / 画布溢出 | 看 `layout_issues`；用 `grid auto` 或 `grid c x r` + `at`、增大 `gap_x/gap_y` 或 `canvas`，重渲染 |
| 标签遮挡 | 缩短 `label`、增大节点 `w`、用 `frac f=.. t=..` 或 `port E->W` 错开连线；最多 2 轮 |
| 编辑后无法生成预览 | `preview_svg.py` 退出码 3 时如实记录“无可用 SVG 渲染器”，保留编辑后的 SVG 与修改记录 |
| 导出失败 | 读 `run_case.py` 输出中该图的 `check_errors`；降级为 SVG 并如实记录 |

## 5. 输出目录约定（`/app/output`）

```
<stem>.svg        分层可编辑源文件（layer-canvas/grid/apparatus/flows/labels/legend/title/annotations，
                  每个节点/连线带 data-node-id / data-edge-id / data-source，内嵌完整 IR 可再渲染）
<stem>.png        300 DPI 位图预览（matplotlib）
<stem>.pdf        矢量 PDF，TrueType 字体嵌入（matplotlib）
<stem>.pptx       可编辑 PPTX（形状命名 层:节点id；chart 类型为原生图表）
ir.json           主图的结构化中间表示
traceability.md   逐元素溯源表（人读）
traceability.json 同上（机读）
result.json       case_id、status、figures、artifacts、sources、data_mapping、legend、steps、checks、
                  changes、uncertainties、traceability、runtime、output_contract_result
```

多图工单时每张图各有一组 `<stem>.*`，`figures[]` 列出各自类型与文件；`result.json` 的 `output_contract_result` 会按字段名中的图名/类型（如 `route_svg`、`chart_png`）映射到对应文件。

## 6. 最小示例（虚构，仅示意接口）

```bash
# 精简描述 -> 全流程（装置图）
python3 "$SKILL_DIR/scripts/run_case.py" --case "$SKILL_DIR/examples/case_demo.json" --work /tmp/w --out /tmp/o \
    --specs "$SKILL_DIR/examples/example_apparatus_quick.scifig.txt"
# 多图工单（生物路线 + 真实数据图 + 装置图）
python3 "$SKILL_DIR/scripts/run_case.py" --case "$SKILL_DIR/examples/case_demo.json" --work /tmp/w --out /tmp/o \
    --specs "$SKILL_DIR/examples/example_bio_route.scifig.txt" "$SKILL_DIR/examples/example_chart_data.scifig.txt" \
            "$SKILL_DIR/examples/example_apparatus_quick.scifig.txt"
```

`examples/` 下另有 JSON 版示例（`example_flow.json`、`example_route.json`、`example_chart.json`）与 `example_edit_ops.json`。这些示例的所有实体、数据和来源文件均为虚构，**不是正式案例答案**。

## 7. 适用范围与限制

- 适用：实验装置结构与装配关系、带编号的操作/工艺流程、分流合流与回流、分阶段技术路线与里程碑、依据源数据的柱状/折线图、生物/组学实验流程、对现有 SVG/PPTX 的局部修改。
- 不做：数值拟合与统计推断、实验方案合理性判断、期刊排版适配；不自动补造材料中没有的部件、连接或数据。
- 已知限制：自动布局是分层正交/网格布局，不是通用力导向布局；图元是示意符号（化学：瓶、烧杯、柱、泵、阀、加热套、冷凝器、传感器、过滤器、混合器、储罐；生物：培养瓶、离心管、移液器、离心机、培养箱、显微镜、生物反应器、摇床、冰箱、电脑、测序仪、凝胶、水浴；通用：仪器、里程碑、阶段、孔板、generic），复杂设备用 `generic` + 标签表达；文本宽度为估算，极端长标签需人工调整。
