#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_ir.py — 把紧凑的 .scifig 描述编译成完整 IR JSON(也可规范化已有 JSON IR)。

为什么需要它: 直接手写几百行 JSON 既费 token 又容易语法出错。用本描述语言,
一个 10 节点的装置图只需约 15 行; 编译器负责补齐 id、默认尺寸、来源对象等。

用法:
  python3 build_ir.py work/figure.scifig --out work/ir.json [--case /input/case.json]
  python3 build_ir.py --json work/ir_draft.json --out work/ir.json [--case /input/case.json]

描述语言(每行一条语句, # 开头为注释, 双引号内可写任意文字):
  case demo-01                       # case_id; 缺省时从 --case 文件读取
  type apparatus                     # apparatus | flow | route | chart | edit
  title "带回流冷凝的常压反应装置"
  subtitle "所有实体均来自材料"
  direction lr                       # lr(默认, 自左向右) | tb(自上而下)
  canvas 1600x1000 dpi=300 margin=70 gapx=110 gapy=70
  grid 4x3                           # 网格布局; 或 grid auto 自动划分
  style label_size=18 title_size=32
  default_src "paper.pdf#p.3"        # 之后未写 src 的节点/边默认来源
  stem figure                        # 输出文件名前缀

  node <id> <type> "<label>" [at c,r] [rank n] [row n] [step n] [w n] [h n]
       [attr "参数文字"] [note "支路 A"] [missing "规格未给出"] [uncertain "不确定"]
       [src "file#locator" ["逐字摘录"]]
  edge <id> <from> <to> [flow|data|control|reflux|link] ["标签"]
       [frac f=0.4 t=0.7] [port E->W] [side E] [straight] [src "file#loc" ["摘录"]]
  step <n> <node> "步骤文字" [branch "A"] [src "file#loc"]
  phase <id> "阶段名" rank n [fill "#f8fafc"]
  legend auto                        # 默认: 按使用的连线类型生成
  legend none
  legend flow "物料流向" ; reflux "回流/循环" ; control "控制/信号"
  chart bar|line "图标题" x "横轴" y "纵轴" [ylim 0,12]
  series "样品 A" [color "#2563eb"] [src "data.csv#rows 2-4"]
  point "对照组" 5.2 [sd 0.3]
  uncertain "说明" [node id] [edge id] [step n]
  note "说明文字"
"""
import argparse
import json
import os
import re
import sys

KINDS = {"flow", "data", "control", "reflux", "link"}
TYPES = {"vessel", "flask", "beaker", "column", "pump", "valve", "heater", "condenser", "sensor",
         "filter", "mixer", "tank", "source", "waste", "instrument", "milestone", "stage", "plate",
         "generic", "tube", "cellflask", "incubator", "centrifuge", "microscope", "bioreactor",
         "shaker", "freezer", "computer", "sequencer", "gel", "waterbath", "pipette"}


class ParseError(Exception):
    pass


def tokenize(line, lineno):
    """把一行切成 token: 带引号的字符串去掉引号并标记 q=True; 裸词标记 q=False。"""
    toks = []
    i, n = 0, len(line)
    buf = ""
    def flush():
        nonlocal buf
        if buf != "":
            toks.append({"q": False, "v": buf})
            buf = ""
    while i < n:
        ch = line[i]
        if ch == '"':
            flush()
            j = i + 1
            s = ""
            while j < n and line[j] != '"':
                s += line[j]
                j += 1
            if j >= n:
                raise ParseError(f"第 {lineno} 行: 引号未闭合")
            toks.append({"q": True, "v": s})
            i = j + 1
        elif ch == "#":
            break
        elif ch.isspace() or ch == ";":
            flush()
            if ch == ";":
                toks.append({"q": False, "v": ";"})
            i += 1
        else:
            buf += ch
            i += 1
    flush()
    return toks


def split_src(tok):
    v = tok["v"]
    if "#" in v:
        f, loc = v.split("#", 1)
        return {"file": f, "locator": loc, "quote": ""}
    return {"file": v, "locator": "", "quote": ""}


def take_value(toks, i, what, lineno):
    if i >= len(toks):
        raise ParseError(f"第 {lineno} 行: {what} 缺少取值")
    return toks[i]


def parse_spec(text, default_case_id=None):
    ir = {"case_id": default_case_id, "figure_type": "apparatus", "title": "", "direction": "lr",
          "canvas": {}, "nodes": [], "edges": [], "steps": [], "phases": [], "legend": None,
          "chart": None, "annotations": [], "notes": [], "uncertainties": []}
    default_src = None
    cur_series = None
    for lineno, raw in enumerate(text.splitlines(), 1):
        toks = tokenize(raw, lineno)
        if not toks:
            continue
        kw = toks[0]["v"]
        T = toks[1:]
        try:
            if kw == "case":
                ir["case_id"] = T[0]["v"]
            elif kw == "type":
                ir["figure_type"] = T[0]["v"]
            elif kw == "title":
                ir["title"] = T[0]["v"]
            elif kw == "subtitle":
                ir["subtitle"] = T[0]["v"]
            elif kw == "direction":
                ir["direction"] = T[0]["v"]
            elif kw == "stem":
                ir["output_stem"] = T[0]["v"]
            elif kw == "canvas":
                w, h = T[0]["v"].lower().split("x")
                ir["canvas"] = {"width": float(w), "height": float(h)}
                for t in T[1:]:
                    if t["q"]:
                        continue
                    k, v = t["v"].split("=", 1)
                    ir["canvas"][{"gapx": "gap_x", "gapy": "gap_y"}.get(k, k)] = float(v)
            elif kw == "grid":
                ir["grid"] = "auto" if T[0]["v"] == "auto" else dict(zip(("cols", "rows"), map(int, T[0]["v"].lower().split("x"))))
            elif kw == "style":
                ir.setdefault("style", {})
                for t in T:
                    if t["q"]:
                        continue
                    k, v = t["v"].split("=", 1)
                    try:
                        v = float(v) if "." in v else int(v)
                    except ValueError:
                        pass
                    ir["style"][k] = v
            elif kw == "default_src":
                default_src = split_src(T[0])
                if len(T) > 1 and T[1]["q"]:
                    default_src["quote"] = T[1]["v"]
            elif kw == "node":
                nid, typ, label = T[0]["v"], T[1]["v"], take_value(T, 2, "node 标签", lineno)["v"]
                if typ not in TYPES:
                    raise ParseError(f"第 {lineno} 行: 未知图元类型 {typ!r}")
                node = {"id": nid, "type": typ, "label": label, "source": dict(default_src) if default_src else {"file": "", "locator": "", "quote": ""}}
                i = 3
                while i < len(T):
                    t = T[i]
                    if t["v"] == ";":
                        i += 1
                        continue
                    k = t["v"]
                    i += 1
                    if k == "at":
                        c, r = take_value(T, i, "at", lineno)["v"].split(",")
                        node["pos"] = [int(c), int(r)]
                        i += 1
                    elif k == "pos":
                        x, y = take_value(T, i, "pos", lineno)["v"].split(",")
                        node["x"], node["y"] = float(x), float(y)
                        i += 1
                    elif k == "size":
                        w, h = take_value(T, i, "size", lineno)["v"].split(",")
                        node["w"], node["h"] = float(w), float(h)
                        i += 1
                    elif k in ("w", "h", "rank", "row", "step"):
                        node[k] = float(T[i]["v"]) if k in ("w", "h", "rank", "row") else int(T[i]["v"])
                        i += 1
                    elif k in ("attr", "note", "missing", "uncertain", "symbol"):
                        node.setdefault("attrs", {})[{"attr": "value"}.get(k, k)] = take_value(T, i, k, lineno)["v"]
                        i += 1
                    elif k == "src":
                        node["source"] = split_src(take_value(T, i, "src", lineno))
                        i += 1
                        if i < len(T) and T[i]["q"]:
                            node["source"]["quote"] = T[i]["v"]
                            i += 1
                    else:
                        raise ParseError(f"第 {lineno} 行: node 不认识的属性 {k!r}")
                ir["nodes"].append(node)
            elif kw == "edge":
                eid, frm, to = T[0]["v"], T[1]["v"], T[2]["v"]
                edge = {"id": eid, "from": frm, "to": to, "kind": "flow",
                        "source": dict(default_src) if default_src else {"file": "", "locator": "", "quote": ""}}
                i = 3
                while i < len(T):
                    t = T[i]
                    if t["v"] == ";":
                        i += 1
                        continue
                    if t["q"] and "label" not in edge:
                        edge["label"] = t["v"]
                        i += 1
                        continue
                    k = t["v"]
                    i += 1
                    if k in KINDS:
                        edge["kind"] = k
                    elif k == "frac":
                        # 允许两种写法: frac f=0.5 t=0.35  或  frac f=0.5,t=0.35
                        parts = []
                        while i < len(T) and re.fullmatch(r"[ft]=\d*\.?\d+", T[i]["v"]):
                            parts.append(T[i]["v"])
                            i += 1
                        if not parts and i < len(T):
                            parts = take_value(T, i, "frac", lineno)["v"].split(",")
                            i += 1
                        for part in parts:
                            kk, vv = part.split("=")
                            edge["from_frac" if kk.startswith("f") else "to_frac"] = float(vv)
                    elif k == "port":
                        a, b = take_value(T, i, "port", lineno)["v"].split("->")
                        edge["from_port"], edge["to_port"] = a.strip(), b.strip()
                        i += 1
                    elif k == "side":
                        edge["side"] = take_value(T, i, "side", lineno)["v"]
                        i += 1
                    elif k == "straight":
                        edge["route"] = "straight"
                    elif k == "src":
                        edge["source"] = split_src(take_value(T, i, "src", lineno))
                        i += 1
                        if i < len(T) and T[i]["q"]:
                            edge["source"]["quote"] = T[i]["v"]
                            i += 1
                    else:
                        raise ParseError(f"第 {lineno} 行: edge 不认识的属性 {k!r}")
                ir["edges"].append(edge)
            elif kw == "step":
                st = {"n": int(T[0]["v"]), "node": T[1]["v"], "label": take_value(T, 2, "step 文字", lineno)["v"]}
                i = 3
                while i < len(T):
                    k = T[i]["v"]
                    i += 1
                    if k == ";":
                        continue
                    if k == "branch":
                        st["branch"] = take_value(T, i, "branch", lineno)["v"]
                        i += 1
                    elif k == "src":
                        st["source"] = split_src(take_value(T, i, "src", lineno))
                        i += 1
                ir["steps"].append(st)
            elif kw == "phase":
                ph = {"id": T[0]["v"], "label": take_value(T, 1, "phase 名称", lineno)["v"]}
                i = 2
                while i < len(T):
                    k = T[i]["v"]
                    i += 1
                    if k == "rank":
                        v = T[i]["v"]
                        if "-" in v:
                            a, b = v.split("-", 1)
                            ph["rank_from"], ph["rank_to"] = int(a), int(b)
                        else:
                            ph["rank"] = int(v)
                        i += 1
                    elif k == "fill":
                        ph["fill"] = take_value(T, i, "fill", lineno)["v"]
                        i += 1
                ir["phases"].append(ph)
            elif kw == "legend":
                if T[0]["v"] == "none":
                    ir["legend"] = None
                elif T[0]["v"] == "auto":
                    ir["legend"] = "auto"
                else:
                    if not isinstance(ir["legend"], list):
                        ir["legend"] = []
                    i = 0
                    while i < len(T):
                        if T[i]["v"] == ";":
                            i += 1
                            continue
                        ent = {"key": T[i]["v"], "label": take_value(T, i + 1, "legend 文字", lineno)["v"]}
                        ir["legend"].append(ent)
                        i += 2
            elif kw == "chart":
                kind = T[0]["v"]
                ch = {"kind": kind, "title": take_value(T, 1, "chart 标题", lineno)["v"], "series": []}
                i = 2
                while i < len(T):
                    k = T[i]["v"]
                    i += 1
                    if k == "x":
                        ch["x_label"] = take_value(T, i, "x", lineno)["v"]
                        i += 1
                    elif k == "y":
                        ch["y_label"] = take_value(T, i, "y", lineno)["v"]
                        i += 1
                    elif k == "ylim":
                        a, b = take_value(T, i, "ylim", lineno)["v"].split(",")
                        ch["y_lim"] = [float(a), float(b)]
                        i += 1
                ir["chart"] = ch
            elif kw == "series":
                cur_series = {"name": take_value(T, 0, "series 名称", lineno)["v"], "data": []}
                i = 1
                while i < len(T):
                    k = T[i]["v"]
                    i += 1
                    if k == "color":
                        cur_series["color"] = take_value(T, i, "color", lineno)["v"]
                        i += 1
                    elif k == "src":
                        cur_series["source"] = split_src(take_value(T, i, "src", lineno))
                        i += 1
                ir["chart"].setdefault("series", []).append(cur_series)
            elif kw == "point":
                if cur_series is None:
                    raise ParseError("point 必须出现在 series 之后")
                pt = {"x": take_value(T, 0, "point x", lineno)["v"], "y": float(T[1]["v"])}
                if len(T) > 3 and T[2]["v"] == "sd":
                    pt["sd"] = float(T[3]["v"])
                cur_series["data"].append(pt)
            elif kw == "uncertain":
                u = {"text": take_value(T, 0, "uncertain 说明", lineno)["v"]}
                i = 1
                while i < len(T):
                    k = T[i]["v"]
                    i += 1
                    if k in ("node", "edge", "step"):
                        u[k] = T[i]["v"] if k != "step" else int(T[i]["v"])
                        i += 1
                ir["uncertainties"].append(u)
            elif kw == "note":
                ir["notes"].append(take_value(T, 0, "note", lineno)["v"])
            else:
                raise ParseError(f"第 {lineno} 行: 不认识的语句 {kw!r}")
        except (IndexError, ValueError) as e:
            raise ParseError(f"第 {lineno} 行: 参数不完整或格式错误 ({e})")
    if ir["legend"] == "auto":
        ir["legend"] = None
    if ir["chart"] is None:
        ir.pop("chart")
    if not ir["phases"]:
        ir.pop("phases")
    return ir


def normalize_json(ir, case_id=None):
    """规范化已有 JSON IR: 补 case_id、节点 label、边来源(继承节点来源)、输出前缀。"""
    ir = dict(ir)
    if not ir.get("case_id") and case_id:
        ir["case_id"] = case_id
    ids = {}
    for i, n in enumerate(ir.get("nodes", []), 1):
        n.setdefault("id", f"n{i}")
        n.setdefault("label", n["id"])
        n.setdefault("type", "generic")
        ids[n["id"]] = n
    for e in ir.get("edges", []):
        e.setdefault("kind", "flow")
        src = e.get("source") or {}
        if not src.get("locator"):
            for end in ("from", "to"):
                ns = (ids.get(e.get(end)) or {}).get("source") or {}
                if ns.get("locator"):
                    e["source"] = dict(ns)
                    break
    return ir


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("spec", nargs="?", help=".scifig 描述文件（也接受 .scifig.txt）")
    ap.add_argument("--json", default=None, help="改为规范化已有 JSON IR")
    ap.add_argument("--out", required=True)
    ap.add_argument("--case", default=None, help="case.json, 用于补 case_id")
    a = ap.parse_args(argv)
    case_id = None
    if a.case and os.path.exists(a.case):
        with open(a.case, encoding="utf-8") as f:
            c = json.load(f)
        case_id = c.get("case_id") or c.get("id")
    if a.json:
        with open(a.json, encoding="utf-8") as f:
            ir = normalize_json(json.load(f), case_id)
    else:
        if not a.spec:
            ap.error("需要 .scifig（或 .scifig.txt）文件或 --json")
        with open(a.spec, encoding="utf-8") as f:
            ir = parse_spec(f.read(), case_id)
        ir["_compiled_from"] = os.path.basename(a.spec)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(ir, f, ensure_ascii=False, indent=2)
    print(json.dumps({"out": a.out, "case_id": ir.get("case_id"), "figure_type": ir.get("figure_type"),
                      "nodes": len(ir.get("nodes", [])), "edges": len(ir.get("edges", [])),
                      "steps": len(ir.get("steps", []))}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ParseError as e:
        print(f"build_ir: {e}", file=sys.stderr)
        sys.exit(2)
