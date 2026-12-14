# 实验装置与技术路线绘图 Skill · 2.0.0

从原始材料追踪到每个图元。可由 Agent 加载 [SKILL.md](SKILL.md)，也可用 Python 单独复跑图稿。适合设备连接、监测信号、分支流程、阶段路线、基于原始列的图表和已有 SVG 的定点修订。用 [接口说明](references/plan.md) 改图，用 [复核表](references/review.md) 检查结果。

## 最小调用示例

以下为**虚构的接口示例**。原文见 [task.md](examples/input/task.md)，要求和数据都不属于正式测试。示例中 T1 供水，经 P1 到 F1 后分流，净水进 T2，旁路返回 T1。G1 和 D1 之间只传递读数。完整 [plan.json](examples/plan.json) 演示如何指定物料、端口、反馈及独立预期路径。

在本目录中运行，输入、工作和输出目录相互分开。以 Python 3.10+ 为目标。基础 SVG 和回归检查只使用标准库。完整浏览器导出可在有网络的本地环境按下列命令配置，平台上直接复用已装工具。

```sh
python3 -m pip install "playwright>=1.42,<2" "Pillow>=10" "PyMuPDF>=1.23" "lxml>=5"
python3 -m playwright install chromium
```

若已有可用 Chrome/Chromium，可设环境变量 FIG_CHROME 为完整可执行文件路径。安装系统可用的中文字体，例如 Noto Sans CJK SC。脚本不自动下载资源。没有浏览器时可用 Inkscape、rsvg-convert 或 CairoSVG 渲染，缺少 PyMuPDF 时可用 Poppler 部分核验。字体、OCR 引擎、原生 Office 与渲染工具来自本机环境。图元、布局、核查脚本和示例随本版本提供，不要求作者个人文件。Windows 实测采用 Python 3.14、Playwright 1.66、Chrome 158 与 PyMuPDF 1.28。

```sh
python3 scripts/selftest.py
python3 scripts/run.py inspect --input examples/input --work demo/work
python3 scripts/run.py build examples/plan.json --input examples/input --work demo/work --out demo/out
```

build 首次返回 2 并提示 review pending。打开 demo/work/proof.png、pdf-proof.png 和 demo/out 下的成品，回看原文。以下为**示例复核命令**，实际工作请改成真实观察，无法确认的内容用 --limit 记录。

```sh
python3 scripts/run.py review --input examples/input --work demo/work --out demo/out \
  --evidence "示例第 2 行的净水口通往 T2，旁路返回 T1，第 3 行的 G1 到 D1 只传输读数" \
  --proof "示例中回流箭头朝 T1，信号线朝 D1，检查了中文和图例"
```

**示意输出节选**，仅说明接口。

```json
{"case_id":"example-only-water","editable_source":"figure.svg","exports":["figure.png","figure.pdf"],"flow_summary":"T1 → P1 → F1，F1 净水口 → T2，旁路 → T1。G1 → D1 为读数。"}
```

| 文件 | 用途 |
|---|---|
| figure.svg | 分组矢量主图，标签仍为 text，连接和图例可单独编辑 |
| figure.png / figure.pdf | 按相同 SVG 生成的高分辨率位图和 PDF，可回读尺寸与字体 |
| plan.json / history.json | 复跑参数、输入版本、每轮修改理由和文件哈希 |
| audit.json | 证据、元素索引、路径或数据列、编辑差异、实际渲染记录 |
| result.json | 原 case_id、合同字段、主结果、产物、状态、复核和限制 |

## 如何比较改动

1. 将示例复制到工作区。保持输入、字体、画布和渲染器不变，先运行原 plan，再只互换边 a 的 src 和 dst。比较两份 issues，第二份应报告缺失或反向的 T1 → P1，仍可保留草稿检查。这展示了独立路径约束能发现几何上可绘制的错误。若预期路径也抄反，算法无法识别。
2. `scripts/selftest.py` 从真实示例数据结构生成单项故障，覆盖引文、反接、漏边、来源、重叠、误改、原始列、误差截断、嵌套合同及复跑稳定性。执行结果为各探针的实际断言，任何失败均中止。无需运行正式案例。
3. 比较工作流程时使用相同输入与条件，分别记录缺失关系、错误方向、无法定位的对象、预览失败、修改轮次和实际用时。run_seconds 仅为当次脚本时间。平台对照与正式成绩由独立评测生成。

## 方法与维护

脚本位于 scripts。materials 读文件并验证证据，diagram 和 routing 将端口约束转为折线，vector 的 STYLE 和 SYMBOLS 管理图例与符号。charts 读真实列，revise 在保留未改树结构的前提下修改 SVG，export 负责同源导出和预览检测，run 负责汇总与复核。改图元后先运行 selftest，再按示例导出。改字段时同步更新接口说明和用例。提交问题时附最小去敏输入、Python 版本、渲染器、issues 与复现命令。

本工具不推断实验方案是否可行，不拟合数据，不自动判定科研语义。复杂剖面和多面板图需基于原件构建 custom SVG。自动排版适于规模适中的关系图，长标签、密集交叉与图元内部接口仍需人工或 Agent 调整。源图修订支持静态自足 SVG。含活动内容和外部引用的图稿需先在可信环境中检查并处理。栅格底图无法恢复丢失的图层。详见复核表。
