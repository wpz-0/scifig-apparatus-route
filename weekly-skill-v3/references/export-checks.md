# 导出与检查规范

## 1. 交付格式

| 格式 | 生成方式 | 用途 | 关键检查 |
|---|---|---|---|
| SVG | 本 Skill 直接生成 | 可编辑源文件：分层、对象可单独选择、文字可改 | viewBox、图层、稳定 ID、`data-source`、无整幅位图 |
| PDF | matplotlib（Type42 字体嵌入） | 汇报/投稿预览、矢量打印 | 页尺寸、字体嵌入、中文文本可提取、与 PNG 结构一致 |
| PNG | matplotlib 300 dpi | 快速预览、嵌入文档 | 像素尺寸、DPI、非空、边缘无裁切 |
| CSV | 图表数据映射 | 复核数值 | 行数、列名、与 `source_data` 一致 |

文件命名：默认 `<case_id>.svg/pdf/png`、`<case_id>_data.csv`。合约指定文件名或子目录时，用 `--name` 控制主名，再复制/改名到合约路径，并在 `result.json` 写实际相对路径。

## 2. SVG 检查

- 根元素为 `<svg>`，`width`/`height` 与 `viewBox` 一致，单位为 px。
- 图层：`layer-canvas`、`layer-title`、`layer-stages`、`layer-edges`、`layer-nodes`、`layer-legend`、`layer-notes`；图表另有 `#chart`。
- 每个节点组 `id="node-<id>"`、每条边组 `id="edge-<id>"`、每个端口 `id="port-<node>-<port>"`。
- 关键组带 `data-source="材料ID | 定位"`；状态带 `data-status`，便于人工抽查。
- 文字必须是 `<text>`，不能转成路径；字体族写入 `<style>`，优先 probe 找到的 CJK 字体，后备 `Noto Sans CJK SC`/`Microsoft YaHei`/`SimHei`。
- 不得用 `<image href="data:image/...">` 包整幅图；栅格只能作为局部插图并注明来源。

## 3. PDF 检查

- 页数应为 1；页尺寸 = 画布 px × 0.75 pt（例如 1200×760 px → 900×570 pt），允许 ±2.5 pt。
- 字体必须嵌入：`fitz` 的 `get_page_fonts()` 列出字体，`extract_font(xref)` 返回非空缓冲。matplotlib 需设 `pdf.fonttype = 42`（Type42/Type0），避免 Type3 导致文本不可提取。
- 中文文本可提取：`page.get_text()` 应包含 CJK 字符（场景含中文时）。控制台显示乱码不等于 PDF 乱码，需用 UTF-8 输出核对。
- 用 `page.get_pixmap(dpi=150)` 栅格化，与同目录 PNG 缩放后比较平均绝对差；阈值 8（0–255），超过说明两者布局不一致或字体替换。
- 画布、边距、文字不得被裁切；页边应为背景色。

## 4. PNG 检查

- 尺寸 = 画布 px × dpi/96（默认 300 dpi → 3.125 倍），允许 ±2 px。
- `PIL` 读取的 `dpi` 信息应约为设定值；灰度标准差 > 5 说明非空白。
- 四条边 2 px 区域的均值应接近背景色；差异过大说明内容贴边或被裁切。
- 目视检查中文缺字（方框/豆腐块）、文字溢出、箭头压字、图例遮挡。

## 5. verify.json 的解读

`verify.json` 的 `checks` 每项含 `name/status/detail`：

- `pass`：通过。
- `warn`：需要人工判断（如字体族未写入 style、预览差异略大、外部 SVG 字体未验证）。
- `fail`：必须修复（文件缺失、PDF 字体未嵌入、关键 ID 缺失、数据 CSV 缺失、场景校验失败等）。

`ok` 为所有 check 无 fail；有 warn 时仍可交付，但需在 `result.json` 的 `uncertainty` 或 `limitations` 说明。不要只看 `ok`，要逐条看 `failed` 和 `warn`。

## 6. 导出参数建议

- 画布：装置图/流程图 1600×900 或按合约；图表 1200×760；技术路线图 1800×900。
- DPI：PNG 300（印刷/汇报）；仅屏幕预览可用 150，但需在结果中注明。
- 字体：中文优先 Noto Sans CJK SC / Source Han Sans SC / Microsoft YaHei / SimHei；英文可共用同一字体，避免混排缺字。
- 颜色：文本与背景对比度 ≥ 4.5:1；流程配色使用色盲友好调色板；冲突用橙色 `#C77700`，未知用灰色 `#8A8A8A`，不要用红色同时表示“废料”和“冲突”。

## 7. 复核记录

在 `result.json` 中记录：

```json
"checks": {
  "validation": {"ok": true, "counts": {"errors": 0, "warnings": 1}},
  "verify": {"ok": true, "counts": {"pass": 20, "warn": 0, "fail": 0}, "failed": []}
}
```

未核验的项目（如外部 SVG 的字体嵌入、OCR 置信度、合约未要求的格式）写入 `limitations`，不要用“文件存在”代替“检查通过”。
