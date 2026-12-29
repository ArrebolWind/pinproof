"""Synthetic page-local SCH/PCB records for the lamp, not editor-ready projects.

Run python -I -S -B examples/board_demo.py <new-folder> from the checkout.
Only the PCB net assignments change between cases.
"""

import argparse
from pathlib import Path
import sys

if __package__:
    from .generate import dump, fixture
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from generate import dump, fixture


CASES = ("synced", "stale", "swap", "detached")
PROFILE = {
    "boards": {"board": {"uuid": "board", "name": "Lamp"}},
    "schematics": {"schem": {"uuid": "schem", "board": "board", "name": "Status"}},
    "sheets": {"page": {"uuid": "page", "schematic_uuid": "schem", "title": "P1"}},
    "pcbs": {"layout": {"uuid": "layout", "board": "board", "title": "lamp"}},
}
# Physical pads in local ID order. J1.2 has two separate pads on GND.
PADS = {"split": ("1", "2", "2"), "pair": ("1", "2"), "probe": ("1",)}


def board_text(case: str) -> str:
    """List intended nets by pin number independently of the SCH reader."""
    if case not in CASES:
        raise ValueError(case)
    anode = "LED_A" if case == "stale" else "LED_IN"
    parts = {
        "J1": ("split", ("VIN", "GND")),
        "J2": ("pair", ("OUT", "GND")),
        "R1": ("pair", ("VIN", anode)),
        "D1": ("pair", ("OUT", anode) if case == "swap" else (anode, "OUT")),
        "TP1": ("probe", (anode,)),
        "TP2": ("probe", ("" if case == "detached" else "OUT",)),
    }
    rows = []

    def emit(kind, eid=None, **body):
        head = {"type": kind, "ticket": len(rows) + 1}
        if eid is not None:
            head["id"] = eid
        rows.append(dump(head) + "||" + dump(body) + "|")

    for footprint, numbers in PADS.items():
        emit("DOCHEAD", docType="FOOTPRINT", uuid=footprint)
        for local, number in enumerate(numbers, 1):
            emit("PAD", f"pad{local}", num=number)

    emit("DOCHEAD", docType="PCB", uuid="layout")
    for ref, (footprint, names) in parts.items():
        host = "pcb-" + ref
        emit("COMPONENT", host, pinSwap=False)
        for key, value in (("Designator", ref), ("Footprint", footprint)):
            emit("ATTR", host + ":" + key, parentId=host, key=key, value=value)
        for local, number in enumerate(PADS[footprint], 1):
            eid = dump(["PAD_NET", host, number, f"pad{local}"])
            emit("PAD_NET", eid, padNet=names[int(number) - 1])
    return "\n".join(rows)


def build(folder: Path) -> None:
    """Refuse existing destinations, including empty ones."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    manifest = dump({"name": "Lamp", "format": "folder", "profile": PROFILE})
    page = fixture("rename")
    for case in CASES:
        root = folder / case
        sheet = root / "sch" / "Status" / "P1.esch2"
        board = root / "pcb" / "lamp.epcb2"
        sheet.parent.mkdir(parents=True)
        board.parent.mkdir()
        (root / "lamp.eprj3").write_text(manifest, encoding="utf-8")
        sheet.write_text(page, encoding="utf-8")
        board.write_text(board_text(case), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    build(parser.parse_args().folder)
