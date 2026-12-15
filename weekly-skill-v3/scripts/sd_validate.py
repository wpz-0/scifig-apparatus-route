"""Structural and semantic validation of a diagram scene."""
from __future__ import annotations

import math
from typing import Any

from sd_common import FontMetrics, load_json, quote_in_text, sha256_file
from sd_layout import SceneError, build_layout, compute_ranks, normalize_scene


class Issue(dict):
    pass


def _issue(code: str, severity: str, element: str, message: str, evidence: Any = None) -> dict:
    item = {"code": code, "severity": severity, "element": element, "message": message}
    if evidence is not None:
        item["evidence"] = evidence
    return item


def _source_ok(obj: dict) -> bool:
    src = obj.get("source") or {}
    if not isinstance(src, dict):
        return False
    return bool(src.get("material")) and bool(src.get("locator"))


def validate_scene(scene: dict[str, Any], fm: FontMetrics | None = None,
                   do_layout: bool = True, materials_text: str | None = None) -> dict[str, Any]:
    issues: list[dict] = []
    fm = fm or FontMetrics()
    try:
        scene = normalize_scene(scene, fm)
    except SceneError as exc:
        return {
            "ok": False,
            "counts": {"errors": 1, "warnings": 0},
            "issues": [_issue("E_SCENE", "error", "scene", str(exc))],
            "summary": {},
            "open_questions": [],
        }

    kind = scene["kind"]
    nodes = scene["nodes"]
    edges = scene["edges"]
    steps = scene["steps"]
    node_ids = {n["id"] for n in nodes}
    port_ids = set()
    for node in nodes:
        for port in node.get("ports", []):
            port_ids.add(f"{node['id']}:{port['id']}")

    if not scene.get("case_id"):
        issues.append(_issue("W_CASE_ID", "warning", "scene", "case_id is missing"))
    if kind != "chart" and not nodes:
        issues.append(_issue("E_NO_NODES", "error", "scene", "diagram has no nodes"))

    # ---- referential integrity ----------------------------------------
    for node in nodes:
        if not str(node.get("label", "")).strip():
            issues.append(_issue("W_EMPTY_LABEL", "warning", node["id"], "node has empty label"))
        if node.get("status") in ("conflict", "unknown") and not (
            node.get("note") or node.get("alternatives")
        ):
            issues.append(_issue(
                "W_STATUS_DETAIL", "warning", node["id"],
                f"status={node.get('status')} but no note/alternatives recorded"))
        if node.get("critical", True) and not _source_ok(node):
            issues.append(_issue(
                "E_PROVENANCE", "error", node["id"],
                "critical node lacks source.material + source.locator"))
        for port in node.get("ports", []):
            if port.get("side") not in ("n", "e", "s", "w"):
                issues.append(_issue("E_PORT_SIDE", "error", f"{node['id']}:{port['id']}",
                                     "port side must be n/e/s/w"))

    for edge in edges:
        src, dst = str(edge.get("from", "")), str(edge.get("to", ""))
        src_node = src.split(":")[0]
        dst_node = dst.split(":")[0]
        if src_node not in node_ids:
            issues.append(_issue("E_REF_NODE", "error", edge["id"], f"unknown from-node {src_node}"))
        if dst_node not in node_ids:
            issues.append(_issue("E_REF_NODE", "error", edge["id"], f"unknown to-node {dst_node}"))
        if ":" in src and src not in port_ids:
            issues.append(_issue("E_REF_PORT", "error", edge["id"], f"unknown source port {src}"))
        if ":" in dst and dst not in port_ids:
            issues.append(_issue("E_REF_PORT", "error", edge["id"], f"unknown target port {dst}"))
        if src_node == dst_node and edge.get("kind") not in ("recirculation", "feedback"):
            issues.append(_issue("W_SELF_LOOP", "warning", edge["id"], "edge connects a node to itself"))
        if edge.get("flow") not in {ft["id"] for ft in scene["flow_types"]}:
            issues.append(_issue(
                "E_LEGEND_FLOW", "error", edge["id"],
                f"edge uses undeclared flow type '{edge.get('flow')}'"))
        if edge.get("critical", True) and not _source_ok(edge):
            issues.append(_issue(
                "E_PROVENANCE", "error", edge["id"],
                "critical edge lacks source.material + source.locator"))
        if edge.get("status") in ("conflict", "unknown") and not (
            edge.get("note") or edge.get("alternatives")
        ):
            issues.append(_issue(
                "W_STATUS_DETAIL", "warning", edge["id"],
                f"status={edge.get('status')} but no note/alternatives recorded"))

    # ---- direction ------------------------------------------------------
    ranks = compute_ranks(nodes, edges)
    direction_on = kind in ("flow", "route") or bool(
        scene.get("diagram", {}).get("direction_check", False))
    for edge in edges:
        if not direction_on or edge.get("direction_check") is False:
            continue
        if edge.get("kind") in ("recirculation", "feedback", "bypass", "dependency"):
            continue
        src, dst = str(edge.get("from", "")).split(":")[0], str(edge.get("to", "")).split(":")[0]
        if src in ranks and dst in ranks and ranks[dst] < ranks[src]:
            issues.append(_issue(
                "E_DIRECTION", "error", edge["id"],
                f"edge goes from rank {ranks[src]} to rank {ranks[dst]} but is not marked "
                f"recirculation/feedback; check arrow direction",
                {"from": src, "to": dst, "rank_from": ranks[src], "rank_to": ranks[dst]}))

    # ---- steps ----------------------------------------------------------
    seen_index: dict[str, str] = {}
    int_indices: list[int] = []
    for step in steps:
        key = str(step.get("index"))
        if key in seen_index:
            issues.append(_issue("E_STEP_INDEX", "error", step["id"],
                                 f"duplicate step index {key} (also {seen_index[key]})"))
        seen_index[key] = step["id"]
        if isinstance(step.get("index"), int):
            int_indices.append(step["index"])
        node_id = step.get("node_id")
        if node_id and node_id not in node_ids:
            issues.append(_issue("E_STEP_NODE", "error", step["id"],
                                 f"step refers to unknown node {node_id}"))
        if step.get("critical", True) and not _source_ok(step):
            issues.append(_issue("E_PROVENANCE", "error", step["id"],
                                 "step lacks source.material + source.locator"))
    if int_indices and sorted(int_indices) != list(range(1, len(int_indices) + 1)):
        issues.append(_issue("W_STEP_SEQUENCE", "warning", "steps",
                             f"integer step indices are not 1..n: {sorted(int_indices)}"))
    for i in range(len(steps) - 1):
        a, b = steps[i].get("node_id"), steps[i + 1].get("node_id")
        if a in ranks and b in ranks and ranks[b] < ranks[a]:
            issues.append(_issue(
                "E_STEP_ORDER", "error", steps[i + 1]["id"],
                f"step {steps[i + 1].get('index')} follows step {steps[i].get('index')} "
                f"but its node is upstream (rank {ranks[b]} < {ranks[a]})"))

    # ---- chart data -----------------------------------------------------
    chart = scene.get("chart")
    if chart:
        issues.extend(_validate_chart(scene, chart))

    # ---- material coverage + verbatim quotes ---------------------------
    from flowaudit import audit
    network=audit(scene,_critical_elements(scene),issues)
    coverage_issues, coverage_stats = _coverage_and_quote_issues(scene, materials_text)
    issues.extend(coverage_issues)

    # ---- layout checks --------------------------------------------------
    layout = None
    if do_layout:
        try:
            layout = build_layout(scene, fm)
            issues.extend(_layout_issues(scene, layout, fm))
        except SceneError as exc:
            issues.append(_issue("E_LAYOUT", "error", "scene", str(exc)))
        except Exception as exc:  # layout must never crash the validator
            issues.append(_issue("E_LAYOUT", "error", "scene",
                                 f"layout failed: {type(exc).__name__}: {exc}"))

    errors = [i for i in issues if i["severity"] == "error"]
    warnings = [i for i in issues if i["severity"] == "warning"]
    critical = [n for n in nodes if n.get("critical", True)] + \
               [e for e in edges if e.get("critical", True)] + \
               [s for s in steps if s.get("critical", True)]
    with_source = [o for o in critical if _source_ok(o)]
    conflicts = [o for o in nodes + edges if o.get("status") == "conflict"]
    unknowns = [o for o in nodes + edges if o.get("status") == "unknown"]
    open_questions = []
    for obj in conflicts + unknowns:
        open_questions.append({
            "id": obj.get("id"),
            "status": obj.get("status"),
            "note": obj.get("note", ""),
            "alternatives": obj.get("alternatives", []),
            "source": obj.get("source", {}),
        })
    return {
        "network_audit":network,
        "ok": len(errors) == 0,
        "counts": {"errors": len(errors), "warnings": len(warnings)},
        "issues": issues,
        "summary": {
            "kind": kind,
            "nodes": len(nodes),
            "edges": len(edges),
            "steps": len(steps),
            "stages": len(scene.get("stages", [])),
            "critical_elements": len(critical),
            "critical_with_source": len(with_source),
            "conflicts": len(conflicts),
            "unknowns": len(unknowns),
            "flow_types": len(scene["flow_types"]),
            **coverage_stats,
        },
        "open_questions": open_questions,
        "layout": {
            "canvas": layout["canvas"],
        } if layout else None,
    }


def _critical_elements(scene: dict) -> list[tuple[str, str, dict]]:
    items: list[tuple[str, str, dict]] = []
    for node in scene.get("nodes", []):
        if node.get("critical", True):
            items.append(("node", node["id"], node))
    for edge in scene.get("edges", []):
        if edge.get("critical", True):
            items.append(("edge", edge["id"], edge))
    for step in scene.get("steps", []):
        if step.get("critical", True):
            items.append(("step", step["id"], step))
    for series in (scene.get("chart") or {}).get("series", []):
        if series.get("critical", True):
            items.append(("series", str(series.get("id", "")), series))
    return items


def _coverage_and_quote_issues(scene: dict, materials_text: str | None) -> tuple[list[dict], dict]:
    """Check the extraction index and that every quote exists in the materials.

    The index is the agent's written claim about coverage: every critical
    element must be mapped, every omission must carry a reason.  Quotes are
    checked verbatim (whitespace-insensitive) against the concatenated
    material text; when no material text is available the check is reported
    as unchecked rather than silently passing.
    """
    issues: list[dict] = []
    index = scene.get("extraction_index") or []
    critical = _critical_elements(scene)
    mapped: dict[str, list[str]] = {}
    for item in index:
        status = item.get("status")
        if status == "mapped":
            mid = item.get("mapped_id")
            if not mid:
                issues.append(_issue("E_INDEX_MAPPED_ID", "error", item["id"],
                                     "mapped index item has no mapped_id"))
            else:
                mapped.setdefault(str(mid), []).append(item["id"])
        elif status == "omitted":
            if not str(item.get("reason", "")).strip():
                issues.append(_issue("E_INDEX_OMIT_REASON", "error", item["id"],
                                     "omitted index item needs a reason"))
        else:
            issues.append(_issue("E_INDEX_STATUS", "error", item["id"],
                                 f"unknown index status {status!r}"))
        src = item.get("source") or {}
        if not (src.get("material") and src.get("locator")):
            issues.append(_issue("W_INDEX_SOURCE", "warning", item["id"],
                                 "index item lacks source.material/locator"))
    known = {cid for _, cid, _ in critical}
    for mid in mapped:
        if mid not in known:
            issues.append(_issue("E_INDEX_DANGLING", "error", mid,
                                 "mapped_id does not match any critical element"))
    if index:
        uncovered = [cid for typ, cid, _ in critical
                     if typ in ("node", "step", "series") and cid not in mapped]
        if uncovered:
            issues.append(_issue(
                "E_COVERAGE", "error", "extraction_index",
                f"{len(uncovered)} critical entities are not covered: {uncovered[:12]}"))
        uncovered_edges = [cid for typ, cid, _ in critical
                           if typ == "edge" and cid not in mapped]
        if uncovered_edges:
            issues.append(_issue(
                "W_EDGE_INDEX", "warning", "extraction_index",
                f"{len(uncovered_edges)} connections are not indexed (their quotes are still checked): "
                f"{uncovered_edges[:10]}"))
    else:
        issues.append(_issue("W_NO_INDEX", "warning", "extraction_index",
                             "no extraction_index; material coverage cannot be checked"))

    checked = found = 0
    for _, cid, obj in critical:
        quote = (obj.get("source") or {}).get("quote")
        if not quote:
            issues.append(_issue("W_QUOTE_MISSING", "warning", cid,
                                 "critical element has source but no verbatim quote"))
            continue
        if materials_text is None:
            # The per-file audit independently checks all cited quotes.
            continue
        checked += 1
        if quote_in_text(quote, materials_text):
            found += 1
        else:
            issues.append(_issue("E_QUOTE_NOT_FOUND", "error", cid,
                                 f"quote not found verbatim in materials: {str(quote)[:90]!r}"))
    seen: dict[tuple[str, Any], str] = {}
    for ft in scene.get("flow_types", []):
        key = (str(ft.get("color", "")).lower(), ft.get("line"))
        if key in seen:
            issues.append(_issue("W_LEGEND_COLLISION", "warning", ft["id"],
                                 f"flow type shares colour+line with {seen[key]}"))
        seen[key] = ft["id"]
    return issues, {
        "index_items": len(index),
        "index_mapped": len(mapped),
        "quotes_checked": checked,
        "quotes_found": found,
    }


def _validate_chart(scene: dict, chart: dict) -> list[dict]:
    issues: list[dict] = []
    series = chart.get("series", [])
    if not series:
        issues.append(_issue("E_CHART_SERIES", "error", "chart", "chart has no series"))
        return issues
    for idx, s in enumerate(series):
        if not s.get("data"):
            issues.append(_issue("E_CHART_DATA", "error", s.get("id", f"series{idx+1}"),
                                 "series has no data points"))
        if s.get("critical", True) and not _source_ok(s):
            issues.append(_issue("E_PROVENANCE", "error", s.get("id", f"series{idx+1}"),
                                 "chart series lacks source.material + source.locator"))
    lengths = {len(s.get("data", [])) for s in series}
    if len(lengths) > 1:
        issues.append(_issue("W_CHART_LENGTH", "warning", "chart",
                             f"series have different point counts: {sorted(lengths)}"))
    for axis in ("x", "y"):
        block = chart.get(axis, {}) or {}
        if not block.get("label"):
            issues.append(_issue("W_AXIS_LABEL", "warning", f"chart.{axis}",
                                 f"{axis} axis has no label"))
        if not block.get("unit") and block.get("unit_required", True):
            issues.append(_issue("W_AXIS_UNIT", "warning", f"chart.{axis}",
                                 f"{axis} axis has no unit"))
    ys = []
    for s in series:
        for item in s.get("data", []):
            if isinstance(item, dict):
                ys.append(float(item.get("y", 0)))
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                ys.append(float(item[1]))
    if ys:
        lo = chart.get("y", {}).get("min")
        hi = chart.get("y", {}).get("max")
        if lo is not None and min(ys) < float(lo) - 1e-9:
            issues.append(_issue("E_CHART_RANGE", "error", "chart.y",
                                 f"data minimum {min(ys)} below y.min {lo}"))
        if hi is not None and max(ys) > float(hi) + 1e-9:
            issues.append(_issue("E_CHART_RANGE", "error", "chart.y",
                                 f"data maximum {max(ys)} above y.max {hi}"))

    source_data = chart.get("source_data") or {}
    rows = source_data.get("rows") or []
    x_key = source_data.get("x_key")
    if rows and x_key:
        table: dict[float, dict] = {}
        for row in rows:
            try:
                table[float(row[x_key])] = row
            except Exception:
                continue
        tol = float(source_data.get("tolerance", 1e-9))
        for s in series:
            col = s.get("source_column")
            if not col:
                continue
            for item in s.get("data", []):
                if isinstance(item, dict):
                    x, y = item.get("x"), item.get("y")
                elif isinstance(item, (list, tuple)) and len(item) >= 2:
                    x, y = item[0], item[1]
                else:
                    continue
                row = table.get(float(x))
                if row is None or col not in row:
                    issues.append(_issue(
                        "E_CHART_SOURCE", "error", s.get("id", "series"),
                        f"no source row for x={x} / column {col}"))
                    continue
                expected = float(row[col])
                if abs(float(y) - expected) > tol * max(1.0, abs(expected)):
                    issues.append(_issue(
                        "E_CHART_DATA", "error", s.get("id", "series"),
                        f"value at x={x} is {y} but source column '{col}' says {expected}",
                        {"x": x, "actual": y, "expected": expected, "column": col}))
    return issues


def _layout_issues(scene: dict, layout: dict, fm: FontMetrics) -> list[dict]:
    issues: list[dict] = []
    canvas = layout["canvas"]
    boxes = layout["boxes"]
    for nid, box in boxes.items():
        if box["x"] < 0 or box["y"] < 0 or box["x"] + box["w"] > canvas["width"] + 0.5 \
                or box["y"] + box["h"] > canvas["height"] + 0.5:
            issues.append(_issue("E_CANVAS_BOUNDS", "error", nid,
                                 f"node outside canvas: {box['x']:.0f},{box['y']:.0f} "
                                 f"{box['w']:.0f}x{box['h']:.0f}"))
        if box["font_size"] <= 9.0:
            issues.append(_issue("W_TEXT_OVERFLOW", "warning", nid,
                                 f"label needs font size {box['font_size']:.0f}px to fit"))
        for line in box["lines"]:
            if fm.width(line, box["font_size"]) > box["w"] - 8:
                issues.append(_issue("W_TEXT_OVERFLOW", "warning", nid,
                                     f"label line exceeds box width: {line!r}"))
    ids = sorted(boxes)
    allow_overlap = any(n.get("allow_overlap") for n in scene["nodes"])
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            if allow_overlap:
                break
            ba, bb = boxes[a], boxes[b]
            from sd_common import rect_overlap_area
            area = rect_overlap_area(
                [ba["x"], ba["y"], ba["w"], ba["h"]],
                [bb["x"], bb["y"], bb["w"], bb["h"]])
            if area > 4:
                issues.append(_issue("W_NODE_OVERLAP", "warning", f"{a}/{b}",
                                     f"node boxes overlap by {area:.0f} px^2"))
    for eid, el in layout["edges"].items():
        for pt in el["points"]:
            if not (0 <= pt[0] <= canvas["width"] and 0 <= pt[1] <= canvas["height"]):
                issues.append(_issue("E_EDGE_BOUNDS", "error", eid,
                                     f"edge point outside canvas: {pt}"))
                break
        edge = next(e for e in scene["edges"] if e["id"] == eid)
        src = str(edge.get("from", "")).split(":")[0]
        dst = str(edge.get("to", "")).split(":")[0]
        for nid, box in boxes.items():
            if nid in (src, dst):
                continue
            if el["curve"]:
                continue
            from sd_common import path_hits_rect
            if path_hits_rect(el["points"], [box["x"], box["y"], box["w"], box["h"]]):
                issues.append(_issue("W_EDGE_CROSSING", "warning", eid,
                                     f"edge crosses node {nid}"))
                break
    return issues
