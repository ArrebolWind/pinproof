"""Exercise real Tk controls with all dialogs and browser launches mocked."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

try:
    import tkinter as tk
except ImportError:
    tk = None

from pinproof.desktop_core import demo_files


@unittest.skipIf(tk is None, "Tk is not installed")
class DesktopControls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from pinproof.desktop import App
        from pinproof.self_check import wait_ready
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest(str(exc)) from exc
        root.withdraw()
        cls.app = App(root)
        cls.wait = staticmethod(wait_ready)
        cls.addClassCleanup(cls.app.close)

    def setUp(self):
        self.app.clear()
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.old, self.new, self.plan = demo_files(self.folder)
        self.fixed = demo_files(self.folder, fixed=True)[1]
        self.open = self.mock("open_page", None)
        self.file = self.mock("filedialog.askopenfilename", "")
        self.destination = self.mock("filedialog.askdirectory", "")

    def mock(self, name, value):
        hook = patch("pinproof.desktop." + name, return_value=value)
        self.addCleanup(hook.stop)
        return hook.start()

    def choose(self, index, path):
        self.file.return_value = str(path) if path else ""
        self.app.pickers[index].invoke()

    def review(self):
        self.assertEqual(self.app.run.cget("state"), "normal")
        self.app.run.invoke()
        self.wait(self.app)
        self.assertEqual(self.app.root.state(), "withdrawn")
        return self.app.result

    def test_board_tab_keeps_compare_paths_and_invalidates_reports(self):
        from examples.board_demo import build
        temp = self.folder / "pcb-demo"
        build(temp)
        a = self.app
        self.addCleanup(a.mode, False)
        self.choose(0, self.old)
        self.choose(1, self.new)
        self.choose(2, self.plan)
        self.review()
        a.board_tab.invoke()
        self.assertTrue(a.board_mode)
        self.assertIsNone(a.result)
        self.assertEqual(a.run.cget("state"), "disabled")
        self.file.return_value = str(temp / "stale/lamp.eprj3")
        a.board_picker.invoke()
        result = self.review()
        self.assertEqual(result.data["issues"][0]["kind"], "name")
        self.destination.return_value = str(temp / "stale")
        a.export.invoke()
        self.open.assert_not_called()
        self.destination.return_value = str(self.folder)
        a.export.invoke()
        self.assertEqual(a.page.read_text("utf-8"), result.html)
        a.compare_tab.invoke()
        self.assertEqual(a.paths, [self.old, self.new, self.plan])
        self.assertFalse(a.board_mode)
        self.assertIsNone(a.page)
        self.assertIsNone(a.result)
        a.board_tab.invoke()
        self.assertEqual(a.board_path.name, "lamp.eprj3")
        a.reset.invoke()
        self.assertIsNone(a.board_path)
        a.compare_tab.invoke()
        self.assertIn("TP2.1", self.review().html)

    def test_select_review_cancel_export_reopen_and_repair(self):
        a = self.app
        self.choose(0, self.old)
        self.assertEqual(a.run.cget("state"), "disabled")
        self.choose(1, self.new)
        self.choose(2, self.plan)
        result = self.review()
        self.assertEqual(result.title, "2 项待复核")
        self.assertIn("R1  1k → 10k", result.detail)
        self.assertIn("TP2.1  OUT → 无名网", result.detail)
        self.choose(1, None)
        a.export.invoke()
        self.assertIs(result, a.result)
        self.open.assert_not_called()
        self.destination.return_value = str(self.folder)
        a.export.invoke()
        page = a.page
        self.open.assert_called_once_with(page)
        self.assertEqual(page.read_bytes(), result.html.encode())
        self.assertEqual(json.loads(page.with_suffix(".json").read_bytes())["status"], "review")
        a.export.invoke()
        self.assertEqual(self.destination.call_count, 2)
        self.assertEqual(self.open.call_count, 2)
        self.choose(1, self.fixed)
        self.assertIsNone(a.result)
        self.assertIsNone(a.page)
        self.assertEqual(a.export.cget("state"), "disabled")
        self.assertEqual(self.review().data["status"], "pass")
        self.assertTrue(page.is_file())

    def test_demo_never_persists_after_editing_invalid_selection(self):
        a = self.app
        self.choose(0, self.folder / "missing.eprj3")
        self.assertTrue(a.invalid)
        a.fixed.invoke()
        self.wait(a)
        self.assertTrue(a.demo)
        self.assertIn("合成示例", a.head.cget("text"))
        self.choose(2, self.plan)
        self.assertFalse(a.demo)
        self.assertIsNone(a.result)
        self.assertEqual(a.head.cget("text"), "请检查所选文件")
        self.assertEqual(a.export.cget("state"), "disabled")
        self.assertEqual(a.run.cget("state"), "disabled")

    def test_replacing_baseline_clears_plan_stale_plan_does_not_pass(self):
        a = self.app
        self.choose(0, self.old)
        self.choose(1, self.new)
        self.choose(2, self.plan)
        self.choose(0, self.fixed)
        self.assertIsNone(a.paths[2])
        self.choose(2, self.plan)
        self.assertIsNone(self.review())
        self.assertIn("与基准不一致", a.message.cget("text"))
        self.assertEqual(a.export.cget("state"), "disabled")

    def test_strict_setting_only_applies_without_a_plan(self):
        a = self.app
        self.choose(0, self.old)
        self.choose(1, self.fixed)
        self.assertEqual(self.review().data["status"], "pass")
        a.check.invoke()
        self.assertIsNone(a.result)
        self.assertEqual(self.review().data["status"], "review")
        self.choose(2, self.plan)
        self.assertFalse(a.check.winfo_manager())
        self.assertEqual(self.review().data["status"], "pass")
        a.clear_plan.invoke()
        self.assertEqual(a.check.winfo_manager(), "pack")
        self.assertEqual(self.review().data["status"], "review")

    def test_planner_uses_a_new_folder_outside_original(self):
        a = self.app
        self.choose(0, self.old)
        self.destination.return_value = str(self.old.parent / "sch")
        a.editor.invoke()
        self.assertIsNone(a.page)
        self.open.assert_not_called()
        self.assertIn("工程目录以外", a.head.cget("text"))
        self.destination.return_value = str(self.folder)
        a.editor.invoke()
        self.wait(a)
        self.open.assert_called_once_with(a.page)
        self.assertEqual(a.page.name, "plan.html")
        self.assertIn("LED_A", a.page.read_text("utf-8"))
        self.choose(1, self.new)
        self.assertIsNone(a.page)

    def test_multiple_schematics_force_a_deliberate_selection(self):
        a = self.app
        for index, path in enumerate([self.old, self.new]):
            manifest = json.loads(path.read_bytes())
            manifest["profile"]["schematics"]["unused"] = {"name": "Other"}
            path.write_text(json.dumps(manifest), encoding="utf-8")
            self.choose(index, path)
        self.assertEqual(a.names.get(), "")
        self.assertEqual(a.run.cget("state"), "disabled")
        self.assertEqual(a.editor.cget("state"), "disabled")
        a.combo.set("Status")
        a.combo.event_generate("<<ComboboxSelected>>")
        self.assertEqual(self.review().data["status"], "review")
        a.combo.set("Other")
        a.combo.event_generate("<<ComboboxSelected>>")
        self.assertIsNone(a.result)
        self.assertIsNone(self.review())

    def test_same_file_error_replaces_demo(self):
        a = self.app
        self.choose(0, self.old)
        self.choose(1, self.old)
        a.fixed.invoke()
        self.wait(a)
        self.assertIsNone(self.review())
        self.assertIn("同一文件", a.message.cget("text"))
        self.assertEqual(a.export.cget("state"), "disabled")

    def test_saved_report_survives_a_browser_error(self):
        a = self.app
        self.choose(0, self.old)
        self.choose(1, self.fixed)
        self.review()
        self.destination.return_value = str(self.folder)
        self.open.side_effect = OSError("no browser")
        a.export.invoke()
        self.assertTrue(a.page.is_file())
        self.assertIn("手动打开", a.head.cget("text"))
        self.open.side_effect = None
        a.export.invoke()
        self.destination.assert_called_once()
        self.assertEqual(self.open.call_count, 2)

    def test_sheet_report_stays_outside_the_project(self):
        a = self.app
        for index, path in enumerate((self.old, self.new)):
            self.choose(index, path.parent / "sch" / "Status" / "P1.esch2")
        self.review()
        self.destination.return_value = str(self.new.parent / "sch" / "Status")
        a.export.invoke()
        self.assertIsNone(a.page)
        self.open.assert_not_called()
        self.assertIn("工程目录以外", a.head.cget("text"))

    def test_failed_html_export_leaves_no_partial_report(self):
        a = self.app
        self.choose(0, self.old)
        self.choose(1, self.new)
        self.review()
        self.destination.return_value = str(self.folder)
        before = set(self.folder.iterdir())
        from pinproof.desktop_core import new_text

        def refuse_page(path, text):
            if path.suffix == ".html":
                raise OSError("simulated write error")
            new_text(path, text)

        with patch("pinproof.desktop_core.new_text", side_effect=refuse_page):
            a.export.invoke()
        self.assertEqual(before, set(self.folder.iterdir()))
        self.assertEqual(a.head.cget("text"), "未能保存报告")
        self.assertIsNone(a.page)
        self.open.assert_not_called()
