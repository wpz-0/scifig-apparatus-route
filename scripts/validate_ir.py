#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""validate_ir.py — 在渲染前校验结构化中间表示(IR)。

检查项:
  结构   必填字段、id 唯一、边引用存在、kind 合法、来源定位完整
  顺序   步骤编号连续且与节点一致; 物料流向上游步骤 < 下游步骤(回流边除外)
  流向   无断头边; 外部输入/输出必须显式声明; 回流边必须成对或标注
  图例   显式图例覆盖所有使用的 kind; 未使用图例提示
  图面   文本宽度估算(节点标签/标题溢出)、同类部件重复标签、数据映射一致
  不确定 attrs.missing / uncertain 的节点必须出现在 uncertainties 中

用法:
  python3 validate_ir.py ir.json [--case case.json] [--out report.json] [--strict]
退出码: 0 无错误(可能有警告); 1 有错误; --strict 时警告也算失败。
"""
import argparse
import json
import re
import sys

FIGURE_TYPES = {"apparatus", "flow", "route", "chart", "edit"}
KINDS = {"flow", "data", "control", "reflux", "link"}
CJK = re.compile(r"[\u2e80-\u9fff\uf900-\ufaff\uff00-\uffef\u3000-\u303f]")


def text_width(s, size):
    w = 0.0
    for ch in str(s):
        if CJK.match(ch):
            w += 1.0
        elif ch in "il.,;:'|! ":
            w += 0.30
        elif ch.isupper():
            w += 0.68
        else:
            w += 0.55
    return w * size


def validate(ir, case=None):
    errors, warnings, info = [], [], []
    E = errors.append
    W = warnings.append
    I = info.append

    ft = ir.get("figure_type")
    if ft not in FIGURE_TYPES:
        E(f"figure_type 非法: {ft!r}, 应为 {sorted(FIGURE_TYPES)}")
    if not ir.get("case_id"):
        E("缺少 case_id")
    if not ir.get("title"):
        W("缺少图题 title")

    nodes = ir.get("nodes") or []
    edges = ir.get("edges") or []
    ids = {}
    for n in nodes:
        nid = n.get("id")
        if not nid:
            E(f"节点缺少 id: {n.get('label')}")
            continue
        if nid in ids:
            E(f"节点 id 重复: {nid}")
        ids[nid] = n
        if not n.get("label"):
            W(f"节点 {nid} 缺少 label")
        src = n.get("source") or {}
        if not (src.get("file") and src.get("locator")):
            E(f"节点 {nid} 缺少来源定位 (source.file + source.locator)")
        attrs = n.get("attrs") or {}
        if attrs.get("missing") or attrs.get("uncertain"):
            if not any(u.get("node") == nid for u in ir.get("uncertainties", [])):
                E(f"节点 {nid} 标记了缺失/不确定参数, 但未登记到 uncertainties")
    if ft != "chart" and not nodes:
        E("没有任何节点")

    # 同类部件区分
    by_label = {}
    for nid, n in ids.items():
        by_label.setdefault(n.get("label", ""), []).append(nid)
    for lab, lst in by_label.items():
        if lab and len(lst) > 1:
            W(f"多个节点共用标签 {lab!r}: {lst}; 同类部件需用编号或参数区分")

    used_kinds = []
    steps_of = {s["node"]: s["n"] for s in ir.get("steps", []) if s.get("node")}
    for nid, n in ids.items():
        if n.get("step") is not None:
            steps_of[nid] = n["step"]
    for e in edges:
        eid = e.get("id") or f"{e.get('from')}->{e.get('to')}"
        kind = e.get("kind", "flow")
        if kind not in KINDS:
            E(f"边 {eid}: kind 非法 {kind!r}")
        if kind not in used_kinds:
            used_kinds.append(kind)
        f, t = e.get("from"), e.get("to")
        for end, name in ((f, "from"), (t, "to")):
            if end is None:
                E(f"边 {eid}: {name} 为空(断头箭头); 外部输入/输出请用显式 source/waste 节点表示")
            elif end not in ids:
                E(f"边 {eid}: {name}={end!r} 不是已定义节点")
        if not (e.get("source") or {}).get("locator"):
            E(f"边 {eid} 缺少来源定位 source.locator")
        if f in steps_of and t in steps_of and kind == "flow":
            if steps_of[t] < steps_of[f]:
                E(f"边 {eid}: 物料流向与步骤编号矛盾 ({f}#{steps_of[f]} -> {t}#{steps_of[t]})")
            elif steps_of[t] == steps_of[f] and kind == "flow":
                I(f"边 {eid}: 流向两端处于同一步骤 {steps_of[f]}")
        if kind == "reflux":
            if not e.get("label"):
                W(f"回流边 {eid} 缺少说明文字")
            if f in steps_of and t in steps_of and steps_of[t] > steps_of[f]:
                E(f"回流边 {eid} 指向了更晚的步骤, 不是回流")

    # 步骤编号
    steps = ir.get("steps") or []
    nums = [s.get("n") for s in steps]
    if steps:
        if any(not isinstance(x, int) for x in nums):
            E(f"步骤编号必须为整数: {nums}")
        else:
            if nums != list(range(1, len(nums) + 1)):
                E(f"步骤编号应从 1 连续递增且无重复: {nums}")
            branches = {}
            for s in steps:
                if s.get("branch"):
                    branches.setdefault(s["branch"], []).append(s["n"])
            for b, ns in branches.items():
                I(f"并行支路 {b}: 步骤 {ns}")
            for s in steps:
                if s.get("node") and s["node"] not in ids:
                    E(f"步骤 {s.get('n')} 绑定了不存在的节点 {s['node']}")
                src = s.get("source") or (ids.get(s.get("node")) or {}).get("source") or {}
                if not src.get("locator"):
                    E(f"步骤 {s.get('n')} 缺少来源定位(自身或所绑定节点 {s.get('node')})")
            for nid, n in ids.items():
                if n.get("step") is not None and n["step"] not in nums:
                    E(f"节点 {nid} 的 step={n['step']} 不在步骤序列 {nums} 中")

    # 图例
    legend = ir.get("legend")
    if legend is not None:
        keys = [x.get("key") for x in legend]
        for k in used_kinds:
            if k not in keys:
                W(f"图中使用了流向类型 {k}, 但图例未包含")
        for k in keys:
            if k not in used_kinds:
                I(f"图例项 {k} 未在图中使用")
        for ent in legend:
            if ent.get("color") and not re.match(r"#[0-9a-fA-F]{6}$", ent["color"]):
                E(f"图例项 {ent.get('key')} 的颜色格式非法: {ent['color']}")

    # 数据图表
    if ft == "chart":
        ch = ir.get("chart") or {}
        series = ch.get("series") or []
        if not series:
            E("图表缺少 series")
        for i, s in enumerate(series):
            if not (s.get("source") or {}).get("locator"):
                E(f"系列 {i} ({s.get('name')}) 缺少来源定位")
            for j, d in enumerate(s.get("data", [])):
                if d.get("y") is None or not isinstance(d.get("y"), (int, float)):
                    E(f"系列 {i} 第 {j} 个数据点 y 非法: {d}")
                if d.get("x") is None:
                    E(f"系列 {i} 第 {j} 个数据点缺少 x")
        lengths = {len(s.get("data", [])) for s in series}
        if len(lengths) > 1:
            W(f"各系列数据点数量不一致: {sorted(lengths)}")
        if not ch.get("y_label"):
            W("图表缺少 y_label")

    # 画布与文本
    canvas = ir.get("canvas") or {}
    st = ir.get("style") or {}
    W_, H_ = float(canvas.get("width", 1600)), float(canvas.get("height", 1000))
    if W_ <= 0 or H_ <= 0:
        E("画布尺寸非法")
    if canvas.get("dpi", 300) < 150 and ft != "chart":
        W(f"导出 DPI={canvas.get('dpi')} 低于常见投稿要求 (≥300)")
    if ir.get("title"):
        tw = text_width(ir["title"], st.get("title_size", 34))
        if tw > W_ * 0.9:
            W(f"标题估算宽度 {tw:.0f} 超过画布 90% ({W_ * 0.9:.0f}), 建议缩短或换行")
    for nid, n in ids.items():
        lab = n.get("label", "")
        size = n.get("label_size", st.get("label_size", 18))
        w = n.get("w", 160)
        if text_width(lab, size) > w * 1.6:
            W(f"节点 {nid} 标签 {lab!r} 估算宽度超过节点宽度的 1.6 倍, 将换行或溢出")
        if len(lab) > 40:
            W(f"节点 {nid} 标签过长 ({len(lab)} 字)")
    n_nodes = len(nodes)
    est_w = 70 + 4 * 250
    if ft in ("apparatus", "flow", "route") and W_ < 900:
        W(f"画布宽度 {W_} 偏小, 装置/流程图建议 ≥1200")

    # 来源一致性
    files = {n.get("source", {}).get("file") for n in nodes if n.get("source")}
    if case:
        inputs = []
        for key in ("inputs", "materials", "files", "attachments"):
            v = case.get(key)
            if isinstance(v, list):
                inputs += [x.get("name") or x.get("path") or x for x in v if isinstance(x, (str, dict))]
        missing = {f for f in files if f and inputs and f not in inputs and not any(i and str(i).endswith(str(f)) for i in inputs)}
        if missing:
            W(f"来源文件未出现在 case 输入清单中: {sorted(missing)} (输入: {inputs})")

    return {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "info": info,
        "stats": {"nodes": n_nodes, "edges": len(edges), "steps": len(steps),
                  "legend": len(legend) if legend is not None else None,
                  "source_files": sorted(f for f in files if f)},
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("ir")
    ap.add_argument("--case", default=None, help="原始 case.json, 用于核对来源文件")
    ap.add_argument("--out", default=None)
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args(argv)
    with open(a.ir, encoding="utf-8") as f:
        ir = json.load(f)
    case = None
    if a.case:
        with open(a.case, encoding="utf-8") as f:
            case = json.load(f)
    rep = validate(ir, case)
    rep["ir"] = a.ir
    out = json.dumps(rep, ensure_ascii=False, indent=2)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(out)
    print(out)
    failed = rep["errors"] or (a.strict and rep["warnings"])
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
