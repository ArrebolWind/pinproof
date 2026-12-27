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


class Rejected(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise Rejected(reason)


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


def unique(pairs):
    result = dict(pairs)
    require(len(pairs) == len(result), "duplicate JSON field")
    return result


def invalid(_):
    raise Rejected("invalid numeric literal")


def read_json(value):
    return json.loads(value, object_pairs_hook=unique, parse_constant=invalid)


def field(s):
    require(isinstance(s, str) and s.strip() and s.isprintable(), "missing string field")
    return s


def filename(s):
    require(field(s) not in (".", "..") and not any(c in s for c in "/\\:"), "unsafe filename")
    return s


def inside(root, path):
    path = path.resolve(strict=True)
    require(path.is_file() and path.is_relative_to(root), "invalid project file")
    return path


def fingerprint(paths):
    result = hashlib.sha256()
    for path in paths:
        result.update(hashlib.sha256(path.read_bytes()).digest())
    return result.hexdigest()


def inputs(root):
    manifests = list(root.glob("*.eprj3"))
    require(len(manifests) == 1, "expected one manifest")
    manifest = inside(root, manifests[0])
    raw = manifest.read_bytes()
    doc = read_json(raw.decode("utf-8-sig"))
    profile = doc["profile"]
    require(doc["format"] == "folder" and not doc.get("cbb_project")
            and not profile.get("blockSymbols"), "expected a flat folder project")
    require(len(profile["schematics"]) == len(profile["pcbs"]) == 1,
            "expected one schematic and one board file")
    (sid, sch), = profile["schematics"].items()
    (bid, pcb), = profile["pcbs"].items()
    require(sch["uuid"] == sid and pcb["uuid"] == bid
            and field(sch["board"]) == pcb["board"] and pcb["board"] in profile["boards"],
            "schematic and PCB pairing is ambiguous")
    board = inside(root, root / "pcb" / (filename(pcb["title"]) + ".epcb2"))
    folder = root / "sch" / filename(sch["name"])
    pages = {}
    for uid, sheet in sorted(profile["sheets"].items()):
        require(sheet["schematic_uuid"] == sid and sheet["uuid"] == uid, "bad sheet reference")
        path = inside(root, folder / (filename(sheet["title"]) + ".esch2"))
        require(path not in pages, "duplicate sheet path")
        pages[path] = uid
    require(pages, "empty schematic")
    require(raw == manifest.read_bytes(), "manifest changed")
    return manifest, board, bid, pages


def pcb_rows(path, board_id):
    """Independent PCB stream decoder for unambiguous, unrevised fixtures."""
    selected = {("FOOTPRINT", "PAD"), ("DEVICE", "META"), ("PCB", "COMPONENT"),
                ("PCB", "ATTR"), ("PCB", "PAD_NET")}
    docs, seen = set(), set()
    doc = uid = None
    with path.open(encoding="utf-8-sig") as source:
        for line in source:
            if not line.strip():
                continue
            left, right = line.strip().split("||", 1)
            require(right.strip(), "truncated board record")
            head = read_json(left)
            kind = field(head["type"])
            require(kind != "DELETE_DOC", "board contains document deletions")
            value = right.removesuffix("|")
            if kind in ("DOCHEAD", "DOCTYPE"):
                header = read_json(value)
                doc, uid = field(header["docType"]), field(header["uuid"])
                require((doc, uid) not in docs, "repeated board document")
                require(doc != "PCB" or uid == board_id, "unexpected board identity")
                docs.add((doc, uid))
                continue
            require(doc is not None, "missing board document header")
            if (doc, kind) not in selected:
                continue
            key = doc, uid, kind, field(head["id"])
            require(key not in seen, "board contains revisions")
            seen.add(key)
            require(value not in ("", '""'), "board contains tombstones in reference data")
            data = read_json(value)
            require(isinstance(data, dict), "invalid board record")
            yield (*key, data)
    require(("PCB", board_id) in docs, "board document absent")


def reference(path, board_id):
    components, defaults = set(), {}
    attrs, footprints = defaultdict(dict), defaultdict(dict)
    mapping = {}
    for doc, uid, kind, eid, body in pcb_rows(path, board_id):
        if doc == "FOOTPRINT":
            footprints[uid][eid] = body["num"]
        elif doc == "DEVICE":
            require(eid == "META", "unexpected device metadata")
            defaults[uid] = body["attributes"].get("Footprint")
        elif kind == "COMPONENT":
            require(body.get("pinSwap", False) is False, "pin swapping not supported")
            components.add(eid)
        elif kind == "ATTR" and body["key"] in ("Designator", "Footprint", "Device"):
            target = attrs[field(body["parentId"])]
            require(body["key"] not in target, "duplicate board attribute")
            target[body["key"]] = field(body["value"])
        elif kind == "PAD_NET":
            row = read_json(eid)
            require(isinstance(row, list) and len(row) == 4 and row[0] == kind,
                    "expected four-field PAD_NET")
            key = tuple(field(x) for x in row[1:])
            net = body["padNet"]
            require(isinstance(net, str) and (not net or field(net)), "invalid net name")
            require(key not in mapping, "duplicate physical pad")
            mapping[key] = net
    require(components and components == set(attrs), "board attribute coverage mismatch")
    refs = {host: a["Designator"] for host, a in attrs.items()}
    require(len(refs) == len(set(refs.values())), "reused board designator")
    pins, physical = {}, len(mapping)
    for host, a in attrs.items():
        # Instance footprint overrides the default. Resolve missing attributes
        # only from this file and verify every pad number and local pad ID.
        fid = field(a.get("Footprint", defaults.get(a.get("Device"))))
        require(footprints.get(fid), "unresolved board footprint")
        for local, number in footprints[fid].items():
            key = host, field(number), local
            require(key in mapping, "missing or conflicting footprint pad")
            net = mapping.pop(key)
            pin = refs[host], number
            require(pins.setdefault(pin, net) == net, "same logical pin on different nets")
    require(not mapping, "unmatched PAD_NET rows")
    return pins, len(components), physical


def run(root):
    checkout = Path.cwd().resolve()
    require((checkout / "pinproof" / "reader.py").is_file() and not checkout.is_relative_to(root),
            "run from a trusted PinProof checkout separate from the sample")
    sys.path.insert(0, str(checkout))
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
