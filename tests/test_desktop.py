"""Exercise PinProof's desktop API against the real CLI on disposable projects."""

from contextlib import contextmanager, redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from examples.generate import build
from examples.intent_replay import variant
from pinproof.__main__ import main
from pinproof.desktop_core import compare_files, make_report, plan_page


REJECTED = (ValueError, OSError)


def json_value(data):
    # The CLI serializes tuples as arrays. Keep JSON booleans distinct from 0/1.
    return json.dumps(data, sort_keys=True, allow_nan=False, ensure_ascii=False)


class DesktopTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.projects = self.root / "测试 projects"
        build(self.projects)
        self.base = self.project("base")

    def project(self, case):
        return self.projects / case / "lamp.eprj3"

    def sheet(self, case):
        return self.project(case).parent / "sch" / "Status" / "P1.esch2"

    def cli(self, expected, *args):
        messages = StringIO()
        with redirect_stderr(messages), redirect_stdout(messages):
            code = main(list(map(str, args)))
        self.assertEqual(code, expected, messages.getvalue())

    @contextmanager
    def read_only(self):
        # Catch reports left in the working directory as well as changed inputs.
        def tree():
            return {p.relative_to(self.root): (p.stat().st_mtime_ns, p.read_bytes())
                    if p.is_file() else None for p in self.root.rglob("*")}

        before = tree()
        cwd = Path.cwd()
        os.chdir(self.root)
        try:
            yield
        finally:
            os.chdir(cwd)
            self.assertEqual(tree(), before)

    def check_compare(self, source, candidate, code, *, plan=None, schematic=None,
                      strict_names=False):
        args = ["compare", source, candidate]
        if plan is not None:
            args.extend(["--intent", plan])
        if schematic is not None:
            args.extend(["--schematic", schematic])
        if strict_names:
            args.append("--strict-names")
        with TemporaryDirectory(dir=self.root) as tmp:
            page = Path(tmp) / "cli.html"
            report = Path(tmp) / "cli.json"
            self.cli(code, *args, "--html", page, "--json", report)
            expected = json.loads(report.read_text(encoding="utf-8"))
            expected_html = page.read_bytes()
        with self.read_only():
            result = compare_files(source, candidate, plan=plan, schematic=schematic,
                                   strict_names=strict_names)
        self.assertIsInstance(result, tuple)
        data, html = result
        self.assertIsInstance(data, dict)
        self.assertIsInstance(html, str)
        self.assertEqual(data["status"], "review" if code else "pass")
        self.assertIs(data["strict_names"], strict_names)
        self.assertEqual(json_value(data), json_value(expected))
        self.assertEqual(html.encode("utf-8"), expected_html)
        return data

    def check_planner(self, source, schematic=None):
        with TemporaryDirectory(dir=self.root) as tmp:
            page = Path(tmp) / "planner.html"
            args = [] if schematic is None else ["--schematic", schematic]
            self.cli(0, "plan", source, *args, "--html", page)
            expected = page.read_bytes()
        with self.read_only():
            actual = plan_page(source, schematic=schematic)
        self.assertIsInstance(actual, str)
        self.assertEqual(actual.encode("utf-8"), expected)
        self.assertNotIn("@@PAYLOAD@@", actual)

    def test_folder_reports_match_cli_for_pass_review_and_strict_renames(self):
        for case, code in [("repair", 0), ("rename", 0), ("reverse", 1),
                           ("open", 1), ("merge", 1), ("mixed", 1)]:
            with self.subTest(case=case):
                self.check_compare(self.base, self.project(case), code)
        self.check_compare(self.base, self.project("rename"), 1, strict_names=True)

    def test_standalone_sheets_and_planners_match_cli(self):
        self.check_compare(self.sheet("base"), self.sheet("mixed"), 1)
        self.check_planner(self.sheet("base"))
        self.check_planner(self.base)

    def test_selection_is_applied_to_both_projects_and_the_planner(self):
        other = self.project("reverse")
        for manifest in (self.base, other):
            doc = json.loads(manifest.read_text(encoding="utf-8"))
            doc["profile"]["schematics"]["second"] = {"name": "Unused"}
            manifest.write_text(json.dumps(doc), encoding="utf-8")
        self.check_compare(self.base, other, 1, schematic="Status")
        self.check_planner(self.base, "Status")
        for name in (None, "Absent"):
            with self.subTest(schematic=name), self.read_only():
                with self.assertRaises(REJECTED):
                    compare_files(self.base, other, schematic=name)
                with self.assertRaises(REJECTED):
                    plan_page(self.base, schematic=name)

    def rename_plan(self):
        plan = self.root / "LED 改名.json"
        self.cli(0, "plan", self.base, "--rename", "LED_A", "LED_IN", "--json", plan)
        return plan

    def test_intent_controls_verdict_even_with_strict_names(self):
        plan = self.rename_plan()
        variant(self.projects, "rename", "extra",
                {"R1:Value": {"value": "10k"}, "out-1": {"startY": 32}})
        for case, code, counts in [("rename", 0, (3, 0, 0)), ("repair", 1, (0, 3, 0)),
                                   ("extra", 1, (3, 0, 3))]:
            with self.subTest(case=case):
                data = self.check_compare(self.base, self.project(case), code, plan=plan,
                                          schematic="Status", strict_names=True)
                groups = ("expected", "missing", "unexpected")
                self.assertEqual(tuple(len(data["intent"][k]) for k in groups), counts)

    def test_missing_invalid_and_stale_plans_cannot_be_ignored(self):
        stale = self.rename_plan()
        bad = self.root / "broken.json"
        bad.write_text("{", encoding="utf-8")
        for source, plan in [(self.base, self.root / "absent.json"), (self.base, bad),
                             (self.project("rename"), stale)]:
            with self.subTest(plan=plan.name), self.read_only(), self.assertRaises(REJECTED):
                compare_files(source, self.project("repair"), plan=plan)

    def test_unreadable_and_unsupported_inputs_never_produce_a_verdict(self):
        for path in [self.project("absent"), self.project("unsupported"), self.projects]:
            with self.subTest(input=path.name), self.read_only():
                with self.assertRaises(REJECTED):
                    compare_files(self.base, path)
                with self.assertRaises(REJECTED):
                    compare_files(path, self.base)
                with self.assertRaises(REJECTED):
                    plan_page(path)

    def test_same_file_rejected_by_identity_but_an_identical_copy_is_valid(self):
        for source in (self.base, self.sheet("base")):
            alias = source.parent / ".." / source.parent.name / source.name
            self.assertTrue(alias.samefile(source))
            for candidate in (source, alias):
                with self.subTest(path=candidate), self.read_only(), self.assertRaises(REJECTED):
                    compare_files(source, candidate)
        copy = shutil.copytree(self.base.parent, self.root / "副本") / self.base.name
        self.assertFalse(copy.samefile(self.base))
        self.check_compare(self.base, copy, 0)

    def test_two_different_manifests_sharing_a_physical_page_are_rejected(self):
        manifest = self.base.with_name("另存清单.eprj3")
        manifest.write_bytes(self.base.read_bytes())
        with self.read_only(), self.assertRaisesRegex(ValueError, "同一图页"):
            compare_files(self.base, manifest)

    def test_hard_linked_sheet_between_separate_folders_is_rejected(self):
        other = self.root / "改版"
        page = other / "sch" / "Status" / "P1.esch2"
        page.parent.mkdir(parents=True)
        try:
            page.hardlink_to(self.sheet("base"))
        except (NotImplementedError, OSError):
            self.skipTest("This temporary filesystem cannot create a hard link")
        manifest = other / self.base.name
        manifest.write_bytes(self.base.read_bytes())
        with self.read_only(), self.assertRaisesRegex(ValueError, "同一图页"):
            compare_files(self.base, manifest)

    def test_hard_link_to_the_same_project_is_not_a_revision(self):
        alias = self.base.with_name("alias.eprj3")
        try:
            alias.hardlink_to(self.base)
        except (NotImplementedError, OSError):
            self.skipTest("This temporary filesystem cannot create a hard link")
        self.assertTrue(alias.samefile(self.base))
        with self.read_only(), self.assertRaises(REJECTED):
            compare_files(self.base, alias)

    def test_each_export_gets_a_new_folder_and_preserves_previous_files(self):
        folder = self.root / "复核 reports"
        folder.mkdir()
        for name in ("review.html", "review.json"):
            (folder / name).write_bytes(b"keep")
        with self.read_only():
            clean = compare_files(self.base, self.project("repair"))
            review = compare_files(self.base, self.project("mixed"))
        saved = {}
        for data, html in (clean, clean, review):
            page = make_report(folder, data, html)
            self.assertIsInstance(page, Path)
            self.assertEqual(page.name, "review.html")
            self.assertEqual(page.parent.resolve().parent, folder.resolve())
            self.assertNotIn(page.parent.resolve(), saved)
            report = page.with_name("review.json")
            self.assertEqual(page.read_bytes(), html.encode("utf-8"))
            self.assertEqual(json_value(json.loads(report.read_text(encoding="utf-8"))),
                             json_value(data))
            saved[page.parent.resolve()] = (page.read_bytes(), report.read_bytes())
        for path, (html_bytes, json_bytes) in saved.items():
            self.assertEqual((path / "review.html").read_bytes(), html_bytes)
            self.assertEqual((path / "review.json").read_bytes(), json_bytes)
        for name in ("review.html", "review.json"):
            self.assertEqual((folder / name).read_bytes(), b"keep")

    def test_export_requires_an_existing_directory(self):
        with self.read_only():
            data, html = compare_files(self.base, self.project("mixed"))
            for target in [self.root / "missing folder", self.base]:
                with self.subTest(folder=target.name), self.assertRaises(REJECTED):
                    make_report(target, data, html)


if __name__ == "__main__":
    unittest.main()
