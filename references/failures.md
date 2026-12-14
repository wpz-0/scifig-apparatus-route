# 失败清单与处置

按“输入 → IR → 渲染 → 导出 → 结果”的顺序列出已遇到过或可预见的问题、识别方法和处置。每条处置都要求把结果如实写进 `result.json`。

## A. 输入与来源

| # | 现象 | 识别 | 处置 |
|-|-|-|-|
| A1 | PDF 无文本层（扫描件） | `pdftotext` 输出为空或乱码 | 用 OCR（若提供）；否则依据 case 文本字段建 IR，`status=partial`，`uncertainties` 写“PDF 无文本层，以下实体无来源” |
| A2 | PDF 加密/损坏 | 解析抛异常 | 记录异常文本；若 case 提供文本摘要则用之，`status=partial` |
| A3 | 材料内部矛盾（同一接口两种接法、两个温度） | 两处 `quote` 冲突 | 画更明确的一处；另一处写入 `uncertainties`（含两处 locator）；`status=partial` |
| A4 | 部件参数缺失（只有名称没有规格） | `attrs` 无法填 | 节点 `attrs.missing: "规格未给出"`，登记 `uncertainties`；不填默认值 |
| A5 | 来源文件名与 case 清单不一致 | `validate_ir.py` 警告“来源文件未出现在 case 输入清单中” | 改为清单中的真实文件名；材料确实缺失时写进 `uncertainties` |
| A6 | 步骤顺序歧义（“随后”“同时”混用） | 无法确定先后 | 按正文出现顺序编号；可并行的用同一 `n` + `branch`；仍不确定的写入 `uncertainties` |

## B. IR 结构

| # | 现象 | 识别 | 处置 |
|-|-|-|-|
| B1 | 边引用了不存在的节点 | `validate_ir.py` 错误 | 补节点或删除边；外部进出用 `source`/`waste` 节点 |
| B2 | 断头箭头（`from`/`to` 为空） | 同上 | 同上 |
| B3 | 物料流向与步骤编号矛盾 | 错误“物料流向与步骤编号矛盾” | 核对正文顺序，修正 `from/to` 或步骤编号 |
| B4 | 回流边指向更晚步骤 | 错误“回流边指向了更晚的步骤” | 改为真正的上游节点，或改为 `flow` |
| B5 | 步骤编号跳号/重复 | 错误“步骤编号应从 1 连续递增” | 重新编号并同步 `nodes[].step` |
| B6 | 多个节点同标签 | 警告 | 标签加编号/参数 |
| B7 | 图例缺项 | 警告 | 删除自定义 `legend` 让其自动生成，或补齐 |
| B8 | 不确定项未登记 | 错误“标记了缺失/不确定参数, 但未登记到 uncertainties” | 补 `uncertainties` |

## C. 布局与图面

| # | 现象 | 识别 | 处置 |
|-|-|-|-|
| C1 | 节点重叠 | `layout.issues` 含 `node overlap` | 用 `grid`+`pos` 指定位置，或增大 `gap_x/gap_y` |
| C2 | 节点出画布 | `layout.issues` 含 `node out of canvas` | 增大 `canvas.width/height`（脚本也会自动扩展） |
| C3 | 连线穿过中间节点 | 肉眼查看 PNG | 回流边已自动绕外侧；其它连线用 `waypoints` 或调整 `pos` |
| C4 | 箭头重叠在同一点 | 肉眼查看 PNG | 给相关边设置不同的 `from_frac`/`to_frac` |
| C5 | 标签相互遮挡 | 肉眼查看 PNG；`_place_label` 已做避让 | 缩短 `label`、增大节点 `w`、调整 `pos` |
| C6 | 标签压住箭头 | 肉眼查看 PNG | 节点标签带底色会遮住线；改用 `route: "straight"` 的边从侧面出，或调整节点间距 |
| C7 | 里程碑文字超出菱形 | 肉眼查看 PNG | 缩短标签，或增大节点 `w/h` |
| C8 | 标题过宽 | `validate_ir.py` 警告 | 缩短标题或换行（标题支持 `\n`） |
| C9 | 阶段泳道互相叠压 | 多个 `phase` 画成横条且重叠 | 横向流程会自动画成纵向分区；确认各节点 `rank` 落在对应阶段的 `rank`（可写区间 `rank 1-3`）内 |
| C10 | 图例换行后出画布 | 图例第二行看不到 | 已改为从底部向上换行；仍超出时减少 `legend` 项或增大 `canvas.height` |
| C11 | 连线起点穿过节点下方标签 | 肉眼查看 PNG | 南向起点已自动下移到标签之下；仍穿过时改用 `port W->E`/`side` 从侧面出线 |
| C12 | 步骤徽章缺失 | 溯源表 `drawn: false` 的 step | 节点未写 `step` 时会回退用 `steps` 列表中绑定该节点的编号；确认 `step n <node>` 的节点 id 正确 |

## D. 导出

| # | 现象 | 识别 | 处置 |
|-|-|-|-|
| D1 | 没有 matplotlib | `scifig.py` 输出 `matplotlib export failed` | 保留 SVG；`status=partial`，`--reason` 写明；`check_export` 会报缺 PNG/PDF |
| D2 | 没有 python-pptx | 输出 `pptx export failed` | 同上；SVG 仍是可编辑源文件 |
| D3 | 没有中文字体 | `font.path` 为 `null` | SVG 仍生成；`uncertainties` 写“缺少中文字体，位图/PDF 中文可能为方框”；`--font not-found` |
| D4 | PDF 字体未嵌入 / Type3 | `check_export.py` 错误 | 重新运行 `scifig.py`（已设 `pdf.fonttype=42`）；仍失败则 `status=partial` 并记录 |
| D5 | PNG 无 DPI 信息或 < 300 | `check_export.py` 错误 | 脚本会用 Pillow 回写 dpi；若 Pillow 缺失，记录并 `status=partial` |
| D6 | PPTX 没有文本/形状 | `check_export.py` 警告/错误 | 确认 IR 有节点标签；chart 类型用原生图表，文本为空属正常，记录说明 |
| D7 | 导出超时（900 秒预算） | 渲染未结束 | 先保证 SVG 生成；减少 `--formats` 为 `svg,png`；记录降级 |
| D8 | 编辑后的 SVG 无法生成预览 | `preview_svg.py` 退出码 3 | 依次尝试 cairosvg / rsvg-convert / inkscape / 无头浏览器 / ImageMagick 均不可用；保留编辑后 SVG 与修改记录，如实写明无预览 |
| D9 | `.scifig` 编译失败 | `build_ir: 第 N 行: ...` | 按行号修正语法（引号未闭合、`frac` 写法、`src` 缺定位）；或改用 `--json` 规范化已有 IR |

## E. 结果文件

| # | 现象 | 识别 | 处置 |
|-|-|-|-|
| E1 | `output_contract` 有未映射字段 | `result.json.unmapped_contract_fields` 非空 | 若该字段确实对应某产物，调整 IR/产物命名使其可映射；否则保留 `null`，不编造 |
| E2 | `result.json` 写入失败 | 磁盘/权限错误 | 改写到 `/app/output` 根目录并记录 |
| E3 | 修改记录缺失 | `changes` 为空 | 用 `make_result.py log` 补记每次 IR/ops 修改 |
| E4 | 状态与实际不符 | 检查未通过却写 `complete` | 以 `checks.summary.errors` 为准：有错误必须 `partial` 或 `failed` |

## F. 预算与稳定性

| # | 现象 | 处置 |
|-|-|-|
| F1 | 请求接近 64 次 | 停止迭代，保留当前最佳产物，`status=partial`，写明剩余问题 |
| F2 | 渲染-修正超过 2 轮 | 进入结果生成，剩余问题写入 `uncertainties` |
| F3 | 同一 IR 重复运行结果不同 | 不应出现；若出现说明脚本被改动，记录版本号并重跑 |
| F4 | 重复运行时字体不同 | 记录实际 `font.path`，并在 `uncertainties` 说明环境差异 |
