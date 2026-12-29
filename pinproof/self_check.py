"""Exercise bundled Python, Tcl/Tk, resources and analysis without showing a window."""
import json
from pathlib import Path
import tempfile
import time

from .desktop import App, tk
from .desktop_core import demo_files, make_report, plan_page


def require(value):
    if not value:
        raise RuntimeError("PinProof self-check failed")


def wait_ready(app, seconds=15):
    end = time.monotonic() + seconds
    while app.busy and time.monotonic() < end:
        app.root.update()
        time.sleep(0.01)
    require(not app.busy)


def smoke():
    root = tk.Tk(className="PinProof")
    root.withdraw()
    app = App(root)
    try:
        with tempfile.TemporaryDirectory(prefix="PinProof-check-") as tmp:
            folder = Path(tmp)
            old, new, plan = demo_files(folder)
            require("LED_A" in plan_page(old))
            for slot, file in enumerate((old, new, plan)):
                app.set_path(slot, file)
            app.run.invoke()
            wait_ready(app)
            result = app.result
            require(result and result.title == "2 项待复核")
            require(result.data["status"] == "review" and "3 条记录 · 2 项待复核" in result.html)
            require(all(key in result.html for key in ("TP2.1", "R1.1", "R1.2", "LED_IN")))
            page = make_report(folder, result.data, result.html)
            require(page.read_text("utf-8") == result.html)
            require(len(json.loads(page.with_suffix(".json").read_text("utf-8"))["intent"]["unexpected"]) == 3)
            app.set_path(1, demo_files(folder, fixed=True)[1])
            require(app.result is None)
            app.run.invoke()
            wait_ready(app)
            require(app.result and app.result.data["status"] == "pass")
            app.clear()
            for button, expected in ((app.example, "review"), (app.fixed, "pass")):
                button.invoke()
                wait_ready(app)
                require(app.demo and app.result and app.result.data["status"] == expected)
            app.board_tab.invoke()
            require(app.board_mode and app.run.cget("state") == "disabled")
            for button, expected in ((app.example, "review"), (app.fixed, "pass")):
                button.invoke()
                wait_ready(app)
                require(app.demo and app.result and app.result.data["status"] == expected)
                require(app.result.data["scope"] == "page-local" and "核对条件" in app.result.html)
            app.compare_tab.invoke()
            require(not app.board_mode and not app.result)
            require(root.state() == "withdrawn")
    finally:
        app.close()
