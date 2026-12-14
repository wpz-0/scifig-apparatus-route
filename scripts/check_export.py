#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_export.py — 导出件体检: 格式、尺寸、分辨率、字体嵌入、图层、配色可读性。

用法:
  python3 check_export.py --dir outdir --ir ir.json [--stem figure] [--out check.json] [--strict]
检查项:
  SVG   可解析; 图层分组 (canvas/grid/apparatus/flows/labels/legend/title); data-node-id 可追溯;
        font-family 已声明; 所有 IR 节点 id 都出现在 SVG 中
  PNG   文件头尺寸; pHYs DPI; 宽高与画布×DPI/96 一致
  PDF   页数; MediaBox 尺寸; 字体嵌入 (FontFile/FontFile2/FontFile3), 禁止 Type3
  PPTX  zip 结构; 幻灯片数; 形状数; 文本框数; 字体名
  配色  文字/背景对比度 ≥ 4.5, 流向线/背景对比度 ≥ 3
输出 JSON 报告, 退出码 0 表示无错误。
"""
import argparse
import json
import os
import re
import struct
import sys
import xml.etree.ElementTree as ET
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from scifig import contrast, hex_to_rgb, DEFAULT_STYLE
except Exception:  # 兜底实现
    DEFAULT_STYLE = {"bg": "#ffffff", "text": "#1f2937",
                     "kinds": {"flow": {"color": "#2563eb"}, "data": {"color": "#0891b2"},
                               "control": {"color": "#6b7280"}, "reflux": {"color": "#dc2626"},
                               "link": {"color": "#4b5563"}}}

    def hex_to_rgb(c):
        h = c.lstrip("#")
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))

    def contrast(a, b):
        def lum(c):
            def f(v):
                v /= 255.0
                return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
            r, g, b = hex_to_rgb(c)
            return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)
        la, lb = lum(a), lum(b)
        return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


LAYERS = ["canvas", "grid", "apparatus", "flows", "labels", "legend", "title", "annotations"]


def check_svg(path, ir):
    rep = {"path": path, "ok": False, "errors": [], "warnings": []}
    try:
        raw = open(path, encoding="utf-8").read()
        root = ET.fromstring(raw)
    except Exception as e:
        rep["errors"].append(f"SVG 解析失败: {e}")
        return rep
    ns = {"s": "http://www.w3.org/2000/svg"}
    groups = {g.get("data-layer") for g in root.findall("s:g", ns) if g.get("data-layer")}
    rep["layers"] = sorted(x for x in groups if x)
    missing = [l for l in LAYERS if l in ("apparatus", "flows", "labels") and l not in groups]
    if ir.get("figure_type") != "chart" and missing:
        rep["warnings"].append(f"缺少图层: {missing}")
    ids = {n["id"] for n in ir.get("nodes", [])}
    present = set(re.findall(r'data-node-id="([^"]+)"', raw))
    not_found = sorted(ids - present)
    if not_found:
        rep["errors"].append(f"SVG 中找不到节点: {not_found}")
    rep["nodes_traced"] = len(ids & present)
    eids = {e["id"] for e in ir.get("edges", [])}
    epresent = set(re.findall(r'data-edge-id="([^"]+)"', raw))
    rep["edges_traced"] = len(eids & epresent)
    if eids - epresent:
        rep["errors"].append(f"SVG 中找不到连线: {sorted(eids - epresent)}")
    steps = {s["n"] for s in ir.get("steps", []) if s.get("node")}
    spresent = set(re.findall(r'data-step="([^"]+)"', raw))
    rep["steps_traced"] = len(steps & {int(x) for x in spresent if x.isdigit()})
    rep["has_ir_metadata"] = 'id="scifig-ir"' in raw
    if not rep["has_ir_metadata"] and ir.get("figure_type") != "chart":
        rep["warnings"].append("SVG 未内嵌 IR 元数据(非本工具生成或被破坏)")
    rep["text_elements"] = len(root.findall(".//s:text", ns))
    fam = root.get("font-family", "")
    rep["font_family"] = fam
    if not fam and ir.get("figure_type") != "chart":
        rep["warnings"].append("SVG 根元素未声明 font-family")
    rep["bytes"] = os.path.getsize(path)
    rep["ok"] = not rep["errors"]
    return rep


def _png_info(path):
    with open(path, "rb") as f:
        data = f.read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    w, h = struct.unpack(">II", data[16:24])
    dpi = None
    i = 8
    while i + 8 <= len(data):
        ln, typ = struct.unpack(">I4s", data[i:i + 8])
        if typ == b"pHYs":
            x, y, unit = struct.unpack(">IIB", data[i + 8:i + 17])
            if unit == 1:
                dpi = round(x * 0.0254)
        i += 12 + ln
    return {"width": w, "height": h, "dpi": dpi}


def check_png(path, ir):
    rep = {"path": path, "ok": False, "errors": [], "warnings": []}
    info = _png_info(path)
    if not info:
        rep["errors"].append("不是有效 PNG")
        return rep
    rep.update(info)
    canvas = ir.get("canvas", {})
    exp_w = float(canvas.get("width", 0)) * canvas.get("dpi", 300) / 96
    if canvas.get("width") and ir.get("figure_type") != "chart" and abs(info["width"] - exp_w) > 2:
        rep["warnings"].append(f"宽度 {info['width']} 与 画布×DPI/96={exp_w:.0f} 不一致")
    if info["dpi"] is None:
        rep["errors"].append("PNG 缺少 pHYs 物理分辨率信息")
    elif info["dpi"] < 300:
        rep["errors"].append(f"PNG DPI={info['dpi']} 低于 300")
    if min(info["width"], info["height"]) < 1200:
        rep["warnings"].append("PNG 短边 < 1200 px")
    rep["bytes"] = os.path.getsize(path)
    rep["ok"] = not rep["errors"]
    return rep


def check_pdf(path, ir):
    rep = {"path": path, "ok": False, "errors": [], "warnings": []}
    data = open(path, "rb").read()
    if not data.startswith(b"%PDF-"):
        rep["errors"].append("不是有效 PDF")
        return rep
    rep["pages"] = len(re.findall(rb"/Type\s*/Page[^s]", data))
    m = re.search(rb"/MediaBox\s*\[\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", data)
    if m:
        w, h = float(m.group(3)) - float(m.group(1)), float(m.group(4)) - float(m.group(2))
        rep["page_pt"] = [round(w, 1), round(h, 1)]
        rep["page_mm"] = [round(w * 25.4 / 72, 1), round(h * 25.4 / 72, 1)]
    fonts = sorted(set(x.decode("latin-1") for x in re.findall(rb"/BaseFont\s*/([A-Za-z0-9+\-_,]+)", data)))
    rep["fonts"] = fonts
    embedded = bool(re.search(rb"/FontFile[23]?", data))
    rep["fonts_embedded"] = embedded
    if not embedded:
        rep["errors"].append("PDF 未嵌入任何字体 (缺少 FontFile)")
    if re.search(rb"/Subtype\s*/Type3", data):
        rep["errors"].append("PDF 含 Type3 字体 (渲染可能异常), 应使用 TrueType 嵌入")
    if ir.get("title") and len(fonts) == 0:
        rep["errors"].append("PDF 中没有任何字体对象")
    rep["bytes"] = len(data)
    rep["ok"] = not rep["errors"]
    return rep


def check_pptx(path, ir):
    rep = {"path": path, "ok": False, "errors": [], "warnings": []}
    if not zipfile.is_zipfile(path):
        rep["errors"].append("不是有效 PPTX (zip)")
        return rep
    z = zipfile.ZipFile(path)
    slides = [n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)]
    rep["slides"] = len(slides)
    shapes = texts = 0
    fonts = set()
    for n in slides:
        xml = z.read(n).decode("utf-8", "ignore")
        shapes += len(re.findall(r"<p:sp>|<p:cxnSp>|<p:graphicFrame>", xml))
        texts += len(re.findall(r"<a:t>", xml))
        fonts.update(re.findall(r'typeface="([^"]+)"', xml))
    rep["shapes"] = shapes
    rep["text_runs"] = texts
    rep["fonts"] = sorted(fonts)
    if shapes == 0:
        rep["errors"].append("PPTX 没有任何形状")
    if texts == 0 and ir.get("figure_type") != "chart":
        rep["warnings"].append("PPTX 没有文本")
    rep["bytes"] = os.path.getsize(path)
    rep["ok"] = not rep["errors"]
    return rep


def check_colors(ir):
    st = ir.get("style") or {}
    bg = st.get("bg", DEFAULT_STYLE["bg"])
    out = {"bg": bg, "items": [], "warnings": []}
    items = [("正文文字", st.get("text", DEFAULT_STYLE["text"]), 4.5)]
    kinds = dict(DEFAULT_STYLE["kinds"], **(st.get("kinds") or {}))
    for k, v in kinds.items():
        items.append((f"流向 {k}", v.get("color", "#000"), 3.0))
    for e in ir.get("edges", []):
        if e.get("color"):
            items.append((f"边 {e.get('id')}", e["color"], 3.0))
    for name, color, need in items:
        try:
            c = contrast(color, bg)
        except Exception:
            out["warnings"].append(f"{name}: 颜色 {color} 无法解析")
            continue
        out["items"].append({"name": name, "color": color, "contrast": round(c, 2), "required": need, "ok": c >= need})
        if c < need:
            out["warnings"].append(f"{name} 对比度 {c:.2f} < {need}")
    return out


def check_dir(d, ir, stem="figure"):
    report = {"dir": d, "files": {}, "errors": [], "warnings": []}
    expected = {"svg": f"{stem}.svg", "png": f"{stem}.png", "pdf": f"{stem}.pdf", "pptx": f"{stem}.pptx"}
    for fmt, name in expected.items():
        p = os.path.join(d, name)
        if not os.path.exists(p):
            if fmt in ("svg", "png", "pdf") and ir.get("figure_type") != "chart":
                report["errors"].append(f"缺少导出件 {name}")
            elif fmt == "pptx":
                report["warnings"].append(f"缺少可编辑 PPTX {name}")
            continue
        fn = {"svg": check_svg, "png": check_png, "pdf": check_pdf, "pptx": check_pptx}[fmt]
        r = fn(p, ir)
        report["files"][fmt] = r
        report["errors"] += [f"[{fmt}] {e}" for e in r["errors"]]
        report["warnings"] += [f"[{fmt}] {w}" for w in r["warnings"]]
    col = check_colors(ir)
    report["colors"] = col
    report["warnings"] += col["warnings"]
    report["ok"] = not report["errors"]
    return report


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--ir", required=True)
    ap.add_argument("--stem", default="figure")
    ap.add_argument("--out", default=None)
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args(argv)
    with open(a.ir, encoding="utf-8") as f:
        ir = json.load(f)
    rep = check_dir(a.dir, ir, a.stem)
    out = json.dumps(rep, ensure_ascii=False, indent=2)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(out)
    print(out)
    return 1 if (rep["errors"] or (a.strict and rep["warnings"])) else 0


if __name__ == "__main__":
    sys.exit(main())
