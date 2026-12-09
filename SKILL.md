---
name: scifig-apparatus-route
description: 把科研材料（论文方法段、装置清单、工艺描述、数据表或待修改的源图）转成可编辑、可核验的实验装置图、流程图、技术路线图或数据图表。当用户要求根据材料“画装置图 / 画流程图 / 画技术路线图 / 按数据画图 / 修改这张图并保留源文件”时使用。核心做法：先抽取“实体—连接—步骤—流向”的结构化中间表示（IR），再用脚本确定性渲染为分层 SVG / PNG / PDF / PPTX，并自动校验来源、顺序、箭头与导出规范。
---

# 科研装置图 / 流程图 / 技术路线图 Skill（scifig）

## 0. 原则（先读）

1. **材料是唯一事实来源**：图上的每个部件、步骤、流向、数值都必须能定位到输入文件的具体位置（页码 / 段落 / 表格行）。材料没说的连接不要补，材料没给的参数不要编；拿不准就写进 `uncertainties`。
2. **先建 IR，再渲染**：不要手写 SVG，也不要凭记忆画。把材料解析成 `ir.json`，由 `scripts/scifig.py` 确定性生成图。同一份 IR 永远渲染出同一张图，评审可以重跑。
3. **机器自检 + 人眼复核**：`validate_ir.py` 查结构与语义，`check_export.py` 查导出件，然后必须打开 PNG 预览看一眼箭头方向、重叠和错字。
4. **诚实交付**：材料缺失、无法判断、导出失败要分别写进 `result.json` 的 `status` / `uncertainties` / `checks`，不伪造成功。
5. **预算**：总预算 64 次模型请求、900 秒、单次响应 16384 token。把 IR 一次写完整；渲染-检查-修正最多 2 轮；第 5 分钟前先落一版可交付结果。

## 1. 目录

```
SKILL.md                     本文件：工作流程
scripts/scifig.py            IR -> 分层 SVG / PNG / PDF / PPTX（含布局、图元库、字体探测）
scripts/validate_ir.py       IR 结构与语义校验（来源、编号、流向、图例、画布）
scripts/check_export.py      导出件体检（SVG 图层/可追溯、PNG DPI、PDF 字体嵌入、PPTX 结构、对比度）
scripts/make_result.py       记录修改 + 汇总 result.json（含 output_contract 映射）
scripts/edit_source.py       对输入 SVG/PPTX 做保留源文件的局部修改
references/ir_schema.md      IR 字段规范（写 IR 时对照）
references/workorder_guide.md 五类工单的解析清单与 IR 映射
references/style_spec.md      图元、配色、线型、编号、图例、字体与导出规范
references/failures.md        失败清单与处置
examples/                     最小调用示例（虚构数据，仅示意接口）
README.md                    使用与方法说明（给人看的完整文档）
```

所有脚本只依赖 Python 3 标准库即可输出 SVG；`matplotlib`、`python-pptx`、`Pillow` 存在时增强导出 PNG/PDF/PPTX，缺失时降级并如实记录。运行时把 `SKILL_DIR` 设为本文件所在目录，下面的命令都用 `$SKILL_DIR/scripts/...`。

## 2. 快速开始

```bash
SKILL_DIR=/skills/weekly-skill          # 平台安装路径；若不同，以本文件实际所在目录为准
WORK=/app/work; OUT=/app/output; mkdir -p "$WORK" "$OUT"

# 1) 解析材料，写出 IR（见 §3、references/ir_schema.md）
#    -> $WORK/ir.json

# 2) 校验 IR（错误必须清零；警告逐条判断）
python3 "$SKILL_DIR/scripts/validate_ir.py" "$WORK/ir.json" --case /input/case.json --out "$WORK/validate.json"

# 3) 渲染四种导出件 + 布局检查
python3 "$SKILL_DIR/scripts/scifig.py" "$WORK/ir.json" --out "$OUT" --formats svg,png,pdf,pptx --layout-check

# 4) 导出件体检
python3 "$SKILL_DIR/scripts/check_export.py" --dir "$OUT" --ir "$WORK/ir.json" --out "$WORK/check.json"

# 5) 看 PNG 预览（Read 图片），必要时改 IR 后重复 3-4

# 6) 记录修改并生成 result.json
python3 "$SKILL_DIR/scripts/make_result.py" log --out "$WORK/changes.jsonl" --action "..." --target "..." --reason "..." --source "..."
python3 "$SKILL_DIR/scripts/make_result.py" build --case /input/case.json --ir "$WORK/ir.json" --outdir "$OUT" \
    --validate "$WORK/validate.json" --check "$WORK/check.json" --changes "$WORK/changes.jsonl" \
    --status complete --font "<实际使用字体>" --elapsed <秒> --requests <次数>
```

## 3. 工作流程（按顺序执行）

### 第 1 步：读取输入，登记来源
- 读 `/input/case.json` 与 `/input/task.md`（以及 case 指向的任何材料：PDF、CSV、SVG、PPTX 等）。**读实际文件**，不要按标签猜测内容。
- PDF：优先 `pdftotext -layout`，其次 `python3 -c "import pymupdf; ..."` 按页抽文本；扫描件用 OCR（若提供）。记录每个文件名、页码/段落定位方式，`result.json` 会自动登记 sha256。
- 从 case 中找出：任务说明、必须出现的实体/步骤、输出要求（格式、尺寸、语言）、`output_contract` 字段名（后面 result.json 必须逐字段回应）。
- 把工作类型判为下列之一（判据见 `references/workorder_guide.md`）：`apparatus`（装置结构）、`flow`（步骤流程）、`route`（技术路线/阶段）、`chart`（数据图表）、`edit`（修改已有源图）。

### 第 2 步：抽取“实体—连接—步骤—流向”，写出 IR
逐条对照 `references/ir_schema.md` 写 `$WORK/ir.json`，要求：
- `nodes[]`：每个实体一条，`id` 稳定可读（如 `pump-1`），`type` 用图元库中的类型（`references/style_spec.md`），`label` 用材料原词，同类部件用编号/参数区分；`source = {file, locator, quote}` 必填，`quote` 尽量逐字摘录。
- `edges[]`：每条连接/流向一条，`from/to` 必须是已定义节点（外部进出用显式 `source`/`waste` 节点表示，不允许空端点）；`kind` ∈ flow / data / control / reflux / link；方向按材料写，不要“顺手”反过来。
- `steps[]`：按正文出现顺序编号 1..n，绑定到节点；并行支路同一编号加 `branch`；循环/返工写成 `kind: "reflux"` 并加 `label`。
- `chart`（仅 chart 类型）：`series[].data[]` 逐点照抄源数据，`source.locator` 指到表格行；`sd` 有则填。
- `legend`：没有就省略（脚本按使用的 kind 自动生成）。
- `phases`（route 类型）：阶段按 `rank` 编号，节点 `rank` 与之对应，里程碑用 `type: "milestone"`。
- 布局：默认自动分层。需要表达空间关系时用 `grid: {cols, rows}` + 节点 `pos: [col,row]`；同侧多条连线用 `from_frac`/`to_frac`（0–1）错开；紧邻部件用 `route: "straight"`；特殊走线用 `waypoints`。
- 材料缺失或矛盾的项：`attrs.missing: "..."` 并写进 `uncertainties[]`（`validate_ir.py` 会强制要求）。
- 一次写完整个文件，控制在约 300 行以内，避免多次重写消耗请求。

### 第 3 步：校验 IR
运行 `validate_ir.py`。**errors 必须为 0**；warnings 逐条处理：
- 来源文件不在 case 输入清单 → 检查是否写错文件名。
- 同标签多节点 → 加编号/参数区分。
- 回流边缺说明 → 补 `label`。
- 文本溢出 → 缩短标签或加大节点 `w`。
- DPI/画布偏小 → 调 `canvas`。

### 第 4 步：渲染与导出体检
运行 `scifig.py`，再用 `check_export.py`。常见结果：
- `svg` 始终生成；`png`/`pdf` 需要 matplotlib；`pptx` 需要 python-pptx。缺失时 `errors` 中会写明，保留 SVG 并在 `result.json` 记录降级。
- `check_export` 要求 PNG 含 300 DPI、PDF 字体嵌入（FontFile）、SVG 含 `data-node-id` 可追溯；若 PDF 报 Type3 或未嵌入字体，重跑一次渲染（脚本已设 `pdf.fonttype=42`），仍失败则如实记录。
- 记录实际字体：输出 JSON 的 `font.path`/`mpl_font`/`pptx_font` 填到 `make_result.py build --font`。

### 第 5 步：人眼复核（必做）
用 Read 工具打开 `$OUT/figure.png`，逐项核对：
- 每个箭头方向与材料一致；没有断头箭头；回流/循环走线在图外侧。
- 步骤编号 1..n 与正文顺序一致，徽章在正确节点上。
- 标签不互相遮挡、不压在节点上；图例与线型颜色一致；中文不是方框。
- 发现问题：改 IR（优先用 `pos`、`from_frac`/`to_frac`、`waypoints`、`w/h`、缩短 `label`），重跑第 4 步。**最多 2 轮**，然后无论是否完美都进入第 6 步，把剩余问题写进 `uncertainties`。

### 第 6 步：生成 result.json
1. 每次修改用 `make_result.py log` 追加一条（action / target / reason / source）。
2. 运行 `make_result.py build`。它会把 `case.json` 中 `output_contract` 的每个字段映射到实际产物（能映射填值，不能映射填 `null` 并列入 `unmapped_contract_fields`，**不要手工改成看似有值的内容**）。
3. `--status` 取值：`complete`（图、源文件、导出件、来源齐全且检查通过）/ `partial`（有产物但有明确缺口，写 `--reason` 与 `--uncertainty`）/ `failed`（无法产出图，写 `--reason`）。

### 第 7 步（仅 `edit` 类型）：保留源文件的局部修改
若 case 提供的是待修改的 SVG/PPTX 源文件，而不是从零画图：
1. 先读源文件结构（SVG 的 `id`/文字，PPTX 的形状名/文字）。
2. 写 `$WORK/ops.json`（格式见 `edit_source.py` 顶部注释），只改需要改的元素，其余一律保留。
3. `python3 "$SKILL_DIR/scripts/edit_source.py" edit --ops "$WORK/ops.json" --out "$WORK/edit_report.json"`
4. 用 `check_export.py --dir` 检查输出 SVG/PPTX；把 `edit_report.json` 的每条 op 通过 `make_result.py log` 写入 `changes`。
5. 若还需要位图/PDF 预览，对编辑后的 SVG 用 matplotlib/浏览器渲染一份 PNG（若工具可用），不可用则记录。

## 4. 异常处理

| 情况 | 处置 |
|-|-|
| PDF 无法解析 / 是扫描件 | 用 OCR（若提供）；仍失败则根据 case 文本字段尽力建 IR，`status=partial`，`uncertainties` 写明哪些实体无来源 |
| 材料内部矛盾（同一接口两种接法） | 两种都不要画成确定结论；画材料中更明确的一种，另一种写入 `uncertainties`，`status=partial` |
| 部件参数缺失 | 节点 `attrs.missing` 写明，`uncertainties` 登记；不要填默认值 |
| 步骤顺序歧义 | 按正文出现顺序编号；并行用 `branch`；无法判断的写 `uncertainties` |
| 没有中文字体 | `scifig.py` 的 `font.path` 为 `null` 时，SVG 仍可生成；在 `result.json` 的 `uncertainties` 写“缺少中文字体，PNG/PDF 中文可能为方框”，并把 `--font` 写 `not-found` |
| matplotlib / python-pptx 缺失 | 保留 SVG；`check_export` 会报缺 PNG/PDF/PPTX；`status=partial`，`--reason` 写明 |
| 节点重叠 / 画布溢出 | 看 `layout.issues`；用 `grid`+`pos`、增大 `gap_x/gap_y` 或 `canvas`，重渲染 |
| 标签遮挡 | 缩短 `label`、增大节点 `w`、用 `from_frac/to_frac` 错开连线；最多 2 轮 |
| 导出失败 | 读 `scifig.py` 输出的 `errors`；降级为 SVG 并如实记录 |

## 5. 输出目录约定（`/app/output`）

```
figure.svg      分层可编辑源文件（layer-canvas/grid/apparatus/flows/labels/legend/title/annotations，
                每个节点/连线带 data-node-id / data-edge-id，可追溯）
figure.png      300 DPI 位图预览（matplotlib）
figure.pdf      矢量 PDF，TrueType 字体嵌入（matplotlib）
figure.pptx     可编辑 PPTX（形状命名 层:节点id；chart 类型为原生图表）
ir.json         结构化中间表示（输入标识、实体、连接、步骤、来源、不确定性）
result.json     结构化结果：case_id、status、artifacts、sources、data_mapping、
                legend、steps、checks、changes、uncertainties、runtime、output_contract_result
```

文件名前缀可用 `ir.output_stem` 或 `scifig.py --stem` 改；`make_result.py build --stem` 需与之相同。

## 6. 最小示例（虚构，仅示意接口）

```bash
python3 "$SKILL_DIR/scripts/validate_ir.py" "$SKILL_DIR/examples/example_apparatus.json"
python3 "$SKILL_DIR/scripts/scifig.py" "$SKILL_DIR/examples/example_apparatus.json" --out /tmp/demo --formats svg,png,pdf,pptx --layout-check
python3 "$SKILL_DIR/scripts/check_export.py" --dir /tmp/demo --ir "$SKILL_DIR/examples/example_apparatus.json"
```

`examples/` 下另有 `example_flow.json`（并行支路 + 循环回流）、`example_route.json`（阶段泳道 + 里程碑）、`example_chart.json`（源数据柱状图）。这些示例的所有实体、数据和来源文件均为虚构，**不是正式案例答案**。

## 7. 适用范围与限制

- 适用：实验装置结构与装配关系、带编号的操作/工艺流程、分流合流与回流、分阶段技术路线与里程碑、依据源数据的柱状/折线图、对现有 SVG/PPTX 的局部修改。
- 不做：数值拟合与统计推断、实验方案合理性判断、期刊排版适配；不自动补造材料中没有的部件、连接或数据。
- 已知限制：自动布局是分层正交布局，不是通用力导向布局；装置图元是示意符号（瓶、柱、泵、阀、加热套、冷凝器、传感器、过滤器、混合器、储罐、仪器、孔板、里程碑），复杂设备用 `generic` + 标签表达；文本宽度为估算，极端长标签需人工调整。
