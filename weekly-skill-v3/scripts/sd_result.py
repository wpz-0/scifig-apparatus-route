"""Build result.json from the case output contract and check it afterwards."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from sd_common import dump_json, load_json


def _norm(name: str) -> str:
    return "".join(ch for ch in str(name).lower() if ch.isalnum())


def extract_contract(case: dict) -> dict[str, Any]:
    """Return {fields: [...], required: [...], strict: bool, raw: ...}."""
    oc = case.get("output_contract")
    if oc is None:
        oc = case.get("contract")
    raw = oc
    fields: list[dict] = []
    required: list[str] = []
    strict = False
    if isinstance(oc, str):
        try:
            oc = json.loads(oc)
        except Exception:
            oc = {"description": oc}
    if isinstance(oc, list):
        for item in oc:
            if isinstance(item, str):
                fields.append({"name": item, "type": "string"})
            elif isinstance(item, dict):
                fields.append(item)
    elif isinstance(oc, dict):
        nested = oc.get("result") or oc.get("schema") or oc.get("json_schema")
        if isinstance(nested, dict) and ("properties" in nested or "fields" in nested):
            oc = nested
        if "fields" in oc and isinstance(oc["fields"], list):
            fields = [f for f in oc["fields"] if isinstance(f, dict)]
        elif "properties" in oc and isinstance(oc["properties"], dict):
            fields = []
            for name, spec in oc["properties"].items():
                spec = spec if isinstance(spec, dict) else {"type": "string"}
                fields.append({"name": name, "type": spec.get("type", "string"),
                               "description": spec.get("description", "")})
            required = list(oc.get("required", []))
            strict = bool(oc.get("additionalProperties") is False)
        else:
            for name, spec in oc.items():
                if name in ("description", "version", "strict", "additionalProperties"):
                    continue
                if isinstance(spec, dict):
                    fields.append({"name": name, **spec})
                else:
                    fields.append({"name": name, "type": str(spec)})
    for f in fields:
        name = f.get("name") or f.get("key") or f.get("id")
        if name:
            f["name"] = str(name)
            if f.get("required") and f["name"] not in required:
                required.append(f["name"])
    strict = strict or bool(raw.get("strict") if isinstance(raw, dict) else False)
    return {"fields": fields, "required": required, "strict": strict, "raw": raw}


def _coerce(value: Any, typ: str) -> Any:
    typ = (typ or "string").lower()
    typ = {"str": "string", "int": "integer", "float": "number", "bool": "boolean",
           "list": "array", "dict": "object"}.get(typ, typ)
    if value is None:
        return None
    if typ == "string":
        return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    if typ == "integer":
        try:
            return int(value)
        except Exception:
            return value
    if typ == "number":
        try:
            return float(value)
        except Exception:
            return value
    if typ == "boolean":
        if isinstance(value, bool):
            return value
        return str(value).lower() in ("true", "1", "yes")
    if typ == "array":
        if isinstance(value, list):
            return value
        return [value]
    if typ == "object":
        if isinstance(value, dict):
            return value
        return {"value": value}
    return value


def build_result(case: dict, scene: dict, validation: dict, verify: dict,
                 files: dict[str, str], out_dir: str | Path,
                 extra: dict | None = None,
                 fields: dict[str, Any] | None = None) -> dict[str, Any]:
    contract = extract_contract(case)
    case_id = str(case.get("case_id") or case.get("id") or scene.get("case_id") or "")
    status = "complete"
    if not validation.get("ok"):
        status = "partial" if verify.get("counts", {}).get("fail", 1) == 0 else "failed"
    if verify and not verify.get("ok"):
        status = "partial" if status == "complete" else status

    sources = []
    for m in scene.get("materials", []):
        sources.append({
            "id": m.get("id"),
            "path": m.get("path"),
            "sha256": m.get("sha256"),
            "pages": m.get("pages"),
            "role": m.get("role"),
        })
    summary = validation.get("summary", {})
    element_sources = []
    for kind, items in (("node", scene.get("nodes", [])), ("edge", scene.get("edges", [])),
                        ("step", scene.get("steps", []))):
        for obj in items:
            if obj.get("critical", True):
                element_sources.append({
                    "id": obj.get("id"), "type": kind,
                    "label": obj.get("label") or obj.get("name") or "",
                    "status": obj.get("status", "confirmed"),
                    "source": obj.get("source", {}),
                })
    for series in (scene.get("chart") or {}).get("series", []):
        if series.get("critical", True):
            element_sources.append({
                "id": series.get("id"), "type": "series",
                "label": series.get("label", ""),
                "status": series.get("status", "confirmed"),
                "source": series.get("source", {}),
            })
    data_mapping = {
        "flow_types": scene.get("flow_types", []),
        "legend": scene.get("legend", {}),
        "chart_encoding": {
            "x": (scene.get("chart") or {}).get("x", {}),
            "y": (scene.get("chart") or {}).get("y", {}),
            "series": [
                {"id": s.get("id"), "label": s.get("label"), "source_column": s.get("source_column")}
                for s in (scene.get("chart") or {}).get("series", [])
            ],
        } if scene.get("chart") else None,
        "status_markers": {
            "unspecified": "△ 规格未提供·示意",
            "inferred": "灰色虚线",
            "conflict": "红色虚线 + 备选连线",
            "unknown": "灰色点线",
        },
    }
    record = {
        "case_id": case_id,
        "status": status,
        "diagram": {
            "kind": scene.get("kind"),
            "title": scene.get("diagram", {}).get("title", ""),
            "language": scene.get("diagram", {}).get("language", "zh"),
            "canvas": validation.get("layout", {}).get("canvas") if validation.get("layout") else None,
        },
        "files": dict(files),
        "sources": sources,
        "provenance": {
            "critical_elements": summary.get("critical_elements", 0),
            "critical_with_source": summary.get("critical_with_source", 0),
            "conflicts": summary.get("conflicts", 0),
            "unknowns": summary.get("unknowns", 0),
        },
        "uncertainty": validation.get("open_questions", []),
        "element_sources": element_sources,
        "data_mapping": data_mapping,
        "checks": {
            "validation": {"ok": validation.get("ok"),
                           "counts": validation.get("counts", {}),
                           "issues": validation.get("issues", [])},
            "verify": {"ok": verify.get("ok"), "counts": verify.get("counts", {}),
                       "failed": verify.get("failed", [])},
        },
        "changes": (extra or {}).get("changes", []),
        "notes": [n.get("text", "") for n in scene.get("notes", [])],
        "limitations": (extra or {}).get("limitations", []),
        "versions": {"skill": (extra or {}).get("skill_version"),
                     "case": case.get("armiId") or case.get("version")},
        "runtime": (extra or {}).get("runtime", {}),
    }
    if extra:
        if extra.get("data_mapping"):
            record["data_mapping"] = {**record["data_mapping"], **extra["data_mapping"]}
        for key in ("editable_file", "editable_source", "exports", "title", "summary"):
            if key in extra:
                record[key] = extra[key]

    candidates = dict(record)
    for key, value in (fields or {}).items():
        if value is not None:
            candidates[str(key)] = value
    candidates.update({
        "figure": record["diagram"],
        "diagram": record["diagram"],
        "main_figure": record["diagram"],
        "primary_output": record["diagram"],
        "main_result": record["diagram"],
        "outputs": record["files"],
        "artifacts": record["files"],
        "evidence": sources,
        "open_questions": record["uncertainty"],
        "verification": record["checks"],
        "export_checks": record["checks"].get("verify"),
        "edit_record": (extra or {}).get("edit_report"),
        "editable_file": files.get("svg"),
        "editable_source": files.get("svg"),
        "exports": {k: v for k, v in files.items() if k in ("pdf", "png", "svg")},
        "versions": record["versions"],
        "sources_table": element_sources,
        "provenance_table": element_sources,
        "element_sources": element_sources,
        "traceability": element_sources,
        "data_mapping_table": data_mapping,
        "legend_mapping": data_mapping,
        "caveats": record["uncertainty"],
        "modifications": record["changes"],
        "qa": record["checks"],
    })

    result: dict[str, Any] = {}
    unfilled: list[str] = []
    for field in contract["fields"]:
        name = field.get("name")
        typ = field.get("type", "string")
        key = _norm(name)
        value = None
        found = False
        for cand_name, cand_value in candidates.items():
            if _norm(cand_name) == key:
                value, found = cand_value, True
                break
        if not found:
            for cand_name, cand_value in candidates.items():
                if key and (key in _norm(cand_name) or _norm(cand_name) in key):
                    value, found = cand_value, True
                    break
        if found and value is not None:
            result[name] = _coerce(value, typ)
        else:
            result[name] = None
            if name in contract["required"] or field.get("required"):
                unfilled.append(name)
    # case_id is almost always required
    if "case_id" not in result and any(_norm(f["name"]) == "caseid" for f in contract["fields"]):
        result["case_id"] = case_id
    if "case_id" not in result and not contract["fields"]:
        result = record

    nulls = [f["name"] for f in contract["fields"] if result.get(f["name"]) is None]
    if nulls:
        names = {f["name"] for f in contract["fields"]}
        if not contract["strict"] or "null_reasons" in names:
            reasons = dict(result.get("null_reasons") or {})
            for name in nulls:
                reasons.setdefault(name, "脚本未自动匹配；请按材料填写或在 uncertainty 说明")
            result["null_reasons"] = reasons

    out_dir = Path(out_dir)
    dump_json(result, out_dir / "result.json")
    dump_json(record, out_dir / "result.extra.json")
    return {
        "result": result,
        "extra_file": "result.extra.json",
        "unfilled_required": unfilled,
        "contract": contract,
        "record": record,
    }


def check_result(case: dict, result_path: str | Path, out_dir: str | Path) -> dict[str, Any]:
    contract = extract_contract(case)
    result = load_json(result_path, default=None)
    issues: list[dict] = []
    if result is None:
        return {"ok": False, "issues": [{"code": "E_RESULT_MISSING", "message": "result.json missing"}]}
    names = {f["name"] for f in contract["fields"]}
    for name in contract["required"]:
        if name not in result or result[name] is None:
            issues.append({"code": "E_REQUIRED", "field": name,
                           "message": f"required field missing or null: {name}"})
    if contract["strict"]:
        for key in result:
            if key not in names:
                issues.append({"code": "E_EXTRA_FIELD", "field": key,
                               "message": f"field not allowed by strict contract: {key}"})
    for field in contract["fields"]:
        name = field["name"]
        if name not in result or result[name] is None:
            if name not in contract["required"] and not field.get("required"):
                issues.append({"code": "W_NULL_FIELD", "severity": "warning", "field": name,
                               "message": "contract field is null; fill it or record null_reasons"})
            continue
        expected = field.get("type", "string")
        value = result[name]
        type_ok = {
            "string": isinstance(value, str),
            "integer": isinstance(value, int) and not isinstance(value, bool),
            "number": isinstance(value, (int, float)) and not isinstance(value, bool),
            "boolean": isinstance(value, bool),
            "array": isinstance(value, list),
            "object": isinstance(value, dict),
        }.get(expected, True)
        if not type_ok:
            issues.append({"code": "E_TYPE", "field": name,
                           "message": f"expected {expected}, got {type(value).__name__}"})
    # file references
    out_dir = Path(out_dir)
    def walk(obj, path=""):
        if isinstance(obj, dict):
            for k, v in obj.items():
                walk(v, f"{path}.{k}" if path else str(k))
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                walk(v, f"{path}[{i}]")
        elif isinstance(obj, str) and obj.lower().endswith((".svg", ".pdf", ".png", ".csv", ".json", ".jpg", ".xlsx")):
            candidates = [Path(obj), out_dir / obj]
            if not any(p.is_file() for p in candidates):
                issues.append({"code": "E_FILE_REF", "field": path,
                               "message": f"referenced file missing: {obj}"})
    walk(result)
    case_id = str(case.get("case_id") or case.get("id") or "")
    if case_id and result.get("case_id") != case_id:
        issues.append({"code": "E_CASE_ID",
                       "message": f"case_id must be {case_id!r}, got {result.get('case_id')!r}"})
    errors = [i for i in issues if i.get("severity") != "warning"]
    return {"ok": not errors, "issues": issues, "required": contract["required"],
            "errors": len(errors), "warnings": len(issues) - len(errors)}
