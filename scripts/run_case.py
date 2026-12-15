#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_case.py — 一次命令跑完整个案例: 编译 -> 校验 -> 渲染 -> 体检 -> 溯源表 -> result.json。

典型用法(多图工单: 装置图 + 技术路线图 + 数据图, 外加对已有 SVG 的编辑):
  python3 run_case.py --case /input/case.json --work /app/work --out /app/output \
      --specs apparatus.scifig route.scifig chart.scifig --edits edit_ops.json

输出:
  /app/output/<stem>.svg|png|pdf|pptx   每张图四种格式(SVG 内嵌 IR, 可再编辑)
  /app/output/traceability.md|json       逐元素溯源表(图元 -> 来源文件/定位/摘录 -> 是否已绘制)
  /app/output/result.json                映射 output_contract 的结果文件
  /app/work/<stem>.ir.json|validate.json|check.json|render.json   中间产物, 便于复核
退出码: 0 全部通过; 1 有未通过项(已在 result.json 的 status/reason 中如实记录)。
"""
import argparse
import contextlib
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_ir  # noqa: E402
import check_export  # noqa: E402
import edit_source  # noqa: E402
import make_result  # noqa: E402
import preview_svg  # noqa: E402
import scifig  # noqa: E402
import validate_ir  # noqa: E402


def call(fn, argv):
    """调用子脚本 main, 返回 (exit_code, 解析出的 JSON 或原始输出)。子脚本抛异常时记录为错误, 不中断整条工单。"""
    buf = io.StringIO()
    code = 0
    with contextlib.redirect_stdout(buf):
        try:
            code = fn(argv) or 0
        except SystemExit as e:
            code = int(e.code or 0)
        except Exception as e:  # 缺文件、坏输入等: 如实记录, 由调用方决定是否继续
            code = 1
            buf.write(json.dumps({"error": f"{type(e).__name__}: {e}"}, ensure_ascii=False))
    raw = buf.getvalue().strip()
    try:
        data = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        data = {"raw": raw}
    return code, data


def spec_stem(path):
    """描述文件名 -> 输出 stem: 同时去掉 .scifig.txt 与单层扩展名。"""
    base = os.path.basename(path)
    low = base.lower()
    if low.endswith(".scifig.txt"):
        return base[:-len(".scifig.txt")]
    return os.path.splitext(base)[0]


def compile_spec(path, work, case_path):
    stem = spec_stem(path)
    out = os.path.join(work, f"{stem}.ir.json")
    if path.lower().endswith((".scifig", ".scifig.txt")):  # 运行时用 .scifig；随 Skill 分发的示例用 .scifig.txt
        try:
            with open(path, encoding="utf-8") as f:
                case_id = None
                if case_path and os.path.exists(case_path):
                    with open(case_path, encoding="utf-8") as cf:
                        c = json.load(cf)
                    case_id = c.get("case_id") or c.get("id")
                ir = build_ir.parse_spec(f.read(), case_id)
        except build_ir.ParseError as e:
            return stem, os.path.join(work, f"{stem}.ir.json"), {"code": 2, "error": str(e)}
        with open(out, "w", encoding="utf-8") as f:
            json.dump(ir, f, ensure_ascii=False, indent=2)
        return stem, out, {}
    code, data = call(build_ir.main, ["--json", path, "--out", out] + (["--case", case_path] if case_path else []))
    return stem, out, {"code": code, **data}


def trace_figure(ir, svg_path):
    svg = ""
    if os.path.exists(svg_path):
        with open(svg_path, encoding="utf-8") as f:
            svg = f.read()
    drawn_nodes = set(re.findall(r'data-node-id="([^"]+)"', svg))
    drawn_edges = set(re.findall(r'data-edge-id="([^"]+)"', svg))
    rows = []
    for n in ir.get("nodes", []):
        s = n.get("source") or {}
        rows.append({"kind": "node", "id": n["id"], "label": n.get("label", ""), "file": s.get("file", ""),
                     "locator": s.get("locator", ""), "quote": s.get("quote", ""), "drawn": n["id"] in drawn_nodes})
    for e in ir.get("edges", []):
        s = e.get("source") or {}
        rows.append({"kind": "edge", "id": e["id"], "label": e.get("label", f"{e['from']}->{e['to']}"),
                     "file": s.get("file", ""), "locator": s.get("locator", ""), "quote": s.get("quote", ""),
                     "drawn": e["id"] in drawn_edges})
    node_src = {n["id"]: (n.get("source") or {}) for n in ir.get("nodes", [])}
    for st in ir.get("steps", []):
        s = st.get("source") or node_src.get(st.get("node")) or {}
        rows.append({"kind": "step", "id": f"step{st['n']}", "label": st.get("label", ""), "file": s.get("file", ""),
                     "locator": s.get("locator", ""), "quote": s.get("quote", ""),
                     "drawn": f'data-step="{st["n"]}"' in svg})
    ch = ir.get("chart")
    if ch:
        for se in ch.get("series", []):
            s = se.get("source") or {}
            rows.append({"kind": "series", "id": se.get("name", ""), "label": f"{len(se.get('data', []))} 个数据点",
                         "file": s.get("file", ""), "locator": s.get("locator", ""), "quote": s.get("quote", ""),
                         "drawn": bool(se.get("data"))})
    return rows


def md_table(rows):
    out = ["| 类型 | 标识 | 内容 | 来源文件 | 定位 | 逐字摘录 | 已绘制 |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        out.append(f"| {r['kind']} | {r['id']} | {r['label'][:60]} | {r['file']} | {r['locator']} | "
                   f"{r['quote'][:80]} | {'是' if r['drawn'] else '否'} |")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--specs", nargs="*", default=[])
    ap.add_argument("--edits", nargs="*", default=[])
    ap.add_argument("--status", default="auto", choices=["auto", "complete", "partial"])
    ap.add_argument("--requests", type=int, default=0)
    ap.add_argument("--elapsed", type=float, default=0.0)
    a = ap.parse_args(argv)
    os.makedirs(a.work, exist_ok=True)
    os.makedirs(a.out, exist_ok=True)
    with open(a.case, encoding="utf-8") as f:
        case = json.load(f)
    case_id = case.get("case_id") or case.get("id")
    summary = {"case_id": case_id, "figures": [], "edits": [], "problems": []}
    extras = []
    primary = None

    for spec in a.specs:
        stem, ir_path, info = compile_spec(spec, a.work, a.case)
        if info.get("code", 0) != 0:
            summary["problems"].append(f"{stem}: 编译失败 {info}")
            continue
        vpath = os.path.join(a.work, f"{stem}.validate.json")
        vcode, vdata = call(validate_ir.main, [ir_path, "--case", a.case, "--out", vpath])
        rpath = os.path.join(a.work, f"{stem}.render.json")
        rcode, rdata = call(scifig.main, [ir_path, "--out", a.out, "--stem", stem, "--layout-check", "--report", rpath])
        cpath = os.path.join(a.work, f"{stem}.check.json")
        ccode, cdata = call(check_export.main, ["--dir", a.out, "--ir", ir_path, "--stem", stem, "--out", cpath])
        with open(ir_path, encoding="utf-8") as f:
            ir = json.load(f)
        files = rdata.get("files", {}) if isinstance(rdata, dict) else {}
        layout = rdata.get("layout", {}) if isinstance(rdata, dict) else {}
        fig = {"stem": stem, "figure_type": ir.get("figure_type"), "ir": ir_path,
               "validate_errors": (vdata.get("errors") if isinstance(vdata, dict) else None) or [],
               "layout_issues": (layout.get("issues") if isinstance(layout, dict) else None) or [],
               "check_errors": (cdata.get("errors") if isinstance(cdata, dict) else None) or [],
               "check_warnings": (cdata.get("warnings") if isinstance(cdata, dict) else None) or [],
               "files": sorted(os.path.basename(p) for p in files.values())}
        summary["figures"].append(fig)
        if fig["validate_errors"] or fig["layout_issues"] or fig["check_errors"] or rcode != 0:
            summary["problems"].append(f"{stem}: validate={len(fig['validate_errors'])} layout={len(fig['layout_issues'])} check={len(fig['check_errors'])}")
        if primary is None:
            primary = fig
        else:
            extras += [p for p in files.values() if os.path.exists(p)] + [vpath, cpath, rpath]
        rows = trace_figure(ir, files.get("svg", ""))
        fig["trace_rows"] = rows
        fig["traced"] = sum(1 for r in rows if r["drawn"])
        fig["total"] = len(rows)

    for i, ops in enumerate(a.edits, 1):
        with open(ops, encoding="utf-8") as f:
            spec = json.load(f)
        out_svg = spec.get("out") or os.path.join(a.out, f"edited_{os.path.splitext(os.path.basename(spec.get('file', 'figure.svg')))[0]}.svg")
        spec["out"] = out_svg
        tmp_ops = os.path.join(a.work, f"edit_{i}.ops.json")
        with open(tmp_ops, "w", encoding="utf-8") as f:
            json.dump(spec, f, ensure_ascii=False, indent=2)
        report = os.path.join(a.work, f"edit_{i}.report.json")
        code, data = call(edit_source.main, ["edit", "--ops", tmp_ops, "--out", report])
        entry = {"ops": ops, "out": out_svg, "report": report, "ok": bool(isinstance(data, dict) and data.get("ok")),
                 "changes": data.get("changes") if isinstance(data, dict) else None}
        if code == 0 and os.path.exists(out_svg):
            png = os.path.splitext(out_svg)[0] + "_preview.png"
            pcode, pdata = call(preview_svg.main, [out_svg, "--out", png, "--width", "1600"])
            entry["preview"] = pdata
            extras += [out_svg, report] + ([png] if pcode == 0 else [])
        else:
            summary["problems"].append(f"edit {ops}: 失败 {data}")
        summary["edits"].append(entry)

    all_rows = []
    for fig in summary["figures"]:
        all_rows += fig.get("trace_rows", [])
    trace = {"case_id": case_id, "rows": all_rows,
             "drawn": sum(1 for r in all_rows if r["drawn"]), "total": len(all_rows)}
    with open(os.path.join(a.out, "traceability.json"), "w", encoding="utf-8") as f:
        json.dump(trace, f, ensure_ascii=False, indent=2)
    with open(os.path.join(a.out, "traceability.md"), "w", encoding="utf-8") as f:
        f.write(f"# 元素溯源表 — {case_id}\n\n")
        f.write(f"共 {trace['total']} 个图面元素, 其中 {trace['drawn']} 个已在 SVG 中找到对应元素。\n\n")
        f.write(md_table(all_rows) + "\n\n")
        f.write("说明: “逐字摘录”为材料原文片段; “已绘制”通过 SVG 中的 data-node-id / data-edge-id / data-step 属性核对。\n")
    extras.append(os.path.join(a.out, "traceability.md"))
    extras.append(os.path.join(a.out, "traceability.json"))

    status = a.status
    reason = ""
    if status == "auto":
        ok = bool(summary["figures"]) and not summary["problems"] and all(
            f for f in summary["figures"] if {"svg", "png", "pdf"} <= set(f["files"]))
        status = "complete" if ok else "partial"
        reason = "" if ok else "; ".join(summary["problems"]) or "部分格式缺失"
    if primary is None:
        print(json.dumps({"error": "没有成功生成任何图", **summary}, ensure_ascii=False, indent=2))
        return 1
    fig_path = os.path.join(a.work, "figures.json")
    with open(fig_path, "w", encoding="utf-8") as f:
        json.dump([{k: v for k, v in fig.items() if k != "trace_rows"} for fig in summary["figures"]], f, ensure_ascii=False, indent=2)
    argv2 = ["build", "--case", a.case, "--ir", primary["ir"], "--outdir", a.out, "--stem", primary["stem"],
             "--validate", os.path.join(a.work, f"{primary['stem']}.validate.json"),
             "--check", os.path.join(a.work, f"{primary['stem']}.check.json"),
             "--status", status, "--reason", reason, "--case-id", str(case_id),
             "--input-dir", os.path.dirname(os.path.abspath(a.case)),
             "--figures", fig_path,
             "--extra"] + [e for e in extras if os.path.exists(e)] + \
            ["--elapsed", str(a.elapsed), "--requests", str(a.requests)]
    uncertainty = [u.get("text", "") for fig in summary["figures"]
                   for u in (json.load(open(fig["ir"], encoding="utf-8")).get("uncertainties") or [])]
    argv2 += ["--uncertainty"] + uncertainty
    mcode, mdata = call(make_result.main, argv2)
    summary["result"] = mdata
    summary["status"] = status
    summary["reason"] = reason
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if status == "complete" and mcode == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
