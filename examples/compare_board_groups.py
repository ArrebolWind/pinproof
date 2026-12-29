"""Measure four label/mark hypotheses against one PCB, without inferring port scope.

Use an unchanged flat public sample. Run from a trusted source directory with
python -I -S -B examples/compare_board_groups.py <project-folder>.
No paths, designators, part numbers or net labels are printed.
"""

from collections import Counter, defaultdict
from dataclasses import replace
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from examples.verify_public_project import Rejected, fingerprint, idle, inputs, reference, require
from pinproof.connect import connect
from pinproof.model import Circuit
from pinproof.reader import sheet_file


def partition(nl, pads):
    """Use full pin identities, with labels measured separately from membership."""
    groups = set()
    evidence = Counter()
    for net in nl.nets:
        pins = [nl.pins[key] for key in net.pins]
        members = frozenset((p.ref, p.number) for p in pins)
        require(members and len(members) == len(pins) and members not in groups, "ambiguous group")
        groups.add(members)
        for contact in members:
            if net.name:
                evidence["named_contacts"] += 1
                if pads[contact] != net.name:
                    evidence["name_disagreements"] += 1
            elif pads[contact] and not pads[contact].startswith("$"):
                evidence["name_disagreements"] += 1
        if len({p.at.sheet for p in pins}) > 1:
            require(net.name, "unexpected anonymous shared net")
            evidence["multi_page_groups"] += 1
            evidence["multi_page_contacts"] += len(pins)
    require(sum(map(len, groups)) == len(nl.pins), "incomplete partition")
    return groups, evidence


def pcb_groups(names):
    groups = defaultdict(set)
    for contact, name in names.items():
        groups[("name", name) if name else ("isolated", contact)].add(contact)
    return set(map(frozenset, groups.values()))


def differences(observed, target):
    return {"pcb_only_groups": len(target - observed),
            "schematic_only_groups": len(observed - target)}


def compare(root):
    require(not ROOT.is_relative_to(root), "select a sample outside the code directory")
    manifest, board, board_id, pages = inputs(root)
    sources = (manifest, board, *pages)
    before = fingerprint(sources)
    original, seen = [], set()
    for path, uid in pages.items():
        actual, data = sheet_file(path)
        require(actual == uid, "sheet identity mismatch")
        for pin in data.pins:
            key = pin.ref, pin.number
            require(key not in seen, "duplicate schematic terminal")
            seen.add(key)
        original.append(data)
    # Removing the marks is an ablation experiment. It may break a perfectly
    # valid design relying on those marks. It is never a diagnosis or a fix.
    wires = tuple(replace(sheet, flags=()) for sheet in original)
    hypotheses = [
        ("page_local", wires, False),
        ("same_wire_name", wires, True),
        ("page_with_marks", tuple(original), False),
        ("shared_with_marks", tuple(original), True),
    ]
    pads, count, physical = reference(board, board_id)
    require(seen <= pads.keys(), "schematic pin missing from board")
    require(all(not pads[p] for p in pads.keys() - seen), "PCB-only assigned contact")
    require({r for r, _ in pads} == {r for r, _ in seen}, "missing component identity")
    target = pcb_groups({key: pads[key] for key in seen})
    checks = {}
    for tag, sample, shared in hypotheses:
        nl = connect(Circuit("hypothesis", sample, shared))
        observed, info = partition(nl, pads)
        checks[tag] = {
            "cross_page_by_name":shared, "include_ports_and_flags":sample is not wires,
            "group_count":len(observed), **differences(observed, target),
            **{k:info[k] for k in ("named_contacts", "name_disagreements",
                                   "multi_page_groups", "multi_page_contacts")},
            "same_members_and_names":observed == target and not info["name_disagreements"],
        }
    require(fingerprint(sources) == before, "inputs changed")
    return {
        "scope":"name-and-mark-hypotheses-only", "port_scope_inferred":False,
        "logical_terminals":len(seen), "verified_physical_pads":physical,
        "board_components":count, "pcb_only_unassigned_contacts":len(pads) - len(seen),
        "pages":len(pages), "pcb_reference_groups":len(target),
        "inputs_unchanged":True, "source_set_sha256":before, "hypotheses":checks,
    }


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    try:
        idle()
        output = compare(parser.parse_args().project.resolve(strict=True))
    except (Rejected, ValueError, TypeError, KeyError, AttributeError,
            ArithmeticError, RecursionError, OSError) as exc:
        print(json.dumps({"result":"inconclusive", "reason":str(exc) if isinstance(exc, Rejected)
                          else type(exc).__name__}))
        sys.exit(2)
    print(json.dumps(output, indent=2))
    # Success means that at least one explicit hypothesis fits this PCB only.
    sys.exit(0 if any(h["same_members_and_names"] for h in output["hypotheses"].values()) else 1)
