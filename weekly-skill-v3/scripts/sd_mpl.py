"""Matplotlib renderer: vector PDF and high-resolution PNG from the same layout."""
from __future__ import annotations

import datetime
import math
from typing import Any

from sd_common import (
    KIND_STYLE,
    PX2PT,
    FontMetrics,
    fmt_num,
)
from sd_layout import build_layout, normalize_scene

DPI = 96


def _font_props(font_path: str | None, font_name: str | None):
    from matplotlib.font_manager import FontProperties

    if font_path:
        try:
            return FontProperties(fname=font_path)
        except Exception:
            pass
    families = [f for f in [font_name, "Noto Sans CJK SC", "Microsoft YaHei", "SimHei",
                            "DejaVu Sans"] if f]
    return FontProperties(family=families)


def _ls(line: str, width: float):
    if line == "dashed":
        return (0, (max(4, width * 2.6), max(3, width * 1.6)))
    if line == "dotted":
        return (0, (max(1, width * 0.7), max(3, width * 1.8)))
    if line == "dashdot":
        return (0, (max(5, width * 3.2), max(2, width * 1.2), 1.2, max(2, width * 1.2)))
    return "solid"


def _text(ax, x, y, s, size, color, fp, anchor="middle", weight="normal", rotation=0,
          bbox=False, zorder=5):
    ha = {"middle": "center", "start": "left", "end": "right"}[anchor]
    kw = {}
    if bbox:
        kw["bbox"] = dict(boxstyle="round,pad=0.22", facecolor="white", edgecolor="none", alpha=0.92)
    ax.text(x, y, s, fontsize=size * PX2PT, color=color, fontproperties=fp,
            ha=ha, va="baseline", rotation=rotation,
            fontweight=weight, zorder=zorder, **kw)


def _rect(ax, x, y, w, h, fill, stroke, lw=1.6, rx=0.0, dashed=False, zorder=2):
    from matplotlib.patches import FancyBboxPatch, Rectangle

    linestyle = (0, (5, 4)) if dashed else "solid"
    if rx > 0:
        patch = FancyBboxPatch((x + rx, y + rx), max(0.1, w - 2 * rx), max(0.1, h - 2 * rx),
                               boxstyle=f"round,pad={rx:.2f},rounding_size={rx:.2f}",
                               facecolor=fill, edgecolor=stroke, linewidth=lw * PX2PT,
                               linestyle=linestyle, zorder=zorder)
    else:
        patch = Rectangle((x, y), w, h, facecolor=fill, edgecolor=stroke,
                          linewidth=lw * PX2PT, linestyle=linestyle, zorder=zorder)
    ax.add_patch(patch)
    return patch


def _poly(ax, pts, fill, stroke, lw=1.6, zorder=2):
    from matplotlib.patches import Polygon

    ax.add_patch(Polygon(pts, closed=True, facecolor=fill, edgecolor=stroke,
                         linewidth=lw * PX2PT, zorder=zorder))


def _draw_node(ax, node, box, fm, fp):
    from matplotlib.patches import Circle, Ellipse, Rectangle

    x, y, w, h = box["x"], box["y"], box["w"], box["h"]
    style = KIND_STYLE.get(node.get("kind", "process"), KIND_STYLE["other"])
    fill = (node.get("style") or {}).get("fill", style["fill"])
    stroke = (node.get("style") or {}).get("stroke", style["stroke"])
    text_fill = (node.get("style") or {}).get("text", style["text"])
    shape = node.get("shape", "round")
    if shape == "circle":
        ax.add_patch(Ellipse((x + w / 2, y + h / 2), w, h, facecolor=fill,
                             edgecolor=stroke, linewidth=1.6 * PX2PT, zorder=3))
    elif shape == "diamond":
        _poly(ax, [(x + w / 2, y), (x + w, y + h / 2), (x + w / 2, y + h), (x, y + h / 2)],
              fill, stroke, zorder=3)
    elif shape == "hexagon":
        ins = w * 0.16
        _poly(ax, [(x + ins, y), (x + w - ins, y), (x + w, y + h / 2),
                   (x + w - ins, y + h), (x + ins, y + h), (x, y + h / 2)], fill, stroke, zorder=3)
    elif shape == "cylinder":
        ry = min(16.0, h * 0.2)
        ax.add_patch(Ellipse((x + w / 2, y + h - ry), w, 2 * ry, facecolor=fill,
                             edgecolor=stroke, linewidth=1.6 * PX2PT, zorder=3))
        ax.add_patch(Rectangle((x, y + ry), w, h - 2 * ry, facecolor=fill,
                               edgecolor="none", zorder=3.2))
        ax.plot([x, x], [y + ry, y + h - ry], color=stroke,
                linewidth=1.6 * PX2PT, zorder=3.3, solid_capstyle="round")
        ax.plot([x + w, x + w], [y + ry, y + h - ry], color=stroke,
                linewidth=1.6 * PX2PT, zorder=3.3, solid_capstyle="round")
        ax.add_patch(Ellipse((x + w / 2, y + ry), w, 2 * ry, facecolor=fill,
                             edgecolor=stroke, linewidth=1.6 * PX2PT, zorder=4))
    elif shape == "document":
        fold = min(18.0, w * 0.18)
        _poly(ax, [(x, y), (x + w - fold, y), (x + w, y + fold), (x + w, y + h), (x, y + h)],
              fill, stroke, zorder=3)
        ax.plot([x + w - fold, x + w - fold, x + w], [y, y + fold, y + fold],
                color=stroke, linewidth=1.2 * PX2PT, zorder=4)
    else:
        rx = min(18.0, h / 2) if shape in ("round", "stadium") else 6.0
        _rect(ax, x, y, w, h, fill, stroke, rx=rx, zorder=3)

    if node.get("status") in ("conflict", "unknown"):
        color = "#C77700" if node.get("status") == "conflict" else "#8A8A8A"
        _rect(ax, x - 4, y - 4, w + 8, h + 8, "none", color, lw=1.6, rx=10, dashed=True, zorder=2)
        _text(ax, x + w - 6, y + 2, "?", 15, color, fp, "middle", "bold")

    for port in node.get("ports", []):
        pos = port.get("_pos")
        if not pos:
            continue
        ax.add_patch(Circle(pos, 4.2, facecolor="white", edgecolor="#333333",
                            linewidth=1.4 * PX2PT, zorder=5))
        if port.get("label") and node.get("_show_port_labels"):
            dx, dy, anchor = {"n": (0, -8, "middle"), "s": (0, 14, "middle"),
                              "w": (-8, 4, "end"), "e": (8, 4, "start")}[port.get("side", "n")]
            _text(ax, pos[0] + dx, pos[1] + dy, str(port["label"]), 10.5, "#444444", fp, anchor)

    size = box["font_size"]
    lines = box["lines"]
    line_h = size * 1.35
    sub_lines = box.get("sub_lines") or []
    sub_size = box.get("sub_size") or 0.0
    total = line_h * len(lines) + (sub_size * 1.3 * len(sub_lines) + 4 if sub_lines else 0)
    pad = min(16.0, h * 0.2) if node.get("shape") == "cylinder" else 0.0
    cy = y + pad + (h - 2 * pad) / 2 - total / 2
    for line in lines:
        _text(ax, x + w / 2, cy + size * 0.82, line, size, text_fill, fp,
              weight="bold" if node.get("kind") in ("milestone", "decision") else "normal")
        cy += line_h
    if sub_lines:
        cy += 2
        for line in sub_lines:
            _text(ax, x + w / 2, cy + sub_size * 0.82, line, sub_size, text_fill, fp)
            cy += sub_size * 1.3


def _draw_edge(ax, edge, le, flow_types, fm, fp):
    from matplotlib.patches import Circle, FancyArrowPatch, PathPatch
    from matplotlib.path import Path

    ft = next((f for f in flow_types if f["id"] == edge.get("flow")), flow_types[0])
    status = edge.get("status", "confirmed")
    color = ft.get("color", "#0072B2")
    width = float(ft.get("width", 2.2))
    line = ft.get("line", "solid")
    if status == "conflict":
        color, line, width = "#C77700", "dashed", max(width, 2.0)
    elif status == "unknown":
        color, line, width = "#8A8A8A", "dotted", 1.8
    pts = le["points"]
    if le.get("curve") and len(pts) == 2:
        (x1, y1), (x2, y2) = pts
        dx = max(40.0, abs(x2 - x1) * 0.45)
        c1 = (x1 + dx if x2 >= x1 else x1 - dx, y1)
        c2 = (x2 - dx if x2 >= x1 else x2 + dx, y2)
        path = Path([(x1, y1), c1, c2, (x2, y2)],
                    [Path.MOVETO, Path.CURVE4, Path.CURVE4, Path.CURVE4])
    else:
        path = Path(pts, [Path.MOVETO] + [Path.LINETO] * (len(pts) - 1))
    if status == "unknown":
        ax.add_patch(PathPatch(path, fill=False, edgecolor=color, linewidth=width * PX2PT,
                               linestyle=_ls(line, width), zorder=2))
        ax.add_patch(Circle(tuple(pts[-1]), 3.4, facecolor="white", edgecolor=color,
                            linewidth=1.6 * PX2PT, zorder=3))
    else:
        ax.add_patch(FancyArrowPatch(path=path, arrowstyle="-|>", mutation_scale=13,
                                     linewidth=width * PX2PT, color=color,
                                     linestyle=_ls(line, width), shrinkA=0, shrinkB=0,
                                     zorder=2, joinstyle="round", capstyle="round"))
    label = str(edge.get("label", "") or "")
    if not label and status == "conflict":
        label = "去向冲突"
    elif not label and status == "unknown":
        label = "未确认"
    if label:
        lx, ly = le["label_pos"]
        seg_len = max(
            (math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
             for i in range(len(pts) - 1)), default=0.0)
        if seg_len < fm.width(label, 11.5) + 12:
            ly -= 15.0
        elif pts[0][1] > pts[-1][1] + 20:
            ly += 18.0
        elif pts[0][1] < pts[-1][1] - 20:
            ly -= 15.0
        suffix = " ?" if status in ("conflict", "unknown") else ""
        _text(ax, lx, ly + 1, label + suffix, 11.5, color, fp, "middle", bbox=True)


def _draw_stage(ax, stage, box, fm, fp):
    from matplotlib.patches import Rectangle

    _rect(ax, box["x"], box["y"], box["w"], box["h"], "#F7F9FC", "#D9E2EC",
          lw=1.2, rx=12, dashed=True, zorder=0.5)
    ax.add_patch(Rectangle((box["x"], box["y"]), box["w"], 78, facecolor="#E8F1FA",
                           edgecolor="#D9E2EC", linewidth=1.0 * PX2PT, zorder=0.6))
    _text(ax, box["x"] + box["w"] / 2, box["y"] + 26, str(stage.get("name", "")), 17,
          "#12314F", fp, "middle", "bold")
    goal = str(stage.get("goal", "") or "")
    if goal:
        yy = box["y"] + 44
        for line in fm.wrap(goal, 11.5, box["w"] - 18)[:2]:
            _text(ax, box["x"] + box["w"] / 2, yy, line, 11.5, "#33506B", fp)
            yy += 15
    chunks = []
    if stage.get("inputs"):
        chunks.append("输入: " + "、".join(map(str, stage["inputs"])))
    if stage.get("outputs"):
        chunks.append("输出: " + "、".join(map(str, stage["outputs"])))
    if stage.get("methods"):
        chunks.append("方法: " + "、".join(map(str, stage["methods"])))
    yy = box["y"] + box["h"] - 54
    for chunk in chunks:
        for line in fm.wrap(chunk, 10.5, box["w"] - 18)[:1]:
            _text(ax, box["x"] + box["w"] / 2, yy, line, 10.5, "#4A627A", fp)
            yy += 14


def _draw_legend(ax, legend, fm, fp):
    from matplotlib.patches import FancyArrowPatch

    if not legend.get("show", True):
        return
    _rect(ax, legend["x"], legend["y"], legend["w"], legend["h"], "white", "#CBD5E1",
          lw=1.2, rx=10, zorder=4.5)
    _text(ax, legend["x"] + 12, legend["y"] + 20, legend.get("title", "图例"), 13,
          "#333333", fp, "start", "bold", zorder=8)
    yy = legend["y"] + 44
    for kind, label, data in legend["rows"]:
        if kind == "flow":
            color = data.get("color", "#0072B2")
            ax.add_patch(FancyArrowPatch((legend["x"] + 14, yy), (legend["x"] + 52, yy),
                                         arrowstyle="-|>", mutation_scale=11,
                                         linewidth=float(data.get("width", 2.2)) * PX2PT,
                                         color=color, linestyle=_ls(data.get("line", "solid"),
                                                                    float(data.get("width", 2.2))),
                                         shrinkA=0, shrinkB=0, zorder=7))
        else:
            color = KIND_STYLE.get(data.get("kind", "process"), KIND_STYLE["other"])
            _rect(ax, legend["x"] + 18, yy - 7, 26, 14, color["fill"], color["stroke"],
                  lw=1.2, rx=4, zorder=7)
        _text(ax, legend["x"] + 62, yy + 4, label, 12, "#333333", fp, "start", zorder=8)
        yy += 26


def _draw_chart(ax, layout, fm, fp):
    from matplotlib.patches import Circle, Rectangle

    ch = layout["chart"]
    px, py, pw, ph = ch["plot"]["x"], ch["plot"]["y"], ch["plot"]["w"], ch["plot"]["h"]
    y_lo, y_hi = ch["y_lo"], ch["y_hi"]

    def y_of(v):
        return py + ph - (v - y_lo) / (y_hi - y_lo) * ph

    def x_of(i):
        return px + (i + 0.5) / len(ch["categories"]) * pw

    ax.add_patch(Rectangle((px, py), pw, ph, facecolor="white", edgecolor="#D9E2EC",
                           linewidth=1.0, zorder=1))
    for tick in ch["ticks"]:
        yy = y_of(tick)
        if ch["grid"]:
            ax.plot([px, px + pw], [yy, yy], color="#EDF1F5", linewidth=1, zorder=1.5)
        ax.plot([px - 5, px], [yy, yy], color="#666666", linewidth=1, zorder=2)
        _text(ax, px - 9, yy + 4,
              fmt_num(tick, (ch["ticks"][1] - ch["ticks"][0]) if len(ch["ticks"]) > 1 else None),
              11.5, "#444444", fp, "end")
    for i, cat in enumerate(ch["categories"]):
        xx = x_of(i)
        ax.plot([xx, xx], [py + ph, py + ph + 5], color="#666666", linewidth=1, zorder=2)
        _text(ax, xx, py + ph + 20, cat, 11.5, "#444444", fp, "middle")
    ax.plot([px, px], [py, py + ph], color="#333333", linewidth=1.4 * PX2PT, zorder=2)
    ax.plot([px, px + pw], [py + ph, py + ph], color="#333333", linewidth=1.4 * PX2PT, zorder=2)
    y_label = ch["y_label"] + (f" ({ch['y_unit']})" if ch["y_unit"] else "")
    x_label = ch["x_label"] + (f" ({ch['x_unit']})" if ch["x_unit"] else "")
    if y_label:
        _text(ax, px - 72, py + ph / 2, y_label, 13, "#333333", fp, "middle", rotation=90)
    if x_label:
        _text(ax, px + pw / 2, py + ph + 52, x_label, 13, "#333333", fp, "middle")
    if ch["title"]:
        _text(ax, px, py - 72, ch["title"], 18, "#1F2937", fp, "start", "bold")
    n = len(ch["categories"])
    group_w = 0.72
    bar_w = group_w / max(1, len(ch["series"]))
    for sidx, s in enumerate(ch["series"]):
        color = s.get("color", "#0072B2")
        if ch["type"] == "bar":
            for x_i, y_v in zip(s["_xs"], [p[1] for p in s["_points"]]):
                cx = x_of(x_i) - group_w / 2 * (pw / n) + bar_w * (pw / n) * (sidx + 0.5)
                yy = y_of(y_v)
                base = y_of(0)
                ax.add_patch(Rectangle((cx - bar_w * (pw / n) / 2, min(yy, base)),
                                       bar_w * (pw / n), abs(base - yy),
                                       facecolor=color, edgecolor=color,
                                       linewidth=1.0, alpha=0.88, zorder=3))
                if ch["value_labels"]:
                    _text(ax, cx, min(yy, base) - 5, fmt_num(y_v, 0.01), 10, "#333333", fp)
        else:
            pts = [(x_of(x_i), y_of(y_v)) for x_i, y_v in zip(s["_xs"], [p[1] for p in s["_points"]])]
            if ch["type"] == "line":
                ax.plot([p[0] for p in pts], [p[1] for p in pts], color=color,
                        linewidth=2.4 * PX2PT, zorder=3)
            for xx, yy in pts:
                ax.add_patch(Circle((xx, yy), 4.2, facecolor="white", edgecolor=color,
                                    linewidth=2 * PX2PT, zorder=4))
                if ch["value_labels"]:
                    _text(ax, xx, yy - 9, fmt_num(y_v, 0.01), 10, "#333333", fp)
    if ch["legend_position"] == "top":
        lx, ly = px, py - 38
        for s in ch["series"]:
            ax.add_patch(Rectangle((lx, ly - 8), 14, 14, facecolor=s.get("color", "#0072B2"),
                                   edgecolor="none", zorder=3))
            _text(ax, lx + 20, ly + 4, str(s["label"]), 12, "#333333", fp, "start")
            lx += fm.width(str(s["label"]), 12) + 46
    elif ch["legend_position"] == "right":
        ly = py + 10
        for s in ch["series"]:
            ax.add_patch(Rectangle((px + pw + 12, ly), 14, 14, facecolor=s.get("color", "#0072B2"),
                                   edgecolor="none", zorder=3))
            _text(ax, px + pw + 32, ly + 11, str(s["label"]), 12, "#333333", fp, "start")
            ly += 22
    if ch["source_note"]:
        _text(ax, px, py + ph + 74, ch["source_note"], 10.5, "#6B7280", fp, "start")


def render_mpl(scene: dict[str, Any], layout: dict[str, Any], fm: FontMetrics,
               font_path: str | None, font_name: str | None, out_pdf: str | None,
               out_png: str | None, dpi: int = 300) -> dict[str, Any]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams["pdf.fonttype"] = 42
    plt.rcParams["svg.fonttype"] = "none"
    plt.rcParams["axes.unicode_minus"] = False

    width = layout["canvas"]["width"]
    height = layout["canvas"]["height"]
    fp = _font_props(font_path, font_name)
    fig = plt.figure(figsize=(width / DPI, height / DPI), dpi=DPI)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, width)
    ax.set_ylim(height, 0)
    ax.axis("off")
    fig.patch.set_facecolor(scene.get("canvas", {}).get("background", "#ffffff"))

    title = layout["title"]
    if title.get("text"):
        _text(ax, title["x"], title["y"], title["text"], 25, "#1F2937", fp, "start", "bold")
    if title.get("subtitle"):
        _text(ax, title["x"], title["y"] + 24, title["subtitle"], 13, "#4B5563", fp, "start")
    for stage in scene.get("stages", []):
        box = layout["stage_boxes"].get(stage["id"])
        if box:
            _draw_stage(ax, stage, box, fm, fp)
    for edge in scene["edges"]:
        le = layout["edges"].get(edge["id"])
        if le:
            _draw_edge(ax, edge, le, scene["flow_types"], fm, fp)
    for node in scene["nodes"]:
        box = layout["boxes"].get(node["id"])
        if box:
            _draw_node(ax, node, box, fm, fp)
    if layout.get("chart"):
        _draw_chart(ax, layout, fm, fp)
    _draw_legend(ax, layout["legend"], fm, fp)
    note_y = height - 58
    for note in scene.get("notes", []):
        text = str(note.get("text", ""))
        if not text:
            continue
        prefix = {"inferred": "[推断] ", "conflict": "[冲突] ", "unknown": "[未知] "}.get(
            note.get("status"), "")
        _text(ax, title["x"], note_y, prefix + text, 11.5, "#6B7280", fp, "start")
        note_y -= 17

    meta = {"CreationDate": datetime.datetime(2000, 1, 1),
            "ModDate": datetime.datetime(2000, 1, 1),
            "Creator": "scidiag", "Producer": "matplotlib"}
    result: dict[str, Any] = {}
    if out_pdf:
        fig.savefig(out_pdf, format="pdf", metadata=meta)
        result["pdf"] = out_pdf
    if out_png:
        fig.savefig(out_png, format="png", dpi=dpi, metadata={"Software": "scidiag"})
        result["png"] = out_png
    plt.close(fig)
    return result
