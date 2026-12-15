"""Shared utilities for the apparatus/route diagram skill.

Environment probing, CJK font discovery, text measurement, palette and
geometry helpers.  All functions are dependency-light: matplotlib, Pillow,
lxml and PyMuPDF are probed at runtime and only used when present.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Iterable, Sequence

SKILL_VERSION = "1.0.0"
PX2PT = 0.75  # CSS px -> PostScript pt at 96 dpi

# Colour-blind safe palette (Okabe-Ito) plus neutral greys.
FLOW_PALETTE = {
    "material": "#0072B2",
    "energy": "#D55E00",
    "information": "#009E73",
    "waste": "#CC79A7",
    "signal": "#56B4E9",
    "dependency": "#7F7F7F",
    "unknown": "#999999",
}

KIND_STYLE = {
    "apparatus": {"fill": "#E8F1FA", "stroke": "#2F5B88", "text": "#12314F"},
    "process": {"fill": "#EAF4EA", "stroke": "#3F7A46", "text": "#1E3B22"},
    "decision": {"fill": "#FFF4E0", "stroke": "#B7791F", "text": "#5C3A06"},
    "input": {"fill": "#F2F2F2", "stroke": "#666666", "text": "#222222"},
    "output": {"fill": "#E8F5E9", "stroke": "#2E7D32", "text": "#1B5E20"},
    "milestone": {"fill": "#F3E8F7", "stroke": "#6A1B9A", "text": "#4A148C"},
    "waste": {"fill": "#FDECEA", "stroke": "#C62828", "text": "#7F1D1D"},
    "data": {"fill": "#EDE7F6", "stroke": "#4527A0", "text": "#28205E"},
    "other": {"fill": "#F5F5F5", "stroke": "#555555", "text": "#222222"},
}

# Chinese test characters used to confirm that a font really covers CJK.
CJK_PROBE = "中实验装置图技术路线反应器流程"

FONT_PRIORITY = [
    "Noto Sans CJK SC",
    "Source Han Sans SC",
    "Source Han Sans CN",
    "Noto Sans SC",
    "Microsoft YaHei",
    "SimHei",
    "WenQuanYi Zen Hei",
    "WenQuanYi Micro Hei",
    "PingFang SC",
    "Hiragino Sans GB",
    "DengXian",
    "SimSun",
]

COMMON_FONT_DIRS = [
    r"C:\Windows\Fonts",
    "/usr/share/fonts",
    "/usr/local/share/fonts",
    os.path.expanduser("~/.fonts"),
    os.path.expanduser("~/.local/share/fonts"),
    os.path.expanduser("~/Library/Fonts"),
    "/System/Library/Fonts",
]


# ---------------------------------------------------------------------------
# IO helpers
# ---------------------------------------------------------------------------
def ensure_dir(path: str | os.PathLike[str]) -> Path:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


def load_json(path: str | os.PathLike[str], default: Any = None) -> Any:
    p = Path(path)
    if not p.exists():
        return default
    with p.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def dump_json(obj: Any, path: str | os.PathLike[str]) -> None:
    p = Path(path)
    ensure_dir(p.parent)
    with p.open("w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def sha256_file(path: str | os.PathLike[str]) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def relpath(path: str | os.PathLike[str], start: str | os.PathLike[str]) -> str:
    try:
        return os.path.relpath(Path(path).resolve(), Path(start).resolve()).replace("\\", "/")
    except Exception:
        return str(path)


# ---------------------------------------------------------------------------
# Material text
# ---------------------------------------------------------------------------
TEXT_EXT = {
    ".txt", ".md", ".markdown", ".json", ".csv", ".tsv", ".yaml", ".yml",
    ".xml", ".html", ".htm", ".rst", ".log", ".tex", ".bib", ".py",
}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv"}


def normalize_quote(text: Any) -> str:
    """Whitespace-insensitive form used for verbatim quote checks."""
    return re.sub(r"\s+", "", str(text))


def quote_in_text(quote: Any, text: str) -> bool:
    needle = normalize_quote(quote)
    if not needle:
        return False
    return needle in normalize_quote(text)


def load_material_text(path: str | os.PathLike[str]) -> dict[str, Any]:
    """Read one material file into text with provenance.

    PDFs go through pdftotext (preferred) or PyMuPDF; Office files through
    python-docx / openpyxl when installed.  A file that cannot be read is
    reported with a reason instead of raising, so one bad attachment never
    blocks the whole run.
    """
    p = Path(path)
    info: dict[str, Any] = {
        "path": str(p), "name": p.name, "sha256": None, "bytes": None,
        "pages": None, "chars": 0, "text": "", "method": None, "warning": None,
    }
    if not p.exists():
        info["warning"] = "missing"
        return info
    if p.is_dir():
        info["warning"] = "is a directory; expand it before calling materials"
        return info
    info["sha256"] = sha256_file(p)
    info["bytes"] = p.stat().st_size
    ext = p.suffix.lower()
    try:
        if ext in TEXT_EXT or ext == "":
            info["text"] = p.read_text(encoding="utf-8", errors="replace")
            info["method"] = "text"
        elif ext == ".pdf":
            info.update(_pdf_text(p))
        elif ext == ".docx":
            info.update(_docx_text(p))
        elif ext in (".xlsx", ".xlsm"):
            info.update(_xlsx_text(p))
        else:
            info["warning"] = f"unsupported extension {ext!r}; not parsed"
    except Exception as exc:
        info["warning"] = f"{type(exc).__name__}: {exc}"
    info["chars"] = len(info["text"] or "")
    return info


def _pdf_text(p: Path) -> dict[str, Any]:
    out: dict[str, Any] = {"pages": None, "text": "", "method": None, "warning": None}
    if shutil.which("pdftotext"):
        try:
            proc = subprocess.run(
                ["pdftotext", "-layout", "-enc", "UTF-8", str(p), "-"],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=120, check=False,
            )
            if proc.returncode == 0 and (proc.stdout or "").strip():
                out["text"] = proc.stdout
                out["method"] = "pdftotext"
                out["pages"] = len(proc.stdout.rstrip("\f").split("\f"))
                return out
        except Exception:
            pass
    try:
        import fitz  # PyMuPDF

        doc = fitz.open(str(p))
        parts = []
        for page in doc:
            parts.append(page.get_text("text"))
        out["pages"] = doc.page_count
        doc.close()
        out["text"] = "\f".join(parts)
        out["method"] = "pymupdf"
        return out
    except Exception as exc:
        out["warning"] = f"pdf text extraction failed: {type(exc).__name__}: {exc}"
        return out


def _docx_text(p: Path) -> dict[str, Any]:
    out: dict[str, Any] = {"pages": None, "text": "", "method": "python-docx", "warning": None}
    import docx  # python-docx

    document = docx.Document(str(p))
    parts = [para.text for para in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            parts.append("\t".join(cell.text for cell in row.cells))
    out["text"] = "\n".join(parts)
    return out


def _xlsx_text(p: Path) -> dict[str, Any]:
    out: dict[str, Any] = {"pages": None, "text": "", "method": "openpyxl", "warning": None}
    import openpyxl

    book = openpyxl.load_workbook(str(p), data_only=True, read_only=True)
    parts = []
    for sheet in book.worksheets:
        parts.append(f"[sheet] {sheet.title}")
        for row in sheet.iter_rows(values_only=True):
            if any(v is not None for v in row):
                parts.append("\t".join("" if v is None else str(v) for v in row))
    book.close()
    out["text"] = "\n".join(parts)
    return out


def collect_materials(inputs: Iterable[str]) -> dict[str, Any]:
    """Expand files/directories, read every readable material, build full text."""
    files: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in inputs:
        p = Path(item)
        if p.is_dir():
            for f in sorted(p.rglob("*")):
                if f.is_file() and not any(part in SKIP_DIRS for part in f.parts):
                    files.append(load_material_text(f))
                    seen.add(str(f))
        elif p.exists():
            if str(p) not in seen:
                files.append(load_material_text(p))
                seen.add(str(p))
        else:
            files.append(load_material_text(p))
    readable = [f for f in files if f.get("text")]
    chunks = []
    for f in readable:
        head = f"===== FILE: {f['name']} | sha256: {f['sha256']} ====="
        chunks.append(head)
        if f.get("pages"):
            pages = (f["text"] or "").split("\f")
            for i, page in enumerate(pages, 1):
                if page.strip():
                    chunks.append(f"[page {i}]")
                    chunks.append(page)
        else:
            chunks.append(f["text"])
    fulltext = "\n".join(chunks)
    return {
        "files": files,
        "readable": len(readable),
        "total": len(files),
        "fulltext": fulltext,
        "chars": len(fulltext),
        "warnings": [
            f"{f['name']}: {f['warning']}" for f in files if f.get("warning")
        ],
    }


# ---------------------------------------------------------------------------
# Environment probe
# ---------------------------------------------------------------------------
def _tool_version(cmd: Sequence[str]) -> str | None:
    try:
        out = subprocess.run(
            list(cmd), capture_output=True, text=True, timeout=15, check=False
        )
        txt = (out.stdout or "") + (out.stderr or "")
        return txt.strip().splitlines()[0][:160] if txt.strip() else "present"
    except Exception:
        return None


def _font_covers_cjk(path: str) -> bool:
    """Check the font's cmap for a handful of CJK code points."""
    try:
        from fontTools.ttLib import TTFont

        font = TTFont(path, fontNumber=0, lazy=True)
        cmap = set()
        for table in font["cmap"].tables:
            cmap.update(table.cmap.keys())
        font.close()
        return all(ord(ch) in cmap for ch in CJK_PROBE)
    except Exception:
        # Pillow fallback: try to rasterise a CJK glyph.
        try:
            from PIL import ImageFont

            f = ImageFont.truetype(path, 24)
            mask = f.getmask("中")
            return mask.size[0] > 0 and mask.size[1] > 0
        except Exception:
            return False


def list_cjk_fonts() -> list[dict[str, str]]:
    """Return candidate CJK fonts with path, name and coverage flag."""
    seen: dict[str, dict[str, str]] = {}

    def add(path: str, name: str) -> None:
        p = str(Path(path))
        if p in seen or not os.path.isfile(p):
            return
        seen[p] = {"path": p, "name": name, "covers_cjk": "unknown"}

    try:
        from matplotlib import font_manager

        for entry in font_manager.fontManager.ttflist:
            add(entry.fname, entry.name)
    except Exception:
        pass

    for directory in COMMON_FONT_DIRS:
        d = Path(directory)
        if not d.is_dir():
            continue
        for pattern in ("*.ttf", "*.ttc", "*.otf", "*.TTF", "*.TTC", "*.OTF"):
            for f in d.rglob(pattern):
                add(str(f), f.stem)

    candidates = []
    for item in seen.values():
        name = item["name"]
        score = -1
        for idx, wanted in enumerate(FONT_PRIORITY):
            if wanted.lower() == name.lower():
                score = idx
                break
        if score < 0:
            # Keep only fonts whose file name suggests CJK coverage.
            low = name.lower()
            if not any(k in low for k in ("cjk", "hei", "yahei", "song", "han", "wqy", "ming", "kai")):
                continue
            score = 50
        item["priority"] = str(score)
        candidates.append(item)

    candidates.sort(key=lambda x: int(x["priority"]))
    for item in candidates[:40]:
        item["covers_cjk"] = "yes" if _font_covers_cjk(item["path"]) else "no"
        if item["covers_cjk"] == "yes":
            break
    return candidates


def probe_environment() -> dict[str, Any]:
    info: dict[str, Any] = {
        "skill_version": SKILL_VERSION,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "packages": {},
        "tools": {},
        "fonts": [],
        "cjk_font": None,
        "cjk_font_name": None,
        "warnings": [],
    }
    for mod in (
        "matplotlib",
        "fitz",
        "PIL",
        "lxml",
        "fontTools",
        "numpy",
        "openpyxl",
        "docx",
        "pdfplumber",
    ):
        try:
            m = __import__(mod)
            info["packages"][mod] = getattr(m, "__version__", "present")
        except Exception:
            info["packages"][mod] = None

    for tool in (
        "pdftotext",
        "pdftoppm",
        "pdffonts",
        "pdfimages",
        "tesseract",
        "inkscape",
        "rsvg-convert",
        "soffice",
        "libreoffice",
        "chromium",
        "chromium-browser",
        "google-chrome",
        "magick",
    ):
        info["tools"][tool] = shutil.which(tool)

    fonts = list_cjk_fonts()
    info["fonts"] = [
        {"name": f["name"], "path": f["path"], "covers_cjk": f["covers_cjk"]}
        for f in fonts[:12]
    ]
    chosen = next((f for f in fonts if f["covers_cjk"] == "yes"), None)
    if chosen:
        info["cjk_font"] = chosen["path"]
        info["cjk_font_name"] = chosen["name"]
    else:
        info["warnings"].append("no CJK font with verified coverage found")
    if info["packages"]["matplotlib"] is None:
        info["warnings"].append("matplotlib missing: PDF/PNG export will use fallback")
    if info["packages"]["fitz"] is None:
        info["warnings"].append("PyMuPDF missing: PDF verification limited")
    return info


# ---------------------------------------------------------------------------
# Text metrics
# ---------------------------------------------------------------------------
class FontMetrics:
    """Measure and wrap text with a real font file when available."""

    def __init__(self, font_path: str | None = None, font_name: str = "sans-serif"):
        self.path = font_path
        self.name = font_name
        self._cache: dict[int, Any] = {}
        self._pil_ok = False
        if font_path:
            try:
                from PIL import ImageFont

                ImageFont.truetype(font_path, 16)
                self._pil_ok = True
            except Exception:
                self._pil_ok = False

    def _font(self, size: float):
        from PIL import ImageFont

        key = max(4, int(round(size * 4)))
        if key not in self._cache:
            self._cache[key] = ImageFont.truetype(self.path, key)
        return self._cache[key]

    @staticmethod
    def _is_wide(ch: str) -> bool:
        code = ord(ch)
        return (
            0x2E80 <= code <= 0x9FFF
            or 0xF900 <= code <= 0xFAFF
            or 0xFE30 <= code <= 0xFE4F
            or 0xFF00 <= code <= 0xFFEF
            or 0x20000 <= code <= 0x2FA1F
        )

    def char_width(self, ch: str, size: float) -> float:
        if self._pil_ok:
            return self._font(size).getlength(ch) / 4.0
        return size * (1.0 if self._is_wide(ch) else 0.55)

    def width(self, text: str, size: float) -> float:
        if not text:
            return 0.0
        if self._pil_ok:
            return self._font(size).getlength(text) / 4.0
        return sum(self.char_width(ch, size) for ch in text)

    def _tokens(self, text: str) -> list[str]:
        tokens: list[str] = []
        buf = ""
        for ch in text:
            if self._is_wide(ch):
                if buf:
                    tokens.append(buf)
                    buf = ""
                tokens.append(ch)
            elif ch == " ":
                if buf:
                    tokens.append(buf)
                    buf = ""
                tokens.append(" ")
            else:
                buf += ch
        if buf:
            tokens.append(buf)
        return tokens

    def wrap(self, text: str, size: float, max_width: float) -> list[str]:
        """Greedy wrap; keeps explicit newlines and avoids CJK mid-word breaks."""
        if not text:
            return [""]
        lines: list[str] = []
        for para in str(text).split("\n"):
            if para == "":
                lines.append("")
                continue
            current = ""
            for token in self._tokens(para):
                if token == " " and not current:
                    continue
                candidate = current + token
                if self.width(candidate, size) <= max_width or not current:
                    current = candidate
                else:
                    lines.append(current.rstrip())
                    current = token.lstrip()
            if current.strip() or not lines:
                lines.append(current.rstrip())
        return lines or [""]

    def fit_size(self, text: str, max_width: float, max_height: float,
                 start: float = 18.0, minimum: float = 10.0,
                 line_gap: float = 1.35) -> tuple[float, list[str]]:
        """Largest font size whose wrapped text fits the box."""
        size = start
        while size >= minimum:
            lines = self.wrap(text, size, max_width)
            height = len(lines) * size * line_gap
            if height <= max_height and all(self.width(l, size) <= max_width for l in lines):
                return size, lines
            size -= 1.0
        return minimum, self.wrap(text, minimum, max_width)


# ---------------------------------------------------------------------------
# Geometry
# ---------------------------------------------------------------------------
def point_in_rect(x: float, y: float, rect: Sequence[float]) -> bool:
    rx, ry, rw, rh = rect
    return rx <= x <= rx + rw and ry <= y <= ry + rh


def rects_overlap(a: Sequence[float], b: Sequence[float], tol: float = 0.5) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return (
        ax < bx + bw - tol
        and bx < ax + aw - tol
        and ay < by + bh - tol
        and by < ay + ah - tol
    )


def rect_overlap_area(a: Sequence[float], b: Sequence[float]) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    w = min(ax + aw, bx + bw) - max(ax, bx)
    h = min(ay + ah, by + bh) - max(ay, by)
    return max(0.0, w) * max(0.0, h)


def _orient(p, q, r) -> float:
    return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])


def segments_intersect(p1, p2, p3, p4) -> bool:
    d1 = _orient(p3, p4, p1)
    d2 = _orient(p3, p4, p2)
    d3 = _orient(p1, p2, p3)
    d4 = _orient(p1, p2, p4)
    if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)):
        return True
    return False


def segment_hits_rect(p1, p2, rect: Sequence[float], pad: float = 1.0) -> bool:
    """True when the open segment crosses the rectangle interior."""
    rx, ry, rw, rh = rect
    inner = (rx + pad, ry + pad, rw - 2 * pad, rh - 2 * pad)
    if inner[2] <= 0 or inner[3] <= 0:
        return False
    if point_in_rect(*p1, inner) or point_in_rect(*p2, inner):
        return True
    x, y, w, h = inner
    corners = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    for i in range(4):
        if segments_intersect(p1, p2, corners[i], corners[(i + 1) % 4]):
            return True
    return False


def path_hits_rect(points: Sequence[Sequence[float]], rect: Sequence[float],
                   skip_first: bool = False, skip_last: bool = False) -> bool:
    n = len(points)
    for i in range(n - 1):
        if skip_first and i == 0:
            continue
        if skip_last and i == n - 2:
            continue
        if segment_hits_rect(points[i], points[i + 1], rect):
            return True
    return False


def nice_ticks(lo: float, hi: float, count: int = 5) -> list[float]:
    if not math.isfinite(lo) or not math.isfinite(hi):
        return []
    if hi <= lo:
        hi = lo + 1.0
    raw = (hi - lo) / max(1, count - 1)
    if raw <= 0:
        return [lo]
    mag = 10 ** math.floor(math.log10(raw))
    norm = raw / mag
    if norm < 1.5:
        step = mag
    elif norm < 3.5:
        step = 2 * mag
    elif norm < 7.5:
        step = 5 * mag
    else:
        step = 10 * mag
    start = math.ceil(lo / step) * step
    ticks = []
    value = start
    while value <= hi + step * 1e-9:
        ticks.append(round(value, 10))
        value += step
    return ticks


def fmt_num(value: float, step: float | None = None) -> str:
    if step is None:
        step = 1.0
    decimals = 0
    if step < 1:
        decimals = min(6, max(0, int(math.ceil(-math.log10(step)))))
    if abs(value) < 1e-12:
        value = 0.0
    text = f"{value:.{decimals}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def hex_to_rgb(value: str) -> tuple[float, float, float]:
    value = value.lstrip("#")
    if len(value) == 3:
        value = "".join(c * 2 for c in value)
    return tuple(int(value[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def luminance(value: str) -> float:
    r, g, b = hex_to_rgb(value)
    def lin(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contrast_ratio(a: str, b: str) -> float:
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def escape_xml(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))
