#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scifig.py — 结构化中间表示(IR) -> 分层 SVG / PNG / PDF / PPTX 渲染器。

设计目标:
  * 布局与绘制分离: 先把 IR 解析为图元(primitives), 再由不同后端输出,
    保证 SVG / PNG / PDF / PPTX 四种导出是同一张图。
  * 图面元素可追溯: 每个节点组带 data-source / data-node-id, 便于复核。
  * 纯标准库即可生成 SVG; matplotlib / python-pptx 仅在可用时增强导出。

用法:
  python3 scifig.py ir.json --out outdir [--formats svg,png,pdf,pptx] [--layout-check]
  python3 scifig.py ir.json --emit-prims prims.json   # 只输出图元, 供调试
"""
import json
import math
import os
import re
import shutil
import subprocess
import sys
from html import unescape as html_unescape

CJK_RE = re.compile(r'[\u2e80-\u9fff\uf900-\ufaff\uff00-\uffef\u3000-\u303f]')

DEFAULT_STYLE = {
    "font": "Noto Sans CJK SC, Source Han Sans SC, Microsoft YaHei, PingFang SC, "
            "WenQuanYi Micro Hei, Noto Sans CJK JP, sans-serif",
    "bg": "#ffffff",
    "text": "#1f2937",
    "line": "#374151",
    "muted": "#6b7280",
    "node_fill": "#ffffff",
    "node_stroke": "#374151",
    "title_size": 34,
    "label_size": 18,
    "small_size": 14,
    "line_width": 2,
    "palette": ["#2563eb", "#dc2626", "#059669", "#d97706", "#7c3aed",
                "#0891b2", "#be185d", "#4b5563"],
    "kinds": {
        "flow":    {"color": "#2563eb", "dash": None},
        "data":    {"color": "#0891b2", "dash": None},
        "control": {"color": "#6b7280", "dash": "6 4"},
        "reflux":  {"color": "#dc2626", "dash": "6 4"},
        "link":    {"color": "#4b5563", "dash": "2 4"},
    },
    "kind_labels": {
        "flow": "物料流向", "data": "数据/信号", "control": "控制/依赖",
        "reflux": "回流/循环", "link": "关联",
    },
}

NODE_DEFAULT_SIZE = {
    "vessel": (110, 120), "beaker": (110, 110), "flask": (110, 120),
    "column": (90, 160), "pump": (90, 90), "valve": (80, 80), "heater": (100, 100),
    "condenser": (90, 150), "sensor": (80, 80), "filter": (90, 110),
    "mixer": (100, 100), "tank": (110, 130), "source": (130, 70),
    "waste": (130, 70), "instrument": (130, 80), "milestone": (110, 80),
    "stage": (150, 90), "generic": (160, 80), "plate": (120, 80),
    # 生物 / 组学 / 数据类图元
    "tube": (70, 130), "cellflask": (110, 120), "incubator": (130, 110), "centrifuge": (120, 120),
    "microscope": (120, 130), "bioreactor": (120, 150), "shaker": (130, 90), "freezer": (120, 110),
    "computer": (140, 110), "sequencer": (140, 100), "gel": (110, 130), "waterbath": (130, 90),
    "pipette": (60, 130),
}


# ---------------------------------------------------------------- 工具
def text_width(s, size):
    """近似文本宽度(画布单位), CJK 按 1em, 其他按 0.3~0.68em。"""
    w = 0.0
    for ch in s:
        if CJK_RE.match(ch):
            w += 1.0
        elif ch in "il.,;:'|! ":
            w += 0.30
        elif ch.isupper():
            w += 0.68
        else:
            w += 0.55
    return w * size


def wrap_text(s, size, max_w):
    lines = []
    for para in str(s).split("\n"):
        cur = ""
        for ch in para:
            if cur and text_width(cur + ch, size) > max_w:
                lines.append(cur)
                cur = ch
            else:
                cur += ch
        lines.append(cur)
    return lines


def hex_to_rgb(c):
    c = (c or "#000000").strip()
    if c.startswith("#"):
        h = c[1:]
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    m = re.match(r"rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", c)
    return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)


def luminance(c):
    def f(v):
        v /= 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = hex_to_rgb(c)
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def contrast(a, b):
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def find_cjk_font():
    """发现可用的中文字体, 返回 (path 或 None, 说明)。"""
    env = os.environ.get("SCIFIG_FONT")
    if env and os.path.exists(env):
        return env, "env"
    candidates = [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJKsc-Regular.otf",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        "/usr/share/fonts/truetype/arphic/uming.ttc",
        "/usr/share/fonts/opentype/source-han-sans/SourceHanSansSC-Regular.otf",
        "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/google-noto-cjk/NotoSansCJK-Regular.ttc",
        "C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simhei.ttf",
        "C:/Windows/Fonts/simsun.ttc",
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/STHeiti Light.ttc",
    ]
    for p in candidates:
        if os.path.exists(p):
            return p, "known-path"
    for tool in (["fc-list", ":lang=zh", "file"], ["fc-list", ":lang=zh"]):
        try:
            out = subprocess.run(tool, capture_output=True, text=True, timeout=10).stdout
            for line in out.splitlines():
                path = line.split(":")[0].strip()
                if path and os.path.exists(path):
                    return path, "fc-list"
        except Exception:
            pass
    try:
        import matplotlib.font_manager as fm
        for f in fm.fontManager.ttflist:
            if re.search(r"CJK|Han|Hei|Song|Ming|YaHei|WenQuanYi|PingFang", f.name, re.I):
                return f.fname, "matplotlib"
    except Exception:
        pass
    return None, "not-found"


# ---------------------------------------------------------------- 图元
def rect(x, y, w, h, fill="none", stroke="none", sw=2, rx=0, dash=None, opacity=None, extra=None):
    d = {"t": "rect", "x": x, "y": y, "w": w, "h": h, "fill": fill, "stroke": stroke,
         "sw": sw, "rx": rx, "dash": dash}
    if opacity is not None:
        d["opacity"] = opacity
    if extra:
        d.update(extra)
    return d


def line(pts, stroke="#000", sw=2, dash=None, cap="round", opacity=None, extra=None):
    d = {"t": "line", "pts": [[float(p[0]), float(p[1])] for p in pts], "stroke": stroke,
         "sw": sw, "dash": dash, "cap": cap}
    if opacity is not None:
        d["opacity"] = opacity
    if extra:
        d.update(extra)
    return d


def poly(pts, fill="none", stroke="none", sw=1, opacity=None, extra=None):
    d = {"t": "poly", "pts": [[float(p[0]), float(p[1])] for p in pts], "fill": fill,
         "stroke": stroke, "sw": sw}
    if opacity is not None:
        d["opacity"] = opacity
    if extra:
        d.update(extra)
    return d


def circle(cx, cy, r, fill="none", stroke="none", sw=1, dash=None, extra=None):
    d = {"t": "circle", "cx": cx, "cy": cy, "r": r, "fill": fill, "stroke": stroke, "sw": sw}
    if dash:
        d["dash"] = dash
    if extra:
        d.update(extra)
    return d


def text(x, y, s, size=18, fill="#1f2937", anchor="start", weight="normal", extra=None, italic=False):
    d = {"t": "text", "x": float(x), "y": float(y), "text": str(s), "size": size, "fill": fill,
         "anchor": anchor, "weight": weight, "italic": italic}
    if extra:
        d.update(extra)
    return d


def ellipse(cx, cy, rx, ry, fill="none", stroke="none", sw=1, dash=None):
    # 用多边形近似椭圆, 保持各后端一致
    pts = []
    n = 32
    for i in range(n + 1):
        a = 2 * math.pi * i / n
        pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
    return poly(pts, fill=fill, stroke=stroke, sw=sw, extra={"dash": dash} if dash else None)


def arc_points(cx, cy, r, a0, a1, n=16):
    return [(cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a)))
            for a in [a0 + (a1 - a0) * i / n for i in range(n + 1)]]


def arrow_head(tip, frm, size=10, color="#000"):
    """在 tip 处按 frm->tip 方向绘制实心三角箭头。"""
    ang = math.atan2(tip[1] - frm[1], tip[0] - frm[0])
    p1 = (tip[0] - size * math.cos(ang - 0.42), tip[1] - size * math.sin(ang - 0.42))
    p2 = (tip[0] - size * math.cos(ang + 0.42), tip[1] - size * math.sin(ang + 0.42))
    return poly([tip, p1, p2], fill=color, stroke=color, sw=1)


# ---------------------------------------------------------------- 布局
def _port(n, side, frac=0.5, outset=False):
    """节点边上的接口点; frac 为沿该边的比例(0..1), 用于把同侧多条连线错开。
    标签在图元下方时, 南向接口下移到标签之下, 避免连线穿过标签文字。"""
    x, y, w, h = n["x"], n["y"], n["w"], n["h"]
    if side == "N":
        return (x + w * frac, y)
    if side == "S":
        return (x + w * frac, y + h + (n.get("_label_h", 0) + 4 if outset else 0))
    if side == "W":
        return (x, y + h * frac)
    return (x + w, y + h * frac)


_CLOSE_PUNCT = set("）)]}》」』】，。、；：！？%")
_OPEN_PUNCT = set("（([{《「『【")


def _ranks(nodes, edges):
    """分层: 以显式 rank 为锚点, 沿非回流边做前向最长路径与后向修正。"""
    fixed = {k: int(n["rank"]) for k, n in nodes.items() if isinstance(n.get("rank"), (int, float))}
    rank = {k: fixed.get(k, 0) for k in nodes}
    fwd = [(e["from"], e["to"]) for e in edges
           if e.get("kind") != "reflux" and e["from"] in nodes and e["to"] in nodes]
    indeg = {k: 0 for k in nodes}
    adj = {k: [] for k in nodes}
    for u, v in fwd:
        adj[u].append(v)
        indeg[v] += 1
    q = [k for k in nodes if indeg[k] == 0]
    order = []
    while q:
        u = q.pop(0)
        order.append(u)
        for v in adj[u]:
            indeg[v] -= 1
            if indeg[v] == 0:
                q.append(v)
    for u in order:  # 前向: 下游不早于上游 +1
        for v in adj[u]:
            if v not in fixed:
                rank[v] = max(rank[v], rank[u] + 1)
    for u, v in reversed(fwd):  # 后向: 上游不晚于下游 -1
        if u not in fixed:
            rank[u] = min(rank[u], rank[v] - 1)
    lo = min(rank.values())
    if lo < 0:
        for k in rank:
            rank[k] -= lo
        for k in fixed:
            fixed[k] = rank[k]
    return rank


def _order_nodes(nodes, edges, rank, direction, fixed=False):
    layers = {}
    for k, n in nodes.items():
        layers.setdefault(rank[k], []).append(k)
    keys = sorted(layers)
    if fixed:  # 显式 rank: 保持输入顺序(或 row), 不做重心重排
        return layers
    pos = {}
    for r in keys:
        for i, k in enumerate(layers[r]):
            pos[k] = i
    # 重心法减少交叉
    for _ in range(3):
        for r in keys:
            lst = layers[r]
            def bary(k):
                vals = []
                for e in edges:
                    if e["from"] == k and e["to"] in pos:
                        vals.append(pos[e["to"]])
                    if e["to"] == k and e["from"] in pos:
                        vals.append(pos[e["from"]])
                return sum(vals) / len(vals) if vals else pos[k]
            scored = sorted(enumerate(lst), key=lambda t: (bary(t[1]), t[0]))
            layers[r] = [k for _, k in scored]
            for i, k in enumerate(layers[r]):
                pos[k] = i
    return layers


def layout(ir):
    """计算节点坐标(x,y,w,h 为左上角)与边路由。"""
    st = ir.get("style", {})
    canvas = ir.get("canvas", {})
    direction = ir.get("direction", "lr")
    margin = canvas.get("margin", 70)
    gap_x = canvas.get("gap_x", 90)
    gap_y = canvas.get("gap_y", 80)
    nodes = {n["id"]: dict(n) for n in ir.get("nodes", [])}
    edges = ir.get("edges", [])
    for n in nodes.values():
        dw, dh = NODE_DEFAULT_SIZE.get(n.get("type", "generic"), (160, 80))
        n["w"] = float(n.get("w", dw))
        n["h"] = float(n.get("h", dh))
    st_full = dict(DEFAULT_STYLE, **st)
    inside_types = {"source", "waste", "instrument", "milestone", "stage", "generic"}
    for n in nodes.values():
        size = n.get("label_size", st_full["label_size"])
        attrs = n.get("attrs") or {}
        if n.get("type", "generic") in inside_types:
            n["_label_h"] = 0
        else:
            lines = wrap_tokens(n.get("label", n["id"]), size, max(n["w"] * 2.0, 160))
            n["_label_h"] = (len(lines) * size * 1.25 +
                             (st_full["small_size"] * 1.6 if (attrs.get("value") or attrs.get("note")) else 0) + 6)
    title_size = st_full.get("title_size", 34)
    small = st_full.get("small_size", 14)
    legend_reserve = 110 if (ir.get("legend") is None or ir.get("legend")) else 30
    top = margin
    ir["_title_baseline"] = None
    ir["_subtitle_baseline"] = None
    if ir.get("title"):
        ir["_title_baseline"] = margin + title_size * 0.9
        top = margin + title_size * 1.15
    if ir.get("subtitle"):
        ir["_subtitle_baseline"] = (ir["_title_baseline"] or margin) + title_size * 0.35 + small * 1.5
        top = max(top, ir["_subtitle_baseline"] + small * 0.6)
    top += 30
    grid = ir.get("grid")
    if grid == "auto":
        # 自动网格: 已给 pos 的保留; 其余按 rank(其次输入顺序)填入空格
        import math
        occupied = {tuple(int(v) for v in n["pos"][:2]) for n in nodes.values() if n.get("pos")}
        pending = [k for k, n in nodes.items() if not n.get("pos")]
        n_all = len(nodes)
        cols = max(1, int(math.ceil(math.sqrt(max(1, n_all) * 1.6))))
        if occupied:
            cols = max(cols, max(c for c, r in occupied) + 1)
        rows = max(1, int(math.ceil(n_all / cols)))
        if occupied:
            rows = max(rows, max(r for c, r in occupied) + 1)
        order = sorted(pending, key=lambda k: (float(nodes[k].get("rank", 0)), list(nodes).index(k)))
        free = [(c, r) for r in range(rows + len(order)) for c in range(cols) if (c, r) not in occupied]
        for k, cell in zip(order, free):
            nodes[k]["pos"] = list(cell)
        rows = max(r for c, r in (n["pos"] for n in nodes.values() if n.get("pos"))) + 1
        grid = ir["grid"] = {"cols": cols, "rows": rows}
    positioned = [k for k, n in nodes.items()
                  if (isinstance(n.get("x"), (int, float)) and isinstance(n.get("y"), (int, float)))
                  or (grid and n.get("pos"))]
    if grid:
        cols, rows = int(grid.get("cols", 3)), int(grid.get("rows", 3))
        avail_h = float(canvas.get("height", 1000)) - top - legend_reserve - margin
        cw = (float(canvas.get("width", 1600)) - 2 * margin) / cols
        chh = max(120, avail_h / rows)
        for k, n in nodes.items():
            if n.get("pos"):
                c, r = n["pos"][0], n["pos"][1]
                cs, rs = (n.get("span") or [1, 1])
                cx0 = margin + c * cw
                cy0 = top + r * chh
                cw_cell, ch_cell = cw * cs, chh * rs
                n["w"] = min(n["w"], cw_cell * 0.85)
                n["h"] = max(40, min(n["h"], ch_cell * 0.85 - n["_label_h"]))
                n["x"] = cx0 + (cw_cell - n["w"]) / 2
                n["y"] = cy0 + (ch_cell - (n["h"] + n["_label_h"])) / 2
                positioned.append(k)
    auto = [k for k in nodes if k not in positioned]
    if auto:
        rank = _ranks(nodes, edges)
        fixed = all(isinstance(n.get("rank"), (int, float)) for n in nodes.values())
        layers = _order_nodes(nodes, edges, rank, direction, fixed=fixed)
        for r in layers:
            idx = {k: i for i, k in enumerate(layers[r])}
            layers[r].sort(key=lambda k: (nodes[k].get("row", 10 ** 6), idx[k]))
        keys = sorted(layers)
        maxw = {r: max(nodes[k]["w"] for k in layers[r]) for r in keys}
        maxh = {r: max(nodes[k]["h"] for k in layers[r]) for r in keys}
        col_h = {r: sum(nodes[k]["h"] + nodes[k]["_label_h"] for k in layers[r]) + gap_y * (len(layers[r]) - 1) for r in keys}
        row_w = {r: sum(nodes[k]["w"] for k in layers[r]) + gap_x * (len(layers[r]) - 1) for r in keys}
        avail_w = float(canvas.get("width", 1600)) - 2 * margin
        avail_h = float(canvas.get("height", 1000)) - top - legend_reserve - margin
        if direction == "tb":  # 自上而下: 层为行, 同层横向排列
            content_w = max(row_w.values())
            total_h = sum(maxh[r] for r in keys) + gap_y * (len(keys) - 1)
            y, cur = {}, top + max(0, (avail_h - total_h) / 2)
            for r in keys:
                y[r] = cur
                cur += maxh[r] + gap_y
            for r in keys:
                x = margin + max(0, (avail_w - row_w[r]) / 2)
                for k in layers[r]:
                    n = nodes[k]
                    n["x"] = x
                    n["y"] = y[r] + (maxh[r] - n["h"]) / 2
                    x += n["w"] + gap_x
            ir["canvas"]["width"] = max(float(canvas.get("width", 1600)), 2 * margin + content_w)
            ir["canvas"]["height"] = max(float(canvas.get("height", 1000)), top + total_h + legend_reserve + margin)
        else:  # 自左向右: 层为列, 同层纵向排列
            content_h = max(col_h.values())
            total_w = sum(maxw[r] for r in keys) + gap_x * (len(keys) - 1)
            start_x = margin + max(0, (avail_w - total_w) / 2)
            xs, cur = {}, start_x
            for r in keys:
                xs[r] = cur
                cur += maxw[r] + gap_x
            for r in keys:
                y = top + max(0, (avail_h - content_h) / 2) + (content_h - col_h[r]) / 2
                for k in layers[r]:
                    n = nodes[k]
                    n["x"] = xs[r] + (maxw[r] - n["w"]) / 2
                    n["y"] = y
                    y += n["h"] + n["_label_h"] + gap_y
            ir["canvas"]["width"] = max(float(canvas.get("width", 1600)), 2 * margin + total_w)
            ir["canvas"]["height"] = max(float(canvas.get("height", 1000)), top + content_h + legend_reserve + margin)
    # 边路由
    bounds = None
    if nodes:
        bounds = (min(n["x"] for n in nodes.values()), min(n["y"] for n in nodes.values()),
                  max(n["x"] + n["w"] for n in nodes.values()), max(n["y"] + n["h"] for n in nodes.values()))
    routed = []
    for e in edges:
        if e["from"] not in nodes or e["to"] not in nodes:
            continue
        s, t = nodes[e["from"]], nodes[e["to"]]
        pts = e.get("waypoints") or route_edge(s, t, e, bounds=bounds, direction=direction)
        routed.append(dict(e, pts=[[float(p[0]), float(p[1])] for p in pts]))
    ir["_nodes"] = nodes
    ir["_edges"] = routed
    # 画布自适应: 不小于内容包围盒
    if nodes:
        maxr = max(n["x"] + n["w"] for n in nodes.values())
        maxb = max(n["y"] + n["h"] + n.get("_label_h", 0) for n in nodes.values())
        ir["canvas"]["width"] = max(float(ir["canvas"].get("width", 1600)), maxr + margin)
        ir["canvas"]["height"] = max(float(ir["canvas"].get("height", 1000)), maxb + legend_reserve + margin)
    return ir


_SIDE_VEC = {"E": (1, 0), "W": (-1, 0), "S": (0, 1), "N": (0, -1)}


def _choose_sides(s, t, e, direction="lr"):
    fo, ti = e.get("from_port"), e.get("to_port")
    if fo and ti:
        return fo, ti
    if e.get("kind") == "reflux" or e.get("back"):
        side = e.get("side", "E")
        return side, side
    # 跨层(阶段)的连线按层序决定出/入方向, 而不是按几何偏移
    if isinstance(s.get("rank"), (int, float)) and isinstance(t.get("rank"), (int, float)) and t["rank"] != s["rank"]:
        fwd = t["rank"] > s["rank"]
        if direction == "tb":
            return ("S", "N") if fwd else ("N", "S")
        return ("E", "W") if fwd else ("W", "E")
    scx, scy = s["x"] + s["w"] / 2, s["y"] + s["h"] / 2
    tcx, tcy = t["x"] + t["w"] / 2, t["y"] + t["h"] / 2
    dx, dy = tcx - scx, tcy - scy
    if abs(dx) >= abs(dy):
        return ("E", "W") if dx >= 0 else ("W", "E")
    return ("S", "N") if dy >= 0 else ("N", "S")


def route_edge(s, t, e, clearance=30, bounds=None, direction="lr"):
    """正交路由: 同侧出进时在外侧绕行(回流), 异侧时取中点折线, 混合时走 L 形。
    bounds 为整图内容包围盒; 回流边绕到整图外侧, 避免穿过中间节点。"""
    so, si = _choose_sides(s, t, e, direction)
    back = so == si
    sp = _port(s, so, e.get("from_frac", 0.3 if back else 0.5), outset=True)
    tp = _port(t, si, e.get("to_frac", 0.25 if back else 0.5), outset=(si == "S"))
    if e.get("route") == "straight":  # 直连(如套管内外、紧邻部件)
        return [sp, tp]
    vo, vi = _SIDE_VEC[so], _SIDE_VEC[si]
    if back and bounds and so in ("E", "W"):  # 绕整图外侧
        x = bounds[2] + clearance if so == "E" else bounds[0] - clearance
        return [sp, (x, sp[1]), (x, tp[1]), tp]
    if back and bounds and so in ("S", "N"):
        y = bounds[3] + clearance if so == "S" else bounds[1] - clearance
        return [sp, (sp[0], y), (tp[0], y), tp]
    if so == si:  # 同侧绕行
        if so in ("E", "W"):
            x = (max(sp[0], tp[0]) + clearance) if so == "E" else (min(sp[0], tp[0]) - clearance)
            return [sp, (x, sp[1]), (x, tp[1]), tp]
        y = (max(sp[1], tp[1]) + clearance) if so == "S" else (min(sp[1], tp[1]) - clearance)
        return [sp, (sp[0], y), (tp[0], y), tp]
    if vo[0] != 0 and vi[0] != 0:  # 水平-水平
        if (tp[0] - sp[0]) * vo[0] > 0:
            x = (sp[0] + tp[0]) / 2
        else:  # 目标在出发方向的反侧: 绕外侧
            x = sp[0] + vo[0] * (clearance + 20)
        return [sp, (x, sp[1]), (x, tp[1]), tp]
    if vo[1] != 0 and vi[1] != 0:  # 垂直-垂直
        if (tp[1] - sp[1]) * vo[1] > 0:
            y = (sp[1] + tp[1]) / 2
        else:
            y = sp[1] + vo[1] * (clearance + 20)
        return [sp, (sp[0], y), (tp[0], y), tp]
    # 混合: 先沿出边方向伸出, 再到入边方向的外侧点, 最后进入
    p1 = (sp[0] + vo[0] * clearance, sp[1] + vo[1] * clearance)
    p2 = (tp[0] + vi[0] * clearance, tp[1] + vi[1] * clearance)
    if vo[0] != 0:  # 出边水平 -> 先水平后垂直
        mid = (p2[0], p1[1])
    else:
        mid = (p1[0], p2[1])
    return [sp, p1, mid, p2, tp]


# ---------------------------------------------------------------- 图元库
def draw_glyph(prims, n, st, label_lines):
    """按类型绘制装置图元, 并返回标签位置。"""
    x, y, w, h = n["x"], n["y"], n["w"], n["h"]
    typ = n.get("type", "generic")
    s = st["node_stroke"]
    lw = st["line_width"]
    f = st.get("node_fill", "#ffffff")
    cx, cy = x + w / 2, y + h / 2
    attr = {"data-node-id": n["id"]}
    _src = n.get("source") or {}
    if _src.get("file"):
        attr["data-source"] = f"{_src['file']}#{_src.get('locator', '')}"
    if typ in ("vessel", "flask"):
        neck_w = w * 0.28
        top = y + h * 0.08
        body_top = y + h * 0.42
        pts = [(cx - neck_w / 2, top), (cx + neck_w / 2, top), (cx + neck_w / 2, body_top),
               (x + w, y + h), (x, y + h), (cx - neck_w / 2, body_top)]
        prims.append(poly(pts, fill=f, stroke=s, sw=lw, extra=attr))
        # 液面
        lvl = y + h * 0.72
        frac = (lvl - body_top) / max(1e-6, (y + h - body_top))
        hw = (w / 2) * frac
        prims.append(poly([(cx - hw, lvl), (cx + hw, lvl), (x + w, y + h), (x, y + h)],
                          fill="#dbeafe", stroke="none", sw=0, extra={"opacity": 0.8}))
        prims.append(line([(cx - neck_w / 2, top), (cx - neck_w / 2, body_top)], stroke=s, sw=lw))
        return {"label_y": y + h + st["label_size"] * 1.3, "label_x": cx}
    if typ == "beaker":
        prims.append(line([(x + w * 0.1, y + h * 0.1), (x + w * 0.1, y + h * 0.9),
                           (x + w * 0.9, y + h * 0.9), (x + w * 0.9, y + h * 0.1)], stroke=s, sw=lw))
        prims.append(line([(x + w * 0.1, y + h * 0.55), (x + w * 0.9, y + h * 0.55)],
                         stroke="#60a5fa", sw=max(1, lw - 1)))
        for i in range(3):
            yy = y + h * (0.3 + 0.2 * i)
            prims.append(line([(x + w * 0.1, yy), (x + w * 0.2, yy)], stroke=s, sw=max(1, lw - 1)))
        return {"label_y": y + h + st["label_size"] * 1.3, "label_x": cx}
    if typ == "column":
        prims.append(rect(x + w * 0.2, y + h * 0.05, w * 0.6, h * 0.9, fill=f, stroke=s, sw=lw, rx=w * 0.08))
        for i in range(4):
            yy = y + h * (0.2 + 0.17 * i)
            prims.append(line([(x + w * 0.25, yy), (x + w * 0.75, yy)], stroke="#9ca3af", sw=max(1, lw - 1), dash="3 3"))
        prims.append(line([(cx, y), (cx, y + h * 0.05)], stroke=s, sw=lw))
        prims.append(line([(cx, y + h * 0.95), (cx, y + h)], stroke=s, sw=lw))
        return {"label_y": y + h + st["label_size"] * 1.3, "label_x": cx}
    if typ == "pump":
        r = min(w, h) * 0.42
        prims.append(circle(cx, cy, r, fill=f, stroke=s, sw=lw))
        prims.append(poly([(cx - r * 0.4, cy - r * 0.55), (cx - r * 0.4, cy + r * 0.55), (cx + r * 0.65, cy)],
                          fill=s, stroke=s, sw=1))
        return {"label_y": y + h + st["label_size"] * 1.3, "label_x": cx}
    if typ == "valve":
        prims.append(poly([(x + w * 0.1, y + h * 0.25), (x + w * 0.5, y + h * 0.5), (x + w * 0.1, y + h * 0.75)],
                          fill=f, stroke=s, sw=lw))
        prims.append(poly([(x + w * 0.9, y + h * 0.25), (x + w * 0.5, y + h * 0.5), (x + w * 0.9, y + h * 0.75)],
                          fill=f, stroke=s, sw=lw))
        prims.append(line([(cx, y + h * 0.5), (cx, y + h * 0.12)], stroke=s, sw=lw))
        return {"label_y": y + h + st["label_size"] * 1.3, "label_x": cx}
    if typ == "heater":
        prims.append(rect(x, y + h * 0.2, w, h * 0.6, fill="#fff7ed", stroke=s, sw=lw, rx=6))
        zig = []
        for i in range(7):
            zig.append((x + w * (0.1 + 0.8 * i / 6), y + h * (0.4 if i % 2 == 0 else 0.6)))
        prims.append(line(zig, stroke="#ea580c", sw=max(1, lw - 1)))
        return {"label_y": y + h + st["label_size"] * 1.3, "label_x": cx}
    if typ == "condenser":
        prims.append(rect(x + w * 0.2, y, w * 0.6, h, fill=f, stroke=s, sw=lw, rx=w * 0.1))
        zig = []
        for i in range(9):
            zig.append((cx + w * (0.25 if i % 2 == 0 else -0.25), y + h * (0.08 + 0.84 * i / 8)))
        prims.append(line(zig, stroke="#0284c7", sw=max(1, lw - 1)))
        prims.append(line([(x, y + h * 0.15), (x + w * 0.2, y + h * 0.15)], stroke=s, sw=lw))
        prims.append(line([(x + w * 0.8, y + h * 0.85), (x + w, y + h * 0.85)], stroke=s, sw=lw))
        return {"label_y": y + h + st["label_size"] * 1.3, "label_x": cx}
    if typ == "sensor":
        r = min(w, h) * 0.3
        prims.append(circle(cx, cy, r, fill="#ecfeff", stroke=s, sw=lw))
        prims.append(text(cx, cy + st["small_size"] * 0.35, n.get("attrs", {}).get("symbol", "T"),
                          size=st["small_size"], fill=st["text"], anchor="middle"))
        return {"label_y": y + h + st["label_size"] * 1.3, "label_x": cx}
    if typ == "filter":
        prims.append(poly([(x + w * 0.1, y + h * 0.1), (x + w * 0.9, y + h * 0.1),
                           (cx, y + h * 0.75)], fill=f, stroke=s, sw=lw))
        prims.append(line([(cx, y + h * 0.75), (cx, y + h)], stroke=s, sw=lw))
        return {"label_y": y + h + st["label_size"] * 1.3, "label_x": cx}
    if typ == "mixer":
        prims.append(rect(x, y + h * 0.15, w, h * 0.85, fill=f, stroke=s, sw=lw))
        prims.append(line([(cx, y + h * 0.15), (cx, y + h * 0.45)], stroke=s, sw=lw))
        prims.append(line([(x + w * 0.2, y + h * 0.55), (x + w * 0.8, y + h * 0.7)], stroke=s, sw=lw))
        return {"label_y": y + h + st["label_size"] * 1.3, "label_x": cx}
    if typ == "tank":
        prims.append(rect(x, y + h * 0.1, w, h * 0.85, fill=f, stroke=s, sw=lw))
        prims.append(ellipse(cx, y + h * 0.1, w / 2, h * 0.08, fill=f, stroke=s, sw=lw))
        return {"label_y": y + h + st["label_size"] * 1.3, "label_x": cx}
    if typ in ("source", "waste"):
        dash = "4 4" if typ == "waste" else None
        prims.append(rect(x, y + h * 0.2, w, h * 0.6, fill="#f9fafb" if typ == "source" else "#fef2f2",
                          stroke=s, sw=lw, rx=h * 0.3, dash=dash))
        return {"label_y": cy + st["label_size"] * 0.35, "label_x": cx}
    if typ == "instrument":
        prims.append(rect(x, y + h * 0.15, w, h * 0.7, fill="#f5f3ff", stroke=s, sw=lw, rx=6))
        prims.append(circle(x + w * 0.2, y + h * 0.5, h * 0.12, fill="#ddd6fe", stroke=s, sw=max(1, lw - 1)))
        prims.append(line([(x + w * 0.35, y + h * 0.35), (x + w * 0.9, y + h * 0.35)], stroke=s, sw=max(1, lw - 1)))
        prims.append(line([(x + w * 0.35, y + h * 0.6), (x + w * 0.8, y + h * 0.6)], stroke=s, sw=max(1, lw - 1)))
        return {"label_y": cy + st["label_size"] * 0.35, "label_x": cx + w * 0.1}
    if typ == "milestone":
        prims.append(poly([(cx, y), (x + w, cy), (cx, y + h), (x, cy)], fill="#fefce8", stroke=s, sw=lw))
        return {"label_y": cy + st["small_size"] * 0.35, "label_x": cx}
    if typ == "plate":
        prims.append(rect(x, y, w, h, fill=f, stroke=s, sw=lw, rx=6))
        for i in range(3):
            for j in range(2):
                prims.append(circle(x + w * (0.2 + 0.3 * i), y + h * (0.3 + 0.4 * j), h * 0.08,
                                    fill="#e5e7eb", stroke="#9ca3af", sw=max(1, lw - 1)))
        return {"label_y": y + h + st["label_size"] * 1.3, "label_x": cx}
    # ---- 生物 / 组学 / 数据类图元 (标签统一放在图元下方) ----
    lab = {"label_y": y + h + st["label_size"] * 1.3, "label_x": cx}
    if typ == "tube":
        prims.append(poly([(x + w * 0.15, y + h * 0.12), (x + w * 0.85, y + h * 0.12), (x + w * 0.85, y + h * 0.5),
                           (cx, y + h), (x + w * 0.15, y + h * 0.5)], fill=f, stroke=s, sw=lw, extra=attr))
        prims.append(rect(x + w * 0.08, y, w * 0.84, h * 0.1, fill="#94a3b8", stroke=s, sw=max(1, lw - 1), rx=3))
        prims.append(rect(x + w * 0.15, y + h * 0.5, w * 0.7, h * 0.12, fill="#bfdbfe", stroke="none", sw=0))
        return lab
    if typ == "pipette":
        prims.append(rect(cx - w * 0.12, y, w * 0.24, h * 0.3, fill="#e2e8f0", stroke=s, sw=max(1, lw - 1), rx=4, extra=attr))
        prims.append(rect(cx - w * 0.16, y + h * 0.3, w * 0.32, h * 0.42, fill=f, stroke=s, sw=lw, rx=4))
        prims.append(poly([(cx - w * 0.12, y + h * 0.72), (cx + w * 0.12, y + h * 0.72), (cx, y + h)], fill="#cbd5e1", stroke=s, sw=max(1, lw - 1)))
        return lab
    if typ == "cellflask":
        # 细胞培养瓶: 顶部瓶颈+瓶盖, 瓶体上窄下宽, 下部为培养液
        prims.append(poly([(x + w * 0.08, y + h), (x, y + h * 0.38), (x + w, y + h * 0.38), (x + w * 0.92, y + h)],
                          fill=f, stroke=s, sw=lw, extra=attr))
        prims.append(rect(cx - w * 0.1, y + h * 0.14, w * 0.2, h * 0.25, fill=f, stroke=s, sw=lw))
        prims.append(rect(cx - w * 0.14, y + h * 0.06, w * 0.28, h * 0.09, fill="#94a3b8", stroke=s, sw=max(1, lw - 1), rx=2))
        prims.append(poly([(x + w * 0.1, y + h * 0.7), (x + w * 0.9, y + h * 0.7), (x + w * 0.92, y + h), (x + w * 0.08, y + h)],
                          fill="#dbeafe", stroke="none", sw=0, extra={"opacity": 0.8}))
        return lab
    if typ == "incubator":
        prims.append(rect(x, y, w, h, fill=f, stroke=s, sw=lw, rx=6, extra=attr))
        prims.append(rect(x + w * 0.08, y + h * 0.1, w * 0.5, h * 0.22, fill="#0f172a", stroke="none", sw=0, rx=3))
        prims.append(line([(x + w * 0.65, y + h * 0.5), (x + w * 0.92, y + h * 0.5)], stroke=s, sw=max(1, lw)))
        prims.append(line([(x + w * 0.08, y + h * 0.7), (x + w * 0.92, y + h * 0.7)], stroke="#94a3b8", sw=max(1, lw - 1)))
        return lab
    if typ == "centrifuge":
        prims.append(rect(x, y + h * 0.08, w, h * 0.84, fill=f, stroke=s, sw=lw, rx=10, extra=attr))
        prims.append(circle(cx, cy + h * 0.05, min(w, h) * 0.3, fill="#e2e8f0", stroke=s, sw=lw))
        for ang in (90, 210, 330):
            a = math.radians(ang)
            prims.append(circle(cx + math.cos(a) * min(w, h) * 0.18, cy + h * 0.05 + math.sin(a) * min(w, h) * 0.18,
                                min(w, h) * 0.05, fill="#64748b", stroke="none", sw=0))
        prims.append(circle(cx, cy + h * 0.05, min(w, h) * 0.04, fill=s, stroke="none", sw=0))
        return lab
    if typ == "microscope":
        prims.append(rect(x + w * 0.05, y + h * 0.85, w * 0.9, h * 0.12, fill=f, stroke=s, sw=lw, rx=3, extra=attr))
        prims.append(rect(cx - w * 0.08, y + h * 0.25, w * 0.16, h * 0.35, fill=f, stroke=s, sw=lw))
        prims.append(rect(cx - w * 0.1, y + h * 0.1, w * 0.2, h * 0.16, fill="#94a3b8", stroke=s, sw=max(1, lw - 1), rx=3))
        prims.append(line([(cx + w * 0.08, y + h * 0.3), (x + w * 0.75, y + h * 0.3), (x + w * 0.75, y + h * 0.85)], stroke=s, sw=lw))
        prims.append(rect(x + w * 0.25, y + h * 0.62, w * 0.5, h * 0.08, fill="#cbd5e1", stroke=s, sw=max(1, lw - 1)))
        prims.append(rect(cx - w * 0.07, y + h * 0.55, w * 0.14, h * 0.08, fill="#475569", stroke="none", sw=0))
        return lab
    if typ == "bioreactor":
        prims.append(rect(x + w * 0.1, y + h * 0.12, w * 0.8, h * 0.86, fill=f, stroke=s, sw=lw, rx=w * 0.3, extra=attr))
        prims.append(rect(x + w * 0.1, y + h * 0.5, w * 0.8, h * 0.4, fill="#dbeafe", stroke="none", sw=0, rx=w * 0.3))
        prims.append(line([(cx, y + h * 0.12), (cx, y + h * 0.85)], stroke=s, sw=lw))
        prims.append(line([(cx - w * 0.25, y + h * 0.8), (cx + w * 0.25, y + h * 0.8)], stroke=s, sw=lw))
        prims.append(line([(x + w * 0.3, y), (x + w * 0.3, y + h * 0.14)], stroke=s, sw=lw))
        prims.append(line([(x + w * 0.7, y), (x + w * 0.7, y + h * 0.14)], stroke=s, sw=lw))
        prims.append(circle(x + w * 0.3, y, 3, fill="#ef4444", stroke="none", sw=0))
        prims.append(circle(x + w * 0.7, y, 3, fill="#2563eb", stroke="none", sw=0))
        return lab
    if typ == "shaker":
        prims.append(rect(x, y + h * 0.6, w, h * 0.3, fill=f, stroke=s, sw=lw, rx=6, extra=attr))
        prims.append(poly([(cx - w * 0.2, y + h * 0.1), (cx + w * 0.2, y + h * 0.1), (cx + w * 0.28, y + h * 0.6),
                           (cx - w * 0.28, y + h * 0.6)], fill=f, stroke=s, sw=lw))
        for i in range(3):
            yy = y + h * (0.68 + 0.08 * i)
            prims.append(line([(x + w * 0.08, yy), (x + w * 0.35, yy)], stroke="#94a3b8", sw=max(1, lw - 1), dash="3 3"))
        return lab
    if typ == "freezer":
        prims.append(rect(x, y, w, h, fill=f, stroke=s, sw=lw, rx=6, extra=attr))
        prims.append(line([(x, y + h * 0.45), (x + w, y + h * 0.45)], stroke=s, sw=lw))
        prims.append(line([(x + w * 0.8, y + h * 0.15), (x + w * 0.8, y + h * 0.35)], stroke=s, sw=max(2, lw)))
        prims.append(line([(x + w * 0.8, y + h * 0.55), (x + w * 0.8, y + h * 0.9)], stroke=s, sw=max(2, lw)))
        prims.append(line([(x + w * 0.1, y + h * 0.6), (x + w * 0.6, y + h * 0.6)], stroke="#38bdf8", sw=max(1, lw - 1), dash="4 3"))
        return lab
    if typ == "computer":
        prims.append(rect(x + w * 0.08, y, w * 0.84, h * 0.62, fill=f, stroke=s, sw=lw, rx=4, extra=attr))
        prims.append(rect(x + w * 0.12, y + h * 0.05, w * 0.76, h * 0.52, fill="#e0f2fe", stroke="none", sw=0))
        prims.append(rect(cx - w * 0.06, y + h * 0.62, w * 0.12, h * 0.18, fill="#94a3b8", stroke="none", sw=0))
        prims.append(rect(x + w * 0.25, y + h * 0.8, w * 0.5, h * 0.12, fill=f, stroke=s, sw=max(1, lw - 1), rx=3))
        return lab
    if typ == "sequencer":
        prims.append(rect(x, y + h * 0.1, w, h * 0.8, fill=f, stroke=s, sw=lw, rx=6, extra=attr))
        for i in range(5):
            prims.append(line([(x + w * (0.12 + 0.18 * i), y + h * 0.3), (x + w * (0.12 + 0.18 * i), y + h * 0.8)],
                              stroke="#2563eb", sw=max(1, lw - 1), dash="2 2"))
        prims.append(rect(x + w * 0.08, y + h * 0.14, w * 0.36, h * 0.12, fill="#0f172a", stroke="none", sw=0, rx=2))
        return lab
    if typ == "gel":
        prims.append(rect(x, y, w, h, fill="#f8fafc", stroke=s, sw=lw, rx=3, extra=attr))
        for i in range(4):
            lx = x + w * (0.2 + 0.2 * i)
            prims.append(rect(lx - 3, y + h * 0.08, 6, h * 0.06, fill="#334155", stroke="none", sw=0))
            for j, fy in enumerate((0.35, 0.55, 0.72)):
                if (i + j) % 2 == 0:
                    prims.append(line([(lx - 8, y + h * fy), (lx + 8, y + h * fy)], stroke="#1d4ed8", sw=max(2, lw), dash="5 2"))
        return lab
    if typ == "waterbath":
        prims.append(rect(x, y + h * 0.25, w, h * 0.7, fill="#e0f2fe", stroke=s, sw=lw, rx=4, extra=attr))
        for i in range(3):
            x0 = x + w * (0.1 + 0.3 * i)
            prims.append(line([(x0, y + h * 0.45), (x0 + w * 0.1, y + h * 0.4), (x0 + w * 0.2, y + h * 0.45)],
                              stroke="#0284c7", sw=max(1, lw - 1)))
        prims.append(circle(x + w * 0.85, y + h * 0.1, h * 0.06, fill="#f87171", stroke="none", sw=0))
        return lab
    # generic / stage
    fill = "#eff6ff" if typ == "stage" else f
    rx = 8 if typ == "generic" else 12
    prims.append(rect(x, y, w, h, fill=fill, stroke=s, sw=lw, rx=rx, extra=attr))
    if typ == "stage":
        prims.append(line([(x, y + h * 0.3), (x + w, y + h * 0.3)], stroke=s, sw=max(1, lw - 1)))
        return {"label_y": y + h * 0.22, "label_x": cx}
    return {"label_y": cy + st["label_size"] * 0.35, "label_x": cx}


# ---------------------------------------------------------------- 绘制
def wrap_tokens(s, size, max_w):
    """按 token 换行: ASCII 词/数字/单位不拆开, CJK 逐字, 优先在空格处断行。"""
    tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9.\-/°%+]*|\s+|.", str(s))
    lines, cur = [], ""
    for tok in tokens:
        if tok == "\n":
            lines.append(cur.rstrip())
            cur = ""
            continue
        cand = cur + tok
        if cur and text_width(cand.rstrip(), size) > max_w:
            if tok.isspace():
                lines.append(cur.rstrip())
                cur = ""
                continue
            if tok in _CLOSE_PUNCT or cur[-1] in _OPEN_PUNCT:
                cur = cand  # 闭合标点不另起一行, 左括号不留在行尾
                continue
            lines.append(cur.rstrip())
            cur = tok
        else:
            cur = cand
    lines.append(cur.rstrip())
    return [l for l in lines if l] or [""]


def _overlap(a, b):
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def _place_label(pts, tw, th, size, occupied):
    """在最长段上寻找不与节点/已放置标签重叠的位置; 沿段滑动 + 垂直偏移, 取重叠最小者。"""
    best, bi = 0, 0
    for i in range(len(pts) - 1):
        d = math.dist(pts[i], pts[i + 1])
        if d > best:
            best, bi = d, i
    (x0, y0), (x1, y1) = pts[bi], pts[bi + 1]
    horizontal = abs(x1 - x0) >= abs(y1 - y0)
    cands = []
    for f in (0.5, 0.35, 0.65, 0.2, 0.8):
        mx, my = x0 + (x1 - x0) * f, y0 + (y1 - y0) * f
        for off in (14, -14, 28, -28):
            cx = mx + (0 if horizontal else off)
            cy = my + (off if horizontal else 0)
            box = (cx - tw / 2 - 4, cy - th / 2 - 2, cx + tw / 2 + 4, cy + th / 2 + 2)
            if not any(_overlap(box, o) for o in occupied):
                return cx, cy + size * 0.35, box
            cands.append((box, sum(_overlap_area(box, o) for o in occupied)))
    if cands:
        box, _ = min(cands, key=lambda t: t[1])
        return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2 + size * 0.35, box
    return x0, y0, (x0, y0, x0 + tw, y0 + th)


def _overlap_area(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return max(0, w) * max(0, h)


def _step_of_node(ir, nid):
    """节点自身无 step 时, 从 steps 列表中查绑定该节点的步骤编号。"""
    for s in ir.get("steps") or []:
        if s.get("node") == nid:
            return s.get("n")
    return None


def _in_phase(rank, ph):
    """节点 rank 是否属于该阶段: 支持 rank n 或 rank_from-rank_to 区间。"""
    if rank is None:
        return False
    if ph.get("rank_from") is not None:
        return ph["rank_from"] <= float(rank) <= ph.get("rank_to", ph["rank_from"])
    return float(rank) == float(ph.get("rank", -1))


def render(ir):
    st = dict(DEFAULT_STYLE, **ir.get("style", {}))
    st["kinds"] = dict(DEFAULT_STYLE["kinds"], **ir.get("style", {}).get("kinds", {}))
    ir["style"] = st
    W, H = ir["canvas"]["width"], ir["canvas"]["height"]
    layers = {k: [] for k in ("canvas", "grid", "apparatus", "flows", "labels", "legend", "title", "annotations")}
    layers["canvas"].append(rect(0, 0, W, H, fill=st["bg"]))
    nodes, edges = ir["_nodes"], ir["_edges"]

    # 阶段泳道: 横向流程(lr)画成纵向分区, 纵向流程(tb)画成横向分区, 避免多条泳道互相叠压
    phases = ir.get("phases") or []
    if phases:
        horizontal_bands = ir.get("direction", "lr") == "tb"
        gy0 = min(n["y"] for n in nodes.values()) - 40
        gy1 = max(n["y"] + n["h"] + n.get("_label_h", 0) for n in nodes.values()) + 20
        gx0 = min(n["x"] for n in nodes.values()) - 40
        gx1 = max(n["x"] + n["w"] for n in nodes.values()) + 40
        for ph in phases:
            ranks = [k for k, n in nodes.items() if _in_phase(n.get("rank"), ph)]
            if not ranks:
                continue
            if horizontal_bands:
                y0 = min(nodes[k]["y"] for k in ranks) - 40
                y1 = max(nodes[k]["y"] + nodes[k]["h"] + nodes[k].get("_label_h", 0) for k in ranks) + 20
                box = (gx0, y0, gx1 - gx0, y1 - y0)
                lx, ly, anchor = gx0 + 14, y0 + st["small_size"] * 1.2, "start"
            else:
                x0 = min(nodes[k]["x"] for k in ranks) - 40
                x1 = max(nodes[k]["x"] + nodes[k]["w"] for k in ranks) + 40
                box = (x0, gy0, x1 - x0, gy1 - gy0)
                lx, ly, anchor = x0 + 14, gy0 + st["small_size"] * 1.2, "start"
            layers["grid"].append(rect(box[0], box[1], box[2], box[3], fill=ph.get("fill", "#f8fafc"),
                                      stroke="#cbd5e1", sw=1, rx=10, dash="4 4",
                                      extra={"data-phase-id": ph.get("id", "")}))
            layers["grid"].append(text(lx, ly, ph.get("label", ""), size=st["small_size"], fill=st["muted"],
                                       weight="bold", anchor=anchor,
                                       extra={"data-phase-id": ph.get("id", ""), "data-role": "phase-label"}))

    # 节点标签预先排版(供连线标签避让)
    inside_types = {"source", "waste", "instrument", "milestone", "stage", "generic"}
    label_plan = {}
    for n in nodes.values():
        label = n.get("label", n["id"])
        size = n.get("label_size", st["label_size"])
        inside = n.get("type", "generic") in inside_types
        attrs = n.get("attrs") or {}
        attr_text = attrs.get("value") or attrs.get("note") or ""
        if inside:
            maxw = n["w"] * (0.55 if n.get("type") == "milestone" else 0.92)
        else:
            maxw = max(n["w"] * 2.0, 160)
        lines = wrap_tokens(label, size, maxw)
        while inside and size > 12 and len(lines) > (3 if n.get("type") == "milestone" else 2):
            size -= 2
            lines = wrap_tokens(label, size, maxw)
        lh = size * 1.25
        if inside:
            cy = n["y"] + n["h"] / 2 if n.get("type") != "stage" else n["y"] + n["h"] * 0.22
            ty = cy - (len(lines) - 1) * lh / 2 + size * 0.35
        else:
            ty = n["y"] + n["h"] + size * 1.3
        bottom = ty + (len(lines) - 1) * lh + size * 0.35 + (st["small_size"] * 1.6 if attr_text else 0)
        box = (n["x"] + n["w"] / 2 - maxw / 2, ty - size * 1.05,
               n["x"] + n["w"] / 2 + maxw / 2, bottom)
        label_plan[n["id"]] = {"lines": lines, "size": size, "ty": ty, "lh": lh, "box": box,
                               "inside": inside, "attr": attr_text}

    # 边(流向)
    occupied = [(n["x"] - 4, n["y"] - 4, n["x"] + n["w"] + 4, n["y"] + n["h"] + 4) for n in nodes.values()]
    occupied += [p["box"] for p in label_plan.values()]
    arrowheads = []  # 箭头最后绘制, 避免被标签底色盖住
    for e in edges:
        kind = e.get("kind", "flow")
        ks = st["kinds"].get(kind, st["kinds"]["flow"])
        color = e.get("color", ks["color"])
        dash = e.get("dash", ks["dash"])
        pts = e["pts"]
        # 末段缩短一个箭头长度, 避免圆头线帽盖住箭头
        short = list(pts)
        if len(short) >= 2:
            (x0, y0), (x1, y1) = short[-2], short[-1]
            d = math.dist((x0, y0), (x1, y1))
            if d > 1:
                cut = min(d, 12 + st["line_width"])
                short[-1] = [x1 - (x1 - x0) / d * cut, y1 - (y1 - y0) / d * cut]
        layers["flows"].append(line(short, stroke=color, sw=st["line_width"], dash=dash,
                                    extra={"data-edge-id": e.get("id", "")}))
        arrowheads.append(arrow_head(pts[-1], pts[-2], size=12 + st["line_width"], color=color))
        lbl = e.get("label")
        if lbl:
            tw = text_width(lbl, st["small_size"])
            th = st["small_size"] * 1.3
            cx, cy, box = _place_label(pts, tw, th, st["small_size"], occupied)
            occupied.append(box)
            layers["labels"].append(rect(box[0], box[1], box[2] - box[0], box[3] - box[1],
                                         fill=st["bg"], stroke="none", sw=0, rx=3,
                                         extra={"data-edge-id": e.get("id", ""), "data-role": "edge-label-bg"}))
            layers["labels"].append(text(cx, cy, lbl, size=st["small_size"], fill=color, anchor="middle",
                                         weight="bold", extra={"data-edge-id": e.get("id", "")}))

    # 节点
    for n in nodes.values():
        lp = draw_glyph(layers["apparatus"], n, st, None)
        plan = label_plan[n["id"]]
        size, lh, ty = plan["size"], plan["lh"], plan["ty"]
        if not plan["inside"]:
            b = plan["box"]
            layers["labels"].append(rect(b[0], b[1], b[2] - b[0], b[3] - b[1], fill=st["bg"], stroke="none",
                                         sw=0, rx=3, extra={"data-node-id": n["id"], "data-role": "node-label-bg"}))
        for i, ln in enumerate(plan["lines"]):
            layers["labels"].append(text(lp["label_x"], ty + i * lh, ln, size=size, fill=st["text"],
                                         anchor="middle", extra={"data-node-id": n["id"], "data-role": "node-label"}))
        # 步骤编号徽章(节点未写 step 时, 回退到 steps 列表中绑定该节点的编号)
        step = n.get("step")
        if step is None:
            step = _step_of_node(ir, n["id"])
        if step is not None:
            bx, by, br = n["x"] + 4, n["y"] + 4, size * 0.75
            layers["labels"].append(circle(bx, by, br, fill=st["palette"][0], stroke=st["bg"], sw=2,
                                          extra={"data-node-id": n["id"], "data-step": str(step)}))
            layers["labels"].append(text(bx, by + size * 0.28, str(step), size=size * 0.8, fill="#ffffff",
                                         anchor="middle", weight="bold", extra={"data-node-id": n["id"]}))
        # 参数标注
        if plan["attr"]:
            layers["annotations"].append(text(lp["label_x"], ty + len(plan["lines"]) * lh + size * 0.6,
                                              plan["attr"], size=st["small_size"], fill=st["muted"],
                                              anchor="middle",
                                              extra={"data-node-id": n["id"], "data-role": "node-attr"}))

    # 标题
    layers["labels"] += arrowheads
    if ir.get("title"):
        layers["title"].append(text(W / 2, ir.get("_title_baseline") or margin_top(ir, st), ir["title"],
                                    size=st["title_size"], fill=st["text"], anchor="middle", weight="bold",
                                    extra={"data-role": "title"}))
    if ir.get("subtitle"):
        layers["title"].append(text(W / 2, ir.get("_subtitle_baseline") or margin_top(ir, st), ir["subtitle"],
                                    size=st["small_size"], fill=st["muted"], anchor="middle",
                                    extra={"data-role": "subtitle"}))

    # 图例(左下, 超宽自动换行)
    legend = ir.get("legend")
    if legend is None:
        used = []
        for e in edges:
            k = e.get("kind", "flow")
            if k not in used:
                used.append(k)
        legend = [{"key": k, "label": st["kind_labels"].get(k, k)} for k in used]
    if legend:
        lx = 70
        # 先按宽度分行, 再从底部向上排, 保证换行后不出画布
        rows, cur_row, cur = [], [], lx
        for ent in legend:
            need = 48 + text_width(ent.get("label", ent.get("key", "")), st["small_size"]) + 36
            if cur + need > W - 40 and cur_row:
                rows.append(cur_row)
                cur_row, cur = [], lx
            cur_row.append(ent)
            cur += need
        if cur_row:
            rows.append(cur_row)
        row_idx = {id(e): i for i, r in enumerate(rows) for e in r}
        ly = H - 46 - (len(rows) - 1) * st["small_size"] * 1.8
        layers["legend"].append(text(lx, ly - st["small_size"] * 1.8, "图例", size=st["small_size"],
                                     fill=st["muted"], weight="bold", extra={"data-role": "legend-title"}))
        cur, prev = lx, -1
        for ent in legend:
            i = row_idx[id(ent)]
            if i != prev:
                cur, prev = lx, i
            ly = H - 46 - (len(rows) - 1 - i) * st["small_size"] * 1.8
            key = ent.get("key", "")
            ks = st["kinds"].get(key, {"color": ent.get("color", st["palette"][0]), "dash": ent.get("dash")})
            color = ent.get("color", ks["color"])
            dash = ent.get("dash", ks["dash"])
            label = ent.get("label", key)
            need = 48 + text_width(label, st["small_size"]) + 36
            layers["legend"].append(line([(cur, ly), (cur + 40, ly)], stroke=color, sw=st["line_width"], dash=dash,
                                         extra={"data-legend-key": key}))
            layers["legend"].append(arrow_head((cur + 40, ly), (cur, ly), size=10, color=color))
            layers["legend"].append(text(cur + 48, ly + st["small_size"] * 0.35, label,
                                         size=st["small_size"], fill=st["text"], extra={"data-legend-key": key}))
            cur += need

    # 注释
    for a in ir.get("annotations", []):
        layers["annotations"].append(text(a["x"], a["y"], a["text"], size=a.get("size", st["small_size"]),
                                          fill=st["muted"], anchor=a.get("anchor", "start")))
    return layers


def margin_top(ir, st):
    return ir.get("canvas", {}).get("margin", 70)


# ---------------------------------------------------------------- 后端: SVG
def _esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def to_svg(ir, layers):
    st = ir["style"]
    W, H = ir["canvas"]["width"], ir["canvas"]["height"]
    font = st["font"]
    out = []
    out.append('<?xml version="1.0" encoding="UTF-8"?>')
    out.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:g}" height="{H:g}" '
               f'viewBox="0 0 {W:g} {H:g}" font-family="{_esc(font)}">'
               f'<title>{_esc(ir.get("title", ""))}</title>'
               f'<desc>scifig IR render; case={_esc(ir.get("case_id", ""))}</desc>')
    # 把 IR 嵌入 SVG: 编辑后仍可用 --from-svg 重新渲染, SVG 自身即"可编辑源文件"
    public_ir = {k: v for k, v in ir.items() if not k.startswith("_") or k == "_compiled_from"}
    out.append(f'<metadata id="scifig-ir">{_esc(json.dumps(public_ir, ensure_ascii=False))}</metadata>')
    for name in ("canvas", "grid", "apparatus", "flows", "labels", "legend", "title", "annotations"):
        prims = layers.get(name, [])
        if not prims:
            continue
        out.append(f'<g id="layer-{name}" data-layer="{name}">')
        for p in prims:
            out.append(_prim_svg(p))
        out.append("</g>")
    out.append("</svg>")
    return "\n".join(out)


def _prim_svg(p):
    t = p["t"]
    extra = {k: v for k, v in p.items() if k.startswith("data-")}
    attrs = " ".join(f'{k}="{_esc(v)}"' for k, v in extra.items())
    dash = f' stroke-dasharray="{p["dash"]}"' if p.get("dash") else ""
    op = f' opacity="{p["opacity"]}"' if p.get("opacity") is not None else ""
    if t == "rect":
        return (f'<rect x="{p["x"]:g}" y="{p["y"]:g}" width="{p["w"]:g}" height="{p["h"]:g}" '
                f'rx="{p["rx"]:g}" fill="{_esc(p["fill"])}" stroke="{_esc(p["stroke"])}" '
                f'stroke-width="{p["sw"]:g}"{dash}{op} {attrs}/>')
    if t == "line":
        pts = " ".join(f"{x:g},{y:g}" for x, y in p["pts"])
        return (f'<polyline points="{pts}" fill="none" stroke="{_esc(p["stroke"])}" '
                f'stroke-width="{p["sw"]:g}" stroke-linecap="{p.get("cap", "round")}" '
                f'stroke-linejoin="round"{dash}{op} {attrs}/>')
    if t == "poly":
        pts = " ".join(f"{x:g},{y:g}" for x, y in p["pts"])
        return (f'<polygon points="{pts}" fill="{_esc(p["fill"])}" stroke="{_esc(p["stroke"])}" '
                f'stroke-width="{p["sw"]:g}" stroke-linejoin="round"{dash}{op} {attrs}/>')
    if t == "circle":
        return (f'<circle cx="{p["cx"]:g}" cy="{p["cy"]:g}" r="{p["r"]:g}" fill="{_esc(p["fill"])}" '
                f'stroke="{_esc(p["stroke"])}" stroke-width="{p["sw"]:g}"{dash}{op} {attrs}/>')
    if t == "text":
        w = f' font-weight="{p["weight"]}"' if p.get("weight", "normal") != "normal" else ""
        it = ' font-style="italic"' if p.get("italic") else ""
        return (f'<text x="{p["x"]:g}" y="{p["y"]:g}" font-size="{p["size"]:g}" fill="{_esc(p["fill"])}" '
                f'text-anchor="{p["anchor"]}"{w}{it} {attrs}>{_esc(p["text"])}</text>')
    return ""


# ---------------------------------------------------------------- 后端: matplotlib
def to_mpl(ir, layers, out_png=None, out_pdf=None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle, Circle, Polygon as MPoly
    from matplotlib import font_manager as fm

    st = ir["style"]
    W, H = ir["canvas"]["width"], ir["canvas"]["height"]
    font_path, _ = find_cjk_font()
    family = None
    if font_path:
        try:
            fm.fontManager.addfont(font_path)
            family = fm.FontProperties(fname=font_path).get_name()
        except Exception:
            family = None
    if not family:
        names = [f.name for f in fm.fontManager.ttflist
                 if re.search(r"CJK|Han|Hei|YaHei|WenQuanYi|PingFang|SimHei|Microsoft", f.name)]
        family = names[0] if names else "DejaVu Sans"
    plt.rcParams["font.family"] = family
    plt.rcParams["pdf.fonttype"] = 42
    plt.rcParams["svg.fonttype"] = "none"
    plt.rcParams["axes.unicode_minus"] = False
    fig = plt.figure(figsize=(W / 96, H / 96), dpi=96)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, W)
    ax.set_ylim(H, 0)
    ax.axis("off")
    k = 0.75  # px -> pt

    def dash_of(d):
        if not d:
            return None
        parts = [float(v) * k for v in str(d).replace(",", " ").split()]
        return tuple(parts) if len(parts) % 2 == 0 else tuple(parts * 2)

    for name in ("canvas", "grid", "apparatus", "flows", "labels", "legend", "title", "annotations"):
        for p in layers.get(name, []):
            t = p["t"]
            if t == "rect":
                ax.add_patch(Rectangle((p["x"], p["y"]), p["w"], p["h"],
                                       facecolor=p["fill"] if p["fill"] != "none" else "none",
                                       edgecolor=p["stroke"] if p["stroke"] != "none" else "none",
                                       linewidth=p["sw"] * k, linestyle="--" if p.get("dash") else "-"))
            elif t == "line":
                xs = [q[0] for q in p["pts"]]
                ys = [q[1] for q in p["pts"]]
                ax.plot(xs, ys, color=p["stroke"], linewidth=p["sw"] * k,
                        linestyle=(0, dash_of(p.get("dash"))) if p.get("dash") else "-",
                        solid_capstyle=p.get("cap", "round"))
            elif t == "poly":
                ax.add_patch(MPoly(p["pts"], closed=True,
                                   facecolor=p["fill"] if p["fill"] != "none" else "none",
                                   edgecolor=p["stroke"] if p["stroke"] != "none" else "none",
                                   linewidth=p["sw"] * k, linestyle=(0, dash_of(p.get("dash"))) if p.get("dash") else "-"))
            elif t == "circle":
                ax.add_patch(Circle((p["cx"], p["cy"]), p["r"],
                                    facecolor=p["fill"] if p["fill"] != "none" else "none",
                                    edgecolor=p["stroke"] if p["stroke"] != "none" else "none",
                                    linewidth=p["sw"] * k, linestyle=(0, dash_of(p.get("dash"))) if p.get("dash") else "-"))
            elif t == "text":
                ha = {"start": "left", "middle": "center", "end": "right"}.get(p["anchor"], "left")
                ax.text(p["x"], p["y"], p["text"], fontsize=p["size"] * k, color=p["fill"], ha=ha,
                        va="baseline", fontweight=p.get("weight", "normal"),
                        fontstyle="italic" if p.get("italic") else "normal", fontfamily=family)
    if out_pdf:
        fig.savefig(out_pdf, format="pdf")
    if out_png:
        fig.savefig(out_png, format="png", dpi=int(ir["canvas"].get("dpi", 300)))
    plt.close(fig)
    return family


# ---------------------------------------------------------------- 后端: PPTX
def to_pptx(ir, layers, out):
    from pptx import Presentation
    from pptx.util import Emu
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
    from pptx.oxml.ns import qn
    import copy

    st = ir["style"]
    W, H = ir["canvas"]["width"], ir["canvas"]["height"]
    prs = Presentation()
    prs.slide_width = Emu(int(W * 9525))
    prs.slide_height = Emu(int(H * 9525))
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    font_path, _ = find_cjk_font()
    family = None
    if font_path:
        try:
            import matplotlib.font_manager as fm
            fm.fontManager.addfont(font_path)
            family = fm.FontProperties(fname=font_path).get_name()
        except Exception:
            family = None
    if not family:
        family = "Microsoft YaHei"

    def rgb(c):
        if not c or c == "none":
            return None
        return RGBColor(*hex_to_rgb(c))

    def E(v):
        return Emu(int(v * 9525))

    for name in ("canvas", "grid", "apparatus", "flows", "labels", "legend", "title", "annotations"):
        for p in layers.get(name, []):
            t = p["t"]
            tag = name
            if t == "rect":
                shp = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if p["rx"] else MSO_SHAPE.RECTANGLE,
                                             E(p["x"]), E(p["y"]), E(p["w"]), E(p["h"]))
                if p["rx"]:
                    shp.adjustments[0] = min(0.5, p["rx"] / max(1, min(p["w"], p["h"])))
                if rgb(p["fill"]):
                    shp.fill.solid()
                    shp.fill.fore_color.rgb = rgb(p["fill"])
                else:
                    shp.fill.background()
                if rgb(p["stroke"]):
                    shp.line.color.rgb = rgb(p["stroke"])
                    shp.line.width = Emu(int(p["sw"] * 9525))
                    if p.get("dash"):
                        ln = shp.line._get_or_add_ln()
                        pd = ln.makeelement(qn("a:prstDash"), {"val": "dash"})
                        ln.append(pd)
                else:
                    shp.line.fill.background()
                shp.name = f"{tag}:{p.get('data-node-id', p.get('data-phase-id', 'rect'))}"
            elif t == "line":
                pts = p["pts"]
                for i in range(len(pts) - 1):
                    (x0, y0), (x1, y1) = pts[i], pts[i + 1]
                    cn = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, E(x0), E(y0), E(x1), E(y1))
                    cn.line.color.rgb = rgb(p["stroke"]) or RGBColor(0, 0, 0)
                    cn.line.width = Emu(int(p["sw"] * 9525))
                    if p.get("dash"):
                        ln = cn.line._get_or_add_ln()
                        ln.append(ln.makeelement(qn("a:prstDash"), {"val": "dash"}))
                    if i == len(pts) - 2:
                        ln = cn.line._get_or_add_ln()
                        ln.append(ln.makeelement(qn("a:tailEnd"), {"type": "triangle", "w": "med", "len": "med"}))
                    cn.name = f"{tag}:{p.get('data-edge-id', p.get('data-legend-key', 'line'))}"
            elif t == "poly":
                fb = slide.shapes.build_freeform(E(p["pts"][0][0]), E(p["pts"][0][1]), scale=1.0)
                fb.add_line_segments([(E(x), E(y)) for x, y in p["pts"][1:]], close=True)
                shp = fb.convert_to_shape()
                if rgb(p["fill"]):
                    shp.fill.solid()
                    shp.fill.fore_color.rgb = rgb(p["fill"])
                else:
                    shp.fill.background()
                if rgb(p["stroke"]):
                    shp.line.color.rgb = rgb(p["stroke"])
                    shp.line.width = Emu(int(p["sw"] * 9525))
                else:
                    shp.line.fill.background()
                shp.name = f"{tag}:{p.get('data-node-id', 'poly')}"
            elif t == "circle":
                shp = slide.shapes.add_shape(MSO_SHAPE.OVAL, E(p["cx"] - p["r"]), E(p["cy"] - p["r"]),
                                             E(2 * p["r"]), E(2 * p["r"]))
                if rgb(p["fill"]):
                    shp.fill.solid()
                    shp.fill.fore_color.rgb = rgb(p["fill"])
                else:
                    shp.fill.background()
                if rgb(p["stroke"]):
                    shp.line.color.rgb = rgb(p["stroke"])
                    shp.line.width = Emu(int(p["sw"] * 9525))
                else:
                    shp.line.fill.background()
                shp.name = f"{tag}:{p.get('data-node-id', 'circle')}"
            elif t == "text":
                size = max(1, int(round(p["size"] * 0.75)))
                est_w = text_width(p["text"], p["size"]) + 10
                anchor = p["anchor"]
                if anchor == "middle":
                    left = p["x"] - est_w / 2
                elif anchor == "end":
                    left = p["x"] - est_w
                else:
                    left = p["x"]
                box = slide.shapes.add_textbox(E(left), E(p["y"] - p["size"] * 1.1), E(est_w), E(p["size"] * 1.5))
                tf = box.text_frame
                tf.word_wrap = False
                tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
                para = tf.paragraphs[0]
                from pptx.enum.text import PP_ALIGN
                para.alignment = {"start": PP_ALIGN.LEFT, "middle": PP_ALIGN.CENTER, "end": PP_ALIGN.RIGHT}[anchor]
                run = para.add_run()
                run.text = p["text"]
                run.font.size = Emu(int(size * 12700))
                run.font.bold = p.get("weight") == "bold"
                run.font.name = family
                run.font.color.rgb = rgb(p["fill"]) or RGBColor(0, 0, 0)
                box.name = f"{tag}:{p.get('data-node-id', p.get('data-edge-id', 'text'))}"
    prs.save(out)
    return family


# ---------------------------------------------------------------- 图表
def render_chart(ir, outdir, stem="figure"):
    """数据图表: 原生 matplotlib(PNG/PDF/SVG) + 可编辑 PPTX 原生图表。"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager as fm
    st = dict(DEFAULT_STYLE, **(ir.get("style") or {}))
    ir["style"] = st
    font_path, _ = find_cjk_font()
    family = None
    if font_path:
        try:
            fm.fontManager.addfont(font_path)
            family = fm.FontProperties(fname=font_path).get_name()
        except Exception:
            family = None
    plt.rcParams["font.family"] = family or "DejaVu Sans"
    plt.rcParams["pdf.fonttype"] = 42
    plt.rcParams["axes.unicode_minus"] = False
    ch = ir["chart"]
    kind = ch.get("kind", "bar")
    fig, ax = plt.subplots(figsize=(10, 6), dpi=100)
    palette = st["palette"]
    series = ch.get("series", [])
    all_x = []
    for s in series:
        for d in s.get("data", []):
            if d.get("x") not in all_x:
                all_x.append(d.get("x"))
    n = max(1, len(series))
    width = 0.8 / n
    for i, s in enumerate(series):
        xs = [d.get("x") for d in s.get("data", [])]
        ys = [d.get("y") for d in s.get("data", [])]
        es = [d.get("sd") for d in s.get("data", [])]
        es = [e if e is not None else 0 for e in es]
        color = s.get("color", palette[i % len(palette)])
        if kind == "line":
            ax.errorbar(range(len(xs)), ys, yerr=es if any(es) else None, marker="o", color=color,
                        label=s.get("name", f"系列{i+1}"), capsize=3, linewidth=2)
        else:
            ax.bar([x + (i - (n - 1) / 2) * width for x in range(len(xs))], ys, width=width * 0.9,
                   yerr=es if any(es) else None, color=color, label=s.get("name", f"系列{i+1}"),
                   capsize=3, edgecolor="white", linewidth=0.5)
    ax.set_xticks(range(len(all_x)))
    ax.set_xticklabels([str(x) for x in all_x])
    ax.set_xlabel(ch.get("x_label", ""))
    ax.set_ylabel(ch.get("y_label", ""))
    if ch.get("title"):
        ax.set_title(ch["title"])
    if ch.get("y_lim"):
        ax.set_ylim(*ch["y_lim"])
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis="y", linestyle="--", alpha=0.3)
    if len(series) > 1 or series and series[0].get("name"):
        ax.legend(frameon=False)
    fig.tight_layout()
    outs = {}
    for fmt in ("png", "pdf", "svg"):
        p = os.path.join(outdir, f"{stem}.{fmt}")
        fig.savefig(p, format=fmt, dpi=int(ir["canvas"].get("dpi", 300)))
        outs[fmt] = p
    plt.close(fig)
    # 可编辑 PPTX 原生图表
    try:
        from pptx import Presentation
        from pptx.chart.data import CategoryChartData
        from pptx.enum.chart import XL_CHART_TYPE
        from pptx.util import Inches
        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        cd = CategoryChartData()
        cd.categories = [str(x) for x in all_x]
        for s in series:
            ys = [d.get("y") for d in s.get("data", [])]
            cd.add_series(s.get("name", "系列"), ys)
        ct = XL_CHART_TYPE.LINE_MARKERS if kind == "line" else XL_CHART_TYPE.COLUMN_CLUSTERED
        gf = slide.shapes.add_chart(ct, Inches(0.5), Inches(0.5), Inches(9), Inches(5.5), cd)
        gf.chart.has_legend = len(series) > 1
        p = os.path.join(outdir, f"{stem}.pptx")
        prs.save(p)
        outs["pptx"] = p
    except Exception as e:  # 不因 PPTX 失败而中断
        outs["pptx_error"] = str(e)
    return outs


# ---------------------------------------------------------------- CLI
def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="IR -> SVG/PNG/PDF/PPTX")
    ap.add_argument("ir")
    ap.add_argument("--out", required=True)
    ap.add_argument("--formats", default="svg,png,pdf,pptx")
    ap.add_argument("--stem", default=None)
    ap.add_argument("--emit-prims", default=None)
    ap.add_argument("--layout-check", action="store_true")
    ap.add_argument("--from-svg", action="store_true", help="输入是本工具生成的 SVG: 从 <metadata id=scifig-ir> 还原 IR 后重绘")
    ap.add_argument("--report", default=None, help="把渲染报告另存为 JSON")
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    if a.from_svg or a.ir.lower().endswith(".svg"):
        with open(a.ir, encoding="utf-8") as f:
            svg_text = f.read()
        m = re.search(r'<metadata id="scifig-ir">(.*?)</metadata>', svg_text, re.S)
        if not m:
            print(json.dumps({"errors": [f"{a.ir}: 未找到 <metadata id=scifig-ir>, 不是本工具生成的 SVG"]}, ensure_ascii=False))
            return 2
        ir = json.loads(html_unescape(m.group(1)))
        stem = a.stem or ir.get("output_stem", "figure")
    else:
        with open(a.ir, encoding="utf-8") as f:
            ir = json.load(f)
        stem = a.stem or ir.get("output_stem", "figure")
    fmts = [s.strip() for s in a.formats.split(",") if s.strip()]
    report = {"case_id": ir.get("case_id"), "figure_type": ir.get("figure_type"), "files": {}, "errors": []}
    if ir.get("figure_type") == "chart" and ir.get("chart"):
        outs = render_chart(ir, a.out, stem)
        report["files"] = outs
        report["backend"] = "matplotlib-chart"
    else:
        layout(ir)
        layers = render(ir)
        if a.emit_prims:
            with open(a.emit_prims, "w", encoding="utf-8") as f:
                json.dump(layers, f, ensure_ascii=False)
        font_path, how = find_cjk_font()
        report["font"] = {"path": font_path, "found_via": how}
        if "svg" in fmts:
            p = os.path.join(a.out, f"{stem}.svg")
            with open(p, "w", encoding="utf-8") as f:
                f.write(to_svg(ir, layers))
            report["files"]["svg"] = p
        if "png" in fmts or "pdf" in fmts:
            try:
                fam = to_mpl(ir, layers,
                              out_png=os.path.join(a.out, f"{stem}.png") if "png" in fmts else None,
                              out_pdf=os.path.join(a.out, f"{stem}.pdf") if "pdf" in fmts else None)
                report["mpl_font"] = fam
                for k in ("png", "pdf"):
                    if k in fmts:
                        report["files"][k] = os.path.join(a.out, f"{stem}.{k}")
                if "png" in fmts:
                    _fix_png_dpi(os.path.join(a.out, f"{stem}.png"), int(ir["canvas"].get("dpi", 300)))
            except Exception as e:
                report["errors"].append(f"matplotlib export failed: {e}")
        if "pptx" in fmts:
            try:
                fam = to_pptx(ir, layers, os.path.join(a.out, f"{stem}.pptx"))
                report["files"]["pptx"] = os.path.join(a.out, f"{stem}.pptx")
                report["pptx_font"] = fam
            except Exception as e:
                report["errors"].append(f"pptx export failed: {e}")
        if a.layout_check:
            report["layout"] = layout_check(ir)
    if a.report:
        with open(a.report, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not report["errors"] or any(k in report["files"] for k in ("svg", "png", "pdf")) else 1


def _fix_png_dpi(path, dpi):
    try:
        from PIL import Image
        im = Image.open(path)
        im.save(path, dpi=(dpi, dpi))
    except Exception:
        pass


def layout_check(ir):
    nodes = ir["_nodes"]
    W, H = ir["canvas"]["width"], ir["canvas"]["height"]
    issues = []
    ids = list(nodes)
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            a, b = nodes[ids[i]], nodes[ids[j]]
            if a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"] and \
               a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]:
                issues.append(f"node overlap: {ids[i]} <-> {ids[j]}")
    for k, n in nodes.items():
        if n["x"] < 0 or n["y"] < 0 or n["x"] + n["w"] > W or n["y"] + n["h"] + 40 > H:
            issues.append(f"node out of canvas: {k}")
    return {"ok": not issues, "issues": issues}


if __name__ == "__main__":
    sys.exit(main())
