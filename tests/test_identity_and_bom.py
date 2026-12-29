"""Small original pin tables and metadata. These tests require no EDA installation."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pinproof.audit import audit
from pinproof.intent import baseline_id, check_intent
from pinproof.model import Circuit, FormatError, Net, Netlist, Pin, Point
from pinproof.planner import build_plan, planner_html
from pinproof.reader import Document, _instance_fields, _pins_by_part, _properties
from pinproof.reference import load_reference, verify
from pinproof.render import html_report, unexpected_groups


def nets(*groups):
    pins, rows = {}, []
    for name, keys in groups:
        row = []
        for ref, number in keys:
            role = {"1": "A", "2": "K"}.get(number, "") if ref == "D1" else ""
            pin = Pin(ref, number, role, "", Point("demo", 0, 0))
            pins[pin.key] = pin
            row.append(pin.key)
        rows.append(Net(name, tuple(sorted(row))))
    return Netlist(Circuit("Test", (), False), pins, tuple(rows))


class Evidence(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "case.json"

    def save(self, data):
        self.file.write_text(json.dumps(data), encoding="utf8")
        return self.file

    def test_dotted_key_is_not_an_identity(self):
        old, new = nets(("G", [("U1.A", "1")])), nets(("G", [("U1", "A.1")]))
        self.assertFalse(audit(old, old))
        self.assertFalse(audit(new, new))
        for a, b in ((old, new), (new, old)):
            with self.assertRaises(FormatError):
                audit(a, b)

    def test_table_keeps_original_identity(self):
        expected = load_reference(self.save({"rows": [{"ref": "U1.A", "pins": [["1", "G"]]}]}))
        self.assertEqual(verify(nets(("G", [("U1.A", "1")])), expected)["status"], "pass")
        with self.assertRaises(FormatError):
            verify(nets(("G", [("U1", "A.1")])), expected)

    def test_label_alone_cannot_verify_a_partition(self):
        expected = load_reference(self.save({"rows": [{"ref": "U1", "pins": [["1", "G"], ["2", "G"]]}]}))
        one = nets(("G", [("U1", "1"), ("U1", "2")]))
        two = nets(("G", [("U1", "1")]), ("G", [("U1", "2")]))
        self.assertEqual(verify(one, expected)["status"], "pass")
        self.assertIn("2 组", verify(two, expected)["differences"][0])

    def test_blank_net_and_named_net_require_review_both_ways(self):
        ground, floating = (nets((name, [("J1", "1")])) for name in ("GND", ""))
        for a, b in ((ground, floating), (floating, ground)):
            finding, = audit(a, b)
            self.assertEqual(finding.code, "label")
            self.assertTrue(finding.blocking)

    def test_mpn_with_unchanged_supplier_is_reviewed_and_can_be_planned(self):
        old = nets(("A", [("D1", "1")]), ("K", [("D1", "2")]))
        def supply(mpn):
            return replace(old, pins={k:replace(p, part="C900", mpn=mpn) for k,p in old.pins.items()})
        a, b = supply("XB-1"), supply("XB-2")
        finding, = audit(a, b)
        self.assertIn("厂商型号 XB-1 → XB-2", finding.message)
        self.assertNotEqual(baseline_id(a), baseline_id(b))
        plan = build_plan(a, [])
        missing = check_intent(a, b, self.save(plan))
        self.assertEqual([v["field"] for v in missing["unexpected"]], ["mpn", "mpn"])
        self.assertEqual(len(unexpected_groups(missing["unexpected"], a, b)), 1)
        page = html_report(a, b, [finding], intent=missing)
        self.assertIn("同一次型号变更涉及 2 个引脚", page)
        self.assertIn("XB-1", planner_html(a, plan))
        plan["changes"] = missing["unexpected"]
        target = check_intent(a, b, self.save(plan))
        self.assertEqual(len(target["expected"]), 2)
        self.assertFalse(target["missing"] or target["unexpected"])

    def test_old_lock_omitting_mpn_is_not_accepted(self):
        a = nets(("A", [("D1", "1")]))
        a.pins["D1.1"] = replace(a.pins["D1.1"], part="C10")
        plan = build_plan(a, [])
        b = replace(a, pins={"D1.1":replace(a.pins["D1.1"], mpn="OLD")})
        with self.assertRaisesRegex(FormatError, "基准不一致"):
            check_intent(b, b, self.save(plan))

    def test_manufacturer_code_is_not_lcsc(self):
        a = nets(("A", [("D1", "1")]))
        a.pins["D1.1"] = replace(a.pins["D1.1"], mpn="C10")
        ref = load_reference(self.save({"rows":[{"ref":"D1","lcsc":"C10","pins":[["1","A"]]}]}))
        self.assertEqual(verify(a, ref)["status"], "review")

    def test_table_checks_mpn_even_if_lcsc_matches(self):
        a = nets(("A", [("D1","1")]))
        a.pins["D1.1"] = replace(a.pins["D1.1"], part="C10", mpn="X2")
        row = dict(ref="D1", lcsc="C10", mpn="X1", pins=[["1","A"]])
        result = verify(a, load_reference(self.save({"rows":[row]})))
        self.assertEqual(result["status"], "review")
        self.assertEqual(result["mpns"], 1)
        self.assertIn("预期厂商型号 X1，实际 X2", result["differences"][0])
        row["mpn"] = "X2"
        self.assertEqual(verify(a, load_reference(self.save({"rows":[row]})))["status"], "pass")

    def test_table_refuses_ignored_fields(self):
        row = dict(ref="D1", pins=[["1","A"]])
        for doc in ({"rows":[row], "note":"typo"}, {"rows":[dict(row, mnp="typo")]},
                    {"rows":[dict(row, mpn="")]}):
            with self.assertRaises(FormatError):
                load_reference(self.save(doc))

    def test_inline_instance_and_library_use_per_field_precedence(self):
        d = {"dev": {"attributes":{"Value":"1k","Manufacturer Part":"MX","Supplier Part":"C1"}}}
        instance = _instance_fields({"attrs":{"Value":"2k","Device":"dev"}},{"Supplier Part":""})
        self.assertEqual(_properties(instance, d, {}), ("","MX","2k"))
        instance["Value"] = "3k"
        self.assertEqual(_properties(instance, d, {}), ("","MX","3k"))
        self.assertEqual(_properties({"Device":"dev"}, d, {}), ("C1","MX","1k"))

    def test_do_not_inherit_across_unresolved_device_binding(self):
        symbol = {"attributes":{"Supplier Part":"C1","Value":"1k"}}
        self.assertEqual(_properties({"Device":"dev"}, {}, symbol), ("","",""))
        self.assertEqual(_properties({}, {}, symbol), ("C1","","1k"))
        self.assertEqual(_properties({"Value":""}, {}, symbol), ("C1","",""))

    def test_reject_malformed_attributes(self):
        with self.assertRaises(FormatError):
            _instance_fields({"attrs":[]}, {})
        for value in (None, False, {}, 0):
            with self.assertRaises(FormatError):
                _properties({"Value":value}, {}, {})
        with self.assertRaises(FormatError):
            _properties({}, {}, {"attributes":{"Value":42}})

    def test_detect_orphan_before_filtering_a_placed_unit(self):
        for owner in ({},{"partId":"n/a"},{"partId":False},{"partId":["B"]}):
            sym = Document.parse({("PART","A"):{},("PART","B"):{},
                ("PIN","p"):{"partId":"A"},("PIN","q"):owner})
            with self.assertRaises(FormatError):
                _pins_by_part(sym)

    def test_spare_parts_and_legacy_omission(self):
        sym = Document.parse({("PART","A"):{},("PART","B"):{},("PIN","p"):{"partId":"B"}})
        self.assertEqual(_pins_by_part(sym)["A"], [])
        legacy = Document.parse({("PART","A"):{},("PIN","x"):{"x":0}})
        self.assertEqual(_pins_by_part(legacy), {"A":[("x",{"x":0})]})

    def test_exchange_witness_or_ambiguity(self):
        a, b, c, d = ("D1","1"),("D1","2"),("J1","1"),("J1","2")
        for name, kind in (("POS","polarity"),("","rewired")):
            old, new = nets((name,[a,c]),("",[b,d])), nets((name,[b,c]),("",[a,d]))
            for x,y in ((old,new),(new,old)):
                finding, = audit(x,y)
                self.assertEqual(finding.code, kind)
                self.assertTrue(finding.blocking)
                self.assertEqual(len(finding.pins), 2 if name else 4)

    def test_move_between_an_attached_and_spare_terminal(self):
        a, b, c, d = ("D1","1"),("D1","2"),("J1","1"),("J1","2")
        old, new = nets(("",[a,b,c]),("",[d])), nets(("",[a,b,d]),("",[c]))
        for x,y in ((old,new),(new,old)):
            finding, = audit(x,y)
            self.assertEqual((finding.code, finding.pins), ("swap", ("J1.1","J1.2")))
