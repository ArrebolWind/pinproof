import unittest
from decimal import Decimal

from pinproof.model import FormatError, Point
from pinproof.reader import records, _place, coord, decode, Document


class ReaderTests(unittest.TestCase):
    header = '{"type":"DOCHEAD"}||{"docType":"SCH_PAGE","uuid":"p","client":"b"}|'

    def project(self, *rows):
        return records([self.header, *rows])["SCH_PAGE", "p"]

    def test_version_and_tombstone(self):
        old = '{"type":"WIRE","ticket":1,"id":"w"}||{"zIndex":1}|'
        update = '{"type":"WIRE","ticket":4,"id":"w"}||{"zIndex":5}'
        for deleted in ['{"type":"WIRE","ticket":3,"id":"w"}|||',
                        '{"type":"WIRE","ticket":3,"id":"w"}||""|']:
            self.assertEqual(self.project(deleted, old), {})
            self.assertEqual(self.project(update, deleted, old), {("WIRE", "w"): {"zIndex": 5}})

    def test_smaller_client_wins_both_orders(self):
        second = self.header.replace('"b"', '"a"')
        v1 = '{"type":"WIRE","ticket":6,"id":"w"}||{"zIndex":1}|'
        v2 = v1.replace("Index\":1", "Index\":2")
        self.assertEqual(self.project(v1, second, v2), self.project(second, v2, self.header, v1))
        self.assertEqual(self.project(v1, second, v2)["WIRE", "w"]["zIndex"], 2)
        with self.assertRaisesRegex(FormatError, "冲突"):
            self.project(v1, v2)

    def test_truncated_or_ambiguous(self):
        with self.assertRaises(FormatError):
            records(['{"type":"WIRE","id":"a","ticket":1}||{}|'])
        for row in ["oops", '{"type":"LINE","id":"a","ticket":1}||',
                    '{"type":"LINE","id":"a","ticket":1}||null|',
                    '{"type":"LINE","id":"a","ticket":1}||{"x":',
                    '{"type":"DELETE_DOC"}||{}|', '{"type":"LINE","id":"a"}||{}|',
                    '{"type":"LINE","id":"a","ticket":1}||{"x":0,"x":1}|']:
            with self.subTest(row=row), self.assertRaises(FormatError):
                self.project(row)

    def test_delimiter_inside_value(self):
        line = '{"type":"TEXT","ticket":1,"id":"b"}||{"content":"a||b"}|'
        self.assertEqual(self.project(line)["TEXT", "b"]["content"], "a||b")

    def test_coordinates(self):
        comp = {"x": 100, "y": 30, "isMirror": False}
        pin = {"x": -5, "y": 10}
        for angle, expected in [(0, (95, 40)), (90, (90, 25)), (180, (105, 20)),
                                (270, (110, 35)), (360, (95, 40))]:
            comp["rotation"] = angle
            self.assertEqual(_place("P", comp, pin), Point("P", *expected))
        comp.update(rotation=0, isMirror=True)
        self.assertEqual(_place("P", comp, pin), Point("P", 105, 40))
        for angle in (12, 90, 270):
            comp["rotation"] = angle
            with self.assertRaises(FormatError):
                _place("P", comp, pin)
        with self.assertRaises(FormatError):
            _place("P", dict(comp, rotation=0, yAxisDirection="down"), pin)

    def test_grid_and_numbers(self):
        for value in ("0.00000001", "NaN", "1e+12", "true", "null"):
            with self.assertRaises(FormatError):
                coord(decode(value))
        self.assertEqual(coord(decode("0.0000200")), Decimal("0.00002"))

    def test_duplicate_tags(self):
        row = {"key": "NET", "parentId": "g", "value": "A"}
        with self.assertRaises(FormatError):
            Document.parse({("ATTR", "a"): row, ("ATTR", "b"): dict(row, value="B")})
