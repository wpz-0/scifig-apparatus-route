# 编辑任务规则

编辑任务的第一原则：**保留原件，只改要求改的对象，并证明其他对象没变**。

## 1. 两种编辑路径

### A. 本 Skill 生成的 SVG（含 `<metadata id="scidiag-scene">`）

优先用 `scene_ops` 修改场景后重渲染。脚本从 SVG 的 metadata 读回场景，应用操作，重新布局/渲染/校验/复核。优点：其余对象、数据、图层和样式由同一场景重建，不会因 XML 局部修改而错位。

```json
{
  "input_svg": "/input/draft.svg",
  "name": "draft_edited",
  "formats": "svg,pdf,png",
  "scene_ops": [
    {"op": "set_label", "target": "node-reactor", "text": "反应器 R-101"},
    {"op": "set_edge_label", "target": "e_feed", "text": "2.0 mL/min"},
    {"op": "set_axis_label", "axis": "y", "text": "收率"}
  ]
}
```

支持的 `scene_ops`：

| op | target | 参数 | 说明 |
|---|---|---|---|
| `set_label` | 节点 id | `text` | 改主标注 |
| `set_sublabel` | 节点 id | `text` | 改副标注 |
| `set_node_status` | 节点 id | `status` | 改状态（confirmed/inferred/conflict/unknown） |
| `set_edge_label` | 边 id | `text` | 改边标签 |
| `set_edge_status` | 边 id | `status` | 改边状态 |
| `reverse_edge` | 边 id | — | 交换 from/to（仅在原文确实要求反向时使用） |
| `set_step_text` | 步骤 id | `text` | 改步骤文字 |
| `remove_node` | 节点 id | — | 删除节点及其关联边 |
| `set_axis_label` | `axis` | `text` | 改图表 x/y 轴标签 |
| `set_series_value` | 系列 id | `x`, `y` | 改单个数据点（需同步源数据） |
| `set_series_label` | 系列 id | `text` | 改系列名 |

### B. 外部 SVG（无 metadata）

用对象级 `operations`，直接改 XML：

```json
{
  "input_svg": "/input/draft.svg",
  "output_svg": "/app/output/draft_edited.svg",
  "operations": [
    {"op": "set_text", "target": "#label-3", "text": "新标注"},
    {"op": "set_attr", "target": "#arrow-7", "attr": "marker-end", "value": "url(#arrow-reverse)"},
    {"op": "add_element", "parent": "#layer-edges", "xml": "<path id=\"edge-new\" d=\"M10,10 L20,20\" stroke=\"#0072B2\"/>"},
    {"op": "remove_element", "target": "#node-old"}
  ]
}
```

| op | 参数 | 说明 |
|---|---|---|
| `set_text` | `target`, `text` | 替换元素直接文本（不改子元素） |
| `set_attr` | `target`, `attr`, `value` | 设置/覆盖属性 |
| `remove_attr` | `target`, `attr` | 删除属性 |
| `add_class` | `target`, `class` | 追加 class |
| `add_element` | `parent`, `xml` | 在父元素末尾添加 SVG 片段 |
| `replace_element` | `target`, `xml` | 用片段替换目标 |
| `remove_element` | `target` | 删除目标 |
| `move_element` | `target`, `dx`, `dy` | 平移（追加 transform） |

`target` 支持 `#id`、`.class`、`#id .class`、`#id > .class`、`xpath://...`。

## 2. 保留性证明

`edit_report.json` 包含：

- `operations`：每个操作的目标与命中数量。
- `changed_paths`：前后逐元素“外壳”（标签、属性、直接文本、tail）发生变化的对象路径；祖先不会因后代变化被误判。
- `expected_paths`：操作目标；`unexpected_changes` 必须为空。
- `preserved_elements` / `total_elements_before/after`：未变化对象数与总数。
- `input_sha256` / `output_sha256`：原件与副本哈希。
- 图表编辑：对比编辑前后 `*_data.csv` 的 sha256，必须一致（除非明确改数据）。

若 `unexpected_changes` 非空，说明改动波及未授权对象；回退重做，不要直接交付。

## 3. 原件与副本

- 输入文件只读；输出写到 `/app/output` 或 `/app/output/edit`，文件名加 `_edited` 或按合约命名。
- 在 `result.json` 的 `changes` 中记录：改了哪个对象、从什么改成什么、依据哪份材料/哪条指令。
- 保留原件的图层、未改对象、样式和数据；不要重新排版整张图。

## 4. 外部 SVG 的预览与限制

- 外部 SVG 的 PDF/PNG 预览由 PyMuPDF 栅格化/转换生成；它不掌握原始字体嵌入信息，中文可能以回退字体渲染。
- 因此外部 SVG 的可编辑交付件是 SVG 本身；PDF/PNG 仅作预览，需在 `uncertainty` 中注明“外部 SVG 预览字体未验证”。
- 若外部 SVG 使用了滤镜、蒙版、外部图像或复杂字体，预览可能失真；以 SVG 在浏览器/Illustrator 中的显示为准，并在结果中说明。

## 5. 编辑自检

- [ ] 原件未被覆盖，副本路径正确。
- [ ] 只改了要求改的对象；`unexpected_changes` 为空。
- [ ] 未改对象的标签、位置、样式、数据与原件一致。
- [ ] 图表数据 CSV 哈希一致（或已按指令更新并记录）。
- [ ] 修改后重新导出 SVG/PDF/PNG，并通过 `verify`。
- [ ] `result.json` 记录了对象级变更和修改依据。
