#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_result.py — 汇总 IR / 校验 / 导出体检 / 修改记录, 生成符合 output_contract 的 result.json。

用法:
  # 记录一次修改(渲染/编辑过程中随时调用, 追加写 changes.jsonl)
  python3 make_result.py log --out work/changes.jsonl --action "add node" \
      --target "node:pump2" --reason "材料步骤 2 提到两台泵" --source "paper.pdf#p4"

  # 生成最终结果
  python3 make_result.py build --case /input/case.json --ir work/ir.json \
      --outdir /app/output --validate work/validate.json --check work/check.json \
      --changes work/changes.jsonl --status complete

  # 生成最小可交付的失败/部分结果
  python3 make_result.py build --case /input/case.json --status failed --reason "PDF 无法解析" --outdir /app/output

说明:
  * case.json 若含 output_contract(dict 或 list), 其每个字段都会出现在 result["output_contract_result"] 中;
    能映射到实际产物的填值, 不能映射的填 null 并列入 unmapped_contract_fields, 绝不编造。
  * 所有路径均为相对于 outdir 的路径, 便于平台直接定位。
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import platform
import sys

FIELD_HINTS = [
    (["traceab", "provenance_table"], "traceability"),
    (["svg", "editable_source", "source_file", "editable", "vector"], "svg"),
    (["pptx", "slide", "powerpoint"], "pptx"),
    (["png", "preview", "image", "raster"], "png"),
    (["pdf", "export"], "pdf"),
    (["ir", "intermediate", "structured", "graph", "model"], "ir"),
    (["legend"], "legend"),
    (["step"], "steps"),
    (["check", "valid", "qa", "verify"], "checks"),
    (["change", "diff", "history", "revision"], "changes"),
    (["uncertain", "limit", "assumption"], "uncertainties"),
    (["source", "provenance", "citation", "evidence", "trace"], "sources"),
    (["data", "mapping", "chart", "value"], "data_mapping"),
    (["input"], "inputs"),
    (["status"], "status"),
    (["figure", "title", "result", "output"], "main_result"),
]
FORMATS = ("pptx", "svg", "png", "pdf")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def relpath(path, base):
    try:
        return os.path.relpath(path, base).replace("\\", "/")
    except Exception:
        return path


def artifact_entry(path, outdir, role, fmt, editable):
    return {
        "path": relpath(path, outdir),
        "role": role,
        "format": fmt,
        "editable": editable,
        "bytes": os.path.getsize(path),
        "sha256": sha256(path),
    }


def map_contract(contract, result, figures=None):
    """把 output_contract 字段名映射到 result 的实际内容。

    多图工单时, 字段名若同时含"图名/类型"(如 route、chart 或文件名前缀)与"格式"(svg/png/pdf/pptx),
    优先映射到对应那张图的文件, 避免把主图误填到其它图的字段。
    """
    fields = list(contract.keys()) if isinstance(contract, dict) else list(contract)
    figures = figures or []
    mapped, unmapped = {}, []
    for f in fields:
        name = f if isinstance(f, str) else str(f.get("name", f))
        desc = contract.get(f) if isinstance(contract, dict) else (f.get("description") if isinstance(f, dict) else None)
        key = name.lower()
        hit = None
        fmt = next((x for x in FORMATS if x in key), None)
        if fmt:
            for fig in figures:
                stem = str(fig.get("stem", "")).lower()
                ftype = str(fig.get("figure_type", "")).lower()
                if (stem and stem in key) or (ftype and ftype in key):
                    path = fig.get("files_abs", {}).get(fmt)
                    if path:
                        mapped[name] = {"description": desc, "value": os.path.relpath(path, result["_outdir"]).replace("\\", "/"),
                                        "from": f"figures[{fig.get('stem')}].{fmt}"}
                        hit = "done"
                        break
        if hit:
            continue
        for hints, target in FIELD_HINTS:
            if any(h in key for h in hints):
                hit = target
                break
        if hit and hit in result and result[hit] is not None:
            mapped[name] = {"description": desc, "value": result[hit], "from": hit}
        else:
            mapped[name] = {"description": desc, "value": None, "from": None}
            unmapped.append(name)
    return mapped, unmapped


def list_inputs(case_dir="/input"):
    out = []
    if not os.path.isdir(case_dir):
        return out
    for root, _, files in os.walk(case_dir):
        for fn in files:
            p = os.path.join(root, fn)
            try:
                out.append({"path": relpath(p, case_dir), "bytes": os.path.getsize(p), "sha256": sha256(p)})
            except Exception as e:
                out.append({"path": relpath(p, case_dir), "error": str(e)})
    return out


def lib_versions():
    v = {"python": platform.python_version(), "platform": platform.platform()}
    for mod in ("matplotlib", "pptx", "PIL", "pymupdf", "cairosvg"):
        try:
            m = __import__(mod)
            v[mod] = getattr(m, "__version__", "present")
        except Exception:
            v[mod] = None
    if v.get("pymupdf") is None:
        try:
            import fitz  # noqa: F401  (旧版 PyMuPDF 的模块名)
            v["fitz"] = "present"
        except Exception:
            pass
    return v


def build(a):
    case = {}
    if a.case and os.path.exists(a.case):
        with open(a.case, encoding="utf-8") as f:
            case = json.load(f)
    ir = {}
    if a.ir and os.path.exists(a.ir):
        with open(a.ir, encoding="utf-8") as f:
            ir = json.load(f)
    validate = json.load(open(a.validate, encoding="utf-8")) if a.validate and os.path.exists(a.validate) else None
    check = json.load(open(a.check, encoding="utf-8")) if a.check and os.path.exists(a.check) else None
    changes = []
    if a.changes and os.path.exists(a.changes):
        for ln in open(a.changes, encoding="utf-8"):
            ln = ln.strip()
            if ln:
                try:
                    changes.append(json.loads(ln))
                except Exception:
                    changes.append({"raw": ln})
    os.makedirs(a.outdir, exist_ok=True)
    stem = a.stem or ir.get("output_stem", "figure")
    files = {k: os.path.join(a.outdir, f"{stem}.{k}") for k in ("svg", "png", "pdf", "pptx")}
    ir_out = os.path.join(a.outdir, "ir.json")
    if ir:
        with open(ir_out, "w", encoding="utf-8") as f:
            json.dump(ir, f, ensure_ascii=False, indent=2)

    case_id = case.get("case_id") or case.get("id") or ir.get("case_id") or a.case_id
    inputs = list_inputs(a.input_dir)
    artifacts = []
    roles = {"svg": ("可编辑矢量源文件", True), "pptx": ("可编辑演示源文件", True),
             "png": ("高分辨率位图预览", False), "pdf": ("矢量导出件", False)}
    for k, p in files.items():
        if os.path.exists(p):
            artifacts.append(artifact_entry(p, a.outdir, roles[k][0], k, roles[k][1]))
    if ir and os.path.exists(ir_out):
        artifacts.append(artifact_entry(ir_out, a.outdir, "结构化中间表示(IR)", "json", True))
    if a.extra:
        for p in a.extra:
            if os.path.exists(p):
                base = os.path.basename(p).lower()
                if base.startswith("traceability"):
                    role, editable = "元素溯源表", True
                elif base.endswith((".json",)):
                    role, editable = "校验/渲染报告", False
                else:
                    role, editable = os.path.splitext(p)[1].lstrip(".") + " 附件", None
                artifacts.append(artifact_entry(p, a.outdir, role, os.path.splitext(p)[1].lstrip("."), editable))
    figures = []
    if a.figures and os.path.exists(a.figures):
        with open(a.figures, encoding="utf-8") as f:
            figures = json.load(f)
    for fig in figures:
        fig["files_abs"] = {os.path.splitext(fn)[1].lstrip("."): os.path.join(a.outdir, fn) for fn in fig.get("files", [])}

    sources = []
    for n in ir.get("nodes", []):
        s = n.get("source") or {}
        sources.append({"element": f"node:{n.get('id')}", "label": n.get("label"), "file": s.get("file"),
                       "locator": s.get("locator"), "quote": s.get("quote")})
    for e in ir.get("edges", []):
        s = e.get("source") or {}
        sources.append({"element": f"edge:{e.get('id')}", "label": e.get("label"), "kind": e.get("kind"),
                        "from": e.get("from"), "to": e.get("to"), "file": s.get("file"),
                        "locator": s.get("locator"), "quote": s.get("quote")})
    for s_ in ir.get("steps", []):
        s = s_.get("source") or {}
        sources.append({"element": f"step:{s_.get('n')}", "label": s_.get("label"), "node": s_.get("node"),
                        "file": s.get("file"), "locator": s.get("locator"), "quote": s.get("quote")})

    data_mapping = []
    for s in (ir.get("chart") or {}).get("series", []):
        data_mapping.append({"series": s.get("name"), "source": s.get("source"),
                             "points": [{"x": d.get("x"), "y": d.get("y"), "sd": d.get("sd")} for d in s.get("data", [])]})
    for n in ir.get("nodes", []):
        attrs = n.get("attrs") or {}
        if attrs:
            data_mapping.append({"node": n.get("id"), "attrs": attrs, "source": n.get("source")})

    checks = {"validation": validate, "export": check,
               "summary": {
                   "errors": (len(validate["errors"]) if validate else 0) + (len(check["errors"]) if check else 0),
                   "warnings": (len(validate["warnings"]) if validate else 0) + (len(check["warnings"]) if check else 0),
                   "export_ok": check.get("ok") if check else None,
                   "validation_ok": validate.get("ok") if validate else None,
               }}
    main = {
        "figure_type": ir.get("figure_type"),
        "title": ir.get("title"),
        "svg": relpath(files["svg"], a.outdir) if os.path.exists(files["svg"]) else None,
        "png": relpath(files["png"], a.outdir) if os.path.exists(files["png"]) else None,
        "pdf": relpath(files["pdf"], a.outdir) if os.path.exists(files["pdf"]) else None,
        "pptx": relpath(files["pptx"], a.outdir) if os.path.exists(files["pptx"]) else None,
        "nodes": len(ir.get("nodes", [])), "edges": len(ir.get("edges", [])), "steps": len(ir.get("steps", [])),
    }
    result = {
        "case_id": case_id,
        "status": a.status,
        "status_reason": a.reason,
        "figure_type": ir.get("figure_type"),
        "title": ir.get("title"),
        "figures": [{k: v for k, v in fig.items() if k != "files_abs"} for fig in figures] or None,
        "inputs": inputs,
        "input_identifiers": {"case_file": a.case, "ir_file": a.ir, "input_dir": a.input_dir},
        "main_result": main,
        "artifacts": artifacts,
        "sources": sources,
        "data_mapping": data_mapping,
        "legend": ir.get("legend"),
        "steps": ir.get("steps"),
        "checks": checks,
        "changes": changes,
        "uncertainties": ir.get("uncertainties", []) + (a.uncertainty or []),
        "notes": ir.get("notes", []),
        "runtime": {
            "generated_at": dt.datetime.now(dt.timezone.utc).astimezone().isoformat(timespec="seconds"),
            "elapsed_seconds": a.elapsed,
            "model_requests": a.requests,
            "libraries": lib_versions(),
            "font": a.font,
            "skill_version": "2.0.0",
        },
    }
    contract = case.get("output_contract")
    for k in ("svg", "png", "pdf", "pptx"):  # 便于按字段名直接映射
        result[k] = main.get(k)
    result["ir"] = relpath(ir_out, a.outdir) if ir and os.path.exists(ir_out) else None
    for p in (a.extra or []):
        if os.path.basename(p) == "traceability.json" and os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                tr = json.load(f)
            result["traceability"] = {"file": relpath(p, a.outdir), "drawn": tr.get("drawn"),
                                      "total": tr.get("total"),
                                      "elements": len(tr.get("rows", []))}
            break
    result["_outdir"] = a.outdir
    if contract:
        mapped, unmapped = map_contract(contract, result, figures)
        result["output_contract_result"] = mapped
        result["unmapped_contract_fields"] = unmapped
        for name, m in mapped.items():  # 顶层同时给出, 方便平台按字段名直接读取
            if m.get("value") is not None and name not in result:
                result[name] = m["value"]
    result.pop("_outdir", None)
    out = os.path.join(a.outdir, "result.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(json.dumps({"result": out, "status": a.status, "artifacts": len(artifacts),
                      "sources": len(sources), "errors": checks["summary"]["errors"],
                      "warnings": checks["summary"]["warnings"]}, ensure_ascii=False))
    return 0


def log(a):
    import time
    rec = {"time": dt.datetime.now().isoformat(timespec="seconds"), "action": a.action,
           "target": a.target, "reason": a.reason, "source": a.source}
    with open(a.out, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(json.dumps(rec, ensure_ascii=False))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--case", required=True)
    b.add_argument("--ir", default=None)
    b.add_argument("--outdir", required=True)
    b.add_argument("--stem", default=None)
    b.add_argument("--validate", default=None)
    b.add_argument("--check", default=None)
    b.add_argument("--changes", default=None)
    b.add_argument("--status", default="complete", choices=["complete", "partial", "failed"])
    b.add_argument("--reason", default="")
    b.add_argument("--case-id", default=None)
    b.add_argument("--input-dir", default="/input")
    b.add_argument("--extra", nargs="*", default=[])
    b.add_argument("--figures", default=None, help="run_case.py 生成的 figures.json(多图工单)")
    b.add_argument("--uncertainty", nargs="*", default=[])
    b.add_argument("--font", default="")
    b.add_argument("--elapsed", type=float, default=0.0)
    b.add_argument("--requests", type=int, default=0)
    b.set_defaults(func=build)
    l = sub.add_parser("log")
    l.add_argument("--out", required=True)
    l.add_argument("--action", required=True)
    l.add_argument("--target", default="")
    l.add_argument("--reason", default="")
    l.add_argument("--source", default="")
    l.set_defaults(func=log)
    a = ap.parse_args(argv)
    return a.func(a)


if __name__ == "__main__":
    sys.exit(main())
