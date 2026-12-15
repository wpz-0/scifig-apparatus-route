# scifig 精简描述语言（.scifig）

`build_ir.py` 把 `.scifig` 编译成完整 IR JSON。目的：用 15–40 行写完一张图，少花 token、少出语法错。
每行一条语句；`#` 开头为注释；文字一律用双引号；`src` 的定位直接复制 `material.py find` 的输出。
文件名：运行时写在 `$WORK/<stem>.scifig`；随 Skill 分发的示例文件以 `.scifig.txt` 结尾（平台只接受常见文本扩展名），`run_case.py` / `build_ir.py` 两种后缀都识别。

## 1. 文件头

| 语句 | 说明 | 示例 |
|-|-|-|
| `case <id>` | case_id；省略时取 `--case` 文件里的 id | `case demo-01` |
| `type <t>` | `apparatus` / `flow` / `route` / `chart` / `edit` | `type route` |
| `title "<文>"` / `subtitle "<文>"` | 图题 / 副标题 | `title "常压反应装置"` |
| `direction lr\|tb` | 主流程方向，默认 `lr` | `direction tb` |
| `canvas <w>x<h> [dpi=300] [margin=70] [gapx=110] [gapy=70]` | 画布与间距 | `canvas 1800x1000 dpi=300` |
| `grid <c>x<r>` 或 `grid auto` | 网格布局；`auto` 按 rank 自动分配空格 | `grid auto` |
| `style k=v ...` | 覆盖样式（`label_size`、`title_size`、`line_width`…） | `style label_size=18` |
| `default_src "文件#定位" ["摘录"]` | 之后未写 `src` 的节点/边默认来源 | `default_src "paper.pdf#p.3"` |
| `stem <名>` | 输出文件名前缀 | `stem figure_route` |

## 2. 节点

```
node <id> <type> "<标签>" [at 列,行] [rank n] [row n] [step n] [w n] [h n]
     [attr "参数文字"] [note "支路/备注"] [missing "缺失说明"] [uncertain "不确定说明"]
     [src "文件#定位" ["逐字摘录"]]
```

- `type` 见 `style_spec.md` 图元表（化学、生物/组学、通用）。
- `label` 用材料原词；同类部件用编号或参数区分，否则校验器给出警告。
- `attr` 显示在标签下方的小字；`missing`/`uncertain` 必须同时写一条 `uncertain ... node <id>`。
- 示例：
  `node pump pump "计量泵" at 1,1 rank 1 step 1 w 90 h 90 ; attr "2 mL/min" ; src "paper.pdf#p.3 L13" "流速 2 mL/min"`

## 3. 连线

```
edge <id> <from> <to> [flow|data|control|reflux|link] ["标签"]
     [frac f=0.4 t=0.7] [port E->W] [side E] [straight] [src "文件#定位" ["摘录"]]
```

- `from`/`to` 必须是已定义节点；外部进出用 `source` / `waste` 节点显式表示。
- `frac` 把起止点沿节点边错开（0–1）；`port` 指定接口方向 `N/S/E/W`；`side` 指定绕行侧；`straight` 走直线。
- 示例：`edge e2 pump vessel flow "2 mL/min" ; frac f=0.5 t=0.4 ; src "paper.pdf#p.3 L13" "流速 2 mL/min"`

## 4. 步骤与阶段

```
step <n> <node> "步骤文字" [branch "A"] [src "文件#定位"]
phase <id> "阶段名" rank <n|a-b> [fill "#f5f3ff"]
```

- `step` 按正文顺序 1..n；并行支路同一编号加 `branch`。
- `phase` 的 `rank` 支持区间（`rank 1-3`），横向流程自动画成纵向泳道分区。

## 5. 数据图

```
chart bar|line "图标题" x "横轴名" y "纵轴名" [ylim 0,12]
series "系列名" [color "#2563eb"] [src "data.csv#r2-r4"]
point "横轴取值" <y> [sd <标准差>]
```

- 数据逐点照抄源数据；`series` 的 `src` 指向表格行；`sd` 有则填。
- `chart` 类型不需要节点；导出为 matplotlib 原生图 + PPTX 原生图表。

## 6. 图例与说明

```
legend auto                 # 默认: 按使用的连线类型生成
legend none
legend flow "物料流向" ; data "数据流转" ; control "控制/信号"
uncertain "说明" [node id] [edge id] [step n]
note "说明文字"
```

## 7. 编译与自检

```bash
python3 "$SKILL_DIR/scripts/build_ir.py" "$WORK/figure.scifig" --out "$WORK/ir.json" --case /input/case.json
python3 "$SKILL_DIR/scripts/validate_ir.py" "$WORK/ir.json" --case /input/case.json
```

编译错误形如 `build_ir: 第 12 行: edge 不认识的属性 't=0.35'`，按行号修正即可。也可以用 `--json` 规范化已有 IR（补 id、继承来源、补 case_id）。
