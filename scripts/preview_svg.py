#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""preview_svg.py — 把任意 SVG(包括 edit_source.py 改过的 SVG)渲染成 PNG/PDF 预览。

用途: 题目要求"编辑后重新导出真实 PNG/PDF"。本脚本不依赖 IR, 按顺序尝试:
  cairosvg -> rsvg-convert -> inkscape -> Chrome/Edge headless -> ImageMagick
找到第一个可用的渲染器; 全部不可用时如实报告(退出码 3), 不会伪造预览。

用法:
  python3 preview_svg.py figure.svg --out preview.png [--width 1600]
  python3 preview_svg.py figure.svg --out preview.pdf
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys


def _run(cmd, timeout=120):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return r.returncode == 0, (r.stderr or r.stdout)[-400:]


def with_cairosvg(svg, out, width):
    try:
        import cairosvg  # type: ignore
    except Exception:
        return None, "cairosvg 不可用"
    if out.lower().endswith(".pdf"):
        cairosvg.svg2pdf(url=svg, write_to=out)
    else:
        cairosvg.svg2png(url=svg, write_to=out, output_width=width)
    return "cairosvg", None


def with_cli(exe, svg, out, width):
    if not shutil.which(exe):
        return None, f"{exe} 不在 PATH"
    if exe == "rsvg-convert":
        cmd = [exe, "-w", str(width), svg, "-o", out]
    else:
        cmd = [exe, svg, "--export-type=" + ("pdf" if out.lower().endswith(".pdf") else "png"), f"--export-filename={out}"]
    ok, msg = _run(cmd)
    return (exe, None) if ok else (None, f"{exe}: {msg}")


def _browser_paths():
    cands = []
    for exe in ("chrome", "google-chrome", "chromium", "chromium-browser", "msedge"):
        p = shutil.which(exe)
        if p:
            cands.append(p)
    env = os.environ
    for p in (env.get("PROGRAMFILES", ""), env.get("PROGRAMFILES(X86)", ""), env.get("LOCALAPPDATA", "")):
        if p:
            cands += [os.path.join(p, "Google", "Chrome", "Application", "chrome.exe"),
                      os.path.join(p, "Microsoft", "Edge", "Application", "msedge.exe")]
    return [c for c in cands if os.path.exists(c)]


def with_browser(svg, out, width):
    out = out if out.lower().endswith(".png") else out[:-4] + ".png"
    # 窗口按 SVG 自身尺寸设置, 避免截断
    sw, sh = width, int(width * 0.6)
    try:
        head = open(svg, encoding="utf-8", errors="ignore").read(4000)
        m = re.search(r'<svg[^>]*\swidth="([\d.]+)"[^>]*\sheight="([\d.]+)"', head)
        if m:
            sw, sh = int(float(m.group(1))), int(float(m.group(2)))
            if sw > 4000:
                sh, sw = int(sh * 4000 / sw), 4000
    except Exception:
        pass
    for path in _browser_paths():
        cmd = [path, "--headless=new", "--disable-gpu", "--no-sandbox", f"--window-size={sw},{sh}",
               f"--screenshot={os.path.abspath(out)}", f"file://{os.path.abspath(svg)}"]
        ok, msg = _run(cmd)
        if ok and os.path.exists(out) and os.path.getsize(out) > 0:
            return os.path.basename(path), None
    return None, "未找到可用的无头浏览器"


def with_magick(svg, out, width):
    exe = shutil.which("magick") or shutil.which("convert")
    if not exe:
        return None, "ImageMagick 不可用"
    ok, msg = _run([exe, "-density", "200", svg, out])
    return (exe, None) if ok else (None, msg)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("svg")
    ap.add_argument("--out", required=True)
    ap.add_argument("--width", type=int, default=1600)
    a = ap.parse_args(argv)
    if not os.path.exists(a.svg):
        print(json.dumps({"ok": False, "error": f"{a.svg} 不存在"}, ensure_ascii=False))
        return 2
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    tried = []
    for fn in (lambda: with_cairosvg(a.svg, a.out, a.width),
               lambda: with_cli("rsvg-convert", a.svg, a.out, a.width),
               lambda: with_cli("inkscape", a.svg, a.out, a.width),
               lambda: with_browser(a.svg, a.out, a.width),
               lambda: with_magick(a.svg, a.out, a.width)):
        name, err = fn()
        if name:
            print(json.dumps({"ok": True, "renderer": name, "out": a.out, "tried": tried}, ensure_ascii=False))
            return 0
        tried.append(err)
    print(json.dumps({"ok": False, "error": "没有可用的 SVG 渲染器, 请如实报告无法生成预览", "tried": tried}, ensure_ascii=False))
    return 3


if __name__ == "__main__":
    sys.exit(main())
