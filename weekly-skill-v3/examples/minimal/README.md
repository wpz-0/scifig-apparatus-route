# 最小示例（明确标注为示例，不是正式案例）

本目录只演示接口与调用方式，不对应平台任何固定案例，也不构成正式答案。

## 输入

`scene.example.json`：一个固定床反应装置示例。

- 节点：管式炉 F-1、进料泵 P-1、固定床反应器 R-1、冷阱 C-1、在线气相色谱 GC-1、气相色谱 GC-2、接收瓶 V-1。
- 流型：物料（实线）、能量（橙色虚线）。
- 每个节点、边都带 `source`，指向同目录 `material.example.md` 的段落。
- 材料为自拟文本，仅用于演示 `source` 与调用方式，不是真实实验数据。

## 调用

```sh
python /skills/weekly-skill/scripts/scidiag.py example --out /app/work/example
```

等价于：

```sh
python /skills/weekly-skill/scripts/scidiag.py run \
  --scene examples/minimal/scene.example.json \
  --out /app/work/example --name example
```

## 输出（示例）

在 `/app/work/example` 下生成：

| 文件 | 说明 |
|---|---|
| `example.svg` | 分层可编辑源文件，含 `node-*`/`edge-*` 稳定 ID 与 `data-source` |
| `example.pdf` | 矢量 PDF，字体嵌入，中文可提取 |
| `example.png` | 300 dpi 预览 |
| `validation.json` | 结构/来源/方向/步骤校验结果 |
| `verify.json` | 导出后复核结果（SVG/PDF/PNG/预览一致性） |
| `scene.normalized.json` | 补齐默认值后的场景 |
| `render_manifest.json` | 画布、字体、后端、文件清单 |

示例检查目标为 `validation.ok = true`，`verify.counts.fail = 0`。

## 注意

- 示例中的材料路径 `examples/minimal/material.example.md` 指向示例原文，用于演示 `source` 字段；正式案例必须指向实际附件。
- 示例图上的文字、编号和流程均为演示用途，不代表任何真实工艺。
- 不要把示例输出当作平台案例结果提交；平台会使用自己的固定案例重新运行。
