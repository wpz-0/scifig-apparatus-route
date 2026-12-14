# plan.json 接口 2.0

UTF-8 JSON，一个工单一份。完整可运行例子见 [循环水示例](../examples/plan.json)。下列仅是语法片段，内容和键名应随材料变化。脚本不调用模型，不从标题猜关系。

## 共用字段

```json
{
 "mode":"graph", "title":"图名", "caption":"图的独立说明、范围、关键方向、符号与单位。",
 "refs":{
   "M":{"file":"methods.pdf","page":4,"loc":"印刷页 121，图 2b 右侧","visual":"经查看该区域所见的形状、位置和箭头端点"},
   "T":{"file":"task.md","loc":"第 3 至 4 行","lines":[3,4],"quote":"原材料中的短引文"}
 },
 "stem":"figure","dpi":300,
 "answers":{}, "uncertainties":[], "required_ids":[],
 "change":"依据原材料建立第一版"
}
```

- `file` 相对输入目录，支持子目录。`refs` 为键到证据的字典。对象用 `ref:"T"` 或 `ref:["M","T"]` 引用。区分工单的绘图指令与原材料中的科学证据。即便图注精确匹配，也需判断其是否支持箭头、介质或阶段。版本用文件 SHA-256 锁定，另有 DOI、修订号时可保留在来源中。
- 文本用 `quote`，可用从 1 起算的闭区间 `lines` 缩小范围。PDF 用从 1 起算的文件页 `page`，`loc` 写段落、图表或面板。PDF 原图和扫描件据实际观察填 `visual`，保留定位和限制。SVG 可用 `element` 精确到唯一 id。引用校验按 Unicode NFKC 和去空白比对。核对上标、负号、量纲与原文，错字不可借归一化掩盖。不能定位时不填假引文。
- `mm` 是目标导出宽度，等比缩放，默认采用 SVG 宽度，1 CSS px 按 1/96 in。`dpi` 是 PNG 物理分辨率，像素宽度为 round(mm × dpi / 25.4)。`min_pt` 默认 8，依据工单调整。`canvas:[W,H]` 为 graph/chart 的用户坐标系。若要求物理源图尺寸，确保源图宽高与目标一致，必要时使用 custom 设置 mm 和 viewBox。`font` 为 SVG 字体栈。`stem` 不含扩展名与目录。若要求不同文件名，按原合同命名并同步索引。
- `answers` 填工单特有字段的实际值，包含指定层级及类型，直接放入 result.json 顶层。默认键包括 case_id、status、main_result、editable_source、exports、artifacts、sources、element_map、data_mapping、checks、changes、uncertainties、review、issues。不要在 answers 中替换 artifacts、review、issues 等审计字段，若合同对这些字段有另一种定义，复核后在独立的最终转换中做映射并保留原始 audit.json。`required_ids` 校验元素索引里必须覆盖的对象。`uncertainties` 写明对象、原因、影响及处理，影响交付的缺口还须写入 `unresolved`。仅在有真实记录时填写 `manual_confirmation`。
- 一张图有多个面板可共用 groups。要求多张独立图时分别指定 `--work`、`--out` 到独立工作子目录，逐张 build 和 review。把交付件按图名归档到最终目录，汇总一个符合原合同的 result.json，保留每张图的证据和实际状态。不要用最后一次运行覆盖其他图。

## graph　结构与路线

```json
{
 "nodes":[
   {"id":"A","label":"入口","detail":"原文条件","at":[0,0],"step":"1","ref":"T"},
   {"id":"B","label":"泵 P1","symbol":"pump","at":[1,0],"ref":"T"}
 ],
 "edges":[{"id":"pipe","src":"A:E","dst":"B:W","kind":"flow","label":"水","ref":"T"}],
 "paths":[["A","B"]],"forbid":[["B","A"]],
 "legend":{"flow":"水流方向"}
}
```

节点、边、阶段 id 全图唯一，建议字母开头，不含冒号，避开图层 id。自然层次布局默认从左到右，可选 `vertical:true`。有明确位置或多条循环边时给所有节点显式坐标。`at:[列,行]` 从 0 起，可用小数。中心为 (148 + 306列,161 + 166行)，`pitch:[306,166]` 可改间距。`xy:[x,y]` 直接指定中心，`size:[206,90]` 改外框。增加字号前先留足空间。`label` 换行用 \n，`detail` 放条件、参数、方法或交付物，`step` 沿用材料编号或明确标识的阅读序号，`font_size/detail_size` 默认 18/15。`color/fill` 为描边和浅底。`symbol` 可取 tank、valve、pump、column、filter、sensor、vessel、split、detector、heater、sample、milestone、decision、document、waste。省略则直接排文字。自绘符号设 `symbol:"custom"` 和 52×52 坐标下的 SVG path `glyph`。
 
`panels:[{"id":"stage1","box":[20,78,260,210],"label":"阶段名","ref":"T"}]` 建立阶段区，box 为左、上、宽、高。标题在上方 25 px，勿与步骤徽标重叠。底部留 68 px 图例区。按阶段目标、输入、方法、输出、下一阶段依赖组织，颜色不代替箭头。

端点为 `id[:N|E|S|W[:分数]]`，分数按从左到右或从上到下计，默认 0.5。多出口用 `P:E:0.28` 和 `P:E:0.72`。只有实际共用同一管口才给后续边 `shared:true`。中心线在边框间连接，遇障碍按距离、转弯和交叉代价找折线路径。`via:[[x1,y1],[x2,y2]]` 手工指定中间拐点，`via:[]` 表示直连。`label_at:[x,y]` 固定标签中心。`paths` 的相邻项须有直接有向边，`forbid` 检查明确禁止的有向边，不对传递关系作推断。

| kind | 图面表达 |
|---|---|
| flow / step | 青绿物料箭头 / 深色顺序箭头 |
| data / control / heat | 蓝短虚线 / 紫点划线 / 橙点线，各有箭头 |
| return | 橙长虚线，显式写回流或反馈条件 |
| link | 只有物理连接，无方向 |
| inhibit | 末端 T 形阻断符，仅在来源支持时用 |
| possible | 点线加不确定标签，仅在任务允许展示假说时用 |

`lang:"en"` 切换默认图例。优先用 `legend` 按实际介质重命名。不要把不同物料都解释为同一物质。复杂路径、层级嵌套与真实装置外形用 custom。

## edit　保留原 SVG

```json
{
 "mode":"edit","file":"source.svg",
 "refs":{"old":{"file":"source.svg","loc":"#signal","element":"signal"},
         "req":{"file":"task.md","loc":"L3","quote":"改为蓝色虚线"}},
 "ops":[{"id":"signal","expect":{"stroke":"#333"},"set":{"stroke":"#215489","stroke-dasharray":"6 4"},
         "reason":"依工单区分信息线","ref":["old","req"]}]
}
```

补全共用 caption 等字段。每个 op 必须有唯一 id 或用 `match` 完全匹配唯一的 text/tspan 叶节点。`was` 校验旧文字，`text` 设新文字，`expect` 校验旧属性，`set` 改属性，值 null 删除。行内样式优先时用 `style:{"fill":"#142f43"}`。`move:[dx,dy]` 在原变换外平移，留意父坐标系。`add` 为带独立 id 的子 SVG 片段，父对象可为 `@root`。所有选择器基于原树。`remove:true` 仅用于指定删除，复查其他对象引用。原稿不用改的内容可用 elements 登记关键对象的来源。原稿无 id 且目标为复杂路径时，先在工作副本中精确定位并保存索引差异，采用 custom 并另附对照记录。

检查未授权修改的子树、属性、文字和顺序，逐项留旧值新值、结构哈希和原件哈希。命名空间前缀、引号和空白序列化可能变化。样式级联、共享 defs 和箭头引用可能改变其他可见对象，检查前后图像的变化范围。保留可编辑文字、图层、标记、viewBox 与坐标变换。

## custom　自定义分层图稿

在 work 生成自足 SVG，根节点含 xmlns、width、height、viewBox。`mode:"custom", file:"drawing.svg"` 相对 **work**，refs 仍相对输入目录。`elements:[{"id":"port01","ref":"M","role":"出口","relation":"原文描述"}]` 以 SVG 真实 id 建立索引。每个关键轮廓、箭头和数据标记都有独立 id，按设备、连接、标签、图例分 g，箭头与文字分别可编辑。可直接复用 scripts/vector.py 的 svg、layer、group、path、label、connector 辅助函数。图中使用标准 SVG 命名空间与 text，避免脚本和外链。自定义科学关系须自行核对。将复跑脚本随结果保留。

## chart　源表直接绘图

```json
{
 "mode":"chart","type":"line","file":"measurements.csv",
 "x":"t","xlabel":"时间 (s)","ylabel":"读数 (V)",
 "series":[{"y":"voltage","error":"sd","label":"电压 ± SD","ref":"T"}]
}
```

UTF-8 CSV/TSV 首行为字段，1 至 4 组系列。line 与 scatter 用原始数值横轴，bar 用类别并保留零基线。error 只用于材料明示的对称误差列，说明 SD、SE 或区间含义。不补零、不隐式排序，异常记录需核对。点号 `s1-r2` 表示第一系列第二条数据记录，审计含原始字符串、列号对应的字段名、坐标与文件哈希。`ylim:[min,max]` 必须包含数据和误差范围。若有不等距时间、缺失区间、非对称误差、多个表或要求原生图表，按原合同制作，使用原表与转换脚本逐项追溯。
