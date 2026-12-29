"""Cross-check named pins with a normalized, independently prepared pin table."""

from dataclasses import dataclass
from pathlib import Path

from .model import FormatError
from .reader import decode, nonempty


@dataclass(frozen=True)
class ReferencePin:
    ref: str
    number: str
    name: str
    part: str | None
    mpn: str | None


def load_reference(path):
    data = decode(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("rows"), list) or not data["rows"]:
        raise FormatError("对照表须包含非空 rows 数组")
    if data.keys() - {"rows"}:
        raise FormatError("对照表顶层仅支持 rows")
    assigned = {}
    for row in data["rows"]:
        if not isinstance(row, dict) or not isinstance(row.get("pins"), list) or not row["pins"]:
            raise FormatError("对照表每行须包含非空 pins 数组")
        ref = nonempty(row.get("ref"), "对照位号")
        if row.keys() - {"ref", "pins", "lcsc", "mpn"}:
            raise FormatError(f"{ref} 对照字段仅支持 ref、pins、lcsc 和 mpn")
        part = nonempty(row.get("lcsc"), "对照料号") if "lcsc" in row else None
        mpn = nonempty(row.get("mpn"), "对照厂商型号") if "mpn" in row else None
        for pair in row["pins"]:
            if not isinstance(pair, list) or len(pair) != 2:
                raise FormatError("每个引脚须提供 [脚号, 网名]")
            number = nonempty(pair[0], "对照脚号")
            key = ref + "." + number
            if key in assigned:
                raise FormatError(f"重复的对照引脚 {key}")
            assigned[key] = ReferencePin(ref, number, nonempty(pair[1], "对照网名"), part, mpn)
    return assigned


def verify(nl, expected):
    index = nl.by_pin()
    found = []
    # The reference table describes one logical group per nonempty label.
    # Matching the text alone does not prove that pins are in the same group.
    observed = {}
    for key in sorted(index.keys() | expected.keys()):
        if key not in index:
            found.append(f"{key} 工程缺少此引脚")
            continue
        if key not in expected:
            found.append(f"{key} 对照表缺少此引脚")
            continue
        match = expected[key]
        nl.pins[key].require_identity(match.ref, match.number)
        name, part = match.name, match.part
        if index[key].name != name:
            found.append(f"{key} 预期 {name}，实际 {index[key].name or '无名网'}")
        else:
            observed.setdefault(name, set()).add(index[key].pins[0])
        if part and nl.pins[key].part != part:
            found.append(f"{key} 预期料号 {part}，实际 {nl.pins[key].part or '无料号'}")
        if match.mpn and nl.pins[key].mpn != match.mpn:
            found.append(f"{key} 预期厂商型号 {match.mpn}，实际 {nl.pins[key].mpn or '无型号'}")
    for name, groups in sorted(observed.items()):
        if len(groups) > 1:
            found.append(f"{name} 同名引脚分属 {len(groups)} 组独立连接，需核对作用域")
    return {
        "schema": "pinproof/reference/1",
        "status": "review" if found else "pass",
        "pins": len(index),
        "expected_pins": len(expected),
        "nets": len(nl.nets),
        "parts": len({nl.pins[k].ref for k in index if k in expected and expected[k].part}),
        "mpns": len({nl.pins[k].ref for k in index if k in expected and expected[k].mpn}),
        "differences": found,
    }
