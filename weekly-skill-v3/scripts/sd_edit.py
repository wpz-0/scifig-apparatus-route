"""Minimal, object-level SVG editing with before/after preservation checks."""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from lxml import etree

from sd_common import dump_json, ensure_dir, sha256_bytes


def _shell(el) -> tuple:
    """Element identity excluding descendants (used for minimal-change diffing)."""
    return (el.tag, tuple(sorted(el.attrib.items())), el.text, el.tail)


def _snapshot(root) -> dict[str, tuple]:
    return {root.getroottree().getpath(el): _shell(el) for el in root.iter()}


def _resolve(root, selector: str) -> list:
    selector = (selector or "").strip()
    if selector.startswith("xpath:"):
        return root.xpath(selector[6:].strip())
    if selector.startswith("#"):
        ident = selector[1:].split()[0]
        return root.xpath(f"//*[@id=$ident]", ident=ident)
    if " > " in selector:
        parent_sel, child_sel = selector.split(" > ", 1)
        parents = _resolve(root, parent_sel)
        out = []
        for parent in parents:
            out.extend(_resolve_children(parent, child_sel, direct=True))
        return out
    if " " in selector:
        parent_sel, child_sel = selector.split(" ", 1)
        parents = _resolve(root, parent_sel)
        out = []
        for parent in parents:
            out.extend(_resolve_children(parent, child_sel, direct=False))
        return out
    if selector.startswith("."):
        cls = selector[1:]
        return root.xpath(
            "//*[contains(concat(' ', normalize-space(@class), ' '), $cls)]", cls=f" {cls} ")
    return []


def _resolve_children(parent, selector: str, direct: bool) -> list:
    if direct:
        return [c for c in parent if _matches(c, selector)]
    return [el for el in parent.iter() if _matches(el, selector)]


def _matches(el, selector: str) -> bool:
    if selector.startswith("#"):
        return el.get("id") == selector[1:].strip()
    if selector.startswith("."):
        cls = selector[1:].strip()
        classes = (el.get("class") or "").split()
        return cls in classes
    return etree.QName(el).localname == selector


def _svg_fragment(xml: str) -> etree._Element:
    wrapped = (
        '<root xmlns="http://www.w3.org/2000/svg" '
        'xmlns:xlink="http://www.w3.org/1999/xlink">' + xml + "</root>"
    )
    root = etree.fromstring(wrapped.encode("utf-8"))
    return root[0] if len(root) else None


def apply_svg_edit(edit: dict, out_dir: str | Path, fm=None) -> dict[str, Any]:
    out_dir = ensure_dir(out_dir)
    src = Path(edit["input_svg"])
    dst = Path(edit.get("output_svg", out_dir / (src.stem + ".edited.svg")))
    operations = edit.get("operations", [])
    parser = etree.XMLParser(remove_blank_text=False, huge_tree=True)
    tree = etree.parse(str(src), parser)
    root = tree.getroot()
    before = _snapshot(root)

    expected_paths: set[str] = set()
    applied = []
    for idx, op in enumerate(operations):
        kind = op.get("op")
        target_sel = op.get("target")
        try:
            if kind in ("set_text", "set_attr", "remove_attr", "add_class", "remove_element",
                        "replace_element", "move_element"):
                targets = _resolve(root, target_sel)
                if not targets:
                    raise ValueError(f"target not found: {target_sel}")
                for el in targets:
                    expected_paths.add(root.getroottree().getpath(el))
                if kind == "set_text":
                    for el in targets:
                        el.text = str(op.get("text", ""))
                elif kind == "set_attr":
                    for el in targets:
                        el.set(str(op["attr"]), str(op.get("value", "")))
                elif kind == "remove_attr":
                    for el in targets:
                        el.attrib.pop(str(op["attr"]), None)
                elif kind == "add_class":
                    for el in targets:
                        classes = (el.get("class") or "").split()
                        if op["class"] not in classes:
                            classes.append(str(op["class"]))
                            el.set("class", " ".join(classes))
                elif kind == "remove_element":
                    for el in targets:
                        parent = el.getparent()
                        if parent is not None:
                            parent.remove(el)
                elif kind == "replace_element":
                    for el in targets:
                        new_el = _svg_fragment(str(op["xml"]))
                        if new_el is not None:
                            el.getparent().replace(el, new_el)
                elif kind == "move_element":
                    dx, dy = float(op.get("dx", 0)), float(op.get("dy", 0))
                    for el in targets:
                        transform = el.get("transform")
                        extra = f"translate({dx:g},{dy:g})"
                        el.set("transform", f"{transform} {extra}".strip() if transform else extra)
            elif kind == "add_element":
                parents = _resolve(root, op.get("parent", "svg"))
                if not parents:
                    raise ValueError(f"parent not found: {op.get('parent')}")
                new_el = _svg_fragment(str(op["xml"]))
                if new_el is None:
                    raise ValueError("empty xml fragment")
                for parent in parents:
                    parent.append(copy.deepcopy(new_el))
                applied.append({"op": kind, "parent": op.get("parent")})
                continue
            else:
                raise ValueError(f"unknown op: {kind}")
            applied.append({"op": kind, "target": target_sel, "count": len(targets)})
        except Exception as exc:
            applied.append({"op": kind, "target": target_sel, "error": str(exc)})

    after = _snapshot(root)
    changed = sorted(p for p in set(before) | set(after) if before.get(p) != after.get(p))
    unexpected = [p for p in changed if p not in expected_paths]
    # elements added by add_element are expected
    added = [p for p in after if p not in before]
    unexpected = [p for p in unexpected if p not in added]

    tree.write(str(dst), xml_declaration=True, encoding="utf-8", pretty_print=False)
    result = {
        "input_svg": str(src),
        "output_svg": str(dst),
        "operations": applied,
        "changed_paths": changed,
        "expected_paths": sorted(expected_paths),
        "unexpected_changes": unexpected,
        "preserved_elements": max(0, len(before) - len([p for p in changed if p in before])),
        "total_elements_before": len(before),
        "total_elements_after": len(after),
        "input_sha256": sha256_bytes(src.read_bytes()),
        "output_sha256": sha256_bytes(dst.read_bytes()),
        "ok": not unexpected and not any("error" in a for a in applied),
    }
    dump_json(result, out_dir / "edit_report.json")
    return result


def scene_edit(scene: dict, operations: list[dict]) -> tuple[dict, dict]:
    """Apply object-level edits to a scene and report exactly what changed."""
    before = json.dumps(scene, ensure_ascii=False, sort_keys=True)
    changed: list[str] = []
    errors = []
    for op in operations:
        kind = op.get("op")
        target = str(op.get("target", ""))
        try:
            if kind == "set_label":
                node = _find(scene["nodes"], target)
                node["label"] = str(op["text"])
                changed.append(f"node:{target}.label")
            elif kind == "set_sublabel":
                node = _find(scene["nodes"], target)
                node["sublabel"] = str(op.get("text", ""))
                changed.append(f"node:{target}.sublabel")
            elif kind == "set_node_status":
                node = _find(scene["nodes"], target)
                node["status"] = str(op["status"])
                changed.append(f"node:{target}.status")
            elif kind == "set_edge_label":
                edge = _find(scene["edges"], target)
                edge["label"] = str(op["text"])
                changed.append(f"edge:{target}.label")
            elif kind == "set_edge_status":
                edge = _find(scene["edges"], target)
                edge["status"] = str(op["status"])
                changed.append(f"edge:{target}.status")
            elif kind == "reverse_edge":
                edge = _find(scene["edges"], target)
                edge["from"], edge["to"] = edge["to"], edge["from"]
                changed.append(f"edge:{target}.from_to")
            elif kind == "set_step_text":
                step = _find(scene["steps"], target)
                step["text"] = str(op["text"])
                changed.append(f"step:{target}.text")
            elif kind == "remove_node":
                scene["nodes"] = [n for n in scene["nodes"] if n["id"] != target]
                scene["edges"] = [e for e in scene["edges"]
                                  if target not in (str(e.get("from", "")).split(":")[0],
                                                    str(e.get("to", "")).split(":")[0])]
                changed.append(f"node:{target}")
            elif kind == "set_axis_label":
                chart = scene.get("chart") or {}
                axis = str(op["axis"])
                chart.setdefault(axis, {})["label"] = str(op["text"])
                changed.append(f"chart.{axis}.label")
            elif kind == "set_series_value":
                chart = scene.get("chart") or {}
                for s in chart.get("series", []):
                    if s.get("id") != target:
                        continue
                    for point in s.get("data", []):
                        if abs(float(point["x"]) - float(op["x"])) < 1e-9:
                            point["y"] = float(op["y"])
                            changed.append(f"series:{target}[x={op['x']}].y")
            elif kind == "set_series_label":
                chart = scene.get("chart") or {}
                for s in chart.get("series", []):
                    if s.get("id") == target:
                        s["label"] = str(op["text"])
                        changed.append(f"series:{target}.label")
            else:
                errors.append(f"unknown scene op: {kind}")
        except Exception as exc:
            errors.append(f"{kind} {target}: {exc}")
    after = json.dumps(scene, ensure_ascii=False, sort_keys=True)
    report = {"operations": operations, "changed": changed, "errors": errors,
              "scene_changed": before != after,
              "ok": bool(changed) and not errors}
    return scene, report


def _find(items: list[dict], ident: str) -> dict:
    for item in items:
        if item.get("id") == ident:
            return item
    raise KeyError(f"id not found: {ident}")
