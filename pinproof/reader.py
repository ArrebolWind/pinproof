"""Read EasyEDA Pro 4 folder projects. Never launch EDA or edit source files."""

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
import json
import math
from pathlib import Path

from .model import Circuit, FormatError, Pin, Point, Sheet, Wire


def _invalid(value):
    raise FormatError(f"不支持非有限数值 {value}")


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise FormatError(f"重复 JSON 字段 {key}")
        result[key] = value
    return result


def decode(text: str):
    return json.loads(text, parse_float=Decimal, parse_constant=_invalid, object_pairs_hook=_object)


def nonempty(value, item):
    if not isinstance(value, str) or not value.strip() or not value.isprintable():
        raise FormatError(f"{item} 缺失或包含控制字符")
    return value


def _text(attrs, key):
    """Missing optional attributes have no text. A present non-string is ambiguous."""
    value = attrs.get(key, "")
    if not isinstance(value, str):
        raise FormatError(f"{key} 属性值须为字符串")
    return value


def records(lines):
    """Merge by document, primitive type and ID. Tombstones also compete by ticket."""
    documents = {}
    active = None
    seen_header = False
    client = ""
    for index, row in enumerate(lines, 1):
        row = row.strip()
        if not row:
            continue
        try:
            # Some 4.x saves omit the last pipe on the final complete record.
            if "||" not in row:
                raise FormatError("记录缺少分隔符")
            left, raw = row.split("||", 1)
            if not raw.strip():
                raise FormatError("记录被截断")
            right = raw.removesuffix("|")
            header = decode(left)
            if not isinstance(header, dict):
                raise FormatError("图元头应为对象")
            kind = nonempty(header.get("type"), "记录类型")
            if kind == "DELETE_DOC":
                raise FormatError("暂不支持整文档删除日志")
            if kind in {"DOCHEAD", "DOCTYPE"}:
                seen_header = True
                body = decode(right)
                if not isinstance(body, dict):
                    raise FormatError("文档头缺失")
                domain = nonempty(body.get("docType"), "文档类型")
                client = str(body.get("client", ""))
                if domain in {"SCH_PAGE", "SYMBOL", "DEVICE"}:
                    uuid = nonempty(body.get("uuid"), "文档 uuid")
                    active = documents.setdefault((domain, uuid), {})
                else:
                    active = None
                continue
            if not seen_header:
                raise FormatError("首条记录缺少文档头")
            if active is None:
                # Footprint artwork and blobs have no sheet connectivity.
                continue
            eid = nonempty(header.get("id"), "图元 ID")
            ticket = header.get("ticket")
            if type(ticket) is not int or ticket < 0:
                raise FormatError("ticket 须为非负整数")
            deleted = right.strip() in {"", '""'}
            body = None if deleted else decode(right)
            if not deleted and not isinstance(body, dict):
                raise FormatError("图元体应为对象")
            sequence = (-ticket, client)
            key = (kind, eid)
            old = active.get(key)
            if old and old[0] == sequence and old[1] != body:
                raise FormatError(f"{kind} 的相同版本具有冲突数据")
            if old is None or sequence < old[0]:
                active[key] = sequence, body
        except (ValueError, TypeError, KeyError) as exc:
            raise FormatError(f"第 {index} 行：{exc}") from exc
    return {
        key: {eid: body for eid, (_, body) in rows.items() if body is not None}
        for key, rows in documents.items()
    }


@dataclass
class Document:
    groups: dict = field(default_factory=lambda: defaultdict(dict))
    attrs: dict = field(default_factory=lambda: defaultdict(dict))

    @classmethod
    def parse(cls, rows):
        result = cls()
        for (kind, eid), body in rows.items():
            result.groups[kind][eid] = body
            if kind == "ATTR":
                host = body.get("parentId")
                key = body.get("key")
                if not isinstance(host, str) or not isinstance(key, str):
                    raise FormatError("属性缺少 parentId 或 key")
                # Older embedded symbols use uppercase keys on PIN hosts.
                # Normalize before conflict checks, never on a component or wire.
                if ("PIN", host) in rows:
                    key = {"NUMBER": "Pin Number", "NAME": "Pin Name"}.get(key, key)
                target = result.attrs[host]
                value = body.get("value")
                if key in target and value != target[key] and key in {
                    "Symbol", "Device", "Pin Name", "Pin Number", "Designator", "NET", "Name",
                    "Supplier Part", "Manufacturer Part", "Value", "Global Net Name", "Reuse Block",
                }:
                    raise FormatError(f"{key} 存在多个相互冲突的属性")
                target[key] = value
        return result


def coord(value):
    """The sheet reader accepts exact grid values to 0.000001 drawing unit."""
    if type(value) not in (int, Decimal) or not -1_000_000_000 <= value <= 1_000_000_000:
        raise FormatError("坐标缺失或越界")
    if isinstance(value, Decimal) and value.as_tuple().exponent < -6:
        if value != value.quantize(Decimal(".000001")):
            raise FormatError("坐标精度超出支持范围")
    return value


def point(sheet, x, y):
    def numeric(number):
        return int(number) if number == int(number) else float(number)

    return Point(sheet, numeric(x), numeric(y))


def _up(item):
    if item.get("yAxisDirection", "up") != "up":
        raise FormatError("仅支持显式向上或旧版省略方向的坐标记录")


def _place(sheet, comp, pin, *, screen_axes=False):
    _up(comp)
    _up(pin)
    angle = comp.get("rotation")
    mirrored = comp.get("isMirror")
    if type(angle) not in (int, Decimal) or angle not in (0, 90, 180, 270, 360):
        raise FormatError("仅接受正交元件角度")
    if type(mirrored) is not bool:
        raise FormatError("isMirror 须为布尔值")
    if mirrored and angle in (90, 270):
        raise FormatError("镜像后再旋转 90° 或 270° 的组合尚未校准")
    if screen_axes:
        # Keep file coordinates in the report. In screen coordinates a positive
        # counterclockwise angle maps (x, y) to (y, -x) at 90 degrees.
        angle = (-int(angle)) % 360
    x = coord(pin.get("x"))
    y = coord(pin.get("y"))
    if mirrored:
        x = -x
    for _ in range(int(angle) // 90):
        x, y = -y, x
    return point(sheet, coord(comp.get("x")) + x, coord(comp.get("y")) + y)


def _symbol_id(attrs, devices):
    if "Symbol" in attrs:
        return nonempty(attrs["Symbol"], "器件 Symbol 属性")
    device = nonempty(attrs.get("Device"), "缺少 Symbol 时的 Device 引用")
    meta = devices.get(device, {})
    defaults = meta.get("attributes")
    if not isinstance(defaults, dict):
        raise FormatError("器件缺少 Symbol，且没有可用的内嵌 DEVICE 属性")
    return nonempty(defaults.get("Symbol"), "内嵌 DEVICE 的 Symbol 属性")


def _legacy_origin(comp):
    """Only recover integer origins within two binary64 steps in old screen rows."""
    if "yAxisDirection" in comp:
        return comp
    result = comp
    for key in ("x", "y"):
        value = comp.get(key)
        if not isinstance(value, Decimal) or not 1 <= value.copy_abs() <= 1_000_000_000:
            continue
        rounded = value.to_integral_value()
        if not 0 < abs(value - rounded) <= Decimal("1e-12"):
            continue
        origin, raw = float(rounded), float(value)
        if raw == origin or Decimal(str(raw)) != value:
            continue
        first = math.nextafter(origin, raw)
        if raw not in (first, math.nextafter(first, raw)):
            continue
        if result is comp:
            result = comp.copy()
        result[key] = int(rounded)
    return result


def _instance_fields(comp, explicit):
    """A parented ATTR wins per key, including an explicitly empty string."""
    inline = comp.get("attrs", {})
    if not isinstance(inline, dict):
        raise FormatError("器件 attrs 须为属性对象")
    return {**inline, **explicit}


def _properties(instance, devices, symbol):
    """Resolve only the three BOM fields. Never inherit a designator or net.

    See EasyEDA viewer collectAttrs (6afb7258, src/core/model.ts). A device
    reference takes precedence over a symbol reference for library defaults.
    Explicit instance values, including blank overrides, stay authoritative.
    """
    device = _text(instance, "Device")
    library = devices.get(device, {}) if device else symbol
    defaults = library.get("attributes", {})
    if not isinstance(defaults, dict):
        raise FormatError("库文档 META.attributes 应为属性对象")

    def effective(name):
        if name in instance:
            return _text(instance, name)
        raw = defaults.get(name)
        if raw in (None, "", [], {}, "[]", "{}"):
            return ""
        return _text(defaults, name)

    # A supplier catalogue number and a manufacturer's ordering code are
    # different identifiers. Neither can stand in for the other in verification.
    return effective("Supplier Part"), effective("Manufacturer Part"), effective("Value")


def _pins_by_part(symbol):
    """Validate the whole symbol before selecting a placed unit.

    A valid spare unit can be unplaced. An unowned or dangling pin cannot
    be discarded merely because other pins in the same symbol are usable.
    """
    parts = symbol.groups["PART"]
    by_part = {uid: [] for uid in parts}
    for pid, pad in symbol.groups["PIN"].items():
        if "partId" not in pad and len(parts) == 1:
            part = next(iter(parts))
        else:
            part = nonempty(pad.get("partId"), f"引脚 {pid} 的归属部件 partId")
        if part not in by_part:
            raise FormatError(f"引脚 {pid} 指向不存在的部件 {part}")
        by_part[part].append((pid, pad))
    return by_part


def components(sheet, page, symbols, *, local_ports=True, devices=None):
    pins, flags = [], []
    pad_index = {}
    endpoints = None
    for eid, comp in page.groups["COMPONENT"].items():
        attrs = _instance_fields(comp, page.attrs[eid])
        sym_id = _symbol_id(attrs, devices or {})
        if sym_id not in symbols:
            raise FormatError("图页中找不到器件引用的内嵌符号")
        symbol = symbols[sym_id]
        meta = symbol.groups["META"].get("META", {})
        category = meta.get("docType")
        if type(category) is not int:
            raise FormatError("符号类型须为整数")
        if "Symbol" not in attrs and category != 2:
            raise FormatError("仅允许通过 DEVICE 解析普通器件符号")
        if category == 20 and not symbol.groups["PIN"]:
            continue  # Drawing border.
        if category not in (2, 18, 19):
            raise FormatError(f"不支持符号类型 {category}，请复核层次块或端口")
        if category == 19:
            # NETPORT can act as a sheet label or expose a block pin. A port
            # name alone is not sufficient to infer any hierarchical links.
            if (not local_ports or attrs.get("Reuse Block") not in (None, "")
                    or attrs.get("Designator") not in (None, "")):
                raise FormatError("网络端口仅支持单页内连接，无法判定跨页或层次图作用域")
            if len(symbol.groups["PART"]) != 1 or len(symbol.groups["PIN"]) != 1:
                raise FormatError("网络端口须为单部件且仅有一个引脚")
        partid = nonempty(comp.get("partId"), "器件 partId")
        if partid not in symbol.groups["PART"]:
            raise FormatError("器件引用的 PART 在符号中不存在")
        if sym_id not in pad_index:
            pad_index[sym_id] = _pins_by_part(symbol)
        pads = pad_index[sym_id][partid]
        if not pads or (category == 18 and len(pads) != 1):
            raise FormatError("符号无可用引脚，或电源标志引脚数不明确")
        placed = _legacy_origin(comp) if category == 2 else comp
        start = len(pins)
        direction = comp.get("yAxisDirection", "down")
        if category == 2:
            part, maker, value = _properties(attrs, devices or {}, meta)
        for pid, pad in pads:
            if direction != pad.get("yAxisDirection", "down"):
                raise FormatError("符号引脚与元件的纵轴方向不一致")
            pos = _place(sheet, placed, pad, screen_axes=direction == "down")
            if category in (18, 19):
                label = nonempty(attrs.get("Name"), "电源标志名称" if category == 18 else "网络端口名称")
                if any(_text(attrs, k) not in ("", label) for k in ("NET", "Global Net Name")):
                    raise FormatError(f"网络标识或端口 {label} 的网名与名称不一致")
                flags.append((pos, label))
                continue
            ref = nonempty(attrs.get("Designator"), "位号")
            if "?" in ref:
                raise FormatError(f"{ref} 尚未分配唯一位号")
            pad_attrs = symbol.attrs[pid]
            number = nonempty(pad_attrs.get("Pin Number"), f"{ref} 脚号")
            role = _text(pad_attrs, "Pin Name")
            pins.append(Pin(ref, number, role, part, pos, value, maker))
        if placed is not comp:
            if endpoints is None:
                endpoints = {(line.get(end + "X"), line.get(end + "Y"))
                             for line in page.groups["LINE"].values() for end in ("start", "end")}
            contacts = {(pin.at.x, pin.at.y) for pin in pins[start:]}
            if len(endpoints & contacts) < 2:
                raise FormatError("浮点尾差缺少两个独立导线端点印证")
    return tuple(pins), tuple(flags)


def decode_sheet(name, data, *, local_ports=True):
    ids = [uid for kind, uid in data if kind == "SCH_PAGE"]
    if len(ids) != 1:
        raise FormatError("每个文件须恰含一个有效 SCH_PAGE")
    page = Document.parse(data["SCH_PAGE", ids[0]])
    graphics = {"META", "CANVAS", "TEXT", "RECT", "POLY", "ARC", "CIRCLE", "ELLIPSE",
                "TABLE", "OBJ", "BEZIER", "GROUP", "MASK_REGION", "ELE_PLACEHOLDER"}
    unsupported = set(page.groups) - graphics - {"WIRE", "LINE", "ATTR", "COMPONENT"}
    if unsupported:
        raise FormatError("不支持图元 " + ", ".join(sorted(unsupported)))
    for canvas in page.groups["CANVAS"].values():
        _up(canvas)
    axes = [row.get("yAxisDirection", "down") for group in ("COMPONENT", "LINE", "CANVAS")
            for row in page.groups[group].values()]
    if any(direction != axes[0] for direction in axes):
        raise FormatError("图页坐标系混用，无法判定连接")
    symbols = {uid: Document.parse(rows) for (kind, uid), rows in data.items() if kind == "SYMBOL"}
    devices = {uid: rows.get(("META", "META"), {}) for (kind, uid), rows in data.items()
               if kind == "DEVICE"}
    pins, flags = components(name, page, symbols, local_ports=local_ports, devices=devices)
    groups = defaultdict(list)
    for item in page.groups["LINE"].values():
        _up(item)
        group = nonempty(item.get("lineGroup"), "线段的 lineGroup")
        if group not in page.groups["WIRE"]:
            raise FormatError("线段未引用有效 WIRE")
        start, end = [point(name, coord(item.get(k + "X")), coord(item.get(k + "Y")))
                      for k in ("start", "end")]
        if start.x != end.x and start.y != end.y:
            raise FormatError("暂不支持非正交导线")
        groups[group].append((start, end))
    wires = []
    for eid in page.groups["WIRE"]:
        label = _text(page.attrs[eid], "NET")
        if label and (not label.strip() or not label.isprintable()):
            raise FormatError("网名无效")
        if _text(page.attrs[eid], "Global Net Name") not in ("", label):
            raise FormatError("导线的局部与全局网名不一致，无法判定层次图连接")
        if not groups[eid]:
            raise FormatError("存在没有线段的 WIRE")
        for a, b in groups[eid]:
            if a == b and (not label or len(groups[eid]) != 1
                           or sum(p.at == a for p in pins) != 1
                           or [name for pt, name in flags if pt == a] != [label]):
                raise FormatError("零长度导线必须独立、具名并与唯一引脚及同名标志重合")
        wires.append(Wire(label, tuple(groups[eid])))
    return ids[0], Sheet(name, pins, tuple(wires), flags)


def sheet_file(path: Path, *, local_ports=True):
    try:
        with path.open(encoding="utf-8-sig") as stream:
            return decode_sheet(path.stem, records(stream), local_ports=local_ports)
    except (ValueError, TypeError, KeyError) as exc:
        raise FormatError(f"{path.name}：{exc}") from exc


def load_project(path, schematic=None, *, seen_pages=None):
    """Optional shared set lets the interactive picker reject reused physical pages."""
    path = Path(path)
    if path.suffix.lower() == ".esch2":
        if schematic:
            raise FormatError("单页输入不能再指定子图")
        return Circuit(path.stem, (sheet_file(path)[1],), False)
    if path.suffix.lower() != ".eprj3":
        raise FormatError("请提供文件夹工程的 .eprj3 清单，或单个 .esch2 图页")
    doc = decode(path.read_text(encoding="utf-8-sig"))
    if not isinstance(doc, dict) or doc.get("format") != "folder":
        raise FormatError("仅支持 folder 工程")
    try:
        profile = doc["profile"]
        choices = [(uid, row["name"]) for uid, row in profile["schematics"].items()
                   if not schematic or row["name"] == schematic]
        if len(choices) != 1:
            raise FormatError("未能选定唯一原理图，请使用 --schematic 指定名称")
        sid, title = choices[0]
        wanted = [(uid, row["title"]) for uid, row in profile["sheets"].items()
                  if row["schematic_uuid"] == sid]
        for _, name in wanted:
            nonempty(name, "图页名")
        if not wanted or len({name for _, name in wanted}) != len(wanted):
            raise FormatError("原理图为空或存在重名图页")
        root = path.resolve().parent
        sheets = []
        local_ports = len(wanted) == 1 and not doc.get("cbb_project") and not profile.get("blockSymbols")
        for uid, name in sorted(wanted, key=lambda item: item[1]):
            for item in [name, title]:
                nonempty(item, "图纸路径")
                if item in {".", ".."} or any(c in item for c in ("/", "\\", ":")):
                    raise FormatError("图纸路径必须为单独的文件或目录名")
            source = (root / "sch" / title / (name + ".esch2")).resolve()
            if not source.is_relative_to(root):
                raise FormatError("图纸位于工程目录外")
            if seen_pages is not None:
                info = source.stat()
                identity = (info.st_dev, info.st_ino) if info.st_ino else source
                if identity in seen_pages:
                    raise FormatError(f"重复引用同一图页 {source.name}，请分别保存两份完整工程。")
                seen_pages.add(identity)
            actual, sheet = sheet_file(source, local_ports=local_ports)
            if actual != uid:
                raise FormatError(f"{name} 的 uuid 与清单不符")
            sheets.append(sheet)
        shared = False
        if len(sheets) > 1:
            setting = doc["config"]["settings"]["UNIVERSAL"]["data"]
            if type(setting.get("netLabelCrossPageConnection")) is not bool:
                raise FormatError("多图页缺少明确的同名网络跨页选项")
            shared = setting["netLabelCrossPageConnection"]
            if not shared and any(s.flags for s in sheets):
                raise FormatError("暂不支持跨页关闭时带全局电源标志的多页工程")
        return Circuit(nonempty(doc.get("name"), "工程名"), tuple(sheets), shared)
    except (KeyError, AttributeError, TypeError) as exc:
        raise FormatError(f"工程清单结构不完整：{exc}") from exc
