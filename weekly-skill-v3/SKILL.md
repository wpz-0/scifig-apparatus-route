---
name: weekly-skill
description: Generate or edit source-traceable experimental apparatus diagrams, process flowcharts, technical route maps and data charts from case materials (PDF/DOCX/XLSX/CSV/Markdown), producing layered editable SVG plus rendered PDF/PNG, a data-mapping CSV and a machine-checkable provenance/verification record. Use when a task asks to draw, convert or modify 实验装置图、装置示意图、工艺流程图、技术路线图、数据图表 from research materials, or when /input/case.json requests diagram/chart deliverables (svg/pdf/png) with evidence tracing.
---

# 实验装置图与技术路线图 Skill

本 Skill 把科研材料转成**可追溯、可编辑、可复核**的图稿：图上的每个部件、端口、连线、步骤、阶段和数据点都带稳定 ID 与来源定位；脚本负责结构校验、布局、渲染和导出后复核，Agent 负责读材料、判断歧义、写场景描述。适用于实验装置图、工艺/步骤流程图、技术路线图和数据图表的生成与局部编辑。

## 1. 运行环境与路径

平台把本 Skill 安装到 `/skills/weekly-skill`。所有脚本按安装位置解析路径，不依赖开发机绝对路径：

```sh
SKILL=/skills/weekly-skill          # 若安装位置不同，改成包含本 SKILL.md 的目录
PY=python                          # 无 python 时改用 python3
"$PY" "$SKILL/scripts/scidiag.py" probe --out /app/work/probe.json
```

`probe` 报告实际可用的 Python 包、外部工具和中文字体。**不要把 `environment/resources.yaml` 中的资源名当成已安装证明**；以 probe 结果为准。PDF 工具缺失时优先用 PyMuPDF（`fitz`），中文字体缺失时用 probe 找到的首个覆盖 CJK 的字体，并在结果中记录字体名。

## 版本 3 的来源与流向核查

在 validate 和 run 前，materials 各条记录须有唯一 id 和真实 path。路径相对当前工作目录，推荐绝对路径。提供 sha256 后会检查材料是否变化。每个关键实体、边、步骤和数据系列都写 source.material、locator，文字证据写 quote 和可选物理页码 page（1 起算）。在 validation.json 的 network_audit 中查每条引文在**指定附件**里的实际命中页、哈希和无法提取的原因。quotes_checked 仅统计额外提供的合并文本。扫描图只记观察、面板定位与待复核项，禁止把读图推断写成原文。

先独立摘录材料要求的每段直接连接到顶层 route_checks，如 [{"path":["P:out","R","C"],"flow":"feed"},{"path":["R","P"],"flow":"feed","forbid":true}]，feed 为已声明的 flow_types.id。每对相邻节点要求同一类型的直接有向边，forbid 逐段排除该类型。节点后可选冒号和端口 ID。ports 中可声明 role 为 in、out、both，flows 为允许的流型 ID 列表。没有材料支持时勿猜端口。检查流型、方向与信号传输是否混同，区分取样分析与实际管线；规则无法自动推断这些科学语义。出现 E_ROUTE 或 E_LOCAL_QUOTE 先检查材料和图，再修订。四段点列的正交分支会尽量将标签分散到各自终段。检查渲染后仍有遮挡时可在边上设 label_offset 为 [dx,dy]，单位为画布坐标。回归检查可在本目录运行 python scripts/flowaudit.py。

## 2. 何时使用

- 案例要求从论文方法、装置清单、工艺描述或研究方案生成装置图、流程图、技术路线图。
- 案例给出 CSV/XLSX/表格数据，要求生成图表并保留数据映射。
- 案例给出已有 SVG 图稿，要求局部修改（改标注、改数值、改箭头）且保留其余对象与原始数据。
- `case.json` 的 `output_contract` 要求 svg/pdf/png、来源记录、修改记录或导出检查。

不适用：数值拟合、实验方案科学性判断、论文排版与期刊格式适配。

## 3. 标准流程（按顺序执行）

### 步骤 1：读输入，锁定合约（1–2 次请求）

必须实际读取，不能根据文件名或领域标签猜测：

1. `/input/case.json`：记录 `case_id`、完整 `output_contract`（字段名、类型、是否必填、是否允许额外字段）、必交文件名、目标格式、尺寸、语言、修改范围。
2. 同目录 `task.md`：记录图种（apparatus / flow / route / chart / edit）、必交内容、尺寸与语言要求。
3. 全部附件与原始文件：PDF、DOCX、XLSX、CSV、图片、已有 SVG。PDF 用 `pdftotext -layout` 取文字，用 `pdftoppm` 出页图；文字与页图不一致时以页图为准，必要时 OCR，并核对上下标、单位、箭头方向。涉及 `figure03` 时回到原始生物学来源核对，不依据图注猜测。
4. 若存在 `environment/resources.yaml`，读取它并再次用 probe 核实实际安装情况。

把证据整理成表：`材料ID | 路径 | 页码/图号/表号/段落 | 原文片段 | 用途`。计算附件 sha256，写入 `scene.materials`。

可用辅助命令减少手工整理（可选）：

```sh
# 把 /input 下的 PDF/DOCX/XLSX/CSV/MD 转成带 sha256 与页码的文本，写入 /app/work
"$PY" "$SKILL/scripts/scidiag.py" materials --input /input --out /app/work
# 读取 case.json，生成 result.json/scene.json 骨架（必须人工补全，不能当答案提交）
"$PY" "$SKILL/scripts/scidiag.py" case --case /input/case.json --out /app/output --work /app/work
```

`case` 生成的只是字段骨架；`materials` 的输出用于定位原文，最终 `scene.json` 仍需 Agent 逐条判断与标注来源。

### 步骤 2：写场景描述 `scene.json`（1–2 次请求）

`scene.json` 是可序列化的图形描述，字段见 `references/scene-schema.md`。核心要求：

- 每个节点、边、步骤、阶段、数据系列都有稳定 `id`；关键元素写 `source: {material, locator}`，`locator` 精确到页码/图号/表行/段落。
- 区分 `status`：`confirmed`（原文明确）、`inferred`（有依据的推断）、`conflict`（材料互相矛盾）、`unknown`（材料未说明）。冲突和未知不得静默改成已确认；冲突边用橙色虚线加 `?`，未知边用灰色点线，并在 `open_questions` 中列出。
- 原文没有写的连接**不要补**。需要表达“可能连接”时，写成 `status: "unknown"` 或 `conflict`，并给出 `alternatives` 与来源。
- 保留原文编号、单位、有效数字和上下标；不要重新编号或换算后不记录。
- 装置图：写清同类部件编号（R-101、V-3）、端口（`ports` 的 `side` 为 n/e/s/w）、上下游顺序。流程图：写清主序列、并行支路、回流、终止条件，步骤 `index` 与正文逐条对应。技术路线图：写清阶段目标、方法、输入输出、里程碑和依赖。图表：写清数据系列、坐标轴、单位、精度，系列值必须来自实际源数据。
- 画布尺寸按 `output_contract` 设置；未指定时用 `canvas.auto: true`。

### 步骤 3：校验（脚本，1 次请求）

```sh
"$PY" "$SKILL/scripts/scidiag.py" validate \
  --scene /app/work/scene.json --out /app/work/validation.json
```

`validation.json` 中 `ok: false` 表示存在错误（引用不存在的节点/端口、箭头方向与 rank 相反、步骤编号重复、关键元素缺来源、图表数值与源数据不一致、画布越界等）。先修 `scene.json` 再渲染；无法消解的真实歧义按 `conflict/unknown` 保留，不要为了通过校验而编造。

### 步骤 4：渲染与导出（脚本，1 次请求）

```sh
"$PY" "$SKILL/scripts/scidiag.py" render \
  --scene /app/work/scene.json --out /app/output \
  --formats svg,pdf,png --dpi 300 --name <case_id>
```

产物：`<case_id>.svg`（分层、对象可单独选择、文字可改、每元素带 `data-source`）、`<case_id>.pdf`（矢量、字体嵌入）、`<case_id>.png`（300 dpi）、图表另附 `<case_id>_data.csv`。若合约指定了文件名或子目录，用 `--name` 控制主名，再把文件复制/改名到合约路径，并在 `result.json` 中写实际相对路径。

### 步骤 5：导出后复核（脚本 + 目视，1–2 次请求）

```sh
"$PY" "$SKILL/scripts/scidiag.py" verify \
  --scene /app/work/scene.json --out /app/output \
  --validation /app/work/validation.json
```

`verify.json` 会重新打开 SVG/PDF/PNG：检查 viewBox、关键 ID、来源属性、是否嵌入位图、PDF 页尺寸与字体嵌入、中文文本可提取、PNG 尺寸与内容、图表数据 CSV，以及 PDF 渲染图与 PNG 的结构一致性。**必须实际查看 PNG/PDF 预览**，对照原始证据逐条核对实体、连接方向、顺序、数值、图例、中文缺字、文字溢出和遮挡。发现问题回到步骤 2 修改后重跑；不要只凭文件存在判定通过。

### 步骤 6：写 `result.json`（脚本 + 人工补字段，1 次请求）

```sh
"$PY" "$SKILL/scripts/scidiag.py" result \
  --case /input/case.json --scene /app/work/scene.json --out /app/output
"$PY" "$SKILL/scripts/scidiag.py" check-result \
  --case /input/case.json --result /app/output/result.json --out /app/output
```

`result` 按 `output_contract` 的字段名和类型生成 `result.json`，完整记录写入旁文件 `result.extra.json`。若 `unfilled_required` 非空，按合约语义手工补齐（不要删除必填字段，也不要用占位字符串冒充结果）。合约禁止额外字段时，细节只放 `result.extra.json`。`check-result` 会检查必填、类型、额外字段和文件引用是否存在。

### 步骤 7：编辑任务（如适用）

1. 保留原件，在副本上改；不要覆盖输入文件。
2. 若原件是本 Skill 生成的 SVG（含 `<metadata id="scidiag-scene">`），用 `scene_ops` 修改场景后重渲染，能保证其余对象与数据不变：
   ```json
   {"input_svg": "/input/draft.svg", "name": "draft_edited",
    "scene_ops": [{"op": "set_label", "target": "node-reactor", "text": "反应器 R-101"}]}
   ```
3. 若原件是外部 SVG，用对象级 `operations`（`set_text`、`set_attr`、`add_element`、`remove_element` 等），脚本会做前后逐元素 diff：
   ```json
   {"input_svg": "/input/draft.svg", "output_svg": "/app/output/draft_edited.svg",
    "operations": [{"op": "set_text", "target": "#label-3", "text": "新标注"}]}
   ```
4. 运行：
   ```sh
   "$PY" "$SKILL/scripts/scidiag.py" edit --edit /app/work/edit.json --out /app/output/edit
   ```
5. 检查 `edit_report.json`：`unexpected_changes` 必须为空；`changed` 只包含目标对象；图表的 `*_data.csv` 前后 sha256 必须一致。外部 SVG 的 PDF/PNG 预览由 PyMuPDF 生成，若字体未嵌入需在结果中如实标注。

## 4. 预算与失败处理

每次评测预算 64 次模型请求、900 秒、单次响应 16384 tokens。按以下顺序保存阶段性产物：`scene.json` → `validation.json` → SVG → PDF/PNG → `verify.json` → `result.json`。校验失败时先修场景；渲染失败时保留 SVG 与场景并报告部分完成；字体缺失时换 probe 找到的 CJK 字体并记录；PDF 导出失败时保留 SVG/PNG；合约字段无法映射时手工补齐并在 `result.extra.json` 保留完整记录。详细故障清单见 `references/failure-modes.md`。

## 5. 自查清单（交付前逐项确认）

- [ ] `case_id`、`output_contract` 全部必填字段、类型和文件名与 `case.json` 一致。
- [ ] 图上每个关键实体、端口、连线、步骤、阶段、数据系列都有 `source`，且 `locator` 可复查。
- [ ] 冲突与未知关系以 `?` 标出并列入 `uncertainty`，没有擅自接通或补造。
- [ ] 箭头方向、步骤编号、阶段顺序与原文一致；回流/反馈有明确标注。
- [ ] 图例与连线使用同一 `flow_type` 映射；颜色/线型一致。
- [ ] SVG 分层、ID 稳定、文字可改、无整幅位图套壳；PDF 字体嵌入、中文可提取；PNG 尺寸/DPI 符合要求。
- [ ] 实际查看过 PNG/PDF 预览，文字无溢出、无遮挡、无缺字。
- [ ] `verify.json` 无 fail；`result.json` 通过 `check-result`；引用文件全部存在。
- [ ] 部分完成时，`status` 为 `partial`，并列明已完成/未完成项及原因。

## 6. 限制

- 不做数值拟合、统计推断或实验方案科学性判断；图表只呈现材料给出的数据。
- OCR 可能误读上下标、单位和相似字符；以页图复核，无法确认时标 `unknown`。
- 自动布局适合中等规模（约 ≤25 个节点、≤6 个阶段）的图；复杂装置或需要精确物理位置的图应由 Agent 给出 `pos` 手工布局。
- 编辑引擎的原生对象是 SVG；PPTX/DOCX 原件需先导出/重建为 SVG，并在结果中说明可编辑范围。
- 外部 SVG 的预览由 PyMuPDF 栅格化，字体嵌入弱于本 Skill 自渲染的 PDF；以 SVG 为可编辑交付件。

## 7. 最小示例

```sh
"$PY" "$SKILL/scripts/scidiag.py" example --out /app/work/example
```

输入为 `examples/minimal/scene.example.json`（一个固定床反应装置示例：进料泵 → 固定床反应器 → 冷阱 → 在线气相色谱/接收瓶，含管式炉能量流与信号流，明确标注为示例，不是正式案例），输出 `example.svg/pdf/png`、`validation.json`、`verify.json`。示例输出仅用于说明接口与流程，不得当作平台案例结果提交。字段细节见 `references/scene-schema.md`，提取规则见 `references/extraction-protocol.md`。
