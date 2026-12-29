"""Read-only page-local check against a public folder project's PCB.

From a trusted PinProof checkout, use Python -I -S -B with this script and
one project directory. Only aggregate counts and hashes go to stdout. No
network operations, path output, source writes or cross-page inference.
"""

import argparse
from collections import Counter, defaultdict
import ctypes
import hashlib
import json
import os
from pathlib import Path
import sys


sys.dont_write_bytecode = True


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pinproof.padnet import Rejected, fingerprint, inputs, reference, require


def idle():
    if os.name == "nt":
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.GetCurrentProcess.restype = ctypes.c_void_p
        me = ctypes.c_void_p(k.GetCurrentProcess())
        mask, available = ctypes.c_size_t(), ctypes.c_size_t()
        require(k.SetPriorityClass(me, 0x40)
                and k.GetProcessAffinityMask(me, ctypes.byref(mask), ctypes.byref(available))
                and k.SetProcessAffinityMask(me, ctypes.c_size_t(mask.value & -mask.value)),
                "cannot select idle single-core execution")


def run(root):
    checkout = Path.cwd().resolve()
    require((checkout / "pinproof" / "reader.py").is_file() and not checkout.is_relative_to(root),
            "run from a trusted PinProof checkout separate from the sample")
    from pinproof.reader import sheet_file
    from pinproof.model import Circuit
    from pinproof.connect import connect

    manifest, board, bid, pages = inputs(root)
    sources = [manifest, board, *pages]
    before = fingerprint(sources)
    pins, count, physical = reference(board, bid)
    seen, by_name, totals = set(), Counter(), Counter()
    for page, uid in pages.items():
        actual, sheet = sheet_file(page)
        require(actual == uid, "sheet identity mismatch")
        nl = connect(Circuit("local", (sheet,), False))
        keys = {key: (pin.ref, pin.number) for key, pin in nl.pins.items()}
        expected, observed, used = defaultdict(set), set(), set()
        require(len(keys) == len(sheet.pins), "missing or duplicate sheet pin")
        for net in nl.nets:
            group = set()
            for key in net.pins:
                pin = keys[key]
                require(pin in pins and pin not in seen, "unknown or repeated schematic pin")
                seen.add(pin)
                group.add(pin)
                name = pins[pin]
                expected[("net", name) if name else ("isolated", pin)].add(pin)
                if name:
                    used.add(name)
                if net.name == name:
                    totals["explicit_name_pins" if name else "both_empty_pins"] += 1
                else:
                    require(not net.name and name.startswith("$"), "net name mismatch")
                    totals["unlabeled_pins_with_dollar_pcb_name"] += 1
            require(group, "empty schematic group")
            observed.add(frozenset(group))
        require(sum(map(len, observed)) == len(keys) and len(observed) == len(nl.nets),
                "incomplete schematic partition")
        require(observed == set(map(frozenset, expected.values())), "page partition mismatch")
        by_name.update(used)
        totals["matched_pages"] += 1
        totals["matched_page_groups"] += len(observed)
        totals["page_pin_pairs_covered"] += len(keys) * (len(keys) - 1) // 2
    extra = pins.keys() - seen
    require(all(not pins[pin] for pin in extra), "PCB-only assigned pin")
    require({ref for ref, _ in pins} == {ref for ref, _ in seen}, "component coverage mismatch")
    require(before == fingerprint(sources), "source files changed")
    return {"result": "match", "scope": "page-local", "cross_page_checked": False,
            "inputs_unchanged": True, "source_set_sha256": before,
            "reader_sha256": hashlib.sha256((checkout / "pinproof/reader.py").read_bytes()).hexdigest(),
            "manifest_pages": len(pages), "board_components": count, "verified_physical_pads": physical,
            "pcb_logical_pins": len(pins), "pcb_only_empty_pins": len(extra),
            "pcb_names_seen_on_multiple_pages": sum(n > 1 for n in by_name.values()),
            "schematic_pins": len(seen), **totals}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    args = parser.parse_args()
    try:
        idle()
        report = run(args.project.resolve(strict=True))
    except (Rejected, ValueError, KeyError, TypeError, OSError, ArithmeticError,
            AttributeError, RecursionError, ImportError) as exc:
        # Do not print a parser exception with source contents, names or paths.
        reason = str(exc) if isinstance(exc, Rejected) else type(exc).__name__
        print(json.dumps({"result": "rejected", "reason": reason}))
        sys.exit(2)
    print(json.dumps(report, indent=2))
