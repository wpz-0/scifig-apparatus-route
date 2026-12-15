"""Scene normalisation and layout for apparatus / flow / route / chart scenes."""
from __future__ import annotations

import math
from typing import Any

from sd_common import FontMetrics, clamp, nice_ticks, fmt_num


class SceneError(ValueError):
    pass


DEFAULT_NODE_SIZE = (156.0, 60.0)
MARGIN = (86.0, 78.0, 86.0, 118.0)  # left, top, right, bottom


# ---------------------------------------------------------------------------
# Normalisation
# ---------------------------------------------------------------------------
def _as_list(value: Any) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    raise SceneError(f"expected list, got {type(value).__name__}")


def normalize_scene(scene: dict[str, Any], fm: FontMetrics) -> dict[str, Any]:
    if not isinstance(scene, dict):
        raise SceneError("scene must be a JSON object")
    out = dict(scene)
    out.setdefault("schema_version", "1.0")
    out.setdefault("diagram", {})
    diagram = out["diagram"]
    if not isinstance(diagram, dict):
        raise SceneError("diagram must be an object")
    kind = diagram.get("kind")
    if kind not in ("apparatus", "flow", "route", "chart", "hybrid"):
        if out.get("chart"):
            kind = "chart"
        elif out.get("stages"):
            kind = "route"
        elif out.get("steps"):
            kind = "flow"
        else:
            kind = "apparatus"
        diagram["kind"] = kind
    out["kind"] = kind
    out.setdefault("canvas", {})
    out.setdefault("flow_types", [])
    out.setdefault("nodes", [])
    out.setdefault("edges", [])
    out.setdefault("steps", [])
    out.setdefault("stages", [])
    out.setdefault("notes", [])
    out.setdefault("materials", [])
    out.setdefault("extraction_index", [])
    out["extraction_index"] = _as_list(out["extraction_index"])
    for idx, item in enumerate(out["extraction_index"]):
        if not isinstance(item, dict):
            raise SceneError(f"extraction_index[{idx}] must be an object")
        item.setdefault("id", f"x{idx + 1}")
        item.setdefault("label", item["id"])
        item.setdefault("status", "mapped")
        item.setdefault("mapped_id", None)
        item.setdefault("reason", "")
        item.setdefault("source", {})
    out["nodes"] = _as_list(out["nodes"])
    out["edges"] = _as_list(out["edges"])
    out["steps"] = _as_list(out["steps"])
    out["stages"] = _as_list(out["stages"])
    out["notes"] = _as_list(out["notes"])
    out["flow_types"] = _as_list(out["flow_types"])

    for idx, ft in enumerate(out["flow_types"]):
        ft.setdefault("id", f"ft{idx + 1}")
        ft.setdefault("label", ft["id"])
        ft.setdefault("line", "solid")
        ft.setdefault("color", "#0072B2")
        ft.setdefault("width", 2.2)
        ft.setdefault("marker", "arrow")
    if not out["flow_types"]:
        out["flow_types"] = [{
            "id": "ft_material", "label": "物料流", "line": "solid",
            "color": "#0072B2", "width": 2.2, "marker": "arrow",
        }]

    ids: set[str] = set()
    for idx, node in enumerate(out["nodes"]):
        if not isinstance(node, dict):
            raise SceneError(f"nodes[{idx}] must be an object")
        node.setdefault("id", f"n{idx + 1}")
        if node["id"] in ids:
            raise SceneError(f"duplicate node id: {node['id']}")
        ids.add(node["id"])
        node.setdefault("kind", "process")
        node.setdefault("label", node["id"])
        node.setdefault("shape", _default_shape(node["kind"]))
        node.setdefault("status", "confirmed")
        node.setdefault("critical", True)
        node.setdefault("ports", [])
        node["ports"] = _as_list(node["ports"])
        for pidx, port in enumerate(node["ports"]):
            port.setdefault("id", f"{node['id']}_p{pidx + 1}")
            port.setdefault("side", "n")
            port.setdefault("at", 0.5)
        if "rank" in node:
            node["rank"] = int(node["rank"])
        if "order" in node:
            node["order"] = float(node["order"])

    edge_ids: set[str] = set()
    for idx, edge in enumerate(out["edges"]):
        if not isinstance(edge, dict):
            raise SceneError(f"edges[{idx}] must be an object")
        edge.setdefault("id", f"e{idx + 1}")
        if edge["id"] in edge_ids:
            raise SceneError(f"duplicate edge id: {edge['id']}")
        edge_ids.add(edge["id"])
        edge.setdefault("flow", out["flow_types"][0]["id"])
        edge.setdefault("kind", "process")
        edge.setdefault("route", "orthogonal")
        edge.setdefault("status", "confirmed")
        edge.setdefault("critical", True)
        if "waypoints" in edge:
            edge["waypoints"] = [list(map(float, wp)) for wp in edge["waypoints"]]
    out["_node_ids"] = sorted(ids)
    out["_edge_ids"] = sorted(edge_ids)

    for idx, step in enumerate(out["steps"]):
        step.setdefault("id", f"s{idx + 1}")
        step.setdefault("index", idx + 1)
        step.setdefault("status", "confirmed")
        step.setdefault("source", {})
    for idx, stage in enumerate(out["stages"]):
        stage.setdefault("id", f"st{idx + 1}")
        stage.setdefault("name", f"阶段 {idx + 1}")
        stage.setdefault("rank", idx)
        stage.setdefault("methods", [])
        stage.setdefault("inputs", [])
        stage.setdefault("outputs", [])
    for idx, note in enumerate(out["notes"]):
        note.setdefault("id", f"note{idx + 1}")
        note.setdefault("status", "inferred")
    out.setdefault("legend", {})
    if isinstance(out["legend"], dict):
        out["legend"].setdefault("show", True)
        out["legend"].setdefault("position", "bottom-right")
        out["legend"].setdefault("title", "图例")
        out["legend"].setdefault("shapes", True)
        out["legend"].setdefault("ports", False)
    for node in out["nodes"]:
        node["_show_port_labels"] = bool(out["legend"].get("ports", False))
    return out


def _default_shape(kind: str) -> str:
    return {
        "apparatus": "rect",
        "process": "round",
        "decision": "diamond",
        "input": "stadium",
        "output": "stadium",
        "milestone": "diamond",
        "waste": "rect",
        "data": "document",
    }.get(kind, "round")


# ---------------------------------------------------------------------------
# Ranks
# ---------------------------------------------------------------------------
def compute_ranks(nodes: list[dict], edges: list[dict]) -> dict[str, int]:
    ids = [n["id"] for n in nodes]
    index = {nid: i for i, nid in enumerate(ids)}
    children: dict[str, list[str]] = {nid: [] for nid in ids}
    indeg = {nid: 0 for nid in ids}
    for edge in edges:
        if edge.get("kind") in ("recirculation", "feedback"):
            continue
        src, dst = _endpoints(edge)
        if src in index and dst in index and dst not in children[src]:
            children[src].append(dst)
            indeg[dst] += 1
    rank = {nid: 0 for nid in ids}
    queue = [nid for nid in ids if indeg[nid] == 0]
    seen = 0
    while queue:
        nid = queue.pop(0)
        seen += 1
        for child in children[nid]:
            rank[child] = max(rank[child], rank[nid] + 1)
            indeg[child] -= 1
            if indeg[child] == 0:
                queue.append(child)
    if seen < len(ids):  # cycle: fall back to node order
        for i, nid in enumerate(ids):
            if indeg[nid] > 0:
                rank[nid] = max(rank[nid], i)
    for node in nodes:
        if "rank" in node:
            rank[node["id"]] = node["rank"]
    return rank


def _endpoints(edge: dict) -> tuple[str, str]:
    src = str(edge.get("from", "")).split(":")[0]
    dst = str(edge.get("to", "")).split(":")[0]
    return src, dst


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------
def build_layout(scene: dict[str, Any], fm: FontMetrics) -> dict[str, Any]:
    nodes = scene["nodes"]
    edges = scene["edges"]
    kinds = scene.get("kind")
    ranks = compute_ranks(nodes, edges)

    # --- node boxes -----------------------------------------------------
    boxes: dict[str, dict[str, Any]] = {}
    for node in nodes:
        pos = node.get("pos")
        if pos and len(pos) == 4:
            x, y, w, h = map(float, pos)
            if w <= 0 or h <= 0:
                raise SceneError(f"node {node['id']}: pos width/height must be positive")
        else:
            w = float(node.get("width", DEFAULT_NODE_SIZE[0]))
            h = float(node.get("height", DEFAULT_NODE_SIZE[1]))
            x = y = float("nan")
        label = str(node.get("label", ""))
        sub = str(node.get("sublabel", "") or "")
        max_w = w - 24
        size, lines = fm.fit_size(label, max_w, max(24.0, h - 18), start=17.0, minimum=9.0)
        sub_size = 0.0
        sub_lines: list[str] = []
        if sub:
            sub_size, sub_lines = fm.fit_size(sub, max_w, max(14.0, h * 0.28), start=11.5, minimum=8.0)
            if sub_size >= size:
                sub_size = max(8.0, size - 3.0)
                sub_lines = fm.wrap(sub, sub_size, max_w)
        boxes[node["id"]] = {
            "x": x, "y": y, "w": w, "h": h,
            "lines": lines, "font_size": size,
            "sub_lines": sub_lines, "sub_size": sub_size,
            "node": node,
        }

    # --- columns --------------------------------------------------------
    by_rank: dict[int, list[str]] = {}
    for nid, box in boxes.items():
        by_rank.setdefault(ranks[nid], []).append(nid)
    for rank_value in by_rank:
        by_rank[rank_value].sort(key=lambda nid: (boxes[nid]["node"].get("order", 0.0), nid))
    rank_values = sorted(by_rank)

    col_gap = float(scene.get("layout", {}).get("rank_gap", 96.0))
    row_gap = float(scene.get("layout", {}).get("node_gap", 42.0))
    left, top, right, bottom = MARGIN
    stage_header = 92.0 if scene.get("stages") else 0.0
    stage_footer = 66.0 if scene.get("stages") else 0.0

    col_widths = {r: max(boxes[nid]["w"] for nid in by_rank[r]) for r in rank_values}
    col_x: dict[int, float] = {}
    cursor = left
    for r in rank_values:
        col_x[r] = cursor
        cursor += col_widths[r] + col_gap

    # manual positions determine content extents; auto positions fill columns
    content_top = top + stage_header
    content_bottom_min = 0.0
    for r in rank_values:
        group = by_rank[r]
        total_h = sum(boxes[nid]["h"] for nid in group) + row_gap * (len(group) - 1)
        # determine vertical centre from manual nodes in this column, if any
        manual = [boxes[nid] for nid in group if not math.isnan(boxes[nid]["y"])]
        if manual:
            centre = sum(b["y"] + b["h"] / 2 for b in manual) / len(manual)
        else:
            centre = content_top + (90.0 if scene.get("stages") else 190.0)
        start_y = centre - total_h / 2
        cursor_y = start_y
        for nid in group:
            box = boxes[nid]
            if math.isnan(box["x"]):
                box["x"] = col_x[r] + (col_widths[r] - box["w"]) / 2
            if math.isnan(box["y"]):
                box["y"] = cursor_y
            cursor_y += box["h"] + row_gap

    # --- canvas ---------------------------------------------------------
    canvas = scene.get("canvas", {}) or {}
    auto = bool(canvas.get("auto", True)) or not canvas.get("width") or not canvas.get("height")
    max_x = max((b["x"] + b["w"] for b in boxes.values()), default=0)
    max_y = max((b["y"] + b["h"] for b in boxes.values()), default=0)
    min_x = min((b["x"] for b in boxes.values()), default=0)
    min_y = min((b["y"] for b in boxes.values()), default=0)
    width = float(canvas.get("width") or 0)
    height = float(canvas.get("height") or 0)
    if auto:
        width = max(width, max_x + right, 1200.0)
        height = max(height, max_y + bottom, 760.0)
    if min_x < 0 or min_y < 0:
        # shift everything into the canvas
        dx = -min_x + left if min_x < 0 else 0
        dy = -min_y + top if min_y < 0 else 0
        for box in boxes.values():
            box["x"] += dx
            box["y"] += dy
        max_x += dx
        max_y += dy
    if max_x > width or max_y > height:
        raise SceneError(
            f"canvas {width:.0f}x{height:.0f} too small for content {max_x:.0f}x{max_y:.0f}"
        )

    # --- stages ---------------------------------------------------------
    stage_boxes: dict[str, dict[str, float]] = {}
    for idx, stage in enumerate(scene.get("stages", [])):
        r = int(stage.get("rank", idx))
        members = [nid for nid in boxes if boxes[nid]["node"].get("stage") == stage["id"]]
        if not members:
            members = by_rank.get(r, [])
        if members:
            x0 = min(boxes[nid]["x"] for nid in members) - 22
            x1 = max(boxes[nid]["x"] + boxes[nid]["w"] for nid in members) + 22
            bottom = max(boxes[nid]["y"] + boxes[nid]["h"] for nid in members) + 74.0
        else:
            x0 = col_x.get(r, left)
            x1 = x0 + col_widths.get(r, 220.0)
            bottom = max_y + 74.0
        stage_boxes[stage["id"]] = {
            "x": x0, "y": top + 18, "w": max(80.0, x1 - x0),
            "h": max(120.0, bottom - (top + 18)),
        }

    # --- ports ----------------------------------------------------------
    port_pos: dict[str, tuple[float, float]] = {}
    for node in nodes:
        box = boxes[node["id"]]
        for port in node.get("ports", []):
            side = port.get("side", "n")
            at = float(port.get("at", 0.5))
            if side == "n":
                pos = (box["x"] + box["w"] * at, box["y"])
            elif side == "s":
                pos = (box["x"] + box["w"] * at, box["y"] + box["h"])
            elif side == "w":
                pos = (box["x"], box["y"] + box["h"] * at)
            else:
                pos = (box["x"] + box["w"], box["y"] + box["h"] * at)
            port_pos[f"{node['id']}:{port['id']}"] = pos
            port["_pos"] = [pos[0], pos[1]]

    # --- edges ----------------------------------------------------------
    edge_layout: dict[str, dict[str, Any]] = {}
    for edge in edges:
        src_node, src_port = _split_ref(edge.get("from"))
        dst_node, dst_port = _split_ref(edge.get("to"))
        p1 = port_pos.get(edge["from"]) if ":" in str(edge.get("from")) else None
        p2 = port_pos.get(edge["to"]) if ":" in str(edge.get("to")) else None
        if p1 is None:
            p1 = _border_anchor(boxes[src_node], boxes[dst_node], "out")
        if p2 is None:
            p2 = _border_anchor(boxes[dst_node], boxes[src_node], "in")
        route = edge.get("route", "orthogonal")
        kind = edge.get("kind", "process")
        points = [list(p1)]
        curve = False
        if edge.get("waypoints"):
            points += [list(map(float, wp)) for wp in edge["waypoints"]]
            points.append(list(p2))
        elif route == "curve":
            curve = True
            points = [list(p1), list(p2)]
        elif route == "straight":
            points = [list(p1), list(p2)]
        elif kind in ("recirculation", "feedback") and not _same_column(boxes[src_node], boxes[dst_node]):
            low = max(boxes[src_node]["y"] + boxes[src_node]["h"],
                      boxes[dst_node]["y"] + boxes[dst_node]["h"])
            y_detour = low + 64.0
            if y_detour > height - 40:
                y_detour = height - 40
            points = [
                [p1[0], p1[1]],
                [p1[0], y_detour],
                [p2[0], y_detour],
                [p2[0], p2[1]],
            ]
        else:
            points = _orthogonal_points(p1, p2)
        # keep inside canvas
        for pt in points:
            pt[0] = clamp(pt[0], 2.0, width - 2.0)
            pt[1] = clamp(pt[1], 2.0, height - 2.0)
        label_pos = _edge_label_pos(points, curve)
        # Separate branch labels at the outgoing end instead of stacking on the shared trunk.
        if len(points)==4 and not curve and points[-2][1]==points[-1][1]:
            branches=sum(str(other.get("from")).split(":")[0]==src_node for other in edges)
            if branches>1 and abs(points[-1][0]-points[-2][0])>=fm.width(edge.get('label',''),11.5)+12:
                label_pos=[(points[-2][0]+points[-1][0])/2,points[-1][1]]
        if edge.get('label_offset'):
            dx,dy=map(float,edge['label_offset'])
            label_pos=[label_pos[0]+dx,label_pos[1]+dy]
        edge_layout[edge["id"]] = {
            "points": points, "curve": curve,
            "label_pos": label_pos, "p1": list(p1), "p2": list(p2),
        }

    # --- legend ---------------------------------------------------------
    legend = _legend_box(scene, fm, width, height)

    # --- title ----------------------------------------------------------
    title = str(scene.get("diagram", {}).get("title", "") or "")
    subtitle = str(scene.get("diagram", {}).get("subtitle", "") or "")
    title_layout = {"text": title, "subtitle": subtitle, "x": left, "y": 44.0}

    # --- chart ----------------------------------------------------------
    chart_layout = None
    if scene.get("chart"):
        chart_layout = build_chart_layout(scene, fm, width, height)

    return {
        "canvas": {"width": width, "height": height},
        "boxes": boxes,
        "ranks": ranks,
        "col_x": col_x,
        "stage_boxes": stage_boxes,
        "port_pos": port_pos,
        "edges": edge_layout,
        "legend": legend,
        "title": title_layout,
        "chart": chart_layout,
        "kind": kinds,
    }


def _split_ref(ref: Any) -> tuple[str, str | None]:
    text = str(ref or "")
    if ":" in text:
        node, port = text.split(":", 1)
        return node, port
    return text, None


def _same_column(a: dict, b: dict) -> bool:
    return abs((a["x"] + a["w"] / 2) - (b["x"] + b["w"] / 2)) < 40


def _border_anchor(box: dict, other: dict, direction: str) -> tuple[float, float]:
    cx, cy = box["x"] + box["w"] / 2, box["y"] + box["h"] / 2
    ox, oy = other["x"] + other["w"] / 2, other["y"] + other["h"] / 2
    dx, dy = ox - cx, oy - cy
    if abs(dx) * box["h"] > abs(dy) * box["w"]:
        x = box["x"] + box["w"] if dx > 0 else box["x"]
        return (x, cy)
    y = box["y"] + box["h"] if dy > 0 else box["y"]
    return (cx, y)


def _orthogonal_points(p1, p2) -> list[list[float]]:
    x1, y1 = p1
    x2, y2 = p2
    if abs(y1 - y2) < 6:
        return [[x1, y1], [x2, y2]]
    if abs(x1 - x2) < 6:
        return [[x1, y1], [x2, y2]]
    mid_x = (x1 + x2) / 2.0
    return [[x1, y1], [mid_x, y1], [mid_x, y2], [x2, y2]]


def _edge_label_pos(points, curve: bool) -> list[float]:
    if curve or len(points) == 2:
        return [(points[0][0] + points[-1][0]) / 2, (points[0][1] + points[-1][1]) / 2]
    # choose the longest segment
    best = (0, 0.0)
    for i in range(len(points) - 1):
        dx = points[i + 1][0] - points[i][0]
        dy = points[i + 1][1] - points[i][1]
        length = math.hypot(dx, dy)
        if length > best[1]:
            best = (i, length)
    i = best[0]
    return [(points[i][0] + points[i + 1][0]) / 2, (points[i][1] + points[i + 1][1]) / 2]


def _legend_box(scene: dict, fm: FontMetrics, width: float, height: float) -> dict:
    legend = scene.get("legend", {}) or {}
    rows = []
    for ft in scene.get("flow_types", []):
        rows.append(("flow", ft["label"], ft))
    if legend.get("shapes", True):
        seen = set()
        for node in scene.get("nodes", []):
            kind = node.get("kind", "process")
            if kind in seen:
                continue
            seen.add(kind)
            rows.append(("shape", _kind_label(kind), {"kind": kind}))
    row_h = 26.0
    box_w = 200.0
    for row in rows:
        box_w = max(box_w, fm.width(row[1], 13.0) + 76)
    box_h = 34 + row_h * len(rows)
    pos = legend.get("position", "bottom-right")
    margin = 26.0
    if pos == "bottom-right":
        x, y = width - box_w - margin, height - box_h - margin
    elif pos == "top-right":
        x, y = width - box_w - margin, margin
    elif pos == "bottom-left":
        x, y = margin, height - box_h - margin
    else:
        x, y = margin, margin
    if x < margin:
        x = margin
    if y < margin:
        y = margin
    return {"x": x, "y": y, "w": box_w, "h": box_h, "rows": rows,
            "title": legend.get("title", "图例"), "show": legend.get("show", True)}


def _kind_label(kind: str) -> str:
    return {
        "apparatus": "装置/部件", "process": "处理步骤", "decision": "判断/分支",
        "input": "输入", "output": "输出/产物", "milestone": "里程碑",
        "waste": "废料/排放", "data": "数据", "other": "其他",
    }.get(kind, kind)


# ---------------------------------------------------------------------------
# Chart layout
# ---------------------------------------------------------------------------
def build_chart_layout(scene: dict, fm: FontMetrics, width: float, height: float) -> dict:
    chart = scene["chart"]
    ctype = chart.get("type", "bar")
    if ctype not in ("bar", "line", "scatter"):
        raise SceneError(f"unsupported chart type: {ctype}")
    series = chart.get("series", [])
    if not series:
        raise SceneError("chart has no series")
    for idx, s in enumerate(series):
        s.setdefault("id", f"series{idx + 1}")
        s.setdefault("label", s["id"])
        s.setdefault("color", ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9"][idx % 6])
        s.setdefault("data", [])
    # normalise data to points
    for s in series:
        pts = []
        for item in s["data"]:
            if isinstance(item, dict):
                pts.append((float(item["x"]), float(item["y"]), item.get("label")))
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                pts.append((float(item[0]), float(item[1]), None))
            else:
                raise SceneError(f"series {s['id']}: data points must be [x, y] or {{x, y}}")
        s["_points"] = pts
    all_points = [p for s in series for p in s["_points"]]
    if not all_points:
        raise SceneError("chart series contain no data points")

    categorical = bool(chart.get("x", {}).get("categories"))
    if categorical:
        categories = [str(c) for c in chart["x"]["categories"]]
    else:
        xs = sorted({p[0] for p in all_points})
        categories = [fmt_num(x) for x in xs]
    x_index = {cat: i for i, cat in enumerate(categories)}
    numeric_index: dict[float, int] = {}
    for i, cat in enumerate(categories):
        try:
            numeric_index[float(cat)] = i
        except ValueError:
            pass
    for s in series:
        s["_xs"] = []
        for x, _y, _lbl in s["_points"]:
            key = str(x)
            if key not in x_index:
                key = fmt_num(x)
            if key not in x_index and float(x) in numeric_index:
                s["_xs"].append(numeric_index[float(x)])
                continue
            if key not in x_index:
                # numeric x not in categories: append
                categories.append(key)
                x_index[key] = len(categories) - 1
            s["_xs"].append(x_index[key])
    n = len(categories)
    ys = [p[1] for p in all_points]
    y_lo = chart.get("y", {}).get("min")
    y_hi = chart.get("y", {}).get("max")
    lo = float(y_lo) if y_lo is not None else min(0.0, min(ys))
    hi = float(y_hi) if y_hi is not None else max(ys)
    if hi <= lo:
        hi = lo + 1.0
    pad = (hi - lo) * 0.08 if y_hi is None else 0.0
    lo, hi = lo - pad, hi + pad
    ticks = nice_ticks(lo, hi, 5)
    if ticks:
        lo, hi = min(ticks[0], lo), max(ticks[-1], hi)
        ticks = nice_ticks(lo, hi, 5)

    left, right, top, bottom = 108.0, 44.0, 160.0, 104.0
    if chart.get("title"):
        top += 10.0
    plot_w = width - left - right
    plot_h = height - top - bottom
    if plot_w < 240 or plot_h < 180:
        raise SceneError("canvas too small for chart")
    return {
        "type": ctype, "categories": categories, "x_index": x_index,
        "series": series, "y_lo": lo, "y_hi": hi, "ticks": ticks,
        "plot": {"x": left, "y": top, "w": plot_w, "h": plot_h},
        "x_label": chart.get("x", {}).get("label", ""),
        "y_label": chart.get("y", {}).get("label", ""),
        "x_unit": chart.get("x", {}).get("unit", ""),
        "y_unit": chart.get("y", {}).get("unit", ""),
        "value_labels": bool(chart.get("value_labels", False)),
        "grid": bool(chart.get("grid", True)),
        "legend_position": chart.get("legend_position", "top"),
        "title": chart.get("title", ""),
        "source_note": chart.get("source_note", ""),
        "categorical": categorical,
    }
