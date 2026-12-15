"""Post-render verification: reopen every artefact and check it against the scene."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any

from sd_common import FontMetrics, load_json


def _check(name: str, status: str, detail: str, data: Any = None) -> dict:
    item = {"name": name, "status": status, "detail": detail}
    if data is not None:
        item["data"] = data
    return item


def _critical_ids(scene: dict) -> list[str]:
    ids = []
    for node in scene.get("nodes", []):
        if node.get("critical", True):
            ids.append(f"node-{node['id']}")
    for edge in scene.get("edges", []):
        if edge.get("critical", True):
            ids.append(f"edge-{edge['id']}")
    return ids


def verify_outputs(scene: dict, layout: dict, out_dir: str | Path,
                   files: dict[str, str], validation: dict, fm: FontMetrics,
                   font_name: str | None, dpi: int = 300) -> dict[str, Any]:
    checks: list[dict] = []
    out_dir = Path(out_dir)

    def exists(key: str) -> Path | None:
        rel = files.get(key)
        if not rel:
            checks.append(_check(f"{key}.present", "warn", "no file recorded"))
            return None
        p = out_dir / rel
        if not p.is_file() or p.stat().st_size == 0:
            checks.append(_check(f"{key}.present", "fail", f"missing or empty: {rel}"))
            return None
        checks.append(_check(f"{key}.present", "pass", f"{rel} ({p.stat().st_size} bytes)"))
        return p

    # ---------------- SVG ----------------
    svg_path = exists("svg")
    if svg_path:
        try:
            from lxml import etree

            tree = etree.parse(str(svg_path))
            root = tree.getroot()
            tag = etree.QName(root).localname
            checks.append(_check("svg.root", "pass" if tag == "svg" else "fail",
                                  f"root element is <{tag}>"))
            view = root.get("viewBox", "")
            width = layout["canvas"]["width"]
            height = layout["canvas"]["height"]
            ok_view = view == f"0 0 {width:.0f} {height:.0f}"
            checks.append(_check("svg.viewbox", "pass" if ok_view else "fail",
                                  f"viewBox={view!r}, expected 0 0 {width:.0f} {height:.0f}"))
            all_ids = set(root.xpath("//@id"))
            missing = [i for i in _critical_ids(scene) if i not in all_ids]
            checks.append(_check("svg.ids", "pass" if not missing else "fail",
                                  f"{len(all_ids)} ids; missing critical: {missing[:8]}"))
            empty_text = [
                el.get("id", "") for el in root.iter()
                if etree.QName(el).localname == "text" and not (el.text or "").strip()
            ]
            checks.append(_check("svg.text", "pass" if not empty_text else "warn",
                                  f"{len(empty_text)} empty text elements"))
            no_source = [
                el.get("id") for el in root.iter()
                if etree.QName(el).localname == "g"
                and str(el.get("id", "")).startswith(("node-", "edge-"))
                and not (el.get("data-source") or "").strip()
            ]
            checks.append(_check("svg.provenance", "pass" if not no_source else "warn",
                                  f"{len(no_source)} critical groups without data-source"))
            descs = [
                el for el in root.iter()
                if etree.QName(el).localname == "desc" and (el.text or "").strip()
            ]
            checks.append(_check(
                "svg.desc", "pass" if len(descs) >= max(1, len(_critical_ids(scene)) // 2) else "warn",
                f"{len(descs)} <desc> provenance blocks"))
            legend_text = " ".join(
                root.xpath("//*[starts-with(@id,'layer-legend')]//text()")
            ).strip()
            used_flows = {e.get("flow") for e in scene.get("edges", []) if e.get("flow")}
            missing_flows = [
                ft.get("label", ft.get("id")) for ft in scene.get("flow_types", [])
                if ft.get("id") in used_flows
                and str(ft.get("label", ft.get("id"))) not in legend_text
            ]
            if scene.get("legend", {}).get("show", True) and used_flows:
                checks.append(_check("legend.mapping", "pass" if not missing_flows else "fail",
                                     f"legend missing flow labels: {missing_flows}"))
            else:
                checks.append(_check("legend.mapping", "pass", "legend disabled or no edges"))
            images = root.xpath("//*[local-name()='image']")
            raster = [i for i in images if "data:image" in str(i.get("{http://www.w3.org/1999/xlink}href", ""))]
            checks.append(_check("svg.vector", "pass" if not raster else "fail",
                                  f"{len(raster)} embedded raster images"))
            style = " ".join(root.xpath("//*[local-name()='style']/text()"))
            has_font = (font_name or "sans-serif").split(",")[0].strip("'\" ") in style or "font-family" in style
            checks.append(_check("svg.font", "pass" if has_font else "warn",
                                  f"font stack present: {has_font}"))
            layers = [el.get("id") for el in root.iter()
                      if etree.QName(el).localname == "g"
                      and str(el.get("id", "")).startswith("layer-")]
            checks.append(_check("svg.layers", "pass" if len(layers) >= 4 else "warn",
                                  f"{len(layers)} layers: {layers}"))
        except Exception as exc:
            checks.append(_check("svg.parse", "fail", f"{type(exc).__name__}: {exc}"))

    # ---------------- PDF ----------------
    pdf_path = exists("pdf")
    pdf_text = ""
    if pdf_path:
        try:
            import fitz

            doc = fitz.open(str(pdf_path))
            if doc.page_count != 1:
                checks.append(_check("pdf.pages", "warn", f"{doc.page_count} pages"))
            page = doc[0]
            pw, ph = page.rect.width, page.rect.height
            ew, eh = layout["canvas"]["width"] * 0.75, layout["canvas"]["height"] * 0.75
            ok_size = abs(pw - ew) <= 2.5 and abs(ph - eh) <= 2.5
            checks.append(_check("pdf.size", "pass" if ok_size else "fail",
                                  f"{pw:.1f}x{ph:.1f} pt, expected {ew:.1f}x{eh:.1f}"))
            fonts = doc.get_page_fonts(0)
            unembedded = []
            for f in fonts:
                try:
                    buf = doc.extract_font(f[0])[1]
                    if not buf:
                        unembedded.append(f[3])
                except Exception:
                    unembedded.append(f[3])
            checks.append(_check("pdf.fonts", "pass" if fonts and not unembedded else "fail",
                                  f"{len(fonts)} fonts, unembedded: {unembedded}"))
            pdf_text = page.get_text()
            cjk = sum(1 for ch in pdf_text if "\u4e00" <= ch <= "\u9fff")
            scene_cjk = any("\u4e00" <= ch <= "\u9fff" for ch in _scene_text(scene))
            if scene_cjk:
                checks.append(_check("pdf.cjk", "pass" if cjk > 0 else "fail",
                                      f"{cjk} CJK characters extracted"))
            else:
                checks.append(_check("pdf.cjk", "pass", "no CJK text expected"))
            checks.append(_check("pdf.text", "pass" if len(pdf_text.strip()) > 0 else "fail",
                                  f"{len(pdf_text)} characters extracted"))
            # rasterise for comparison (kept inside the output directory)
            pix = page.get_pixmap(dpi=150)
            tmp = out_dir / "_verify_pdf.png"
            pix.save(str(tmp))
            checks.append(_compare_png(tmp, files.get("png"), out_dir))
            try:
                tmp.unlink()
            except OSError:
                pass
            doc.close()
        except Exception as exc:
            checks.append(_check("pdf.parse", "fail", f"{type(exc).__name__}: {exc}"))

    # ---------------- PNG ----------------
    png_path = exists("png")
    if png_path:
        try:
            from PIL import Image
            import numpy as np

            with Image.open(png_path) as im:
                im.load()
                w, h = im.size
                dpi_info = im.info.get("dpi")
                checks.append(_check("png.size", "pass" if w >= layout["canvas"]["width"] * 2 else "warn",
                                      f"{w}x{h} px, dpi={dpi_info}"))
                try:
                    dpi_ok = bool(dpi_info) and min(float(dpi_info[0]), float(dpi_info[1])) >= 299.0
                except Exception:
                    dpi_ok = False
                checks.append(_check("png.dpi", "pass" if dpi_ok else "warn", f"dpi={dpi_info}"))
                arr = np.asarray(im.convert("L"), dtype=np.float32)
                checks.append(_check("png.content", "pass" if arr.std() > 5 else "fail",
                                      f"std={arr.std():.1f}"))
                border = [arr[0:2, :].mean(), arr[-2:, :].mean(),
                          arr[:, 0:2].mean(), arr[:, -2:].mean()]
                checks.append(_check("png.border", "pass" if max(border) - min(border) < 12 else "warn",
                                      f"border means {[round(float(b), 1) for b in border]}"))
        except Exception as exc:
            checks.append(_check("png.parse", "fail", f"{type(exc).__name__}: {exc}"))

    # ---------------- data mapping ----------------
    if scene.get("chart"):
        csv_path = exists("data_csv")
        if csv_path:
            try:
                import csv

                with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
                    rows = list(csv.reader(fh))
                checks.append(_check("chart.data_csv", "pass" if len(rows) >= 2 else "fail",
                                      f"{len(rows) - 1} data rows"))
            except Exception as exc:
                checks.append(_check("chart.data_csv", "fail", f"{type(exc).__name__}: {exc}"))

    # ---------------- export completeness ----------------
    present = [k for k in ("svg", "pdf", "png") if files.get(k) and (out_dir / files[k]).is_file()]
    checks.append(_check("exports.all", "pass" if len(present) == 3 else "warn",
                         f"present: {present}"))

    # ---------------- validation summary ----------------
    val_ok = validation.get("ok", False)
    checks.append(_check("scene.validation", "pass" if val_ok else "fail",
                          f"{validation.get('counts', {}).get('errors', '?')} errors, "
                          f"{validation.get('counts', {}).get('warnings', '?')} warnings"))
    failed = [c for c in checks if c["status"] == "fail"]
    warned = [c for c in checks if c["status"] == "warn"]
    return {
        "ok": not failed,
        "checks": checks,
        "counts": {"pass": sum(1 for c in checks if c["status"] == "pass"),
                   "warn": len(warned), "fail": len(failed)},
        "failed": [c["name"] for c in failed],
        "pdf_text_sample": pdf_text[:200],
    }


def _compare_png(pdf_png: Path, png_rel: str | None, out_dir: Path) -> dict:
    try:
        from PIL import Image
        import numpy as np

        if not png_rel:
            return _check("preview.match", "warn", "no PNG to compare with PDF render")
        png_path = out_dir / png_rel
        if not png_path.is_file():
            return _check("preview.match", "warn", f"missing {png_rel}")
        a = Image.open(pdf_png).convert("L").resize((900, 600))
        b = Image.open(png_path).convert("L").resize((900, 600))
        aa = np.asarray(a, dtype=np.float32)
        bb = np.asarray(b, dtype=np.float32)
        diff = float(np.abs(aa - bb).mean())
        return _check("preview.match", "pass" if diff < 8.0 else "warn",
                       f"mean abs diff PDF-render vs PNG = {diff:.2f}")
    except Exception as exc:
        return _check("preview.match", "warn", f"{type(exc).__name__}: {exc}")


def _scene_text(scene: dict) -> str:
    parts = [str(scene.get("diagram", {}).get("title", ""))]
    for node in scene.get("nodes", []):
        parts.append(str(node.get("label", "")))
    for edge in scene.get("edges", []):
        parts.append(str(edge.get("label", "")))
    return " ".join(parts)
