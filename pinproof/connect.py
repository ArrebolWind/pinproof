"""Reconstruct contacts from endpoints, pin coordinates and labeled wire islands."""

from collections import defaultdict

from .model import Circuit, FormatError, Net, Netlist


class Components:
    def __init__(self, points):
        self.parent = {point: point for point in points}
        self.rank = {point: 0 for point in points}

    def root(self, point):
        while self.parent[point] != point:
            self.parent[point] = self.parent[self.parent[point]]
            point = self.parent[point]
        return point

    def join(self, a, b):
        a, b = self.root(a), self.root(b)
        if a == b:
            return
        if self.rank[a] < self.rank[b]:
            a, b = b, a
        self.parent[b] = a
        if self.rank[a] == self.rank[b]:
            self.rank[a] += 1


def _sweep(runs, points, graph, *, vertical):
    """Sweep sorted intervals on each axis. Never synthesize a crossing point."""
    def line(p):
        return (p.sheet, p.x if vertical else p.y)

    def offset(p):
        return p.y if vertical else p.x

    lines = defaultdict(list)
    for p in points:
        if line(p) in runs:
            lines[line(p)].append(p)
    for key, intervals in runs.items():
        # Every interval start/end is an existing point. A single pass also
        # handles multiple overlapping intervals without scanning the same pins.
        pending = iter(sorted(intervals))
        upcoming = next(pending, None)
        anchor = last = None
        for p in sorted(lines[key], key=offset):
            at = offset(p)
            if last is not None and at > last:
                last = anchor = None
            while upcoming is not None and upcoming[0] <= at:
                if last is None:
                    anchor, last = p, upcoming[1]
                else:
                    last = max(last, upcoming[1])
                upcoming = next(pending, None)
            if anchor is not None:
                graph.join(anchor, p)


def connect(circuit: Circuit) -> Netlist:
    pins, points, wires, labels = {}, set(), [], []
    vertical, horizontal = defaultdict(list), defaultdict(list)
    for sheet in circuit.sheets:
        for pin in sheet.pins:
            if pin.key in pins:
                raise FormatError(f"重复位号与脚号 {pin.key}，请确认多单元器件")
            pins[pin.key] = pin
            points.add(pin.at)
        for pos, label in sheet.flags:
            labels.append((pos, label))
            points.add(pos)
        for wire in sheet.wires:
            wires.append(wire)
            for a, b in wire.lines:
                points.update((a, b))
                if a.x == b.x:
                    vertical[sheet.name, a.x].append((min(a.y, b.y), max(a.y, b.y)))
                else:
                    horizontal[sheet.name, a.y].append((min(a.x, b.x), max(a.x, b.x)))
            if wire.name:
                labels.append((wire.lines[0][0], wire.name))
    if not pins:
        raise FormatError("没有可用于核对的器件引脚")

    graph = Components(points)
    _sweep(horizontal, points, graph, vertical=False)
    _sweep(vertical, points, graph, vertical=True)

    # A single disconnected WIRE cannot safely tell us which segment owns
    # its NET label. Stop before logical labels can hide the gap.
    for wire in wires:
        roots = {graph.root(a) for a, _ in wire.lines}
        if len(roots) > 1:
            raise FormatError(f"同一 WIRE 分成多段孤岛，网名归属不明确：{wire.name or '无名线'}")

    physical_names, seen = {}, {}
    for pos, label in labels:
        root = graph.root(pos)
        existing = physical_names.setdefault(root, label)
        if existing != label:
            raise FormatError(f"{pos.sheet} ({pos.x}, {pos.y}) 存在物理同网异名 {existing} / {label}")
    for root, label in physical_names.items():
        scope = None if circuit.cross_page else root.sheet
        graph.join(root, seen.setdefault((scope, label), root))
    names = {graph.root(root): label for root, label in physical_names.items()}
    grouped = defaultdict(list)
    for key, pin in pins.items():
        grouped[graph.root(pin.at)].append(key)
    nets = (Net(names.get(root, ""), tuple(sorted(keys))) for root, keys in grouped.items())
    return Netlist(circuit, pins, tuple(sorted(nets, key=lambda item: item.pins)))
