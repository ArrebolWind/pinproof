import random
import unittest

from pinproof.connect import connect
from pinproof.model import Circuit, FormatError, Pin, Point, Sheet, Wire


def sheet(coords, lines=(), flags=(), name="P"):
    def point(xy):
        return Point(name, *xy)
    pins = tuple(Pin(f"{name}{i}", "1", "", "", point(xy)) for i, xy in enumerate(coords))
    wires = tuple(Wire(tag, ((point(a), point(b)),)) for tag, a, b in lines)
    return Sheet(name, pins, wires, tuple((point(xy), tag) for tag, xy in flags))


def graph(*sheets, shared=False):
    return connect(Circuit("demo", sheets, shared))


class Connections(unittest.TestCase):
    def test_crossing_is_not_a_node(self):
        pts = [(0, 10), (20, 10), (10, 0), (10, 20)]
        lines = [("", pts[0], pts[1]), ("", pts[2], pts[3])]
        self.assertEqual([n.pins for n in graph(sheet(pts, lines)).nets],
                         [("P0.1", "P1.1"), ("P2.1", "P3.1")])
        self.assertEqual(len(graph(sheet(pts + [(10, 10)], lines)).nets), 1)

    def test_tee_and_overlap(self):
        pts = [(0, 10), (20, 10), (10, 0), (4, 10), (22, 10)]
        lines = [("A", pts[0], pts[1]), ("", pts[2], (10, 10)), ("", (18, 10), (7, 10))]
        nets = graph(sheet(pts, lines)).nets
        self.assertEqual([len(n.pins) for n in nets], [4, 1])
        self.assertEqual(nets[0].name, "A")

    def test_named_and_unnamed_islands(self):
        pts = [(i, 0) for i in range(8)]
        lines = [(tag, pts[i], pts[i + 1]) for tag, i in [("A", 0), ("A", 2), ("", 4), ("", 6)]]
        self.assertEqual([len(n.pins) for n in graph(sheet(pts, lines)).nets], [4, 2, 2])

    def test_flags_and_conflict(self):
        pts = [(1, 0), (3, 0), (4, 0)]
        flags = [("V", pts[0]), ("V", pts[2])]
        self.assertEqual(len(graph(sheet(pts, flags=flags)).nets), 2)
        with self.assertRaisesRegex(FormatError, "物理同网异名"):
            graph(sheet(pts, [("G", pts[0], pts[1])], flags))

    def test_bad_wire(self):
        t = sheet([(0, 0), (0, 2)], [("", (0, 0), (1, 0)), ("", (0, 2), (1, 2))])
        with self.assertRaisesRegex(FormatError, "孤岛"):
            graph(Sheet("P", t.pins, (Wire("x", t.wires[0].lines + t.wires[1].lines),), ()))

    def test_singletons_and_sheets(self):
        a = sheet([(0, 0), (0, 20)], [("V", (0, 0), (1, 0))], name="A")
        b = sheet([(0, 0), (0, 20)], [("V", (0, 0), (1, 0))], name="B")
        self.assertEqual(len(graph(a, b).nets), 4)
        self.assertEqual(len(graph(a, b, shared=True).nets), 3)
        with self.assertRaisesRegex(FormatError, "重复"):
            graph(a, a)
        with self.assertRaisesRegex(FormatError, "没有"):
            graph(sheet([]))

    def test_random_orthogonal_vs_brute_force(self):
        rng = random.Random(117)
        for _ in range(180):
            def pair():
                return rng.randrange(10), rng.randrange(10)
            pts = [pair() for _ in range(15)]
            lines = []
            for _ in range(22):
                x, y = pair()
                end = (x, rng.randrange(10)) if rng.randrange(2) else (rng.randrange(10), y)
                if end != (x, y):
                    lines.append(("", (x, y), end))
            nodes = set(pts) | {p for _, a, b in lines for p in (a, b)}
            sets = {p: {p} for p in nodes}
            for _, a, b in lines:
                touch = [p for p in nodes if min(a[0], b[0]) <= p[0] <= max(a[0], b[0])
                         and min(a[1], b[1]) <= p[1] <= max(a[1], b[1])]
                union = set().union(*(sets[p] for p in touch))
                for p in union:
                    sets[p] = union
            nets = graph(sheet(pts, lines)).by_pin()
            for i, point in enumerate(pts):
                expected = {f"P{j}.1" for j, target in enumerate(pts) if target in sets[point]}
                self.assertEqual(set(nets[f"P{i}.1"].pins), expected)
