# IR（结构化中间表示）字段规范

IR 是一个 JSON 对象，是“材料 → 图”的唯一中间层。所有字段名区分大小写。

> 推荐先用精简描述语言写 `.scifig`（语法见 `scifig_dsl.md`），再由 `build_ir.py` 编译成符合本规范的 IR；本规范用于直接写 JSON 或核对编译结果。

## 顶层字段

| 字段 | 类型 | 必填 | 说明 |
|-|-|-|-|
| `case_id` | string | 是 | 原样使用 case.json 的 `case_id`（或 `id`） |
| `figure_type` | string | 是 | `apparatus` / `flow` / `route` / `chart` / `edit` |
| `title` | string | 建议有 | 图题，用材料原词 |
| `subtitle` | string | 否 | 副标题（材料名、条件摘要等） |
| `direction` | string | 否 | `lr`（自左向右，默认）或 `tb`（自上而下） |
| `canvas` | object | 否 | `width`、`height`（画布单位 px，按 96 px/in 导出）、`dpi`（默认 300）、`margin`、`gap_x`、`gap_y`；宽高会被自动扩展以容纳内容 |
| `grid` | object \| `"auto"` | 否 | `{"cols": n, "rows": m}` 配合节点 `pos` 做空间布局；`"auto"` 表示按 `rank` 自动填入空格 |
| `style` | object | 否 | 覆盖默认样式：`font`、`bg`、`text`、`line`、`muted`、`node_fill`、`node_stroke`、`title_size`、`label_size`、`small_size`、`line_width`、`palette[]`、`kinds{}`、`kind_labels{}` |
| `nodes` | array | 是（chart/edit 可空） | 实体列表，见下 |
| `edges` | array | 否 | 连接/流向列表，见下 |
| `steps` | array | flow/route 建议有 | 编号步骤列表，见下；节点未写 `step` 时，徽章取 `steps` 中绑定该节点的编号 |
| `phases` | array | route 建议有 | `[{id, label, rank \| rank_from+rank_to, fill?}]`；横向流程画成纵向泳道分区，纵向流程画成横向分区 |
| `legend` | array \| null | 否 | `[{key, label, color?, dash?}]`；省略则按使用的 kind 自动生成；设 `null` 则不画图例 |
| `chart` | object | chart 必填 | 见“图表” |
| `annotations` | array | 否 | `[{x, y, text, size?, anchor?}]` 自由注释（少用） |
| `notes` | array | 否 | 说明文字，写入 result.json |
| `uncertainties` | array | 否 | `[{node?, edge?, step?, text}]`，凡 `attrs.missing/uncertain` 的节点必须在此登记 |
| `output_stem` | string | 否 | 输出文件名前缀，默认 `figure` |

## nodes[]

| 字段 | 类型 | 必填 | 说明 |
|-|-|-|-|
| `id` | string | 是 | 唯一、可读、稳定（如 `reactor-1`） |
| `label` | string | 是 | 图上显示文字，用材料原词；同类部件加编号/参数区分 |
| `type` | string | 否 | 图元类型，默认 `generic`；可选：`vessel` 烧瓶、`beaker` 烧杯、`column` 柱、`pump` 泵、`valve` 阀、`heater` 加热、`condenser` 冷凝器、`sensor` 传感器、`filter` 过滤器、`mixer` 混合器、`tank` 储罐、`source` 原料、`waste` 废料、`instrument` 仪器、`milestone` 里程碑、`stage` 阶段框、`plate` 孔板、`generic` 通用框，以及生物/组学图元 `cellflask`、`tube`、`pipette`、`centrifuge`、`incubator`、`microscope`、`bioreactor`、`shaker`、`freezer`、`waterbath`、`gel`、`sequencer`、`computer`（形状见 `style_spec.md` 第 1 节） |
| `step` | int | 否 | 步骤编号徽章，须在 `steps[].n` 序列内 |
| `rank` | number | 否 | 层号（自动布局时作为锚点；route 类型对应阶段） |
| `row` | number | 否 | 同层内排序 |
| `pos` | [col,row] | 否 | 使用 `grid` 时所在单元格（0 起） |
| `span` | [cspan,rspan] | 否 | 单元格合并 |
| `x`,`y`,`w`,`h` | number | 否 | 直接指定左上角坐标与尺寸（px），给出后不再自动布局 |
| `label_size` | number | 否 | 单个节点标签字号 |
| `attrs` | object | 否 | `value`（参数文字，显示在标签下）、`note`、`symbol`（传感器符号）、`missing`/`uncertain`（缺失或不确定说明，必须登记到 `uncertainties`） |
| `source` | object | 是 | `{file, locator, quote}`：文件名、定位（页码/章节/表行）、逐字摘录 |

## edges[]

| 字段 | 类型 | 必填 | 说明 |
|-|-|-|-|
| `id` | string | 是 | 唯一 |
| `from` / `to` | string | 是 | 节点 id；外部进出请建 `source`/`waste` 节点，不允许 null |
| `kind` | string | 否 | `flow` 物料流向（实线蓝）、`data` 数据/信号（青）、`control` 控制/依赖（灰虚线）、`reflux` 回流/循环（红虚线，绕外侧）、`link` 关联（灰点线） |
| `label` | string | 否 | 箭头上的文字（流量、条件、“是/否”等） |
| `back` | bool | 否 | 与 `kind: reflux` 同义，表示同侧绕行 |
| `side` | `E`/`W`/`S`/`N` | 否 | 回流边绕行的一侧，默认 `E` |
| `from_port`/`to_port` | `N`/`S`/`E`/`W` | 否 | 指定出/入接口 |
| `from_frac`/`to_frac` | 0–1 | 否 | 同侧多条连线的错开位置 |
| `route` | `"straight"` | 否 | 直连（紧邻部件、套管内外） |
| `waypoints` | [[x,y],...] | 否 | 手动走线点 |
| `color`/`dash` | string | 否 | 覆盖颜色/线型 |
| `source` | object | 是 | `{file, locator, quote}` |

## steps[]

| 字段 | 类型 | 必填 | 说明 |
|-|-|-|-|
| `n` | int | 是 | 从 1 连续递增，不重复 |
| `node` | string | 否 | 绑定节点 id |
| `label` | string | 否 | 步骤文字（与正文可逐条对照） |
| `branch` | string | 否 | 并行支路标识；同一 `n` 可对应多个节点 |
| `source` | object | 否 | 自身来源；没有则继承所绑定节点的来源 |

## chart（仅 `figure_type: chart`）

| 字段 | 类型 | 说明 |
|-|-|-|
| `kind` | `"bar"` \| `"line"` | 图表类型 |
| `title` / `x_label` / `y_label` | string | 标题与轴标签 |
| `y_lim` | [min,max] | 可选，纵轴范围 |
| `series[]` | array | `{name, color?, source{file,locator,quote}, data[{x, y, sd?}]}` |
| `series[].data[]` | array | 逐点照抄源数据；`sd` 为误差棒，没有就省略 |

## 来源定位写法

- PDF：`{"file": "paper.pdf", "locator": "p.3 §2.2", "quote": "..."}`
- 表格/CSV：`{"file": "data.csv", "locator": "row 12, col C", "quote": "0.73"}`
- 任务说明：`{"file": "case.json", "locator": "task.requirements[2]", "quote": "..."}`
- 不要写“根据常识”“一般认为”这类无法复核的来源。
