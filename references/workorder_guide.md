# 工单解析指南：从 case 材料到 IR

## 1. 先读什么

1. `/input/case.json`：找 `case_id`、任务描述（常见键：`task`、`prompt`、`description`、`requirements`、`output_contract`）、材料清单（`inputs`/`materials`/`files`/`attachments`）。
2. `/input/task.md`：题目正文，含必须覆盖的要素。
3. 材料本体：PDF、CSV、SVG、PPTX。**按文件实际内容解析**，不要用领域标签去“补”内容。

## 2. 判定工单类型

| 材料主要在描述 | 判为 | 关键 IR |
|-|-|-|
| 部件清单、装配关系、接口、管路连接 | `apparatus` | `nodes`（带类型）+ `edges`（流向）+ 可选 `grid/pos` |
| 操作步骤、工艺流程、先后顺序、分流合流、循环 | `flow` | `steps` + `nodes`（带 `step`）+ `edges`（含 `reflux`） |
| 研究阶段、里程碑、方法手段、阶段依赖 | `route` | `phases` + `nodes`（带 `rank`、`milestone`）+ `edges` |
| 数据表、测量值、均值/误差 | `chart` | `chart.series[].data` + `source` |
| 现成 SVG/PPTX 要求修改某处 | `edit` | `edit_source.py` 的 ops |

一个案例可能同时要“装置图 + 技术路线”，以 task.md 明确要求的主体图为准；若要求两张，分别输出两个 IR（`output_stem` 不同），result.json 的 `main_result` 以主图为准，`artifacts` 列出全部。

## 3. 各类型的抽取清单

### apparatus（装置结构）
- [ ] 每个部件一行：名称、编号/规格、接口（进口/出口/上下左右）。
- [ ] 每条管路：起点部件、终点部件、流向、介质/流量（有则写 label）。
- [ ] 加热/搅拌/测温/控温等辅助单元：用 `control` 边连到被控部件。
- [ ] 回流、循环、回流冷凝：`reflux` 边，必须成对或写清方向。
- [ ] 原料/废料：用 `source`/`waste` 节点显式表示，不要画断头箭头。
- [ ] 空间关系：用 `grid` + `pos`（冷凝器在反应瓶上方、加热套在下方）。
- [ ] 同类部件（两个泵、两个瓶）：标签带编号，避免同标签。

### flow（步骤流程）
- [ ] 按正文出现顺序编号 1..n；编号与正文逐条可对照。
- [ ] 并行支路：同一 `n`，不同 `branch`，`edges` 体现分流/合流。
- [ ] 循环/返工/重做：`kind: "reflux"`，`label` 写触发条件（如“否：重新提取”）。
- [ ] 终止条件：判断节点用 `milestone`（菱形），出口边 `label` 写“是/否”。
- [ ] 每步的关键参数（温度、时间、转速）放 `attrs.value`，并附 `source`。

### route（技术路线）
- [ ] 阶段划分与顺序：`phases[]`，`rank` 0..k。
- [ ] 每阶段的研究内容：节点 `rank` 对应阶段；多节点同阶段按 `row` 排序。
- [ ] 里程碑：`type: "milestone"`，命名 M1/M2…。
- [ ] 阶段依赖：跨阶段边按阶段顺序连；未达标回路用 `reflux`。
- [ ] 输入/输出：阶段产出可写成节点 `attrs.value`。

### chart（数据图表）
- [ ] 系列名、每个点的 x/y/sd 逐点照抄；不得四舍五入或补点。
- [ ] 每个系列 `source.locator` 指到表格行或图注。
- [ ] 轴标签、单位与材料一致；`y_lim` 仅在材料明确时设置。

### edit（修改源图）
- [ ] 明确要改的元素（文字/颜色/位置/新增箭头或图例）。
- [ ] 先读源文件的 id/形状名，再写 ops；未命中的 op 不算成功。
- [ ] 其余元素一律保留，不重建整图。

## 4. 把抽取结果写成 IR 的顺序

1. 写顶层：`case_id`、`figure_type`、`title`、`direction`、`canvas`。
2. 写 `nodes`：先主链路，再辅助单元，再原料/废料。
3. 写 `edges`：按材料顺序逐条；每条补 `source`。
4. 写 `steps`/`phases`/`chart`。
5. 写 `uncertainties`：所有缺失/矛盾/推断项。
6. 用 `validate_ir.py` 校验，错误清零后渲染。

## 5. 常见错误对照

| 现象 | 根因 | 修正 |
|-|-|-|
| 部件名与材料不一致 | 凭记忆改写 | `label`/`quote` 改回原词 |
| 箭头反向 | 把“从 A 到 B”写反 | 交换 `from/to` |
| 多出一条连接 | 材料没说却补上 | 删除该边；确需表达则写进 `uncertainties` |
| 步骤编号跳号 | 漏掉材料中的步骤 | 补节点与 `steps` 条目 |
| 两个节点同标签 | 同类部件未区分 | 标签加编号/参数 |
| 图例颜色与线不一致 | 手动改了 `color` 未同步 | 删除自定义 `color`，或同时更新 `legend` |
