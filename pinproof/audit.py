"""Compare terminal partitions without expanding a net into all pin pairs."""

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass

from .model import Netlist


@dataclass(frozen=True)
class Finding:
    code: str
    message: str
    pins: tuple[str, ...]
    blocking: bool = True


TITLES = {
    "polarity": "极性对换", "swap": "引脚对换", "split": "网络拆分", "merge": "网络合并",
    "open": "支路断开", "renamed": "网络改名", "reused": "网名换组", "added": "新增引脚",
    "removed": "缺失引脚", "part": "器件变更", "role": "脚名变更",
}


def membership(nl):
    return {key: idx for idx, net in enumerate(nl.nets) for key in net.pins}


def _pairs(old, new, i, j):
    """Require stable peers and a unique, reciprocal exchange on one component."""
    overlaps = Counter((i[k], j[k]) for k in i.keys() & j.keys())
    possible = defaultdict(set)
    old_names = Counter(n.name for n in old.nets)
    new_names = Counter(n.name for n in new.nets)
    stable = {old.nets[a].name for a, b in overlaps if old.nets[a].name
              and old.nets[a].name == new.nets[b].name
              and old_names[old.nets[a].name] == new_names[new.nets[b].name] == 1}
    shifts = defaultdict(set)
    for key in i.keys() & j.keys():
        first, second = old.nets[i[key]].name, new.nets[j[key]].name
        if first != second and first in stable and second in stable:
            shifts[old.pins[key].ref, first, second].add(key)
    for (ref, first, second), keys in shifts.items():
        if len(keys) == 1:
            possible[next(iter(keys))].update(shifts.get((ref, second, first), ()))
    for (a, b), count in overlaps.items():
        before, after = old.nets[a], new.nets[b]
        if len(before.pins) != len(after.pins) or len(before.pins) != count + 1:
            continue
        left = next(k for k in before.pins if j.get(k) != b)
        right = next(k for k in after.pins if i.get(k) != a)
        if left not in j or right not in i:
            continue
        if old.pins[left].ref != old.pins[right].ref:
            continue
        if new.pins[right].ref != new.pins[left].ref:
            continue
        if before.name and after.name and before.name != after.name:
            continue
        possible[left].add(right)
    for left in sorted(possible):
        if len(possible[left]) == 1:
            right = next(iter(possible[left]))
            if left < right and possible.get(right) == {left}:
                yield left, right


def _name(n):
    return n.name or ("{" + n.pins[0] + "}")


def audit(old: Netlist, new: Netlist, *, strict_names=False):
    results = []

    def add(code, message, keys, blocking=True):
        results.append(Finding(code, message, tuple(sorted(keys)), blocking))

    i, j = membership(old), membership(new)
    moved = {}
    for left, right in _pairs(old, new, i, j):
        moved[left], moved[right] = right, left
        p, q = old.pins[left], old.pins[right]
        polar = {p.role.upper(), q.role.upper()} in ({"A", "K"}, {"ANODE", "CATHODE"})
        labels = f"{left} ({p.role or '—'}) ↔ {right} ({q.role or '—'})"
        signals = f"{_name(old.nets[i[left]])} ↔ {_name(old.nets[i[right]])}"
        add("polarity" if polar else "swap", f"{labels} 互换了连接，{signals}", (left, right))

    for code, keys, verb in [("added", j.keys() - i.keys(), "新增"),
                              ("removed", i.keys() - j.keys(), "缺少")]:
        by_ref = defaultdict(list)
        source = new if code == "added" else old
        for key in sorted(keys):
            by_ref[source.pins[key].ref].append(key)
        for ref, group in by_ref.items():
            add(code, f"{ref} {verb} {len(group)} 个引脚", group)

    parts = defaultdict(list)
    for key in sorted(i.keys() & j.keys()):
        first, second = old.pins[key], new.pins[key]
        if first.role != second.role:
            add("role", f"{key} 脚名从 {first.role or '—'} 变为 {second.role or '—'}", (key,))
        if (first.part, first.value) != (second.part, second.value):
            before = " ".join(filter(None, (first.part, first.value))) or "—"
            after = " ".join(filter(None, (second.part, second.value))) or "—"
            parts[first.ref, before, after].append(key)
    for (ref, before, after), keys in parts.items():
        add("part", f"{ref} 从 {before} 变为 {after}", keys)

    # Undo confirmed permutations only in the diagnostic projection. A two-pin
    # swap should not be double-counted as two splits and two merges.
    projected = {k: j[moved.get(k, k)] for k in j}
    destinations, origins = defaultdict(set), defaultdict(set)
    for key in i.keys() & projected.keys():
        destinations[i[key]].add(projected[key])
        origins[projected[key]].add(i[key])
    old_names = {n.name for n in old.nets if n.name}
    for a, before in enumerate(old.nets):
        target = sorted(destinations[a])
        if len(target) > 1:
            floating = [b for b in target if len(new.nets[b].pins) == 1 and not new.nets[b].name]
            if floating and len(target) - len(floating) <= 1:
                detached = [new.nets[b].pins[0] for b in floating]
                add("open", f"{_name(before)} 有 {len(detached)} 个引脚变为独立无名节点", detached)
            else:
                add("split", f"{_name(before)} 拆分为 {len(target)} 组连接", before.pins)
        elif len(target) == 1:
            b = target[0]
            after = new.nets[b]
            if len(origins[b]) != 1 or len(before.pins) != len(after.pins):
                continue
            if any(k not in j for k in before.pins):
                continue
            if before.name != after.name:
                reused = after.name in old_names
                add("reused" if reused else "renamed",
                    f"{_name(before)} → {_name(after)}" + ("，新名称原属其他网络" if reused else ""),
                    before.pins, strict_names or reused)
    for b, after in enumerate(new.nets):
        if len(origins[b]) > 1:
            before = [_name(old.nets[a]) for a in sorted(origins[b])]
            add("merge", f"{'、'.join(before[:5])}{'…' if len(before) > 5 else ''} 合入 {_name(after)}",
                after.pins)
    return sorted(results, key=lambda f: (not f.blocking, f.pins, f.code))


def snapshot(nl: Netlist):
    return {
        "name": nl.circuit.name,
        "sheets": [s.name for s in nl.circuit.sheets],
        "components": len({p.ref for p in nl.pins.values()}),
        "pins": {key: asdict(nl.pins[key]) for key in sorted(nl.pins)},
        "nets": [asdict(n) for n in nl.nets],
    }


def report(old, new, findings, strict_names):
    return {
        "schema": "pinproof/1",
        "status": "review" if any(f.blocking for f in findings) else "pass",
        "strict_names": strict_names,
        "before": snapshot(old), "after": snapshot(new),
        "findings": [asdict(f) | {"title": TITLES[f.code]} for f in findings],
    }
