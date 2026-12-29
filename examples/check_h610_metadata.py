"""Read the documented public H610 fixture, edit only parsed records in RAM.

Run from a trusted checkout with python -I -S -B examples/check_h610_metadata.py
../H610-eprj3. No source file is written, executed or uploaded.
"""
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from examples.verify_public_project import fingerprint, inputs, require, idle, Rejected, reference
from examples.compare_board_groups import partition, pcb_groups, differences
from pinproof.audit import audit
from pinproof.connect import connect
from pinproof.model import Circuit
from pinproof.reader import records, decode_sheet, sheet_file
from pinproof.intent import baseline_id

SNAPSHOT = "43ceaf23b987bd88871ed739da8fa10f3b5f5b3b3864338c151f9311514cc758"


def pins_for(data, name):
    _, sheet = decode_sheet(name, data)
    return connect(Circuit("sample", (sheet,), False))


def run(root):
    manifest, board, bid, pages = inputs(root)
    files = (manifest, board, *pages)
    require(fingerprint(files) == SNAPSHOT, "different sample")
    fields, selection = [], {"EC116", "YR112", "LL1"}
    ablation, changes = [], []
    for path, uid in pages.items():
        name = path.stem
        if name not in {"P20 SATA", "P17 RJ45LAN", "P8 PCHSTRAP"}:
            actual, sheet = sheet_file(path)
            require(actual == uid, "sheet identity")
            ablation.append(sheet)
            continue
        with path.open(encoding="utf-8-sig") as f:
            data = records(f)
        old = pins_for(data, name)
        ablation.append(old.circuit.sheets[0])
        values = {(p.ref, p.value, p.part, p.mpn) for p in old.pins.values() if p.ref in selection}
        require(len(values) == 1, "unexpected component count")
        ref, value, part, mpn = values.pop()
        fields.append(dict(ref=ref, value=value, supplier=part, manufacturer=mpn))
        if ref != "EC116":
            expected = {"LL1":"4.7uH/NC", "YR112":"4.7kΩ/NC"}
            require(not part and value == expected[ref], "instance override not preserved")
            continue
        require((value,part,mpn)==("220nF","C16772","CL05B224KO5NNNC"), "missing fallback")
        actual = data["SCH_PAGE",uid]
        attrs = [b for (typ,_),b in actual.items() if typ == "ATTR"]
        host, = [b["parentId"] for b in attrs if b.get("key")=="Designator" and b["value"]==ref]
        device, = [b["value"] for b in attrs if b.get("parentId")==host and b["key"]=="Device"]
        defaults = data["DEVICE",device]["META","META"]["attributes"]
        for key in ("Supplier Part","Manufacturer Part","Value"):
            original = defaults[key]
            defaults[key] = original+"-simulation"
            try:
                new = pins_for(data, name)
                findings = audit(old, new)
                require(bool(findings) and all(f.code=="part" and f.blocking for f in findings),
                        "unexpected model finding")
                require(old.nets==new.nets and baseline_id(old)!=baseline_id(new), "scope drift")
                refs = {new.pins[k].ref for f in findings for k in f.pins}
                require(ref in refs, "expected designator missed")
                changes.append(dict(source="in-memory device default",field=key,
                                    affected_designators=len(refs), key_witness_found=True,
                                    connectivity_unchanged=True, baseline_invalidated=True))
            finally:
                defaults[key] = original

    from dataclasses import replace
    flat = connect(Circuit("label-hypothesis",tuple(replace(s,flags=()) for s in ablation),True))
    pads, _, _ = reference(board,bid)
    viewed={ (pin.ref,pin.number) for pin in flat.pins.values() }
    observed, _ = partition(flat,pads)
    target=pcb_groups({k:pads[k] for k in viewed})
    require(observed==target, "bad initial partition")
    witness=("CPU1","K26")
    group=next(item for item in target if witness in item)
    require(group == frozenset({witness,("MR107","1"),("MR111","2")}), "wrong witness")
    # Change only the reference partition. Leave the measured schematic untouched.
    edited = (target-{group}) | {group-{witness},frozenset({witness})}
    delta = differences(observed,edited)
    require((delta["pcb_only_groups"],delta["schematic_only_groups"])==(2,1),"missed split")
    require(fingerprint(files) == SNAPSHOT and len(fields)==len(changes)==3, "incomplete check")
    return dict(input_unchanged=True, source_set_sha256=SNAPSHOT,
                public_examples=sorted(fields,key=lambda item:item["ref"]),
                synthetic_device_edits=changes,
                synthetic_pcb_split={"contact":"CPU1.K26", **delta})


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    try:
        idle()
        result=run(parser.parse_args().folder.resolve(strict=True))
    except (ArithmeticError, ValueError, TypeError, KeyError, AttributeError,
            OSError, StopIteration, RecursionError) as exc:
        print(json.dumps({"error":str(exc) if isinstance(exc,Rejected) else type(exc).__name__}))
        sys.exit(2)
    print(json.dumps(result, ensure_ascii=False, indent=2))
