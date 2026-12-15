#!/usr/bin/env python
"""scidiag - source-traceable apparatus / flow / route / chart diagrams.

Commands
--------
probe                 Report tools, fonts and versions available at runtime.
case                  Read /input/case.json and scaffold result.json + scene.
materials             Read every material file into text with sha256 and pages.
validate              Validate scene.json (structure, provenance, coverage, quotes).
render                Write layered SVG plus PDF/PNG and a data-mapping CSV.
verify                Reopen every artefact and check it against the scene.
run                   materials -> validate -> render -> verify -> result.json.
edit                  Apply minimal object-level edits and prove preservation.
result                Build result.json from the case output_contract.
check-result          Check result.json against the output_contract.
example               Run the bundled minimal example end to end.

All paths are resolved relative to this file, so the skill works after being
installed at /skills/weekly-skill.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

try:  # keep Chinese readable when stdout is a pipe on Windows
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import sd_common  # noqa: E402
import sd_edit  # noqa: E402
import sd_layout  # noqa: E402
import sd_mpl  # noqa: E402
import sd_result  # noqa: E402
import sd_svg  # noqa: E402
import sd_validate  # noqa: E402
import sd_verify  # noqa: E402


_PROBE_CACHE = None


def _probe():
    global _PROBE_CACHE
    if _PROBE_CACHE is None:
        _PROBE_CACHE = sd_common.probe_environment()
    return _PROBE_CACHE


def _fm(probe):
    return sd_common.FontMetrics(probe.get("cjk_font"), probe.get("cjk_font_name") or "sans-serif")


def _load_scene(path, fm):
    scene = sd_common.load_json(path)
    if scene is None:
        raise SystemExit(f"cannot read scene: {path}")
    return sd_layout.normalize_scene(scene, fm)


def _write_json(obj, path):
    sd_common.dump_json(obj, path)
    return obj


def _materials(args) -> dict:
    inputs = [p.strip() for p in str(args.input).split(",") if p.strip()]
    if not inputs:
        raise SystemExit("materials: --input needs at least one file or directory")
    index = sd_common.collect_materials(inputs)
    out_dir = sd_common.ensure_dir(args.out)
    sd_common.dump_json(index, out_dir / "materials.json")
    fulltext = out_dir / "materials.fulltext.txt"
    fulltext.write_text(index["fulltext"], encoding="utf-8", newline="\n")
    output = {
        "ok": index["readable"] > 0,
        "files": len(index["files"]),
        "readable": index["readable"],
        "chars": index["chars"],
        "fulltext": str(fulltext),
        "materials_json": str(out_dir / "materials.json"),
        "warnings": index["warnings"],
    }
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return output


def _case(args) -> dict:
    case = sd_common.load_json(args.case, default=None)
    if case is None:
        raise SystemExit(f"cannot read case: {args.case}")
    contract = sd_result.extract_contract(case)
    out_dir = sd_common.ensure_dir(args.out)
    work_dir = sd_common.ensure_dir(args.work)
    sd_common.dump_json(case, work_dir / "case.normalized.json")

    case_id = str(case.get("case_id") or case.get("id") or "")
    # Collect material paths from the common keys; inline text is written to work/.
    material_paths: list[str] = []
    inline_dir = work_dir / "materials"
    inline_idx = 0
    for key in ("materials", "files", "attachments", "inputs", "sources"):
        value = case.get(key)
        if isinstance(value, str):
            material_paths.append(value)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, str):
                    material_paths.append(item)
                elif isinstance(item, dict):
                    path = item.get("path") or item.get("file") or item.get("uri")
                    if path:
                        material_paths.append(str(path))
                    elif item.get("text"):
                        inline_idx += 1
                        inline_dir.mkdir(parents=True, exist_ok=True)
                        target = inline_dir / f"inline_{inline_idx}.md"
                        target.write_text(str(item["text"]), encoding="utf-8", newline="\n")
                        material_paths.append(str(target))
    # de-duplicate while preserving order
    seen_paths: set[str] = set()
    material_paths = [p for p in material_paths if not (p in seen_paths or seen_paths.add(p))]
    bootstrap = {"case_id": case_id, "status": "running", "null_reasons": {}}
    for field in contract["fields"]:
        name = field.get("name") or field.get("key") or field.get("id")
        if name and name not in bootstrap:
            bootstrap[name] = None
            bootstrap["null_reasons"][name] = "待 Step N 填入"
    bootstrap["sources"] = []
    bootstrap["uncertainty"] = []
    bootstrap["changes"] = []
    sd_common.dump_json(bootstrap, out_dir / "result.bootstrap.json")

    scene_path = Path(args.scene) if args.scene else None
    if scene_path and scene_path.is_file():
        scene = sd_common.load_json(scene_path)
        scene.setdefault("case_id", case_id)
        scene.setdefault("materials", [
            {"id": f"m{i + 1}", "path": m, "role": "material"}
            for i, m in enumerate(material_paths)
        ])
        scene.setdefault("extraction_index", [])
        sd_common.dump_json(scene, scene_path)
        written = str(scene_path)
    else:
        template = {
            "schema_version": "1.0",
            "case_id": case_id,
            "diagram": {"kind": args.kind, "title": "", "subtitle": "", "language": "zh"},
            "materials": [
                {"id": f"m{i + 1}", "path": m, "role": "material"}
                for i, m in enumerate(material_paths)
            ],
            "flow_types": [
                {"id": "ft_material", "label": "物料", "line": "solid",
                 "color": "#0072B2", "width": 2.4, "marker": "arrow"},
                {"id": "ft_energy", "label": "能量", "line": "dashed",
                 "color": "#D55E00", "width": 2.0, "marker": "arrow"},
                {"id": "ft_signal", "label": "信息/信号", "line": "dotted",
                 "color": "#009E73", "width": 2.0, "marker": "arrow"},
            ],
            "stages": [],
            "nodes": [],
            "edges": [],
            "steps": [],
            "extraction_index": [],
            "legend": {"show": True, "position": "bottom-right", "title": "图例"},
            "notes": [],
        }
        target = work_dir / "scene.template.json"
        sd_common.dump_json(template, target)
        written = str(target)

    output = {
        "ok": True,
        "case_id": case_id,
        "contract_fields": [f.get("name") for f in contract["fields"]],
        "required": contract["required"],
        "strict": contract["strict"],
        "scene": written,
        "result_bootstrap": str(out_dir / "result.bootstrap.json"),
        "next": [
            f"python {HERE / 'scidiag.py'} materials --input <材料路径> --out {work_dir}",
            "按 references/extraction-protocol.md 写 scene.json（每个关键元素带 source.quote）",
            f"python {HERE / 'scidiag.py'} run --scene {written} --out {out_dir} "
            f"--case {args.case} --materials {work_dir / 'materials.fulltext.txt'}",
        ],
    }
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return output


def _chart_csv(scene, layout, path):
    ch = layout.get("chart")
    if not ch:
        return None
    rows = [["x"] + [s["label"] for s in ch["series"]]]
    for i, cat in enumerate(ch["categories"]):
        row = [cat]
        for s in ch["series"]:
            value = ""
            for x_i, point in zip(s["_xs"], s["_points"]):
                if x_i == i:
                    value = sd_common.fmt_num(point[1], 0.0001)
                    break
            row.append(value)
        rows.append(row)
    import csv

    with open(path, "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows(rows)
    return path


def _render(args) -> dict:
    probe = _probe()
    fm = _fm(probe)
    scene = _load_scene(args.scene, fm)
    layout = sd_layout.build_layout(scene, fm)
    name = args.name or scene.get("case_id") or "diagram"
    out_dir = sd_common.ensure_dir(args.out)
    formats = [f.strip().lower() for f in args.formats.split(",") if f.strip()]
    files = {}
    svg_path = out_dir / f"{name}.svg"
    sd_svg.render_svg(scene, layout, fm, probe.get("cjk_font_name"), str(svg_path),
                      embed_scene=not args.no_embed)
    files["svg"] = svg_path.name
    manifest = {
        "backend": "matplotlib",
        "canvas": layout["canvas"],
        "files": files,
        "font": {"path": probe.get("cjk_font"), "name": probe.get("cjk_font_name")},
        "skill_version": sd_common.SKILL_VERSION,
        "dpi": args.dpi,
    }
    if "pdf" in formats or "png" in formats:
        if probe["packages"].get("matplotlib"):
            pdf_path = out_dir / f"{name}.pdf" if "pdf" in formats else None
            png_path = out_dir / f"{name}.png" if "png" in formats else None
            sd_mpl.render_mpl(scene, layout, fm, probe.get("cjk_font"),
                              probe.get("cjk_font_name"),
                              str(pdf_path) if pdf_path else None,
                              str(png_path) if png_path else None, dpi=args.dpi)
            if pdf_path:
                files["pdf"] = pdf_path.name
            if png_path:
                files["png"] = png_path.name
        else:
            manifest["backend"] = "pymupdf-svg"
            manifest["warning"] = "matplotlib missing; PDF/PNG rendered from SVG (font embedding may be weaker)"
            try:
                import fitz

                doc = fitz.open(str(svg_path))
                if "pdf" in formats:
                    pdf_bytes = doc.convert_to_pdf()
                    pdf_path = out_dir / f"{name}.pdf"
                    pdf_path.write_bytes(pdf_bytes)
                    files["pdf"] = pdf_path.name
                if "png" in formats:
                    pix = doc[0].get_pixmap(dpi=args.dpi)
                    png_path = out_dir / f"{name}.png"
                    pix.save(str(png_path))
                    files["png"] = png_path.name
                doc.close()
            except Exception as exc:
                manifest["warning"] = f"fallback export failed: {exc}"
    csv_path = _chart_csv(scene, layout, out_dir / f"{name}_data.csv")
    if csv_path:
        files["data_csv"] = Path(csv_path).name
    sd_common.dump_json(scene, out_dir / "scene.normalized.json")
    manifest["files"] = files
    sd_common.dump_json(manifest, out_dir / "render_manifest.json")
    output = {"ok": True, "files": files, "out_dir": str(out_dir), "manifest": manifest}
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return output


def _verify(args) -> dict:
    probe = _probe()
    fm = _fm(probe)
    scene = _load_scene(args.scene, fm)
    layout = sd_layout.build_layout(scene, fm)
    out_dir = Path(args.out)
    manifest = sd_common.load_json(out_dir / "render_manifest.json", default={})
    files = manifest.get("files") or {k: v for k, v in {
        "svg": f"{args.name or scene.get('case_id') or 'diagram'}.svg",
        "pdf": f"{args.name or scene.get('case_id') or 'diagram'}.pdf",
        "png": f"{args.name or scene.get('case_id') or 'diagram'}.png",
    }.items() if (out_dir / v).exists()}
    validation = sd_common.load_json(args.validation, default={"ok": True, "counts": {}, "issues": []})
    report = sd_verify.verify_outputs(scene, layout, out_dir, files, validation, fm,
                                      probe.get("cjk_font_name"), dpi=args.dpi)
    sd_common.dump_json(report, out_dir / "verify.json")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return report


def _materials_text(args) -> str | None:
    if getattr(args, "materials", None):
        p = Path(args.materials)
        if p.is_file():
            return p.read_text(encoding="utf-8", errors="replace")
    return None


def _validate(args) -> dict:
    probe = _probe()
    fm = _fm(probe)
    scene = _load_scene(args.scene, fm)
    report = sd_validate.validate_scene(scene, fm, do_layout=not args.no_layout,
                                        materials_text=_materials_text(args))
    if args.out:
        sd_common.dump_json(report, args.out)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return report


def _run(args) -> dict:
    started = time.time()
    probe = _probe()
    fm = _fm(probe)
    scene = _load_scene(args.scene, fm)
    out_dir = sd_common.ensure_dir(args.out)
    validation = sd_validate.validate_scene(scene, fm, do_layout=True,
                                            materials_text=_materials_text(args))
    sd_common.dump_json(validation, out_dir / "validation.json")
    result = {"validation": validation, "files": {}, "ok": False}
    if not validation["ok"] and not args.force:
        result["error"] = "validation failed; use --force to render a partial result"
        result["elapsed_s"] = round(time.time() - started, 2)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return result
    if not validation["ok"]:
        result["warning"] = "validation reported errors; rendering partial result"
    try:
        render = _render(argparse.Namespace(
            scene=args.scene, out=args.out, formats=args.formats, dpi=args.dpi,
            name=args.name, no_embed=False))
        result["files"] = render["files"]
        result["render_manifest"] = render["manifest"]
    except Exception as exc:
        result["error"] = f"render failed: {type(exc).__name__}: {exc}"
        result["elapsed_s"] = round(time.time() - started, 2)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return result
    verify = sd_verify.verify_outputs(scene, sd_layout.build_layout(scene, fm), out_dir,
                                      render["files"], validation, fm,
                                      probe.get("cjk_font_name"), dpi=args.dpi)
    sd_common.dump_json(verify, out_dir / "verify.json")
    result["verify"] = verify
    result["ok"] = validation["ok"] and verify["ok"]
    if args.case:
        case = sd_common.load_json(args.case, default={})
        if args.materials:
            mat_json = Path(args.materials).parent / "materials.json"
            index = sd_common.load_json(mat_json, default={}) if mat_json.is_file() else {}
            by_path = {f.get("path"): f for f in index.get("files", [])}
            by_name = {f.get("name"): f for f in index.get("files", [])}
            for material in scene.get("materials", []):
                raw = str(material.get("path", ""))
                record = by_path.get(raw) or by_name.get(Path(raw).name)
                if record:
                    material.setdefault("sha256", record.get("sha256"))
                    material.setdefault("pages", record.get("pages"))
        extra = {
            "skill_version": sd_common.SKILL_VERSION,
            "runtime": {"python": probe["python"], "platform": probe["platform"],
                        "fonts": probe.get("cjk_font_name"),
                        "duration_s": round(time.time() - started, 2)},
            "data_mapping": {"csv": render["files"].get("data_csv")} if render["files"].get("data_csv") else None,
        }
        built = sd_result.build_result(case, scene, validation, verify, render["files"],
                                       out_dir, extra, fields=_load_fields(args.fields))
        result["result"] = built["result"]
        result["unfilled_required"] = built["unfilled_required"]
        check = sd_result.check_result(case, out_dir / "result.json", out_dir)
        result["result_check"] = check
        result["ok"] = result["ok"] and check["ok"] and not built["unfilled_required"]
    result["elapsed_s"] = round(time.time() - started, 2)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return result


def _load_fields(path: str | None) -> dict | None:
    if not path:
        return None
    data = sd_common.load_json(path, default=None)
    if data is None:
        raise SystemExit(f"cannot read fields: {path}")
    return data


def _edit(args) -> dict:
    edit_spec = sd_common.load_json(args.edit)
    if edit_spec is None:
        raise SystemExit(f"cannot read edit spec: {args.edit}")
    out_dir = sd_common.ensure_dir(args.out)
    input_svg = Path(edit_spec["input_svg"])
    if not input_svg.is_absolute():
        if input_svg.exists():
            input_svg = input_svg.resolve()
        else:
            input_svg = (Path(args.edit).resolve().parent / input_svg).resolve()
        edit_spec["input_svg"] = str(input_svg)
    scene_ops = edit_spec.get("scene_ops")
    if scene_ops:
        # Re-render from the embedded scene when available (best fidelity).
        try:
            from lxml import etree

            tree = etree.parse(str(input_svg))
            meta = tree.xpath("//*[@id='scidiag-scene']")
            if meta:
                scene = json.loads(meta[0].text or "{}")
                scene, scene_report = sd_edit.scene_edit(scene, scene_ops)
                sd_common.dump_json(scene, out_dir / "scene.edited.json")
                render = _render(argparse.Namespace(
                    scene=str(out_dir / "scene.edited.json"), out=args.out,
                    formats=edit_spec.get("formats", "svg,pdf,png"), dpi=edit_spec.get("dpi", 300),
                    name=edit_spec.get("name", "edited"), no_embed=False))
                report = {"mode": "scene", "scene_report": scene_report,
                          "files": render["files"], "ok": scene_report["ok"]}
                sd_common.dump_json(report, out_dir / "edit_report.json")
                print(json.dumps(report, ensure_ascii=False, indent=2))
                return report
        except Exception as exc:
            sd_common.dump_json({"warning": f"scene edit failed, falling back to XML: {exc}"},
                                out_dir / "edit_warning.json")
    edit_spec.setdefault("output_svg", str(out_dir / f"{input_svg.stem}.edited.svg"))
    report = sd_edit.apply_svg_edit(edit_spec, out_dir)
    # preview through PyMuPDF when available
    try:
        import fitz

        doc = fitz.open(edit_spec["output_svg"])
        if edit_spec.get("formats", "svg,pdf,png") != "svg":
            pix = doc[0].get_pixmap(dpi=edit_spec.get("dpi", 200))
            png_path = out_dir / f"{input_svg.stem}.edited.png"
            pix.save(str(png_path))
            report["preview_png"] = str(png_path)
            if "pdf" in edit_spec.get("formats", "svg,pdf,png"):
                pdf_path = out_dir / f"{input_svg.stem}.edited.pdf"
                pdf_path.write_bytes(doc.convert_to_pdf())
                report["preview_pdf"] = str(pdf_path)
        doc.close()
    except Exception as exc:
        report["preview_warning"] = f"{type(exc).__name__}: {exc}"
    sd_common.dump_json(report, out_dir / "edit_report.json")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return report


def _result(args) -> dict:
    probe = _probe()
    fm = _fm(probe)
    scene = _load_scene(args.scene, fm)
    case = sd_common.load_json(args.case, default={})
    out_dir = sd_common.ensure_dir(args.out)
    validation = sd_common.load_json(args.validation or out_dir / "validation.json",
                                     default={"ok": True, "counts": {}, "issues": []})
    verify = sd_common.load_json(args.verify or out_dir / "verify.json",
                                 default={"ok": True, "counts": {}, "checks": []})
    manifest = sd_common.load_json(out_dir / "render_manifest.json", default={})
    built = sd_result.build_result(case, scene, validation, verify,
                                   manifest.get("files", {}), out_dir,
                                   {"skill_version": sd_common.SKILL_VERSION,
                                    "runtime": {"python": probe["python"]}},
                                   fields=_load_fields(args.fields))
    check = sd_result.check_result(case, out_dir / "result.json", out_dir)
    output = {"result": built["result"], "unfilled_required": built["unfilled_required"],
              "check": check}
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return output


def _check_result(args) -> dict:
    case = sd_common.load_json(args.case, default={})
    check = sd_result.check_result(case, args.result, args.out)
    print(json.dumps(check, ensure_ascii=False, indent=2))
    return check


def _example(args) -> dict:
    out_dir = sd_common.ensure_dir(args.out)
    src = HERE.parent / "examples" / "minimal" / "scene.example.json"
    material_src = HERE.parent / "examples" / "minimal" / "material.example.md"
    dst = out_dir / "scene.example.json"
    material_dst = out_dir / "material.example.md"
    shutil.copyfile(src, dst)
    if material_src.exists():
        shutil.copyfile(material_src, material_dst)
        scene = sd_common.load_json(dst)
        if scene and scene.get("materials"):
            scene["materials"][0]["path"] = str(material_dst)
        sd_common.dump_json(scene, dst)
    return _run(argparse.Namespace(scene=str(dst), out=str(out_dir), formats="svg,pdf,png",
                                   dpi=300, name="example", case=None, force=False,
                                   materials=None, fields=None))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="scidiag", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("probe")
    p.add_argument("--out")
    p.set_defaults(func=lambda a: _write_json(_probe(), a.out) if a.out else print(json.dumps(_probe(), ensure_ascii=False, indent=2)))

    p = sub.add_parser("case")
    p.add_argument("--case", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--work", required=True)
    p.add_argument("--scene")
    p.add_argument("--kind", default="apparatus")
    p.set_defaults(func=_case)

    p = sub.add_parser("materials")
    p.add_argument("--input", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=_materials)

    p = sub.add_parser("validate")
    p.add_argument("--scene", required=True)
    p.add_argument("--out")
    p.add_argument("--materials")
    p.add_argument("--no-layout", action="store_true")
    p.set_defaults(func=_validate)

    p = sub.add_parser("render")
    p.add_argument("--scene", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--formats", default="svg,pdf,png")
    p.add_argument("--dpi", type=int, default=300)
    p.add_argument("--name")
    p.add_argument("--no-embed", action="store_true")
    p.set_defaults(func=_render)

    p = sub.add_parser("verify")
    p.add_argument("--scene", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--validation")
    p.add_argument("--name")
    p.add_argument("--dpi", type=int, default=300)
    p.set_defaults(func=_verify)

    p = sub.add_parser("run")
    p.add_argument("--scene", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--formats", default="svg,pdf,png")
    p.add_argument("--dpi", type=int, default=300)
    p.add_argument("--name")
    p.add_argument("--case")
    p.add_argument("--materials")
    p.add_argument("--fields")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=_run)

    p = sub.add_parser("edit")
    p.add_argument("--edit", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=_edit)

    p = sub.add_parser("result")
    p.add_argument("--case", required=True)
    p.add_argument("--scene", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--validation")
    p.add_argument("--verify")
    p.add_argument("--fields")
    p.set_defaults(func=_result)

    p = sub.add_parser("check-result")
    p.add_argument("--case", required=True)
    p.add_argument("--result", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=_check_result)

    p = sub.add_parser("example")
    p.add_argument("--out", required=True)
    p.set_defaults(func=_example)

    args = parser.parse_args(argv)
    result = args.func(args)
    if isinstance(result, dict):
        return 0 if result.get("ok", True) else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
