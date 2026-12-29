"""Self-contained local inspection report. No embedded JS or network requests."""

from html import escape
import json
from pathlib import Path

from .audit import TITLES
from . import __version__


def e(text):
    return escape(str(text), quote=True)


def net_name(net):
    if net is None:
        return "无"
    return net.name or ("无名网 · " + net.pins[0])


def diagram(sheet, focus, side):
    """Plot native wire segments only. No invented symbol or pin geometry."""
    lines = [segment for wire in sheet.wires for segment in wire.lines]
    if len(lines) > 12000 or len(sheet.pins) > 4000:
        return '<p class="limit">本页较密，使用下方逐脚坐标表核对。</p>'
    points = [p.at for p in sheet.pins] + [p for pair in lines for p in pair]
    if not points:
        return '<p class="limit">本页没有可显示的引脚或线段。</p>'
    xmin, xmax = min(p.x for p in points), max(p.x for p in points)
    ymin, ymax = min(p.y for p in points), max(p.y for p in points)
    scale = min(502 / max(1, xmax - xmin), 156 / max(1, ymax - ymin))

    def pos(p):
        return (300 + scale * (p.x - (xmin + xmax) / 2),
                122 - scale * (p.y - (ymin + ymax) / 2))

    ink = "#bd462a" if side == "after" else "#006b68"
    rows = ['<svg xmlns="http://www.w3.org/2000/svg" width="600" height="244" '
            'viewBox="0 0 600 244" role="img" aria-label="导线和引脚坐标图">',
            '<rect width="600" height="244" rx="10" fill="#f5f8fb"/>']
    for i in range(20, 600, 24):
        rows.append(f'<path d="M{i},0 V244" stroke="#e7ecf1" stroke-width="0.65"/>')
    for i in range(2, 244, 24):
        rows.append(f'<path d="M0,{i} H600" stroke="#e7ecf1" stroke-width="0.65"/>')
    obstacles = []
    for start, end in lines:
        x, y = pos(start)
        u, v = pos(end)
        obstacles.append((min(x, u), min(y, v), max(x, u), max(y, v)))
        rows.append(f'<line x1="{x:.2f}" y1="{y:.2f}" x2="{u:.2f}" y2="{v:.2f}" '
                    'stroke="#567089" stroke-width="2.2" stroke-linecap="round"/>')
    ordered = sorted(sheet.pins, key=lambda p: (p.key not in focus, p.key))
    for pin in ordered:
        x, y = pos(pin.at)
        obstacles.append((x-7, y-7, x+7, y+7))
    occupied = []
    for pin in ordered:
        x, y = pos(pin.at)
        selected = pin.key in focus
        color = ink if selected else "#27455f"
        if selected:
            rows.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="8.1" fill="none" stroke="{ink}" '
                        'stroke-width="1.2" opacity="0.45"/>')
        role = pin.role if pin.role and pin.role != pin.number else ""
        name = pin.key + (" " + role if role else "")
        radius = 4.5 if selected else (2 if len(ordered) > 70 else 3.6)
        title = f"{name} · ({pin.at.x}, {pin.at.y})"
        rows.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{radius}" fill="{color}" '
                    f'stroke="#fff" stroke-width="1.1"><title>{e(title)}</title></circle>')
        if (not selected and len(ordered) > 35) or len(occupied) > 70:
            continue
        shown = name[:16] + ("…" if len(name) > 16 else "")
        width = sum(8.2 if ord(c) < 128 else 15.0 for c in shown) + 7
        for dy in (-17, 26, -34, 43):
            tx = min(594 - width / 2, max(6 + width / 2, x))
            ty = y + dy
            if not 15 <= ty <= 239:
                continue
            if any(x0 <= tx + width/2 and x1 >= tx - width/2 and y0 <= ty + 4 and y1 >= ty - 13
                   for x0, y0, x1, y1 in obstacles):
                continue
            if any(abs(tx - a) < (width + w) / 2 and abs(ty - b) < 17 for a, b, w in occupied):
                continue
            occupied.append((tx, ty, width))
            rows.append(f'<rect x="{tx-width/2:.2f}" y="{ty-12.5:.2f}" width="{width:.2f}" '
                        'height="16" rx="3" fill="#f5f8fb"/>')
            rows.append(f'<text x="{tx:.2f}" y="{ty:.2f}" font-family="Consolas,monospace" '
                        f'font-size="13" font-weight="bold" fill="{color}" text-anchor="middle">'
                        f'{e(shown)}</text>')
            break
    rows.append("</svg>")
    return "".join(rows)


def evidence(nl, idx, key):
    if key not in nl.pins:
        return '<td class="missing">此版无此脚</td>'
    pin, net = nl.pins[key], idx[key]
    peers = [p for p in net.pins[:7] if p != key][:6]
    others = len(net.pins) - 1 - len(peers)
    text = " · ".join(peers) + (f" 等，另 {others} 脚" if others else "")
    at = pin.at
    return (f'<td><strong>{e(net_name(net))}</strong><i>{e(at.sheet)} &nbsp;'
            f'({at.x}, {at.y})</i><small>{e(text or "无其他同网引脚")}</small></td>')


INTENT_GROUPS = (
    ("missing", "漏改", "目标值"),
    ("unexpected", "意外改动", "实际值"),
    ("expected", "预期改动", "已实现的目标值"),
)
FIELD_LABELS = {
    "net": "网名", "part": "料号", "value": "元件值", "role": "脚名", "mpn": "厂商型号",
    "peers": "同网引脚", "pin": "引脚", "presence": "引脚增删", "topology": "连接分组",
}


def intent_value(field, value):
    if value is None:
        return '<span class="absent">无此脚</span>'
    if not value:
        return "无名网" if field in ("net", "presence") else "空值"
    if field == "topology":
        members = json.loads(value)
        return " · ".join(e(key) for key in members) or "无同组引脚"
    return e(value)


def unexpected_groups(items, old, new):
    """Group equal component properties for display only, in first-seen order."""
    groups, seen = {}, set()
    for index, item in enumerate(items):
        key, field = item["pin"], item["field"]
        group = index  # Every other change keeps its own row.
        if field in ("part", "value", "mpn") and (key, field) not in seen:
            before, after = old.pins.get(key), new.pins.get(key)
            # A dot can belong to the designator or to the pin number.
            if before and after and (before.ref, before.number) == (after.ref, after.number):
                group = (before.ref, field, item["from"], item["to"])
            seen.add((key, field))
        groups.setdefault(group, []).append(item)
    return list(groups.values())


def jump_to_pin(key, targets, content, label):
    target = targets.get(key)
    if not target:
        return content
    return (f'<a class="pinlink" href="#{target}" aria-label="查看{e(label)}的位置及连接">'
            f'{content}<span aria-hidden="true"> ↘</span></a>')


def unexpected_summary(groups, count, old, targets):
    yield ('<section class="changes review-groups" aria-labelledby="review-groups-title">'
           '<h2 id="review-groups-title">意外改动摘要'
           f'<span>{count} 条记录涉及 {len(groups)} 个复核项</span></h2>'
           '<ul role="list">')
    for group in groups:
        item = group[0]
        field, key = item["field"], item["pin"]
        detail = ""
        if len(group) > 1:
            key = old.pins[key].ref
            pins = "、".join(e(row["pin"]) for row in group[:4])
            if len(group) > 4:
                pins += " 等"
            change = {"value": "改值", "mpn": "型号变更", "part": "料号变更"}[field]
            detail = f'<small>同一次{change}涉及 {len(group)} 个引脚 · {pins}</small>'
        tag = jump_to_pin(item["pin"], targets, f'<code>{e(key)}</code>', key)
        yield (f'<li><div><strong>{tag} · {e(FIELD_LABELS.get(field, field))}</strong>'
               f'{detail}</div><div class="delta"><span>{intent_value(field, item["from"])}</span>'
               f'<span>→</span><strong>{intent_value(field, item["to"])}</strong></div></li>')
    yield '</ul></section>'


def intent_tables(intent, targets):
    """Keep the planned target distinct from what actually changed."""
    for group, title, destination in INTENT_GROUPS:
        items = intent[group]
        if not items:
            continue
        yield (f'<section class="changes {group}" id="intent-{group}" aria-labelledby="title-{group}">'
               f'<h2 id="title-{group}">{title} <span>{len(items)}</span></h2>'
               f'<table aria-labelledby="title-{group}"><thead><tr><th scope="col">引脚与字段</th>'
               f'<th scope="col">原值</th><th scope="col">{destination}</th></tr></thead><tbody>')
        for item in items:
            field = item["field"]
            tag = jump_to_pin(item["pin"], targets, f'<code>{e(item["pin"])}</code>', item["pin"])
            yield (f'<tr><th scope="row">{tag}'
                   f'<small>{e(FIELD_LABELS.get(field, field))}</small></th>'
                   f'<td>{intent_value(field, item["from"])}</td>'
                   f'<td>{intent_value(field, item["to"])}</td></tr>')
        yield '</tbody></table></section>'


def html_report(old, new, findings, strict_names=False, intent=None):
    css = Path(__file__).with_name("report.css").read_text(encoding="utf8")
    focus = {key for f in findings for key in f.pins}
    # Never interpolate a designator into an HTML id or URL. Prefer the
    # detailed before/after evidence, with the complete pin list as fallback.
    ordered_keys = sorted(old.pins.keys() | new.pins.keys())
    targets = {}
    for i, item in enumerate(findings):
        for j, key in enumerate(item.pins):
            targets.setdefault(key, f"change-{i}-{j}")
    for idx, key in enumerate(ordered_keys):
        targets.setdefault(key, f"pin-{idx}")
    summary = []
    if intent is None:
        n = sum(f.blocking for f in findings)
        heading = "连接复核结果"
        note = f"{len(findings)-n} 条提示"
        legend = "彩色点标出复核项与提示涉及的引脚"
    else:
        n = len(intent["missing"]) + len(intent["unexpected"])
        groups = unexpected_groups(intent["unexpected"], old, new)
        if len(groups) < len(intent["unexpected"]):
            summary = groups
        scope_id = "基准 " + e(intent["baseline"][:12]) if intent.get("baseline") else "仅核验逐项原值"
        heading = f"改动清单核对 · {scope_id}"
        counts = []
        for group, title, _ in INTENT_GROUPS:
            items = intent[group]
            focus.update(item["pin"] for item in items)
            count = f"{title} {len(items)}"
            counts.append(f'<a href="#intent-{group}">{count}</a>' if items else count)
        note = " · ".join(counts)
        legend = "彩色点标出清单和实际变化涉及的引脚"
    status = "review" if n else "pass"
    label = f"{n} 项待复核" if n else "核对通过"
    if summary:
        label = f'{n} 条记录 · {len(intent["missing"]) + len(summary)} 项待复核'
    doc = ['<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width,initial-scale=1">',
           '<meta http-equiv="Content-Security-Policy" content="default-src &#39;none&#39;; '
           'style-src &#39;unsafe-inline&#39;; base-uri &#39;none&#39;; form-action &#39;none&#39;">',
           f'<title>{e(new.circuit.name)} · PinProof 原理图改版复核</title><style>{css}</style></head>',
           f'<body class="{status}"><main id="start">',
           '<header><b><svg width="30" height="30" viewBox="0 0 30 30" aria-hidden="true">'
           '<rect width="30" height="30" rx="8" fill="#11374e"/>'
           '<path d="M7 9h10l6 6v6H12l-5-5z" fill="none" stroke="#71eadb" stroke-width="2"/>'
           '<circle cx="7" cy="9" r="3" fill="white"/><circle cx="23" cy="21" r="3" fill="white"/>'
           '</svg>PinProof</b><span>原理图改版复核</span></header>',
           f'<section class="overview"><div><div class="eyebrow">{heading}</div>',
           f'<h1>{label}<em>{note}</em></h1><div class="versions"><code>{e(old.circuit.name)}</code>'
           f'<span>→</span><code>{e(new.circuit.name)}</code></div></div><dl>']
    for name, a, b in [("器件", len({p.ref for p in old.pins.values()}),
                         len({p.ref for p in new.pins.values()})),
                        ("引脚", len(old.pins), len(new.pins)), ("网络", len(old.nets), len(new.nets))]:
        doc.append(f'<div><dt>{name}</dt><dd>{a}<span>→</span>{b}</dd></div>')
    doc.append('</dl></section>')
    if intent is not None:
        if summary:
            doc.extend(unexpected_summary(summary, len(intent["unexpected"]), old, targets))
        doc.extend(intent_tables(intent, targets))
    doc.append('<div class="section-title"><h2>导线与引脚</h2>'
               f'<span>{legend}</span></div><section class="maps">')
    for image, side, caption in [(old, "before", "基准"), (new, "after", "改版")]:
        doc.append(f'<article class="{side}">')
        sheets = [s for s in image.circuit.sheets if any(p.key in focus for p in s.pins)]
        if not sheets:
            sheets = image.circuit.sheets[:1]
        for sheet in sheets[:4]:
            doc.append(f'<h3><span>{caption}</span> {e(image.circuit.name)}'
                       f'<small>{e(sheet.name)}</small></h3>{diagram(sheet, focus, side)}')
        if len(sheets) > 4:
            doc.append(f'<small>另有 {len(sheets)-4} 张图页，见下方逐脚记录。</small>')
        doc.append('</article>')
    doc.append('</section>')
    if intent is None:
        doc.append('<div class="section-title"><h2>变更明细</h2>'
                   f'<span>{"严格核对网名" if strict_names else "普通改名仅提示"}</span></div>')
        if not findings:
            doc.append('<p class="clear">引脚分组、网名与已读取的器件属性一致。</p>')
    elif findings:
        doc.append('<div class="section-title"><h2>连接与器件变化</h2></div>')
    left, right = old.by_pin(), new.by_pin()
    for i, finding in enumerate(findings):
        style = "fact" if intent is not None else ("block" if finding.blocking else "notice")
        doc.append(f'<details class="{style}"{" open" if i < 3 else ""}><summary>'
                   f'<span class="num">{i+1:02d}</span><strong>{TITLES[finding.code]}</strong>'
                   f'<span>{e(finding.message)}</span></summary><div class="table-wrap">'
                   '<table><thead><tr><th>引脚</th><th>基准 · 同网引脚</th>'
                   '<th>改版 · 同网引脚</th></tr></thead><tbody>')
        for j, key in enumerate(finding.pins):
            base = new.pins.get(key) or old.pins[key]
            role = base.role if base.role != base.number else ""
            doc.append(f'<tr id="change-{i}-{j}" tabindex="-1"><th scope="row">{e(key)} <i>{e(role)}</i>'
                       '<a class="return" href="#start">↑ 回到摘要</a></th>'
                       f'{evidence(old, left, key)}{evidence(new, right, key)}</tr>')
        doc.append('</tbody></table></div></details>')
    doc.append('<details class="all"><summary><strong>逐脚记录</strong>'
               '<span>位号、引脚、网名与改版位置</span></summary><div class="table-wrap">'
               '<table><thead><tr><th>引脚</th><th>基准网络</th><th>改版网络</th>'
               '<th>改版图页与坐标</th></tr></thead><tbody>')
    for idx, key in enumerate(ordered_keys):
        pt = new.pins[key].at if key in right else None
        pos = f"{pt.sheet} ({pt.x}, {pt.y})" if pt else "—"
        marker = ' class="affected"' if key in focus else ""
        anchor = (f' id="pin-{idx}" tabindex="-1"' if key in focus else "")
        backlink = '<a class="return" href="#start">↑ 回到摘要</a>' if anchor else ""
        doc.append(f'<tr{marker}{anchor}><th scope="row">{e(key)}{backlink}</th><td>{e(net_name(left.get(key)))}</td>'
                   f'<td>{e(net_name(right.get(key)))}</td><td>{e(pos)}</td></tr>')
    scope = "仅核对连接变化" if intent is None else "核对结果仅反映实际改动与清单是否一致"
    doc.append('</tbody></table></div></details><footer><span>坐标沿用图页单位，每单位 10 mil。'
               '示意图只画引脚和正交导线，密集处省略部分标签。'
               f'{scope}，电路功能仍需单独验证。</span>'
               f'<code>PinProof v{__version__}</code></footer></main></body></html>')
    return "".join(doc)
