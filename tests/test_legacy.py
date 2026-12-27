"""Older folder projects. All cases use locally generated records."""

from decimal import Decimal
import unittest

from examples.generate import fixture
from pinproof.connect import connect
from pinproof.model import Circuit, FormatError, Point
from pinproof.reader import decode_sheet, records


def example(*, explicit_up=False):
    data = records(fixture("base").splitlines())
    if not explicit_up:
        for document in data.values():
            for body in document.values():
                body.pop("yAxisDirection", None)
    page = data["SCH_PAGE", "page"]
    return data, page


def netlist(data):
    _, sheet = decode_sheet("P1", data)
    return connect(Circuit("case", (sheet,), False))


def attr(host, key, value):
    return {"parentId": host, "key": key, "value": value}


class LegacyRecords(unittest.TestCase):
    def test_device_fallback_is_local_and_keeps_overrides(self):
        data, page = example()
        del page["ATTR", "R1:Symbol"]
        page["ATTR", "dev"] = attr("R1", "Device", "d")
        data["DEVICE", "d"] = {("META", "META"): {
            "attributes": {"Symbol": "res", "Value": "2k"}}}
        self.assertEqual(netlist(data).pins["R1.1"].value, "1k")
        data["DEVICE", "d"]["META", "META"]["attributes"]["Symbol"] = "led"
        page["ATTR", "override"] = attr("R1", "Symbol", "res")
        self.assertEqual(netlist(data).pins["R1.1"].role, "1")
        page["ATTR", "override"]["value"] = None
        with self.assertRaisesRegex(FormatError, "Symbol"):
            netlist(data)

    def test_embedded_device_uses_the_latest_meta_record(self):
        lines = fixture("base").splitlines()
        lines.extend([
            '{"type":"DOCHEAD"}||{"docType":"DEVICE","uuid":"dev"}|',
            '{"type":"META","id":"META","ticket":9}||{"attributes":{"Symbol":"res"}}|',
            '{"type":"META","id":"META","ticket":3}||{"attributes":{"Symbol":"led"}}|',
        ])
        self.assertEqual(records(lines)["DEVICE", "dev"]["META", "META"]["attributes"]["Symbol"], "res")
        deleted = '{"type":"META","id":"META","ticket":10}|||'
        self.assertEqual(records([*lines, deleted])["DEVICE", "dev"], {})

    def test_reject_unbound_device_and_wrong_part(self):
        for failure in ("missing", "ambiguous", "part", "nonsymbol", "flag"):
            with self.subTest(failure=failure), self.assertRaises(FormatError):
                data, page = example()
                del page["ATTR", "R1:Symbol"]
                page["ATTR", "dev"] = attr("R1", "Device", "d")
                if failure != "missing":
                    data["DEVICE", "d"] = {("META", "META"): {
                        "attributes": {"Symbol": "res" if failure != "nonsymbol" else "unknown"}}}
                if failure == "ambiguous":
                    page["ATTR", "dup"] = attr("R1", "Device", "other")
                elif failure == "part":
                    page["COMPONENT", "R1"]["partId"] = "unknown"
                elif failure == "flag":
                    data["SYMBOL", "res"]["META", "META"]["docType"] = 18
                netlist(data)

    def test_rotation_respects_written_axis_and_implicit_screen_axis(self):
        for explicit, angle, first_y in [(True, 90, 40), (True, 270, 80),
                                         (False, 90, 80), (False, 270, 40)]:
            with self.subTest(explicit=explicit, angle=angle):
                data, page = example(explicit_up=explicit)
                page["COMPONENT", "R1"]["rotation"] = angle
                pin = netlist(data).pins["R1.1"]
                self.assertEqual(pin.at, Point("P1", 70, first_y))
                page["COMPONENT", "R1"]["isMirror"] = True
                with self.assertRaisesRegex(FormatError, "镜像"):
                    netlist(data)

    def test_reject_mixed_axes(self):
        for obj in (("LINE", "rail-0"), ("COMPONENT", "R1"), ("PIN", "pin1")):
            with self.subTest(obj=obj), self.assertRaisesRegex(FormatError, "坐标系|纵轴"):
                data, page = example()
                target = data["SYMBOL", "res"] if obj[0] == "PIN" else page
                target[obj]["yAxisDirection"] = "up"
                netlist(data)

    def test_grid_recovery_requires_two_contacts_and_small_binary64_error(self):
        base = netlist(example()[0]).nets
        for value in ("70.00000000000001", "69.99999999999997"):
            with self.subTest(value=value):
                data, page = example()
                page["COMPONENT", "R1"]["x"] = Decimal(value)
                self.assertEqual(netlist(data).nets, base)
                page["LINE", "rail-0"]["endX"] = 49
                with self.assertRaisesRegex(FormatError, "端点"):
                    netlist(data)
        for explicit, value in [(True, "70.00000000000001"), (False, "70.00000000000004"),
                                (False, "70.00000000000000001"), (False, "70.0000001")]:
            with self.subTest(explicit=explicit, value=value), self.assertRaises(FormatError):
                data, page = example(explicit_up=explicit)
                page["COMPONENT", "R1"]["x"] = Decimal(value)
                netlist(data)

    def test_zero_segment_needs_exact_pin_and_named_flag(self):
        data, page = example()
        data["SYMBOL", "flag"] = {("META", "META"): {"docType": 18}, ("PART", "body"): {},
                                   ("PIN", "p"): {"x": 0, "y": 0, "partId": "body"}}
        page["COMPONENT", "flag"] = dict(page["COMPONENT", "TP1"])
        page["ATTR", "sym"] = attr("flag", "Symbol", "flag")
        page["ATTR", "name"] = attr("flag", "Name", "LED_A")
        page["WIRE", "zero"] = {}
        page["ATTR", "net"] = attr("zero", "NET", "LED_A")
        page["LINE", "zero"] = {"lineGroup": "zero", "startX": 120, "endX": 120,
                                "startY": 20, "endY": 20}
        self.assertEqual(netlist(data).nets, netlist(example()[0]).nets)
        for name in ("", "OTHER"):
            page["ATTR", "net"]["value"] = name
            with self.assertRaisesRegex(FormatError, "零长度"):
                netlist(data)
        page["ATTR", "net"]["value"] = "LED_A"
        page["COMPONENT", "flag"]["x"] = 119
        with self.assertRaisesRegex(FormatError, "零长度"):
            netlist(data)
