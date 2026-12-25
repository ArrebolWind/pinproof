from dataclasses import replace
import unittest

from pinproof.audit import audit, report
from pinproof.model import Circuit, Net, Netlist, Pin, Point


def model(*items):
    pins, nets = {}, []
    for name, group in items:
        keys = group.split()
        for key in keys:
            ref, pid = key.split(".")
            role = {"D1.1": "A", "D1.2": "K"}.get(key, "")
            pins[key] = Pin(ref, pid, role, "", Point("P", 0, 0))
        nets.append(Net(name, tuple(sorted(keys))))
    return Netlist(Circuit("A", (), False), pins, tuple(nets))


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.ref = model(("POS", "D1.1 R1.2"), ("NEG", "D1.2 Q1.3 TP2.1"))

    def test_polarity(self):
        reverse = model(("POS", "D1.2 R1.2"), ("NEG", "D1.1 Q1.3 TP2.1"))
        found = audit(self.ref, reverse)
        self.assertEqual([f.code for f in found], ["polarity"])
        self.assertEqual(found[0].pins, ("D1.1", "D1.2"))
        self.assertTrue(found[0].blocking)

    def test_swap_with_unnamed_peers(self):
        a = model(("", "U1.1 R1.2 TP1.1"), ("", "U1.2 D1.2"))
        b = model(("", "U1.2 R1.2 TP1.1"), ("", "U1.1 D1.2"))
        self.assertEqual([f.code for f in audit(a, b)], ["swap"])

    def test_merge_and_open(self):
        short = model(("POS", "D1.1 R1.2 D1.2 Q1.3 TP2.1"))
        cut = model(("POS", "D1.1 R1.2"), ("NEG", "D1.2 Q1.3"), ("", "TP2.1"))
        self.assertEqual([f.code for f in audit(self.ref, short)], ["merge"])
        self.assertEqual([f.code for f in audit(short, self.ref)], ["split"])
        self.assertEqual([f.code for f in audit(self.ref, cut)], ["open"])

    def test_alias_policy(self):
        alias = model(("DIODE", "D1.1 R1.2"), ("NEG", "D1.2 Q1.3 TP2.1"))
        found = audit(self.ref, alias)
        self.assertEqual([f.code for f in found], ["renamed"])
        self.assertEqual(report(self.ref, alias, found, False)["status"], "pass")
        self.assertTrue(audit(self.ref, alias, strict_names=True)[0].blocking)
        labels = model(("NEG", "D1.1 R1.2"), ("POS", "D1.2 Q1.3 TP2.1"))
        self.assertEqual([f.code for f in audit(self.ref, labels)], ["reused", "reused"])

    def test_singleton_and_membership(self):
        self.assertEqual(audit(self.ref, self.ref), [])
        c = model(("POS", "D1.1 R1.2"), ("NEG", "D1.2 Q1.3"), ("X", "R9.1"))
        self.assertEqual({f.code for f in audit(self.ref, c)}, {"added", "removed"})

    def test_part_role(self):
        edit = replace(self.ref, pins=dict(self.ref.pins))
        edit.pins["D1.1"] = replace(self.ref.pins["D1.1"], part="New", role="K")
        self.assertEqual({f.code for f in audit(self.ref, edit)}, {"part", "role"})
