"""Synthetic compatibility cases. No vendor project or local path required."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pinproof.connect import connect
from pinproof.model import Circuit, FormatError
from pinproof.reader import decode_sheet, load_project


def tag(host, key, value):
    return {"parentId": host, "key": key, "value": value}


def example():
    # Two isolated conductors. The NETPORT pins sit at the far endpoints.
    probe = {
        ("META", "META"): {"docType": 2},
        ("PART", "body"): {},
        ("ATTR", "number"): tag("p", "NUMBER", "1"),
        ("ATTR", "name"): tag("p", "NAME", "TEST"),
        ("PIN", "p"): {"partId": "body", "x": 0, "y": 0},
    }
    port = {
        ("META", "META"): {"docType": 19},
        ("PART", "body"): {},
        ("PIN", "p"): {"partId": "body", "x": -5, "y": 0},
    }
    page = {}
    for i, x in enumerate((0, 100), 1):
        ref, label, wire = f"TP{i}", f"port{i}", f"w{i}"
        for eid, sid, px in [(ref, "probe", x), (label, "port", x + 25)]:
            page["COMPONENT", eid] = {"partId": "body", "x": px, "y": 0,
                                      "isMirror": False, "rotation": 0}
            page["ATTR", "s" + eid] = tag(eid, "Symbol", sid)
        page["ATTR", ref] = tag(ref, "Designator", ref)
        page["ATTR", label] = tag(label, "Name", "RAMP")
        page["WIRE", wire] = {}
        page["LINE", wire] = {"lineGroup": wire, "startX": x, "startY": 0,
                              "endX": x + 20, "endY": 0}
    return {("SYMBOL", "probe"): probe, ("SYMBOL", "port"): port, ("SCH_PAGE", "pg"): page}


def network(data):
    _, sheet = decode_sheet("P", data)
    return connect(Circuit("sample", (sheet,), False))


class Compatibility(unittest.TestCase):
    def setUp(self):
        self.data = example()
        self.page = self.data["SCH_PAGE", "pg"]
        self.port = self.data["SYMBOL", "port"]
        self.probe = self.data["SYMBOL", "probe"]

    def test_ports_merge_only_same_named_contacts(self):
        nl = network(self.data)
        self.assertEqual([(n.name, n.pins) for n in nl.nets], [("RAMP", ("TP1.1", "TP2.1"))])
        self.assertEqual(nl.pins["TP1.1"].role, "TEST")
        self.page["ATTR", "port2"]["value"] = "OTHER"
        self.assertEqual(len(network(self.data).nets), 2)

    def test_aliases_are_exclusive_to_pins(self):
        self.page["ATTR", "alt"] = tag("port1", "NAME", "NOT_THE_PORT_NAME")
        self.probe["ATTR", "n"] = tag("p", "Pin Number", "1")
        self.probe["ATTR", "r"] = tag("p", "Pin Name", "TEST")
        self.assertEqual(network(self.data).nets[0].name, "RAMP")
        del self.page["ATTR", "port1"]
        with self.assertRaisesRegex(FormatError, "端口名称"):
            network(self.data)

    def test_alias_conflicts_in_both_orders(self):
        for key in ("Pin Name", "Pin Number", "NAME", "NUMBER"):
            for reverse in (False, True):
                with self.subTest(key=key, reverse=reverse):
                    data = example()
                    sym = data["SYMBOL", "probe"]
                    sym["ATTR", "conflict"] = tag("p", key, "different")
                    if reverse:
                        data["SYMBOL", "probe"] = dict(reversed(list(sym.items())))
                    with self.assertRaisesRegex(FormatError, "冲突"):
                        network(data)

    def test_port_rejects_unresolved_shape_or_scope(self):
        for k, v in [(("PART", "other"), {}), (("PIN", "q"), {"partId": "body"}),
                     (("META", "META"), {"docType": 17})]:
            with self.subTest(k=k), self.assertRaises(FormatError):
                data = example()
                data["SYMBOL", "port"][k] = v
                network(data)
        for key, value in [("Reuse Block", "block"), ("Designator", "U3"),
                           ("NET", "DIFFERENT"), ("Global Net Name", "DIFFERENT")]:
            with self.subTest(key=key), self.assertRaises(FormatError):
                self.page["ATTR", "extra"] = tag("port1", key, value)
                network(self.data)
        del self.page["ATTR", "extra"]
        self.page["ATTR", "w"] = tag("w1", "NET", "DIFFERENT")
        with self.assertRaisesRegex(FormatError, "物理同网异名"):
            network(self.data)

    def test_manifest_does_not_export_a_local_port(self):
        rows = []
        for (kind, uid), fields in self.data.items():
            rows.append('{"type":"DOCHEAD"}||' + json.dumps({"docType": kind, "uuid": uid}) + "|")
            for index, ((typ, eid), body) in enumerate(fields.items()):
                rows.append(json.dumps({"type": typ, "id": eid, "ticket": index})
                            + "||" + json.dumps(body) + "|")
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.eprj3"
            page = path.parent / "sch" / "Unit" / "P.esch2"
            page.parent.mkdir(parents=True)
            page.write_text("\n".join(rows), encoding="utf8")
            profile = {"schematics": {"unit": {"name": "Unit"}},
                       "sheets": {"pg": {"schematic_uuid": "unit", "title": "P"}}}
            doc = {"format": "folder", "name": "test", "profile": profile}
            path.write_text(json.dumps(doc), encoding="utf8")
            self.assertEqual(len(connect(load_project(path)).nets), 1)
            for mode in ("cbb", "block", "multi"):
                with self.subTest(mode=mode), self.assertRaisesRegex(FormatError, "作用域"):
                    doc["cbb_project"] = mode == "cbb"
                    profile["blockSymbols"] = {"block": {}} if mode == "block" else {}
                    if mode == "multi":
                        profile["sheets"]["p2"] = {"schematic_uuid": "unit", "title": "P2"}
                        page.with_name("P2.esch2").write_text(
                            "\n".join(rows).replace('"pg"', '"p2"'), encoding="utf8")
                        doc["config"] = {"settings": {"UNIVERSAL": {
                            "data": {"netLabelCrossPageConnection": True}}}}
                    path.write_text(json.dumps(doc), encoding="utf8")
                    load_project(path)

    def test_falsy_values_cannot_become_absent(self):
        for host, key in [("TP1", "Value"), ("TP1", "Supplier Part"), ("TP1", "Manufacturer Part"),
                          ("w1", "NET"), ("w1", "Global Net Name"), ("port1", "Name"),
                          ("p", "Pin Name"), ("p", "Pin Number")]:
            for value in (0, False, None, [], {}):
                with self.subTest(key=key, value=value), self.assertRaises(FormatError):
                    data = example()
                    page = data["SCH_PAGE", "pg"]
                    if host == "p":
                        data["SYMBOL", "probe"]["ATTR", key.split()[1].lower()] = tag(host, key, value)
                    else:
                        if key == "Manufacturer Part":
                            page["ATTR", "supplier"] = tag(host, "Supplier Part", "C12")
                        page["ATTR", "port1" if key == "Name" else "new"] = tag(host, key, value)
                    network(data)

    def test_blank_and_string_zero_are_distinct(self):
        self.page["ATTR", "label"] = tag("TP1", "Name", None)
        self.page["ATTR", "optional"] = tag("TP1", "Reuse Block", None)
        self.assertEqual(network(self.data).pins["TP1.1"].value, "")
        self.page["ATTR", "value"] = tag("TP1", "Value", "0")
        self.assertEqual(network(self.data).pins["TP1.1"].value, "0")

    def test_mirror_requires_real_boolean(self):
        for value in (0, 1, "false", None):
            with self.subTest(value=value), self.assertRaisesRegex(FormatError, "isMirror"):
                self.page["COMPONENT", "TP1"]["isMirror"] = value
                network(self.data)
