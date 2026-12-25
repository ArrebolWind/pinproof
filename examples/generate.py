"""Build transparent parser fixtures, never write into an existing EDA project.

These small inputs carry the connectivity records needed by PinProof. They
are NOT editor-ready projects. No graphical art or vendor data is included.
"""

from pathlib import Path
import argparse
import json


CASES = ("base", "reverse", "open", "merge", "rename", "mixed", "repair", "unsupported")


def dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def fixture(case):
    if case not in CASES:
        raise ValueError(case)
    log = []

    def write(kind, eid, body, ticket=None):
        h = {"type": kind, "ticket": ticket if ticket else len(log) + 1}
        if eid:
            h["id"] = eid
        log.append(dump(h) + "||" + ("" if body is None else dump(body)) + "|")

    def doc(name, kind):
        write("DOCHEAD", "", {"docType": kind, "uuid": name, "client": "demo"})

    def attr(host, key, value):
        write("ATTR", host + ":" + key, {"parentId": host, "key": key, "value": value})

    symbols = {
        "socket": [(0, 40, "1"), (0, -40, "2")],
        "res": [(-20, 0, "1"), (20, 0, "2")],
        "led": [(-20, 0, "A"), (20, 0, "K")],
        "probe": [(0, 0, "1")],
    }
    for sid, pads in symbols.items():
        doc(sid, "SYMBOL")
        write("META", "META", {"docType": 2})
        write("PART", "body", {"title": sid})
        for i, (x, y, name) in enumerate(pads, 1):
            pin = f"pin{i}"
            write("PIN", pin, {"partId": "body", "x": x, "y": y, "yAxisDirection": "up"})
            attr(pin, "Pin Name", name)
            attr(pin, "Pin Number", str(i))

    doc("page", "SCH_PAGE")
    write("META", "META", {"title": "P1"})

    def component(ref, symbol, x, y, angle=0):
        write("COMPONENT", ref, {"x": x, "y": y, "rotation": angle, "isMirror": False,
                                "partId": "body", "yAxisDirection": "up"})
        attr(ref, "Designator", ref)
        attr(ref, "Symbol", symbol)

    component("J1", "socket", 10, 20)
    component("J2", "socket", 260, 20)
    component("R1", "res", 70, 60)
    attr("R1", "Value", "1k")
    component("D1", "led", 180, 60, 180 if case in {"reverse", "mixed", "repair"} else 0)
    component("TP1", "probe", 120, 20)
    component("TP2", "probe", 230, 20)
    if case == "repair":
        component("D1", "led", 180, 60, 0)
        # A discarded operation remains in the history.
        write("WIRE", "discard", {"zIndex": 5})
        write("WIRE", "discard", None)

    def wire(label, section, *lines):
        write("WIRE", section, {"zIndex": 1})
        attr(section, "NET", label)
        for index, (ax, ay, bx, by) in enumerate(lines):
            write("LINE", f"{section}-{index}",
                  {"lineGroup": section, "startX": ax, "startY": ay, "endX": bx,
                   "endY": by, "yAxisDirection": "up"})

    wire("VIN", "rail", (10, 60, 50, 60))
    wire("LED_IN" if case == "rename" else "LED_A", "anode", (90, 60, 160, 60), (120, 20, 120, 60))
    wire("LED_A" if case == "merge" else "OUT", "out", (200, 60, 260, 60),
         (230, 24 if case in {"open", "mixed"} else 20, 230, 60))
    wire("GND", "return", (10, -20, 260, -20))
    if case == "unsupported":
        write("BUS", "bus1", {})
    return "\n".join(log)


def build(folder):
    """Create a fresh directory so no normal run can overwrite a source project."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    for case in CASES:
        root = folder / case
        data = root / "sch" / "Status"
        data.mkdir(parents=True)
        manifest = {"name": case, "format": "folder", "profile": {
            "schematics": {"schem": {"name": "Status"}},
            "sheets": {"page": {"title": "P1", "schematic_uuid": "schem"}},
        }}
        (root / "lamp.eprj3").write_text(dump(manifest), encoding="utf-8")
        (data / "P1.esch2").write_text(fixture(case), encoding="utf-8")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="生成独立、可审阅的连接记录测试样例")
    p.add_argument("folder", nargs="?", default="out/examples")
    args = p.parse_args()
    build(args.folder)
    print(f"{len(CASES)} fixtures → {args.folder}")
