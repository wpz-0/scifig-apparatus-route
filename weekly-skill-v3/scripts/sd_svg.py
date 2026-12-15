"""Layered, editable SVG writer for diagram and chart scenes."""
from __future__ import annotations

import json
import math
from typing import Any

from sd_common import (
    FLOW_PALETTE,
    KIND_STYLE,
    FontMetrics,
    contrast_ratio,
    escape_xml,
    fmt_num,
    hex_to_rgb,
)


def _font_family(font_name: str | None) -> str:
    names = [n for n in [font_name, "Noto Sans CJK SC", "Source Han Sans SC",
                         "Microsoft YaHei", "SimHei", "sans-serif"] if n]
    seen = []
    for name in names:
        if name not in seen:
            seen.append(name)
    return ", ".join(f"'{n}'" for n in seen)


def _text(x: float, y: float, s: str, size: float, fill: str = "#222222",
          anchor: str = "middle", weight: str = "normal", cls: str = "",
          style: str = "", extra: str = "") -> str:
    s = escape_xml(s)
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size:.1f}" fill="{fill}" '
        f'text-anchor="{anchor}" font-weight="{weight}" class="{cls}" '
        f'style="{style}" {extra}>{s}</text>'
    )


def _dash(line: str, width: float) -> str:
    if line == "dashed":
        return f'stroke-dasharray="{max(6, width * 3.2):.1f} {max(4, width * 2):.1f}"'
    if line == "dotted":
        return f'stroke-dasharray="{max(1.5, width):.1f} {max(4, width * 2.4):.1f}" stroke-linecap="round"'
    if line == "dashdot":
        return f'stroke-dasharray="{max(8, width * 4):.1f} {max(3, width * 1.6):.1f} 2 {max(3, width * 1.6):.1f}"'
    return 'stroke-linecap="round"'


def _marker_defs(flow_types: list[dict]) -> str:
    parts = []
    for ft in flow_types:
        color = ft.get("color", "#0072B2")
        marker_id = f"arrow-{ft['id']}"
        parts.append(
            f'<marker id="{marker_id}" viewBox="0 0 10 10" refX="9" refY="5" '
            f'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
            f'<path d="M0,0 L10,5 L0,10 Z" fill="{color}"/></marker>'
        )
        parts.append(
            f'<marker id="dot-{ft["id"]}" viewBox="0 0 10 10" refX="5" refY="5" '
            f'markerWidth="6" markerHeight="6" orient="auto">'
            f'<circle cx="5" cy="5" r="3.2" fill="#ffffff" stroke="{color}" stroke-width="1.6"/></marker>'
        )
    parts.append(
        '<marker id="arrow-unknown" viewBox="0 0 10 10" refX="9" refY="5" '
        'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
        '<path d="M0,0 L10,5 L0,10 Z" fill="#999999"/></marker>'
    )
    return "\n".join(parts)


def _node_shape_svg(node: dict, box: dict) -> tuple[str, str]:
    """Return (shape markup, label fill colour)."""
    x, y, w, h = box["x"], box["y"], box["w"], box["h"]
    style = KIND_STYLE.get(node.get("kind", "process"), KIND_STYLE["other"])
    fill = (node.get("style") or {}).get("fill", style["fill"])
    stroke = (node.get("style") or {}).get("stroke", style["stroke"])
    text_fill = (node.get("style") or {}).get("text", style["text"])
    shape = node.get("shape", "round")
    stroke_attr = f'fill="{fill}" stroke="{stroke}" stroke-width="1.6"'
    if shape == "rect":
        body = f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="6" {stroke_attr}/>'
    elif shape == "round":
        body = f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{min(18, h / 2):.1f}" {stroke_attr}/>'
    elif shape == "stadium":
        body = f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{h / 2:.1f}" {stroke_attr}/>'
    elif shape == "circle":
        body = f'<ellipse cx="{x + w / 2:.1f}" cy="{y + h / 2:.1f}" rx="{w / 2:.1f}" ry="{h / 2:.1f}" {stroke_attr}/>'
    elif shape == "diamond":
        pts = f"{x + w / 2:.1f},{y:.1f} {x + w:.1f},{y + h / 2:.1f} {x + w / 2:.1f},{y + h:.1f} {x:.1f},{y + h / 2:.1f}"
        body = f'<polygon points="{pts}" {stroke_attr}/>'
    elif shape == "hexagon":
        inset = w * 0.16
        pts = (f"{x + inset:.1f},{y:.1f} {x + w - inset:.1f},{y:.1f} {x + w:.1f},{y + h / 2:.1f} "
               f"{x + w - inset:.1f},{y + h:.1f} {x + inset:.1f},{y + h:.1f} {x:.1f},{y + h / 2:.1f}")
        body = f'<polygon points="{pts}" {stroke_attr}/>'
    elif shape == "cylinder":
        ry = min(16.0, h * 0.2)
        d = (f"M{x:.1f},{y + ry:.1f} A{w / 2:.1f},{ry:.1f} 0 0 1 {x + w:.1f},{y + ry:.1f} "
             f"L{x + w:.1f},{y + h - ry:.1f} A{w / 2:.1f},{ry:.1f} 0 0 1 {x:.1f},{y + h - ry:.1f} Z")
        body = (f'<path d="{d}" {stroke_attr}/>'
                f'<ellipse cx="{x + w / 2:.1f}" cy="{y + ry:.1f}" rx="{w / 2:.1f}" ry="{ry:.1f}" '
                f'fill="{fill}" stroke="{stroke}" stroke-width="1.6"/>')
    elif shape == "document":
        fold = min(18.0, w * 0.18)
        d = (f"M{x:.1f},{y:.1f} L{x + w - fold:.1f},{y:.1f} L{x + w:.1f},{y + fold:.1f} "
             f"L{x + w:.1f},{y + h:.1f} L{x:.1f},{y + h:.1f} Z")
        body = (f'<path d="{d}" {stroke_attr}/>'
                f'<path d="M{x + w - fold:.1f},{y:.1f} L{x + w - fold:.1f},{y + fold:.1f} '
                f'L{x + w:.1f},{y + fold:.1f}" fill="none" stroke="{stroke}" stroke-width="1.2"/>')
    else:
        body = f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="6" {stroke_attr}/>'
    return body, text_fill


def _draw_node(node: dict, box: dict, fm: FontMetrics, font_name: str) -> str:
    x, y, w, h = box["x"], box["y"], box["w"], box["h"]
    body, text_fill = _node_shape_svg(node, box)
    parts = [f'<g id="node-{node["id"]}" class="node" data-kind="{node.get("kind", "process")}" '
             f'data-status="{node.get("status", "confirmed")}" '
             f'data-source="{escape_xml(_source_attr(node))}">']
    parts.append(f'<title>{escape_xml(str(node.get("label", "")))}</title>')
    desc = _desc_text(node)
    if desc:
        parts.append(f'<desc>{escape_xml(desc)}</desc>')
    parts.append(body)
    # status ring for conflict / unknown
    if node.get("status") in ("conflict", "unknown"):
        color = "#C77700" if node.get("status") == "conflict" else "#8A8A8A"
        parts.append(f'<rect x="{x - 4:.1f}" y="{y - 4:.1f}" width="{w + 8:.1f}" height="{h + 8:.1f}" '
                     f'rx="10" fill="none" stroke="{color}" stroke-width="1.6" stroke-dasharray="5 4"/>')
        parts.append(_text(x + w - 6, y + 2, "?", 15, color, "middle", "bold", "status-badge"))
    # ports
    for port in node.get("ports", []):
        pos = port.get("_pos")
        if not pos:
            continue
        parts.append(f'<circle id="port-{node["id"]}-{port["id"]}" class="port" '
                     f'cx="{pos[0]:.1f}" cy="{pos[1]:.1f}" r="4.2" fill="#ffffff" '
                     f'stroke="#333333" stroke-width="1.4"><title>{escape_xml(str(port.get("label", port["id"])))}</title></circle>')
        if port.get("label") and node.get("_show_port_labels"):
            dx, dy, anchor = _port_label_offset(port.get("side", "n"))
            parts.append(_text(pos[0] + dx, pos[1] + dy, str(port["label"]), 10.5,
                               "#444444", anchor, "normal", "port-label"))
    # label
    size = box["font_size"]
    lines = box["lines"]
    line_h = size * 1.35
    sub_lines = box.get("sub_lines") or []
    sub_size = box.get("sub_size") or 0.0
    total = line_h * len(lines) + (sub_size * 1.3 * len(sub_lines) + 4 if sub_lines else 0)
    pad = min(16.0, h * 0.2) if node.get("shape") == "cylinder" else 0.0
    cy = y + pad + (h - 2 * pad) / 2 - total / 2
    parts.append(f'<g class="node-label">')
    for line in lines:
        parts.append(_text(x + w / 2, cy + size * 0.82, line, size, text_fill,
                           "middle", "bold" if node.get("kind") in ("milestone", "decision") else "normal",
                           "node-label-text"))
        cy += line_h
    if sub_lines:
        cy += 2
        for line in sub_lines:
            parts.append(_text(x + w / 2, cy + sub_size * 0.82, line, sub_size, text_fill,
                               "middle", "normal", "node-sublabel-text"))
            cy += sub_size * 1.3
    parts.append("</g>")
    parts.append("</g>")
    return "\n".join(parts)


def _port_label_offset(side: str) -> tuple[float, float, str]:
    if side == "n":
        return 0, -8, "middle"
    if side == "s":
        return 0, 14, "middle"
    if side == "w":
        return -8, 4, "end"
    return 8, 4, "start"


def _source_attr(obj: dict) -> str:
    src = obj.get("source") or {}
    if not isinstance(src, dict):
        return ""
    return " | ".join(str(x) for x in (src.get("material"), src.get("locator")) if x)


def _desc_text(obj: dict) -> str:
    """Human-readable provenance block embedded as <desc> for each element."""
    src = obj.get("source") or {}
    if not isinstance(src, dict):
        return ""
    parts = []
    if src.get("locator"):
        parts.append(f"locator: {src['locator']}")
    if src.get("quote"):
        parts.append(f"quote: {src['quote']}")
    if src.get("material"):
        parts.insert(0, f"material: {src['material']}")
    return " | ".join(parts)


def _edge_path_d(points: list[list[float]], curve: bool) -> str:
    if curve and len(points) == 2:
        (x1, y1), (x2, y2) = points
        dx = max(40.0, abs(x2 - x1) * 0.45)
        c1 = (x1 + dx if x2 >= x1 else x1 - dx, y1)
        c2 = (x2 - dx if x2 >= x1 else x2 + dx, y2)
        return f"M{x1:.1f},{y1:.1f} C{c1[0]:.1f},{c1[1]:.1f} {c2[0]:.1f},{c2[1]:.1f} {x2:.1f},{y2:.1f}"
    return "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in points)


def _draw_edge(edge: dict, layout_edge: dict, flow_types: list[dict],
               fm: FontMetrics, font_name: str) -> str:
    ft = next((f for f in flow_types if f["id"] == edge.get("flow")), flow_types[0])
    status = edge.get("status", "confirmed")
    color = ft.get("color", "#0072B2")
    width = float(ft.get("width", 2.2))
    line = ft.get("line", "solid")
    marker = f"arrow-{ft['id']}"
    if status == "conflict":
        color, line, width = "#C77700", "dashed", max(width, 2.0)
        marker = "arrow-unknown"
    elif status == "unknown":
        color, line, width = "#8A8A8A", "dotted", 1.8
        marker = f"dot-{ft['id']}"
    points = layout_edge["points"]
    d = _edge_path_d(points, layout_edge["curve"])
    parts = [f'<g id="edge-{edge["id"]}" class="edge" data-flow="{ft["id"]}" '
             f'data-kind="{edge.get("kind", "process")}" data-status="{status}" '
             f'data-source="{escape_xml(_source_attr(edge))}">']
    desc = _desc_text(edge)
    if desc:
        parts.append(f'<desc>{escape_xml(desc)}</desc>')
    parts.append(f'<path class="edge-path" d="{d}" fill="none" stroke="{color}" '
                 f'stroke-width="{width:.1f}" {_dash(line, width)} marker-end="url(#{marker})"/>')
    label = str(edge.get("label", "") or "")
    if not label and status == "conflict":
        label = "去向冲突"
    elif not label and status == "unknown":
        label = "未确认"
    if label:
        lx, ly = layout_edge["label_pos"]
        seg_len = max(
            (math.hypot(points[i + 1][0] - points[i][0], points[i + 1][1] - points[i][1])
             for i in range(len(points) - 1)), default=0.0)
        if seg_len < fm.width(label, 11.5) + 12:
            ly -= 15.0
        elif points[0][1] > points[-1][1] + 20:
            ly += 18.0
        elif points[0][1] < points[-1][1] - 20:
            ly -= 15.0
        size = 11.5
        w = fm.width(label, size) + 10
        parts.append(f'<rect class="edge-label-bg" x="{lx - w / 2:.1f}" y="{ly - size - 3:.1f}" '
                     f'width="{w:.1f}" height="{size + 7:.1f}" rx="4" fill="#ffffff" '
                     f'fill-opacity="0.92" stroke="none"/>')
        suffix = " ?" if status in ("conflict", "unknown") else ""
        parts.append(_text(lx, ly + 1, label + suffix, size, color if status == "confirmed" else color,
                           "middle", "normal", "edge-label-text"))
    parts.append("</g>")
    return "\n".join(parts)


def _draw_stage(stage: dict, box: dict, fm: FontMetrics, font_name: str) -> str:
    parts = [f'<g id="stage-{stage["id"]}" class="stage" data-source="{escape_xml(_source_attr(stage))}">']
    parts.append(f'<rect x="{box["x"]:.1f}" y="{box["y"]:.1f}" width="{box["w"]:.1f}" '
                 f'height="{box["h"]:.1f}" rx="12" fill="#F7F9FC" stroke="#D9E2EC" '
                 f'stroke-width="1.2" stroke-dasharray="6 5"/>')
    header_h = 78.0
    parts.append(f'<rect x="{box["x"]:.1f}" y="{box["y"]:.1f}" width="{box["w"]:.1f}" '
                 f'height="{header_h:.1f}" rx="12" fill="#E8F1FA" stroke="#D9E2EC" stroke-width="1"/>')
    parts.append(_text(box["x"] + box["w"] / 2, box["y"] + 26, str(stage.get("name", "")),
                       17, "#12314F", "middle", "bold", "stage-name"))
    goal = str(stage.get("goal", "") or "")
    if goal:
        lines = fm.wrap(goal, 11.5, box["w"] - 18)[:2]
        yy = box["y"] + 44
        for line in lines:
            parts.append(_text(box["x"] + box["w"] / 2, yy, line, 11.5, "#33506B", "middle",
                               "normal", "stage-goal"))
            yy += 15
    # footer: inputs / outputs / methods
    footer_y = box["y"] + box["h"] - 54
    chunks = []
    if stage.get("inputs"):
        chunks.append("输入: " + "、".join(map(str, stage["inputs"])))
    if stage.get("outputs"):
        chunks.append("输出: " + "、".join(map(str, stage["outputs"])))
    if stage.get("methods"):
        chunks.append("方法: " + "、".join(map(str, stage["methods"])))
    yy = footer_y
    for chunk in chunks:
        for line in fm.wrap(chunk, 10.5, box["w"] - 18)[:1]:
            parts.append(_text(box["x"] + box["w"] / 2, yy, line, 10.5, "#4A627A", "middle",
                               "normal", "stage-io"))
            yy += 14
    parts.append("</g>")
    return "\n".join(parts)


def _draw_legend(legend: dict, fm: FontMetrics, font_name: str) -> str:
    if not legend.get("show", True):
        return ""
    parts = [f'<g id="layer-legend" class="legend">']
    parts.append(f'<rect x="{legend["x"]:.1f}" y="{legend["y"]:.1f}" width="{legend["w"]:.1f}" '
                 f'height="{legend["h"]:.1f}" rx="10" fill="#ffffff" fill-opacity="0.96" '
                 f'stroke="#CBD5E1" stroke-width="1.2"/>')
    parts.append(_text(legend["x"] + 12, legend["y"] + 20, legend.get("title", "图例"),
                       13, "#333333", "start", "bold", "legend-title"))
    yy = legend["y"] + 44
    for row in legend["rows"]:
        kind, label, data = row
        if kind == "flow":
            color = data.get("color", "#0072B2")
            line = data.get("line", "solid")
            width = float(data.get("width", 2.2))
            parts.append(f'<path d="M{legend["x"] + 14:.1f},{yy:.1f} L{legend["x"] + 52:.1f},{yy:.1f}" '
                         f'stroke="{color}" stroke-width="{width:.1f}" {_dash(line, width)} '
                         f'marker-end="url(#arrow-{data["id"]})"/>')
        else:
            color = KIND_STYLE.get(data.get("kind", "process"), KIND_STYLE["other"])
            parts.append(f'<rect x="{legend["x"] + 18:.1f}" y="{yy - 7:.1f}" width="26" height="14" '
                         f'rx="4" fill="{color["fill"]}" stroke="{color["stroke"]}" stroke-width="1.2"/>')
        parts.append(_text(legend["x"] + 62, yy + 4, label, 12, "#333333", "start", "normal", "legend-text"))
        yy += 26
    parts.append("</g>")
    return "\n".join(parts)


def _draw_chart(layout: dict, fm: FontMetrics, font_name: str) -> str:
    ch = layout["chart"]
    parts = ['<g id="chart" class="chart">']
    plot = ch["plot"]
    px, py, pw, ph = plot["x"], plot["y"], plot["w"], plot["h"]
    y_lo, y_hi = ch["y_lo"], ch["y_hi"]

    def y_of(v: float) -> float:
        return py + ph - (v - y_lo) / (y_hi - y_lo) * ph

    def x_of(i: float) -> float:
        return px + (i + 0.5) / len(ch["categories"]) * pw

    # plot background
    parts.append(f'<rect x="{px:.1f}" y="{py:.1f}" width="{pw:.1f}" height="{ph:.1f}" '
                 f'fill="#ffffff" stroke="#D9E2EC" stroke-width="1"/>')
    # grid + y ticks
    for tick in ch["ticks"]:
        yy = y_of(tick)
        if ch["grid"]:
            parts.append(f'<line class="grid" x1="{px:.1f}" y1="{yy:.1f}" x2="{px + pw:.1f}" '
                         f'y2="{yy:.1f}" stroke="#EDF1F5" stroke-width="1"/>')
        parts.append(f'<line x1="{px - 5:.1f}" y1="{yy:.1f}" x2="{px:.1f}" y2="{yy:.1f}" '
                     f'stroke="#666" stroke-width="1"/>')
        parts.append(_text(px - 9, yy + 4, fmt_num(tick, (ch["ticks"][1] - ch["ticks"][0]) if len(ch["ticks"]) > 1 else None),
                           11.5, "#444444", "end", "normal", "tick"))
    # x ticks
    for i, cat in enumerate(ch["categories"]):
        xx = x_of(i)
        parts.append(f'<line x1="{xx:.1f}" y1="{py + ph:.1f}" x2="{xx:.1f}" y2="{py + ph + 5:.1f}" '
                     f'stroke="#666" stroke-width="1"/>')
        parts.append(_text(xx, py + ph + 20, cat, 11.5, "#444444", "middle", "normal", "tick"))
    # axes
    parts.append(f'<line x1="{px:.1f}" y1="{py:.1f}" x2="{px:.1f}" y2="{py + ph:.1f}" stroke="#333" stroke-width="1.4"/>')
    parts.append(f'<line x1="{px:.1f}" y1="{py + ph:.1f}" x2="{px + pw:.1f}" y2="{py + ph:.1f}" stroke="#333" stroke-width="1.4"/>')
    # axis labels
    y_label = ch["y_label"] + (f" ({ch['y_unit']})" if ch["y_unit"] else "")
    x_label = ch["x_label"] + (f" ({ch['x_unit']})" if ch["x_unit"] else "")
    if y_label:
        parts.append(f'<text x="{px - 72:.1f}" y="{py + ph / 2:.1f}" font-size="13" fill="#333333" '
                     f'text-anchor="middle" transform="rotate(-90 {px - 72:.1f} {py + ph / 2:.1f})" '
                     f'class="axis-label">{escape_xml(y_label)}</text>')
    if x_label:
        parts.append(_text(px + pw / 2, py + ph + 52, x_label, 13, "#333333", "middle", "normal", "axis-label"))
    # title
    if ch["title"]:
        parts.append(_text(px, py - 72, ch["title"], 18, "#1F2937", "start", "bold", "chart-title"))
    # series
    n = len(ch["categories"])
    group_w = 0.72
    bar_w = group_w / max(1, len(ch["series"]))
    for sidx, s in enumerate(ch["series"]):
        color = s.get("color", "#0072B2")
        parts.append(f'<g id="series-{s["id"]}" class="series" data-source="{escape_xml(_source_attr(s))}">')
        desc = _desc_text(s)
        if desc:
            parts.append(f'<desc>{escape_xml(desc)}</desc>')
        if ch["type"] == "bar":
            for x_i, y_v, _lbl in zip(s["_xs"], [p[1] for p in s["_points"]], [p[2] for p in s["_points"]]):
                cx = x_of(x_i) - group_w / 2 + bar_w * (sidx + 0.5)
                yy = y_of(y_v)
                parts.append(f'<rect class="bar" x="{cx - bar_w / 2 * (pw / n):.1f}" y="{min(yy, y_of(0)):.1f}" '
                             f'width="{bar_w * (pw / n):.1f}" height="{abs(y_of(0) - yy):.1f}" '
                             f'fill="{color}" fill-opacity="0.88" stroke="{color}" stroke-width="1"/>')
                if ch["value_labels"]:
                    parts.append(_text(cx, min(yy, y_of(0)) - 5, fmt_num(y_v, 0.01), 10, "#333333",
                                       "middle", "normal", "value-label"))
        else:
            pts = [(x_of(x_i), y_of(y_v)) for x_i, y_v in zip(s["_xs"], [p[1] for p in s["_points"]])]
            if ch["type"] == "line":
                d = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts)
                parts.append(f'<path class="line" d="{d}" fill="none" stroke="{color}" stroke-width="2.4"/>')
            for (xx, yy), (x_i, y_v, _lbl) in zip(pts, s["_points"]):
                parts.append(f'<circle class="point" cx="{xx:.1f}" cy="{yy:.1f}" r="4.2" '
                             f'fill="#ffffff" stroke="{color}" stroke-width="2"/>')
                if ch["value_labels"]:
                    parts.append(_text(xx, yy - 9, fmt_num(y_v, 0.01), 10, "#333333", "middle",
                                       "normal", "value-label"))
        parts.append("</g>")
    # legend
    if ch["legend_position"] == "top":
        lx = px
        ly = py - 38
        for s in ch["series"]:
            parts.append(f'<rect x="{lx:.1f}" y="{ly - 8:.1f}" width="14" height="14" rx="3" '
                         f'fill="{s.get("color", "#0072B2")}"/>')
            parts.append(_text(lx + 20, ly + 4, str(s["label"]), 12, "#333333", "start", "normal", "legend-text"))
            lx += fm.width(str(s["label"]), 12) + 46
    elif ch["legend_position"] == "right":
        ly = py + 10
        for s in ch["series"]:
            parts.append(f'<rect x="{px + pw + 12:.1f}" y="{ly:.1f}" width="14" height="14" rx="3" '
                         f'fill="{s.get("color", "#0072B2")}"/>')
            parts.append(_text(px + pw + 32, ly + 11, str(s["label"]), 12, "#333333", "start", "normal", "legend-text"))
            ly += 22
    if ch["source_note"]:
        parts.append(_text(px, py + ph + 74, ch["source_note"], 10.5, "#6B7280", "start", "normal", "source-note"))
    parts.append("</g>")
    return "\n".join(parts)


def render_svg(scene: dict[str, Any], layout: dict[str, Any], fm: FontMetrics,
               font_name: str | None, out_path: str, embed_scene: bool = True) -> dict[str, Any]:
    width = layout["canvas"]["width"]
    height = layout["canvas"]["height"]
    family = _font_family(font_name)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}" '
        f'viewBox="0 0 {width:.0f} {height:.0f}" role="img" '
        f'aria-label="{escape_xml(str(scene.get("diagram", {}).get("title", "diagram")))}">',
        f'<title>{escape_xml(str(scene.get("diagram", {}).get("title", "diagram")))}</title>',
        '<desc>Generated by scidiag; elements carry stable ids and data-source provenance.</desc>',
        f'<defs>{_marker_defs(scene["flow_types"])}</defs>',
        f'<style>text{{font-family:{family};}} .edge-path{{fill:none;}}</style>',
    ]
    if embed_scene:
        payload = json.dumps(scene, ensure_ascii=False, separators=(",", ":"))
        parts.append(f'<metadata id="scidiag-scene">{escape_xml(payload)}</metadata>')
    parts.append(f'<g id="layer-canvas"><rect id="canvas-bg" x="0" y="0" width="{width:.0f}" '
                 f'height="{height:.0f}" fill="{scene.get("canvas", {}).get("background", "#ffffff")}"/></g>')
    # title
    title = layout["title"]
    parts.append('<g id="layer-title">')
    if title.get("text"):
        parts.append(_text(title["x"], title["y"], title["text"], 25, "#1F2937", "start", "bold", "title"))
    if title.get("subtitle"):
        parts.append(_text(title["x"], title["y"] + 24, title["subtitle"], 13, "#4B5563", "start", "normal", "subtitle"))
    parts.append("</g>")
    # stages behind nodes
    parts.append('<g id="layer-stages">')
    for stage in scene.get("stages", []):
        box = layout["stage_boxes"].get(stage["id"])
        if box:
            parts.append(_draw_stage(stage, box, fm, font_name))
    parts.append("</g>")
    # edges
    parts.append('<g id="layer-edges">')
    for edge in scene["edges"]:
        le = layout["edges"].get(edge["id"])
        if le:
            parts.append(_draw_edge(edge, le, scene["flow_types"], fm, font_name))
    parts.append("</g>")
    # nodes
    parts.append('<g id="layer-nodes">')
    for node in scene["nodes"]:
        box = layout["boxes"].get(node["id"])
        if box:
            parts.append(_draw_node(node, box, fm, font_name))
    parts.append("</g>")
    # chart
    if layout.get("chart"):
        parts.append(_draw_chart(layout, fm, font_name))
    # legend
    parts.append(_draw_legend(layout["legend"], fm, font_name))
    # notes / footnotes
    parts.append('<g id="layer-notes">')
    note_y = height - 58
    for note in scene.get("notes", []):
        text = str(note.get("text", ""))
        if not text:
            continue
        prefix = ""
        if note.get("status") == "inferred":
            prefix = "[推断] "
        elif note.get("status") == "conflict":
            prefix = "[冲突] "
        elif note.get("status") == "unknown":
            prefix = "[未知] "
        parts.append(_text(layout["title"]["x"], note_y, prefix + text, 11.5, "#6B7280", "start",
                           "normal", "footnote"))
        note_y -= 17
    parts.append("</g>")
    parts.append("</svg>")
    svg = "\n".join(parts) + "\n"
    with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(svg)
    return {"path": out_path, "bytes": len(svg.encode("utf-8")),
            "canvas": {"width": width, "height": height}}
