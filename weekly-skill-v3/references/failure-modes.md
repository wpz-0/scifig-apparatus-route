# 失败模式与处置

按“先保存已有成果，再修复”的顺序处理。任何无法完成的项都要在 `result.json` 的 `status`、`uncertainty` 或 `limitations` 中写明，不要静默跳过。

| 现象 | 判定 | 处置 | 对交付的影响 |
|---|---|---|---|
| `case.json` 缺失或无法解析 | 输入缺失 | 停止依赖步骤，报告缺失文件与影响；不要猜测合约 | 无法生成合约字段；保留场景与图稿，`status: partial` |
| `output_contract` 字段无法映射 | 合约不匹配 | 运行 `result` 查看 `unfilled_required`，按语义手工补齐；细节写 `result.extra.json` | 必填字段补齐后可交付；否则 `partial` |
| 附件缺失/无法打开 | 材料缺失 | 记录缺失文件与期望内容；不要用通用知识补造 | 相关元素标 `unknown` 或省略；`status: partial` |
| PDF 文字层缺失/乱码 | 解析失败 | 用页图 + OCR；OCR 结果与页图核对；仍无法确认的标 `unknown` | 数值/标注可能不完整；在 `uncertainty` 说明 |
| 中文字体缺失 | 环境限制 | `probe` 找覆盖 CJK 的字体；都没有时用回退字体并在结果注明；不要交付方框图 | 中文可能显示异常；`status: partial` |
| matplotlib 缺失 | 导出受限 | 用 PyMuPDF 从 SVG 转 PDF/PNG；记录 backend 与字体限制 | PDF/PNG 质量下降；SVG 仍可编辑 |
| PyMuPDF 缺失 | 复核受限 | 保留 SVG/PNG；PDF 检查标“未核验” | 无法验证字体嵌入；`limitations` 说明 |
| 画布太小/内容越界 | 布局失败 | 增大 `canvas` 或改 `auto: true`；减少节点/拆图；重跑 | 修复后可交付 |
| 节点重叠/边穿节点 | 布局警告 | 调整 `rank/order/pos`、边 `waypoints` 或 `route`；重跑 | 不修复会降低可读性；`warn` 需说明 |
| 文字溢出 | 排版警告 | 缩短标签、增大节点、减小字号（≥9 px）或换行 | 严重时 `partial` |
| 端口信息冲突 | 材料冲突 | 画 `conflict` 边 + `alternatives` + 脚注；不要选定 | 图上以 `?` 标示；`uncertainty` 列出 |
| 连接未说明 | 材料未知 | 不画确定边；需要时画 `unknown` 灰点线 | 不影响其他部分；列入待确认 |
| 图表数值与源表不一致 | 数据错误 | 以源表为准修正 `series.data`；无法确认时标 `unknown` 并省略该点 | 修正后重跑；否则 `partial` |
| 箭头方向与 rank 相反 | 语义错误 | 检查原文；若确实回流，改 `kind: recirculation/feedback`；否则改 from/to | 修正后重跑 |
| 步骤编号重复/不连续 | 语义错误 | 保留原文编号；重复时核对是否两条不同步骤；不连续时确认是否分支编号 | 修正后重跑 |
| 图例缺少流型 | 一致性错误 | 在 `flow_types` 声明该流型，或改边使用已声明流型 | 修正后重跑 |
| 渲染中途异常 | 运行失败 | 保留 `scene.json`、`validation.json`、已生成的 SVG；记录异常与堆栈 | `status: partial`，列明已完成/未完成 |
| 预算不足（请求/时间） | 资源限制 | 先保存场景 + SVG，再补 PDF/PNG；最后写 result；不要反复重排 | 可能缺少复核记录；如实说明 |
| 外部 SVG 预览字体异常 | 工具限制 | 以 SVG 为可编辑交付件；PDF/PNG 标“预览字体未验证” | 不影响 SVG 编辑；`limitations` 说明 |
| 编辑波及未授权对象 | 编辑错误 | 回退副本，缩小操作范围；检查 `unexpected_changes` | 修正后重跑；否则不交付 |

## 部分完成的写法

```json
{
  "status": "partial",
  "uncertainty": [
    {"id": "e4", "status": "conflict", "note": "V-3 出口去向两份材料矛盾"},
    {"id": "sensor", "status": "unknown", "note": "测点未说明"}
  ],
  "limitations": [
    "外部 SVG 预览由 PyMuPDF 生成，PDF 字体嵌入未验证",
    "OCR 对第 3 页上标识别不确定，相关数值标 unknown"
  ]
}
```

`status` 取值：`completed`（合约要求全部完成且校验通过）、`partial`（有未完成/未核验项）、`failed`（核心图稿无法生成）。不要把 `partial` 写成 `completed`。
