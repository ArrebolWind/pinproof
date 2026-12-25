"""Cross-check named pins with a normalized, independently prepared pin table."""

from pathlib import Path

from .model import FormatError
from .reader import decode, nonempty


def load_reference(path):
    data = decode(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("rows"), list) or not data["rows"]:
        raise FormatError("对照表须包含非空 rows 数组")
    assigned = {}
    for row in data["rows"]:
        if not isinstance(row, dict) or not isinstance(row.get("pins"), list) or not row["pins"]:
            raise FormatError("对照表每行须包含非空 pins 数组")
        ref = nonempty(row.get("ref"), "对照位号")
        part = nonempty(row.get("lcsc"), "对照料号") if "lcsc" in row else None
        for pair in row["pins"]:
            if not isinstance(pair, list) or len(pair) != 2:
                raise FormatError("每个引脚须提供 [脚号, 网名]")
            key = ref + "." + nonempty(pair[0], "对照脚号")
            if key in assigned:
                raise FormatError(f"重复的对照引脚 {key}")
            assigned[key] = (nonempty(pair[1], "对照网名"), part)
    return assigned


def verify(nl, expected):
    index = nl.by_pin()
    found = []
    for key in sorted(index.keys() | expected.keys()):
        if key not in index:
            found.append(f"{key} 工程缺少此引脚")
            continue
        if key not in expected:
            found.append(f"{key} 对照表缺少此引脚")
            continue
        name, part = expected[key]
        if index[key].name != name:
            found.append(f"{key} 预期 {name}，实际 {index[key].name or '无名网'}")
        if part and nl.pins[key].part != part:
            found.append(f"{key} 预期料号 {part}，实际 {nl.pins[key].part or '无料号'}")
    return {
        "schema": "pinproof/reference/1",
        "status": "review" if found else "pass",
        "pins": len(index),
        "expected_pins": len(expected),
        "nets": len(nl.nets),
        "parts": len({nl.pins[k].ref for k in index if k in expected and expected[k][1]}),
        "differences": found,
    }
