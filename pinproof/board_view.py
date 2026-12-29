"""Static local evidence. Full labels remain in the table at all viewport sizes."""

from collections import defaultdict
from pathlib import Path

from . import __version__
from .board import KINDS, same_label, title
from .render import e


def net_map(issue):
    """Place the two groups at the ends of each pin's path. No routing implied."""
    pins = issue["pins"]
    if len(pins) > 14:
        return ""
    def left_key(p):
        return p["group"]

    def right_key(p):
        return p["pcb"] or (p["ref"], p["number"])

    def key(p):
        return left_key(p), not same_label(p["schematic"], p["pcb"]), p["ref"], p["number"]

    # All coordinates are generated locally. Input-derived strings appear only as text.
    rows = sorted(pins, key=key)
    left, right = defaultdict(list), defaultdict(list)
    for i, p in enumerate(rows):
        left[left_key(p)].append(i)
        right[right_key(p)].append(i)
    width, top, step = 708, 59, 40
    height = top + len(rows) * step - 4
    def y(i):
        return top + step * i

    def text(x, y0, label, cls="tag", anchor="middle"):
        return (f'<text x="{x}" y="{y0 + 5}" text-anchor="{anchor}" '
                f'class="{cls}">{e(label)}</text>')

    if any(len(t) > 16 for p in pins for t in (p["schematic"], p["pcb"], p["ref"]+"."+p["number"])):
        return ""
    centers = [{}, {}]
    end_nodes = []
    for side, groups in enumerate((left, right)):
        x = (166, 542)[side]
        order = list(groups)
        if side:
            # Keep identical names at comparable heights so a swap is visible.
            rank = {rows[v[0]]["schematic"]: i for i, v in enumerate(left.values())}
            order.sort(key=lambda net: rank.get(net, len(rank)))
        for i, k in enumerate(order):
            yy = round(y((i + .5) * len(rows) / len(groups) - .5))
            centers[side][k] = yy
            example = rows[groups[k][0]]
            label = (example["schematic"] or "未命名") if not side else (example["pcb"] or "未分配")
            if sum(1 if ord(c) < 128 else 2 for c in label) > 16:
                return ""
            end_nodes += [f'<circle cx="{x}" cy="{yy}" r="5" fill="#16495d"/>',
                          text(x+13 if side else x-13, yy, label, anchor="start" if side else "end")]
    out = [f'<svg class="links" viewBox="0 0 {width} {height}" aria-hidden="true">',
           text(110, 19, "原理图", "caption"), text(354, 19, "关联引脚", "caption"),
           text(598, 19, "PCB 分配", "caption")]
    strokes = []
    for i, p in enumerate(rows):
        cy = y(i)
        a, b = centers[0][left_key(p)], centers[1][right_key(p)]
        changed = not same_label(p["schematic"], p["pcb"])
        pin = p["ref"] + "." + p["number"]
        if sum(1 if ord(c) < 128 else 2 for c in pin) > 15:
            return ""
        style = ' class="delta-line"' if changed else ""
        strokes.append((changed, f'<path d="M166 {a}C224 {a} 229 {cy} 280 {cy} M428 {cy}C480 {cy} 483 {b} 542 {b}"{style}/>'))
        end_nodes.extend((f'<rect x="280" y="{cy-15}" width="148" height="30" rx="7" '
                          f'fill="{"#ffe6d9" if changed else "#e1edee"}"/>',
                          text(354, cy, pin, "alert" if changed else "tag")))
    out.extend(s for _, s in sorted(strokes, key=lambda pair: pair[0]))
    out.extend(end_nodes)
    out.append('</svg>')
    return ''.join(out)


def detail(idx, issue):
    pins = issue["pins"]
    heading = KINDS[issue["kind"]]
    a, b = issue["schematic_groups"], issue["pcb_groups"]
    changes = sum(not same_label(p["schematic"], p["pcb"]) for p in pins)
    label = (f'{e(issue["page"])} · {len(pins)} 只引脚 · '
             f'原理图 {a} 组，PCB {b} 组')
    out = [f'<details class="circuit"{" open" if idx <= 4 else ""}><summary>'
           f'<span class="num">{idx:02d}</span><strong>{heading}</strong><span>{label}</span>'
           '</summary>', net_map(issue)]
    msg = {"name": "这些引脚仍在同一组。请核对两边的网名和同步记录。",
           "split": "这些引脚在图页上相连。请核对分开的焊盘分配。",
           "merge": "这些引脚在图页上分属不同组。请核对 PCB 上的共用网名。",
           "rewire": "两侧的分组成员不同。请优先核对标出的引脚及其封装脚号。"}[issue["kind"]]
    if not changes:
        msg = "分组成员不同，但网名不能定位到单脚。请对照整组连接。"
    out.append(f'<p class="prompt">{msg}</p>'
               '<table><thead><tr><th scope="col">引脚</th><th scope="col">原理图</th>'
               '<th scope="col">PCB 分配</th><th scope="col">图页坐标</th></tr></thead><tbody>')
    for p in sorted(pins, key=lambda x: same_label(x["schematic"], x["pcb"])):
        diff = not same_label(p["schematic"], p["pcb"])
        flag = '<small>网名差异</small>' if diff else ''
        sch = e(p["schematic"]) or '<i>未命名</i>'
        pcb = e(p["pcb"]) or '<i>未分配</i>'
        out.append(f'<tr class="{"changed" if diff else "context"}"><th scope="row">'
                   f'<bdi>{e(p["ref"])}.{e(p["number"])}</bdi>{flag}</th>'
                   f'<td>{sch}<small>组 {p["group"]}</small></td><td>{pcb}</td>'
                   f'<td>{e(p["x"])}, {e(p["y"])}</td></tr>')
    return ''.join(out) + '</tbody></table></details>'


def board_html(data):
    css = Path(__file__).with_name("report.css").read_text(encoding="utf-8")
    issues = data["issues"]
    names = data["names"]
    metrics = [("图页", data["pages"]), ("引脚", data["schematic_pins"]),
               ("焊盘", data["physical_pads"])]
    counters = ''.join(f'<div><dt>{k}</dt><dd>{v:,}</dd></div>' for k, v in metrics)
    parts = ['<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width,initial-scale=1">',
             '<meta http-equiv="Content-Security-Policy" content="default-src &#39;none&#39;; '
             'style-src &#39;unsafe-inline&#39;; base-uri &#39;none&#39;; form-action &#39;none&#39;">',
             f'<title>{title(data)} · PinProof 焊盘对照</title><style>{css}</style></head>',
             f'<body class="board {data["status"]}"><main id="start">',
             '<header><b><svg width="30" height="30" viewBox="0 0 30 30" aria-hidden="true">'
             '<rect width="30" height="30" rx="8" fill="#11374e"/>'
             '<path d="M7 9h10l6 6v6H12l-5-5z" fill="none" stroke="#71eadb" stroke-width="2"/>'
             '<circle cx="7" cy="9" r="3" fill="white"/><circle cx="23" cy="21" r="3" fill="white"/>'
             '</svg>PinProof</b><span>原理图与 PCB 焊盘对照</span></header>',
             '<section class="overview"><div><div class="eyebrow">页内分组与网名</div>',
             f'<h1>{title(data)}</h1><p class="versions">未检查跨页关系、铜连接与电路功能</p>'
             f'</div><dl>{counters}</dl></section>']
    if issues:
        parts += ['<div class="section-title"><h2>需要复核的连接</h2>'
                  '<span>坐标取自原理图 · 每单位 10 mil</span></div>']
        parts.extend(detail(idx, issue) for idx, issue in enumerate(issues, 1))
    else:
        parts += ['<div class="section-title"><h2>检查范围</h2></div>']
    parts += ['<section class="coverage" aria-label="页内核对依据">',
              f'<h2>{data["matched_groups"]:,} / {data["schematic_groups"]:,} 组'
              '页内连接和网名符合核对条件</h2>',
              f'<p>明示网名相同 {names["explicit"]:,} 脚，网名不同 {names["different"]:,} 脚，'
              f'两侧均无网名 {names["empty"]:,} 脚。'
              f'另有 {names["automatic"]:,} 脚仅 PCB 有 $ 开头的名称，只核对页内分组。</p>',
              f'<p>PCB 共 {data["pcb_logical_pins"]:,} 个逻辑脚。仅 PCB 存在且未分配网络的 '
              f'{data["pcb_only_empty_pins"]:,} 脚不参与对照。</p></section>',
              '<footer><span>工程内容摘要 <code>'
              f'{data["source_set_sha256"][:16]}</code></span>'
              f'<code>PinProof v{__version__}</code></footer></main></body></html>']
    return ''.join(parts)
