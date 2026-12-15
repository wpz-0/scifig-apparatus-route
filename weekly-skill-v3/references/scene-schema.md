# scene.json 字段说明（schema v1.0）

`scene.json` 是 Agent 从材料中抽取、脚本负责校验和渲染的可序列化图形描述。所有路径相对于案例输入目录或 `/app/work`；`source.locator` 必须能让人回到原文复查。

## 1. 顶层字段

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `schema_version` | string | 否 | 固定 `"1.0"` |
| `case_id` | string | 是 | 与 `case.json` 一致 |
| `diagram` | object | 是 | `kind`、`title`、`subtitle`、`language` |
| `diagram.kind` | enum | 是 | `apparatus` / `flow` / `route` / `chart` / `hybrid` |
| `canvas` | object | 否 | `width`、`height`（px）、`auto`、`background`；未给尺寸时 `auto: true` |
| `layout` | object | 否 | `rank_gap`（列间距，默认 96）、`node_gap`（行间距，默认 42） |
| `materials` | array | 否 | 材料清单，见 §2 |
| `flow_types` | array | 是 | 流型与图例映射，见 §3 |
| `nodes` | array | 图种非 chart 时必填 | 实体/部件/步骤，见 §4 |
| `edges` | array | 否 | 连接与流向，见 §5 |
| `steps` | array | flow 必填 | 带编号的步骤，见 §6 |
| `stages` | array | route 必填 | 阶段与里程碑，见 §7 |
| `chart` | object | chart 必填 | 数据图表，见 §8 |
| `legend` | object | 否 | `show`、`position`、`title`、`shapes`、`ports` |
| `notes` | array | 否 | 脚注/说明，见 §9 |

## 2. 材料 `materials`

```json
{"id": "m1", "path": "/input/paper.pdf", "sha256": "…",
 "pages": "3-5", "role": "primary", "note": "方法部分"}
```

`id` 在 `source.material` 中引用；`path` 写实际路径；`sha256` 由脚本或 Agent 计算。`role` 可取 `primary` / `secondary` / `figure` / `data`。

## 3. 流型 `flow_types`

```json
{"id": "ft_material", "label": "物料", "line": "solid",
 "color": "#0072B2", "width": 2.4, "marker": "arrow"}
```

`line` 取 `solid` / `dashed` / `dotted` / `dashdot`；`color` 为十六进制；`width` 为 px。每条边的 `flow` 必须引用已声明的 `flow_types.id`，图例由同一映射生成，避免“图例颜色与图形不一致”。建议最多 5 种流型，并使用色盲友好配色（Okabe-Ito）。

## 4. 节点 `nodes`

```json
{"id": "reactor", "kind": "apparatus", "label": "固定床反应器 R-1",
 "sublabel": "T = 180 °C", "shape": "cylinder",
 "rank": 3, "order": 1, "stage": "st2",
 "pos": [420, 260, 170, 70],
 "ports": [{"id": "in", "side": "w", "at": 0.5, "label": "入口"}],
 "status": "confirmed", "critical": true,
 "source": {"material": "m1", "locator": "p.4 Fig.2", "quote": "…"}}
```

| 字段 | 说明 |
|---|---|
| `id` | 稳定唯一；SVG 中生成为 `node-<id>` |
| `kind` | `apparatus` / `process` / `decision` / `input` / `output` / `milestone` / `waste` / `data` / `other` |
| `label` / `sublabel` | 主标注与副标注；脚本自动换行并在盒内缩放字号 |
| `shape` | `rect` / `round` / `stadium` / `circle` / `cylinder` / `diamond` / `hexagon` / `document` |
| `rank` | 列序号（从 0 开始）；用于自动布局和方向校验。未给时按 DAG 最长路径计算 |
| `order` | 同列内的顺序，数值小在上 |
| `stage` | route 图中所属 `stages.id` |
| `pos` | `[x, y, w, h]` 手工布局（px）；给了就不再自动排版 |
| `ports` | 端口数组；`side` 为 `n/e/s/w`，`at` 为沿边比例（0–1） |
| `status` | `confirmed` / `inferred` / `conflict` / `unknown` |
| `critical` | 默认 `true`；为 `true` 时必须有 `source.material` 与 `source.locator` |
| `source` | 见 §10 |
| `style` | 可选 `fill` / `stroke` / `text` 覆盖默认配色 |

## 5. 连接 `edges`

```json
{"id": "e_feed", "from": "tank:p_out", "to": "pump:p_in",
 "flow": "ft_material", "kind": "process", "route": "orthogonal",
 "label": "2 mL/min", "status": "confirmed",
 "source": {"material": "m1", "locator": "§2.3 第1段"}}
```

| 字段 | 说明 |
|---|---|
| `from` / `to` | `node_id` 或 `node_id:port_id`；端口必须存在 |
| `flow` | 引用 `flow_types.id` |
| `kind` | `process` / `recirculation` / `feedback` / `bypass` / `waste` / `energy` / `signal` / `dependency` |
| `route` | `orthogonal`（默认）/ `straight` / `curve`；可用 `waypoints: [[x,y], …]` 强制路径 |
| `label` | 流量、状态或“是/否”等；短边上自动上移避免压线 |
| `status` | `confirmed` / `inferred` / `conflict` / `unknown`；冲突边橙色虚线加 `?`，未知边灰色点线、末端为空心点 |
| `alternatives` | 冲突/未知时的候选去向，每项含 `to` 与 `source` |
| `note` | 冲突或未知的人工确认说明 |
| `direction_check` | 设为 `false` 可跳过该边的方向校验，仅限有明确理由时 |

方向校验：在 `flow`/`route` 图中，若边从 rank 较大的节点指向 rank 较小的节点，且 `kind` 不是 `recirculation`/`feedback`/`bypass`/`dependency`，判为 `E_DIRECTION`。这是防止“材料流向箭头反向”的主要检查。

## 6. 步骤 `steps`（flow）

```json
{"id": "s3", "index": 3, "text": "反应器内生物处理",
 "node_id": "reactor", "status": "confirmed",
 "source": {"material": "m1", "locator": "§2.2 第1段"}}
```

`index` 保留原文编号（整数或字符串，如 `"3a"`）；整数编号应唯一且为 `1..n`，否则给出警告。步骤顺序与节点 rank 矛盾时判为 `E_STEP_ORDER`。

## 7. 阶段 `stages`（route）

```json
{"id": "st1", "name": "阶段一：载体制备", "goal": "比表面积≥200 m²/g",
 "methods": ["前驱体配制", "水热合成"], "inputs": ["硅源"], "outputs": ["载体粉末"],
 "milestone": true, "rank": 0,
 "source": {"material": "m1", "locator": "§3.1"}}
```

阶段按 `rank` 从左到右排列；`goal`、`inputs`、`outputs`、`methods` 显示在阶段带内；里程碑用 `kind: "milestone"` 的节点表示（菱形），阶段本身不再重复画菱形。阶段之间的依赖用 `kind: "dependency"` 的虚线边。

## 8. 图表 `chart`

```json
{"type": "bar", "title": "产率随温度变化",
 "x": {"label": "反应温度", "unit": "°C", "categories": ["80", "120", "160", "200"]},
 "y": {"label": "产率", "unit": "%", "min": 0, "max": 80},
 "value_labels": true, "grid": true, "legend_position": "top",
 "source_note": "数据来源：data.csv",
 "source_data": {"path": "/input/data.csv", "x_key": "temperature", "rows": [
   {"temperature": 80, "yield_A": 42.1, "yield_B": 38.5}]},
 "series": [
   {"id": "yield_A", "label": "催化剂 A", "color": "#0072B2",
    "source_column": "yield_A",
    "data": [{"x": 80, "y": 42.1}],
    "source": {"material": "m1", "locator": "data.csv 列 yield_A"}}]}
```

| 字段 | 说明 |
|---|---|
| `type` | `bar` / `line` / `scatter` |
| `x.categories` | 分类轴标签；数值 x 会按数值匹配到分类 |
| `y.min/max` | 可选；未给时按数据范围加 8% 余量 |
| `value_labels` | 是否在柱/点上方标数值 |
| `source_data` | 源数据表；`rows` 为对象数组，`x_key` 为 x 列名 |
| `series[].source_column` | 用于与 `source_data` 逐点核对；不一致判 `E_CHART_DATA` |
| `series[].data` | `[{x, y}]` 或 `[[x, y], …]`；`y` 必须是材料中的实际值 |

图表输出额外的 `<name>_data.csv`，列为 `x` + 各系列标签，用于复核数据映射。

## 9. 注释 `notes`

```json
{"id": "n1", "text": "橙色虚线表示两份材料记载冲突，需人工确认。", "status": "conflict"}
```

`status` 为 `confirmed` / `inferred` / `conflict` / `unknown`；渲染时分别加前缀 `[推断]`、`[冲突]`、`[未知]`，避免把推断写成事实。

## 10. 来源 `source`

```json
{"material": "m1", "locator": "p.4 Fig.2", "quote": "the effluent was recycled …"}
```

- `material`：`materials.id`。
- `locator`：页码、图号、表号、章节、段落或 CSV 列名，必须具体到可复查。
- `quote`：可选原文片段，用于人工核对；不要改写后当引文。
- 关键元素（`critical: true`）缺 `material` 或 `locator` 判 `E_PROVENANCE`。

## 11. 状态语义

| status | 含义 | 渲染 | 处理 |
|---|---|---|---|
| `confirmed` | 原文明确 | 实线/正常配色 | 可作为事实 |
| `inferred` | 由上下文推断 | 正常配色，注释标“推断” | 在 `uncertainty` 说明依据 |
| `conflict` | 两份材料矛盾 | 橙色虚线 + `?` | 列 `alternatives`，不得静默选定 |
| `unknown` | 材料未说明 | 灰色点线 + 空心点 + `?` | 不补连接，列入待确认 |

## 12. 最小合法示例

```json
{
  "schema_version": "1.0",
  "case_id": "demo",
  "diagram": {"kind": "flow", "title": "示例", "language": "zh"},
  "flow_types": [{"id": "ft1", "label": "物料", "line": "solid", "color": "#0072B2", "width": 2.2}],
  "nodes": [
    {"id": "a", "label": "步骤 A", "kind": "process", "rank": 0,
     "source": {"material": "m1", "locator": "p.1"}},
    {"id": "b", "label": "步骤 B", "kind": "process", "rank": 1,
     "source": {"material": "m1", "locator": "p.1"}}
  ],
  "edges": [{"id": "e1", "from": "a", "to": "b", "flow": "ft1",
             "source": {"material": "m1", "locator": "p.1"}}],
  "materials": [{"id": "m1", "path": "/input/paper.pdf", "role": "primary"}]
}
```

完整字段与默认值以 `scripts/sd_layout.py::normalize_scene` 为准；校验规则见 `scripts/sd_validate.py`。
