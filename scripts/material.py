#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""material.py — 读取案例与科研材料, 输出带定位的文本, 供写 IR 时引用。

用法:
  python3 material.py case /input/case.json                 # 案例摘要: 任务、要求、输出契约、输入清单
  python3 material.py extract /input/paper.pdf --out work/material.txt   # PDF -> 带页码/行号的文本
  python3 material.py extract /input/data.csv  --out work/material.txt   # CSV -> 带行号的文本
  python3 material.py find work/material.txt "回流" [--context 120] [--max 20] [--json]
  python3 material.py find /input/paper.pdf "回流"          # 直接在 PDF 中检索

文本格式(每行):  [p.3 L12] 原文内容        CSV 为 [r12] a,b,c
来源定位写法:    {"file": "paper.pdf", "locator": "p.3 L12", "quote": "原文内容"}
"""
import argparse
import csv
import json
import os
import re
import subprocess
import sys

PDF_TOOLS = ("pdftotext",)


def read_case(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def summarize_case(case, path):
    out = {"file": path, "case_id": case.get("case_id") or case.get("id"), "keys": sorted(case.keys())}
    for k in ("task", "prompt", "description", "instructions", "requirements", "title", "title_zh"):
        if case.get(k) is not None:
            out[k] = case[k]
    out["output_contract"] = case.get("output_contract")
    inputs = []
    for key in ("inputs", "materials", "files", "attachments", "resources"):
        v = case.get(key)
        if isinstance(v, list):
            for x in v:
                if isinstance(x, dict):
                    inputs.append({k: x.get(k) for k in ("name", "path", "file", "type", "kind", "description") if x.get(k)})
                else:
                    inputs.append({"name": str(x)})
        elif isinstance(v, dict):
            inputs.append(v)
    out["inputs"] = inputs
    # 其它可能承载任务说明的字符串字段
    extra = {}
    for k, v in case.items():
        if isinstance(v, str) and len(v) > 40 and k not in out:
            extra[k] = v
    out["other_text_fields"] = extra
    return out


def extract_pdf(path):
    """返回 [(page_no, line_no, text), ...]。优先 pymupdf, 其次 pdftotext。"""
    try:
        import fitz  # pymupdf
        doc = fitz.open(path)
        lines = []
        for pno in range(len(doc)):
            text = doc[pno].get_text("text")
            for i, ln in enumerate(text.splitlines(), 1):
                ln = ln.rstrip()
                if ln.strip():
                    lines.append((pno + 1, i, ln))
        if lines:
            return lines, "pymupdf"
    except Exception:
        pass
    for tool in PDF_TOOLS:
        try:
            txt = subprocess.run([tool, "-layout", path, "-"], capture_output=True, text=True, timeout=120).stdout
            pages = txt.split("\f")
            lines = []
            for pno, page in enumerate(pages, 1):
                for i, ln in enumerate(page.splitlines(), 1):
                    ln = ln.rstrip()
                    if ln.strip():
                        lines.append((pno, i, ln))
            if lines:
                return lines, tool
        except Exception:
            continue
    raise SystemExit(f"无法提取 PDF 文本: {path} (需要 pymupdf 或 pdftotext; 扫描件请用 OCR)")


def extract_csv(path):
    rows = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        for i, row in enumerate(csv.reader(f), 1):
            if any(c.strip() for c in row):
                rows.append((None, i, ",".join(row)))
    return rows, "csv"


def extract_any(path):
    low = path.lower()
    if low.endswith(".pdf"):
        return extract_pdf(path)
    if low.endswith((".csv", ".tsv", ".txt", ".md")):
        return extract_csv(path)
    raise SystemExit(f"不支持的文件类型: {path}")


def fmt_lines(lines):
    out = []
    for p, i, t in lines:
        out.append(f"[r{i}] {t}" if p is None else f"[p.{p} L{i}] {t}")
    return out


def find_in_text(lines, query, context=120, max_hits=20):
    hits = []
    q = query.lower()
    for p, i, t in lines:
        if q in t.lower():
            # 已带 [p.N Lk] 前缀的文本(如 extract 的输出)直接沿用原页码/行号
            m = re.match(r"^\[p\.(\d+) L(\d+)\]\s?(.*)$", t)
            if m:
                p, i, t = int(m.group(1)), int(m.group(2)), m.group(3)
            hits.append({"page": p, "line": i, "text": t[:context]})
            if len(hits) >= max_hits:
                break
    return hits


def find_in_file(path, query, context, max_hits):
    lines, _ = extract_any(path)
    hits = find_in_text(lines, query, context, max_hits)
    for h in hits:
        h["file"] = os.path.basename(path)
        h["locator"] = (f"r{h['line']}" if h["page"] is None else f"p.{h['page']} L{h['line']}")
        h["source"] = {"file": h["file"], "locator": h["locator"], "quote": h["text"]}
    return hits


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("case")
    c.add_argument("path")
    e = sub.add_parser("extract")
    e.add_argument("path")
    e.add_argument("--out", required=True)
    f = sub.add_parser("find")
    f.add_argument("path")
    f.add_argument("query")
    f.add_argument("--context", type=int, default=120)
    f.add_argument("--max", type=int, default=20)
    f.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "case":
        print(json.dumps(summarize_case(read_case(a.path), a.path), ensure_ascii=False, indent=2))
        return 0
    if a.cmd == "extract":
        lines, tool = extract_any(a.path)
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as fh:
            fh.write(f"# extracted from {os.path.basename(a.path)} via {tool}\n")
            fh.write("\n".join(fmt_lines(lines)))
            fh.write("\n")
        print(json.dumps({"file": a.path, "out": a.out, "lines": len(lines), "tool": tool}, ensure_ascii=False))
        return 0
    hits = find_in_file(a.path, a.query, a.context, a.max)
    if a.json:
        print(json.dumps(hits, ensure_ascii=False, indent=2))
    else:
        for h in hits:
            print(f"{h['file']} {h['locator']}: {h['text']}")
    return 0 if hits else 1


if __name__ == "__main__":
    sys.exit(main())
