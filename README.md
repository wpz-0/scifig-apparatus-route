# scifig — 实验装置图 / 流程图 / 技术路线图 Skill

把科研材料（论文方法段、装置清单、工艺描述、数据表或待修改的源图）转成**可编辑、可核验**的图：分层 SVG、300 DPI PNG、字体嵌入的 PDF、可编辑 PPTX。

> 本目录是 Agentic Science Playground 题目「实验装置图与技术路线图」的参赛作品（Skill 本体）。`examples/` 内的实体、数据和来源文件均为虚构，仅用于演示接口，不是任何正式案例的答案。

## 方法：材料 → IR → 确定性渲染

```
材料 (case.json / task.md / PDF / CSV / SVG / PPTX)
   │  1. 抽取“实体—连接—步骤—流向”，每项带来源定位
   ▼
ir.json  (结构化中间表示, 字段见 references/ir_schema.md)
   │  2. validate_ir.py  校验结构、来源、编号、流向
   │  3. scifig.py       布局 → 图元 → 多后端导出
   │  4. check_export.py 检查导出件规范
   ▼
figure.svg / figure.png / figure.pdf / figure.pptx + ir.json + result.json
```

同一份 IR 永远渲染出同一张图；图上的每个节点、连线、步骤都能通过 `data-node-id` / `data-edge-id` 和 `source{file, locator, quote}` 追溯到材料原文。

## 文件

| 文件 | 作用 |
|-|-|
| `SKILL.md` | Agent 使用的工作流程（7 步）、原则、异常处理、输出约定 |
| `scripts/scifig.py` | IR → SVG / PNG / PDF / PPTX；分层布局、正交路由、图元库、中文字体探测 |
| `scripts/validate_ir.py` | IR 校验：id 唯一、边引用、来源必填、步骤编号连续、流向与步骤一致、回流方向、图例覆盖、缺失项登记 |
| `scripts/check_export.py` | 导出件体检：SVG 图层与可追溯性、PNG DPI、PDF 字体嵌入、PPTX 结构、配色对比度 |
| `scripts/make_result.py` | 记录每次修改（`log`），汇总 `result.json` 并映射 `output_contract`（`build`） |
| `scripts/edit_source.py` | 对输入 SVG / PPTX 做保留源文件的局部修改，输出 `edit_report.json` |
| `references/ir_schema.md` | IR 字段规范 |
| `references/workorder_guide.md` | 五类工单（装置 / 流程 / 路线 / 图表 / 修改）的抽取清单 |
| `references/style_spec.md` | 图元、配色、线型、编号、图例、字体与导出规范 |
| `references/failures.md` | 失败清单与处置 |
| `examples/*.json` | 四个虚构示例 |

## 使用

环境：Python 3。只输出 SVG 时仅依赖标准库；PNG / PDF 需要 `matplotlib`，PPTX 需要 `python-pptx`，PNG 回写 DPI 需要 `Pillow`。

```bash
# 校验 IR（--case 可选，用于核对来源文件是否在输入清单中）
python3 scripts/validate_ir.py work/ir.json --case input/case.json --out work/validate.json

# 渲染（格式可任选 svg,png,pdf,pptx；--layout-check 输出节点重叠/出界检查）
python3 scripts/scifig.py work/ir.json --out output --formats svg,png,pdf,pptx --layout-check

# 导出件体检
python3 scripts/check_export.py --dir output --ir work/ir.json --out work/check.json

# 生成 result.json
python3 scripts/make_result.py log  --out work/changes.jsonl --action update --target ir.json --reason "调整布局" --source case.json
python3 scripts/make_result.py build --case input/case.json --ir work/ir.json --outdir output \
    --validate work/validate.json --check work/check.json --changes work/changes.jsonl \
    --status complete --font "C:/Windows/Fonts/msyh.ttc" --elapsed 4 --requests 1

# 修改已有源图（SVG / PPTX），保留其余元素
python3 scripts/edit_source.py edit --ops work/ops.json --out work/edit_report.json
```

最小示例（虚构数据）：

```bash
python3 scripts/scifig.py examples/example_apparatus.json --out /tmp/demo --formats svg,png,pdf,pptx --layout-check
python3 scripts/scifig.py examples/example_route.json     --out /tmp/demo_route --formats svg,png
```

## IR 一览

```json
{
  "case_id": "demo-01",
  "figure_type": "apparatus",
  "title": "示例反应装置",
  "direction": "lr",
  "grid": {"cols": 4, "rows": 3},
  "nodes": [
    {"id": "feed", "type": "source", "label": "原料 A", "pos": [0, 1],
     "source": {"file": "example.md", "locator": "§2", "quote": "原料 A 由储罐进入泵"}},
    {"id": "pump-1", "type": "pump", "label": "计量泵 P-1", "pos": [1, 1],
     "source": {"file": "example.md", "locator": "§2", "quote": "经计量泵 P-1 送入反应瓶"}}
  ],
  "edges": [
    {"id": "e1", "from": "feed", "to": "pump-1", "kind": "flow", "label": "5 mL/min",
     "source": {"file": "example.md", "locator": "§2", "quote": "流量 5 mL/min"}}
  ],
  "steps": [{"n": 1, "node": "feed", "label": "进料"}],
  "uncertainties": []
}
```

支持的四类图：

- `apparatus`：装置结构与装配关系（烧瓶、柱、泵、阀、加热、冷凝器、传感器、过滤器、混合器、储罐、仪器…），支持 `grid+pos` 空间布局和绕外侧的回流管路。
- `flow`：编号步骤流程，支持并行支路、判定里程碑、循环/返工回流。
- `route`：分阶段技术路线（阶段泳道 + 里程碑 + 反馈回路）。
- `chart`：按源数据逐点绘制柱状图 / 折线图（可带误差棒），PPTX 为原生图表。

另有 `edit` 类型：对输入的 SVG / PPTX 做局部修改（改文字、改颜色、隐藏、移动、新增箭头/图例/注释），其余元素原样保留。

## 字体

SVG 的 `font-family` 带完整回退链（Noto Sans CJK → 思源 → 微软雅黑 → 苹方 → 文泉驿 → sans-serif），在任何有中文字体的查看器中都能正常显示。PNG / PDF 使用的字体由 `SCIFIG_FONT` 环境变量或自动探测决定，`scifig.py` 的输出里会报告 `font.path`；PDF 使用 TrueType 嵌入（Type 42）。

## 限制

- 自动布局是分层正交布局，不是通用力导向布局；复杂空间关系用 `grid` + `pos` 显式给出。
- 装置图元是示意符号，不按比例；复杂设备用 `generic` + 带规格的标签表达。
- 文本宽度按字宽估算，极长标签可能需要手动调整节点宽度或换行。
- 不做数据拟合、统计推断或实验方案合理性判断。
