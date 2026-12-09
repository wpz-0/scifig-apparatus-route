#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""edit_source.py — 保留源文件的局部编辑(SVG / PPTX), 其余元素原样保留并生成修改记录。

用法:
  python3 edit_source.py edit --ops ops.json --out work/edit_report.json
ops.json:
  {"file": "/input/source.svg", "out": "/app/output/figure_edited.svg", "ops": [ ... ]}
  支持的 op:
    {"op":"set_text",  "id":"t1" | "contains":"旧文字", "text":"新文字"}
      # id 可匹配元素 id, 也可匹配 scifig 生成的 data-node-id / data-edge-id;
      #   按 data-node-id 匹配会命中该节点的所有图元(形状+标签), 用 "tag":"text" 可只改文字
    {"op":"set_attr",  "id":"n1", "attr":"fill", "value":"#dc2626"}
    {"op":"set_style", "id":"n1", "prop":"stroke-width", "value":"3"}
    {"op":"hide",      "id":"n1"}                       # 保留元素但不显示
    {"op":"move",      "id":"n1", "dx":20, "dy":0}
    {"op":"add_rect",  "id":"new1", "x":..,"y":..,"w":..,"h":..,"fill":"#fff","stroke":"#000","rx":4}
    {"op":"add_text",  "id":"new2", "x":..,"y":..,"text":"...","size":18,"anchor":"middle","fill":"#111"}
    {"op":"add_arrow", "id":"new3", "from":[x,y],"to":[x,y],"color":"#2563eb","label":"流向","dash":null}
    {"op":"add_legend","items":[{"key":"flow","label":"物料流向","color":"#2563eb"}],"x":40,"y_from_bottom":40}
  PPTX 文件只支持 set_text(按形状名或包含文字) / set_fill / set_line_color / hide / add_text。

设计原则:
  * 不重建整张图: 只改命中的元素, 其它节点、图层、样式、注释一律保留。
  * 每条 op 都记录 命中数量 与 结果, 未命中不视为成功。
  * 输出 edit_report.json, 供 result.json 的 changes 字段引用。
"""
import argparse
import copy
import json
import os
import sys
import xml.etree.ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)
ET.register_namespace("inkscape", "http://www.inkscape.org/namespaces/inkscape")
ET.register_namespace("sodipodi", "http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd")


def _q(tag):
    return f"{{{SVG_NS}}}{tag}"


def _find(root, id_=None, contains=None, tag=None):
    out = []
    for el in root.iter():
        if tag and el.tag != _q(tag):
            continue
        if id_ is not None and id_ not in (el.get("id"), el.get("data-node-id"), el.get("data-edge-id")):
            continue
        if contains is not None and contains not in "".join(el.itertext()):
            continue
        if id_ is None and contains is None:
            continue
        out.append(el)
    return out


def _set_text(el, text):
    for ch in list(el):
        el.remove(ch)
    el.text = text


def _ensure_group(root, layer):
    for g in root.findall(_q("g")):
        if g.get("data-layer") == layer:
            return g
    g = ET.SubElement(root, _q("g"), {"id": f"layer-{layer}", "data-layer": layer})
    return g


def edit_svg(spec):
    path, out = spec["file"], spec["out"]
    tree = ET.parse(path)
    root = tree.getroot()
    W = float(root.get("width", "0").replace("px", "") or root.get("viewBox", "0 0 1600 1000").split()[2])
    H = float(root.get("height", "0").replace("px", "") or root.get("viewBox", "0 0 1600 1000").split()[3])
    report = {"file": path, "out": out, "format": "svg", "ops": []}
    ops_done = 0
    for op in spec.get("ops", []):
        kind = op.get("op")
        rec = {"op": kind, "target": op.get("id") or op.get("contains"), "hits": 0, "ok": False, "note": ""}
        try:
            if kind in ("set_text", "set_attr", "set_style", "hide", "move"):
                hits = _find(root, id_=op.get("id"), contains=op.get("contains"), tag=op.get("tag"))
                rec["hits"] = len(hits)
                if not hits:
                    rec["note"] = "未命中任何元素"
                for el in hits:
                    if kind == "set_text":
                        _set_text(el, op["text"])
                    elif kind == "set_attr":
                        el.set(op["attr"], str(op["value"]))
                    elif kind == "set_style":
                        st = [s for s in (el.get("style") or "").split(";") if s.strip() and not s.strip().startswith(op["prop"] + ":")]
                        st.append(f"{op['prop']}:{op['value']}")
                        el.set("style", ";".join(st))
                    elif kind == "hide":
                        el.set("display", "none")
                        el.set("data-hidden-by", "edit_source")
                    elif kind == "move":
                        el.set("transform", f"{el.get('transform') or ''} translate({op.get('dx', 0)},{op.get('dy', 0)})")
                    ops_done += 1
                rec["ok"] = bool(hits)
            elif kind in ("add_rect", "add_text", "add_arrow"):
                layer = _ensure_group(root, op.get("layer", "annotations" if kind == "add_text" else "apparatus"))
                nid = op.get("id") or f"edit-{ops_done + 1}"
                if kind == "add_rect":
                    el = ET.SubElement(layer, _q("rect"), {
                        "id": nid, "x": str(op["x"]), "y": str(op["y"]), "width": str(op["w"]), "height": str(op["h"]),
                        "rx": str(op.get("rx", 0)), "fill": op.get("fill", "none"), "stroke": op.get("stroke", "#374151"),
                        "stroke-width": str(op.get("sw", 2)), "data-added-by": "edit_source"})
                elif kind == "add_text":
                    el = ET.SubElement(layer, _q("text"), {
                        "id": nid, "x": str(op["x"]), "y": str(op["y"]), "font-size": str(op.get("size", 18)),
                        "fill": op.get("fill", "#1f2937"), "text-anchor": op.get("anchor", "start"),
                        "data-added-by": "edit_source"})
                    el.text = op["text"]
                else:
                    (x0, y0), (x1, y1) = op["from"], op["to"]
                    ET.SubElement(layer, _q("polyline"), {
                        "id": nid, "points": f"{x0},{y0} {x1},{y1}", "fill": "none",
                        "stroke": op.get("color", "#2563eb"), "stroke-width": str(op.get("sw", 2)),
                        "stroke-dasharray": op.get("dash") or "none", "data-added-by": "edit_source"})
                    import math
                    ang = math.atan2(y1 - y0, x1 - x0)
                    s = 12
                    p1 = (x1 - s * math.cos(ang - 0.42), y1 - s * math.sin(ang - 0.42))
                    p2 = (x1 - s * math.cos(ang + 0.42), y1 - s * math.sin(ang + 0.42))
                    ET.SubElement(layer, _q("polygon"), {
                        "id": nid + "-head", "points": f"{x1},{y1} {p1[0]},{p1[1]} {p2[0]},{p2[1]}",
                        "fill": op.get("color", "#2563eb"), "data-added-by": "edit_source"})
                    if op.get("label"):
                        t = ET.SubElement(layer, _q("text"), {
                            "id": nid + "-label", "x": str((x0 + x1) / 2), "y": str((y0 + y1) / 2 - 6),
                            "font-size": str(op.get("size", 14)), "fill": op.get("color", "#2563eb"),
                            "text-anchor": "middle", "font-weight": "bold", "data-added-by": "edit_source"})
                        t.text = op["label"]
                rec["hits"] = 1
                rec["ok"] = True
                ops_done += 1
            elif kind == "add_legend":
                layer = _ensure_group(root, "legend")
                x = op.get("x", 40)
                y = H - op.get("y_from_bottom", 40)
                cur = x
                for i, it in enumerate(op.get("items", [])):
                    ET.SubElement(layer, _q("line"), {
                        "id": f"legend-{i}", "x1": str(cur), "y1": str(y), "x2": str(cur + 40), "y2": str(y),
                        "stroke": it.get("color", "#2563eb"), "stroke-width": "2",
                        "stroke-dasharray": it.get("dash") or "none", "data-legend-key": it.get("key", "")})
                    t = ET.SubElement(layer, _q("text"), {
                        "id": f"legend-{i}-label", "x": str(cur + 48), "y": str(y + 5), "font-size": "14",
                        "fill": "#1f2937", "data-legend-key": it.get("key", "")})
                    t.text = it.get("label", it.get("key", ""))
                    cur += 48 + len(it.get("label", "")) * 14 + 36
                rec["hits"] = len(op.get("items", []))
                rec["ok"] = True
                ops_done += 1
            else:
                rec["note"] = f"不支持的 op: {kind}"
        except Exception as e:
            rec["note"] = f"失败: {e}"
        report["ops"].append(rec)
    tree.write(out, encoding="utf-8", xml_declaration=True)
    report["ops_applied"] = ops_done
    report["ok"] = all(r["ok"] for r in report["ops"]) if report["ops"] else False
    report["bytes"] = os.path.getsize(out)
    return report


def edit_pptx(spec):
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    path, out = spec["file"], spec["out"]
    prs = Presentation(path)
    report = {"file": path, "out": out, "format": "pptx", "ops": []}
    shapes = [s for slide in prs.slides for s in slide.shapes]

    def hits_for(op):
        if op.get("id"):
            return [s for s in shapes if s.name == op["id"]]
        if op.get("contains"):
            return [s for s in shapes if s.has_text_frame and op["contains"] in s.text_frame.text]
        return []
    for op in spec.get("ops", []):
        kind = op.get("op")
        rec = {"op": kind, "target": op.get("id") or op.get("contains"), "hits": 0, "ok": False, "note": ""}
        hits = hits_for(op)
        rec["hits"] = len(hits)
        try:
            if kind == "set_text" and hits:
                for s in hits:
                    tf = s.text_frame
                    if op.get("preserve_format", True) and tf.paragraphs and tf.paragraphs[0].runs:
                        tf.paragraphs[0].runs[0].text = op["text"]
                        for r in tf.paragraphs[0].runs[1:]:
                            r.text = ""
                    else:
                        tf.text = op["text"]
                rec["ok"] = True
            elif kind == "set_fill" and hits:
                for s in hits:
                    s.fill.solid()
                    s.fill.fore_color.rgb = RGBColor.from_string(op["color"].lstrip("#"))
                rec["ok"] = True
            elif kind == "set_line_color" and hits:
                for s in hits:
                    s.line.color.rgb = RGBColor.from_string(op["color"].lstrip("#"))
                rec["ok"] = True
            elif kind == "hide" and hits:
                for s in hits:
                    s._element.getparent().remove(s._element)
                rec["ok"] = True
            elif kind == "add_text":
                from pptx.util import Emu
                s = prs.slides[0].shapes.add_textbox(Emu(int(op["x"] * 9525)), Emu(int(op["y"] * 9525)),
                                                     Emu(int(op.get("w", 300) * 9525)), Emu(int(op.get("h", 40) * 9525)))
                s.text_frame.text = op["text"]
                s.name = op.get("id") or "added-text"
                rec["hits"] = 1
                rec["ok"] = True
            elif not hits:
                rec["note"] = "未命中任何形状"
            else:
                rec["note"] = f"PPTX 不支持的 op: {kind}"
        except Exception as e:
            rec["note"] = f"失败: {e}"
        report["ops"].append(rec)
    prs.save(out)
    report["ops_applied"] = sum(1 for r in report["ops"] if r["ok"])
    report["ok"] = all(r["ok"] for r in report["ops"]) if report["ops"] else False
    report["bytes"] = os.path.getsize(out)
    return report


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["edit"])
    ap.add_argument("--ops", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    with open(a.ops, encoding="utf-8") as f:
        spec = json.load(f)
    fn = edit_svg if spec["file"].lower().endswith(".svg") else edit_pptx
    rep = fn(spec)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=2)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
