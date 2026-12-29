"""Check an explicit per-pin change list against independent netlist snapshots."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from .model import FormatError, Netlist
from .reader import decode, nonempty


SCHEMA = "pinproof.intent/v1"
FIELDS = ("net", "part", "value", "role", "mpn")


def _value(pin, net, field):
    return net.name if field == "net" else getattr(pin, field)


def _change(key, field, before, after):
    return {"pin": key, "field": field, "from": before, "to": after}


def baseline_id(nl: Netlist) -> str:
    """Stable across save history, file names, layout-only movement and input order."""
    # Include the exact pin identities and the partition, not just the name on
    # each pin. Two separate islands are allowed to have the same empty name.
    # Preserve existing locks for sheets with no manufacturer part numbers.
    # A recovered library value must invalidate a lock that did not cover it.
    pins = sorted((p.ref, p.number, p.role, p.part, p.value) + ((p.mpn,) if p.mpn else ())
                  for p in nl.pins.values())
    nets = sorted((n.name, sorted(n.pins)) for n in nl.nets)
    wire_format = json.dumps([SCHEMA, pins, nets], ensure_ascii=True, separators=(",", ":"))
    return sha256(wire_format.encode("ascii")).hexdigest()


def _read_plan(path, old, new, left):
    try:
        doc = decode(Path(path).read_text(encoding="utf-8-sig"))
    except (ArithmeticError, ValueError, RecursionError) as exc:
        raise FormatError(f"改动清单 JSON 无效：{exc}") from exc
    if (not isinstance(doc, dict) or doc.get("schema") != SCHEMA or
            "changes" not in doc or doc.keys() - {"schema", "changes", "baseline"}):
        raise FormatError(f"清单须含 schema（{SCHEMA}）和 changes，仅可另含 baseline")
    if "baseline" in doc:
        lock = doc["baseline"]
        if not isinstance(lock, str) or not re.fullmatch("[0-9a-f]{64}", lock):
            raise FormatError("baseline 必须是 plan 产生的 64 位小写十六进制标识")
        if lock != baseline_id(old):
            raise FormatError("清单与基准不一致，请先核对旧图。若旧版未单独记录厂商型号，请从旧图重新制订清单")
    if not isinstance(doc["changes"], list):
        raise FormatError("改动清单 changes 须为数组，空数组表示禁止变更")

    # A bare name cannot identify one of several isolated, sheet-local nets.
    names = [Counter(net.name for net in nl.nets if net.name) for nl in (old, new)]
    planned = {}
    for number, item in enumerate(doc["changes"], 1):
        row = f"改动清单第 {number} 项"
        if not isinstance(item, dict) or item.keys() != {"pin", "field", "from", "to"}:
            raise FormatError(f"{row} 须且仅可包含 pin、field、from、to")
        key = nonempty(item["pin"], row + " pin")
        field = nonempty(item["field"], row + " field")
        if field not in FIELDS:
            raise FormatError(f"{row} field 仅支持 " + "、".join(FIELDS))
        if key not in old.pins:
            raise FormatError(f"{row} 基准中没有此引脚 {key}")
        if (key, field) in planned:
            raise FormatError(f"{row} 重复指定 {key} 的 {field}")
        before, after = item["from"], item["to"]
        for side, value in (("from", before), ("to", after)):
            # The optional properties can be absent. Unnamed nets have no stable ID.
            if field == "net" or value != "":
                nonempty(value, f"{row} {field} 的 {side}")
        if before == after:
            raise FormatError(f"{row} {key} 的 {field} 变更前后相同")
        actual = _value(old.pins[key], left[key], field)
        if before != actual:
            raise FormatError(f"{row} {key} 的 {field} 与基准不符，清单为 {before!r}，基准为 {actual!r}")
        if field == "net":
            for label in (before, after):
                if any(counts[label] > 1 for counts in names):
                    raise FormatError(f"{row} 网名 {label!r} 对应多个独立网络，存在歧义")
        planned[key, field] = _change(key, field, before, after)
    return planned, doc.get("baseline")


def _groups(nl, stable):
    """Project each net onto the pins whose names stayed the same."""
    index = {}
    for net in nl.nets:
        group = tuple(key for key in net.pins if key in stable)
        for key in group:
            index[key] = group
    return index


def _topology(old, new, stable):
    # A planned move changes all of its peers' neighbour lists. Compare only
    # surviving, name-stable pins, retaining anonymous and local-name splits.
    before, after = _groups(old, stable), _groups(new, stable)
    seen_before, seen_after = set(), set()
    for key in sorted(stable):
        a, b = before[key], after[key]
        # One witness per distinct pair of unreported groups bounds the total
        # size of the evidence, even if a large anonymous net falls apart.
        if a[0] in seen_before or b[0] in seen_after:
            continue
        seen_before.add(a[0])
        seen_after.add(b[0])
        if a != b:
            yield _change(key, "topology", json.dumps(a, ensure_ascii=False),
                          json.dumps(b, ensure_ascii=False))


def check_intent(old: Netlist, new: Netlist, path):
    """Return fulfilled requests, unmet requests and unplanned actual changes."""
    left, right = old.by_pin(), new.by_pin()
    planned, baseline = _read_plan(path, old, new, left)
    stable, fulfilled, unexpected = set(), set(), []
    for key in sorted(left.keys() | right.keys()):
        if key not in left or key not in right:
            unexpected.append(_change(key, "presence", left[key].name if key in left else None,
                                      right[key].name if key in right else None))
            continue
        first, second = old.pins[key], new.pins[key]
        if (first.ref, first.number) != (second.ref, second.number):
            raise FormatError(f"{key} 在两个版本中对应不同的位号和脚号，存在歧义")
        if left[key].name == right[key].name:
            stable.add(key)
        for field in FIELDS:
            before = _value(first, left[key], field)
            after = _value(second, right[key], field)
            if before == after:
                continue
            actual = _change(key, field, before, after)
            if actual == planned.get((key, field)):
                fulfilled.add((key, field))
            else:
                unexpected.append(actual)

    unexpected.extend(_topology(old, new, stable))
    return {
        "schema": SCHEMA,
        **({"baseline": baseline} if baseline else {}),
        "expected": [item for key, item in planned.items() if key in fulfilled],
        "missing": [item for key, item in planned.items() if key not in fulfilled],
        "unexpected": unexpected,
    }
