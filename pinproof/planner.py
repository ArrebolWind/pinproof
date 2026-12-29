"""Create a review plan from the agreed baseline only, before looking at a revision."""

from collections import defaultdict
import json
from pathlib import Path

from .intent import SCHEMA, baseline_id
from .model import FormatError, Netlist
from .reader import nonempty


def build_plan(nl: Netlist, renames):
    names = defaultdict(list)
    for net in nl.nets:
        if net.name:
            names[net.name].append(net)
    changes = []
    used, targets = set(), set()
    for source, destination in renames:
        nonempty(source, "原网名")
        nonempty(destination, "新网名")
        if source not in names or len(names[source]) != 1:
            raise FormatError(f"原网名 {source!r} 不存在或不唯一")
        if source in used:
            raise FormatError(f"原网名 {source!r} 已列入计划")
        if destination in names or destination in targets:
            raise FormatError(f"{destination!r} 已占用，整网改名不能用于网络合并")
        used.add(source)
        targets.add(destination)
        for key in sorted(names[source][0].pins):
            changes.append({"pin": key, "field": "net", "from": source, "to": destination})
    return {"schema": SCHEMA, "baseline": baseline_id(nl), "changes": changes}


def planner_html(nl: Netlist, plan):
    groups = {key: i for i, net in enumerate(nl.nets) for key in net.pins}
    rows = []
    for key, pin in sorted(nl.pins.items()):
        group = groups[key]
        rows.append({
            "pin": key, "ref": pin.ref, "net": nl.nets[group].name, "part": pin.part,
            "value": pin.value, "role": pin.role, "sheet": pin.at.sheet, "mpn": pin.mpn,
            "x": pin.at.x, "y": pin.at.y, "group": group,
        })
    payload = {"name": nl.circuit.name, "rows": rows, **plan}
    # This JSON is data, never executable markup, even with hostile net names.
    data = json.dumps(payload, ensure_ascii=True, separators=(",", ":"))
    data = data.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    template = Path(__file__).with_name("planner.html").read_text(encoding="utf-8")
    if template.count("@@PAYLOAD@@") != 1:
        raise FormatError("清单编辑器模板不完整")
    return template.replace("@@PAYLOAD@@", data)
