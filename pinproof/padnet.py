"""Read a single flat project's PCB pad assignments, without guessing connectivity.

The reader accepts unambiguous saved snapshots. A repeated document, pad key
or relevant record is an unsupported revision, never silently last-write-wins.
"""

from collections import defaultdict
from decimal import Decimal
import hashlib
import json

from .model import FormatError


class Rejected(FormatError):
    pass


def require(condition, reason):
    if not condition:
        raise Rejected(reason)


def unique(pairs):
    result = dict(pairs)
    require(len(pairs) == len(result), "工程含重复 JSON 字段")
    return result


def invalid(_):
    raise Rejected("工程数值无效")


def read_json(value):
    return json.loads(value, object_pairs_hook=unique, parse_constant=invalid, parse_float=Decimal)


def field(s):
    require(isinstance(s, str) and s.strip() and s.isprintable(), "焊盘、元件或工程缺少必要文本字段")
    return s


def filename(s):
    require(field(s) not in (".", "..") and not any(c in s for c in "/\\:"), "板名或图纸名不能包含路径")
    return s


def inside(root, path):
    path = path.resolve(strict=True)
    require(path.is_file() and path.is_relative_to(root), "文件不在工程目录内")
    return path


def fingerprint(paths):
    result = hashlib.sha256()
    for path in paths:
        result.update(hashlib.sha256(path.read_bytes()).digest())
    return result.hexdigest()


def inputs(root):
    manifests = list(root.glob("*.eprj3"))
    require(len(manifests) == 1, "目录必须只有一份 .eprj3 工程清单")
    manifest = inside(root, manifests[0])
    raw = manifest.read_bytes()
    doc = read_json(raw.decode("utf-8-sig"))
    profile = doc["profile"]
    require(doc["format"] == "folder" and not doc.get("cbb_project")
            and not profile.get("blockSymbols"), "只支持无层次、无复用模块的文件夹工程")
    require(len(profile["schematics"]) == len(profile["pcbs"]) == 1,
            "请选择只有一份原理图和一份 PCB 的文件夹工程")
    (sid, sch), = profile["schematics"].items()
    field(sid)
    (bid, pcb), = profile["pcbs"].items()
    field(bid)
    require(sch["uuid"] == sid and pcb["uuid"] == bid
            and field(sch["board"]) == pcb["board"]
            and profile["boards"][pcb["board"]]["uuid"] == pcb["board"],
            "无法确认原理图和 PCB 属于同一块板")
    board = inside(root, root / "pcb" / (filename(pcb["title"]) + ".epcb2"))
    folder = root / "sch" / filename(sch["name"])
    pages, identities = {}, set()
    for uid, sheet in sorted(profile["sheets"].items()):
        require(sheet["schematic_uuid"] == sid and sheet["uuid"] == field(uid), "图页不属于所选工程或标识不符")
        path = inside(root, folder / (filename(sheet["title"]) + ".esch2"))
        item = path.stat()
        identity = (item.st_dev, item.st_ino) if item.st_ino else path
        require(path not in pages and identity not in identities, "清单重复引用同一图页")
        identities.add(identity)
        pages[path] = uid
    require(pages, "原理图为空")
    require(raw == manifest.read_bytes(), "读取时工程清单发生变化，请保存完毕后重试")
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
            require(right.strip(), "PCB 记录不完整")
            head = read_json(left)
            kind = field(head["type"])
            require(kind != "DELETE_DOC", "暂不支持 PCB 文档删除记录")
            value = right.removesuffix("|")
            if kind in ("DOCHEAD", "DOCTYPE"):
                header = read_json(value)
                doc, uid = field(header["docType"]), field(header["uuid"])
                require((doc, uid) not in docs, "PCB 存在重复文档，无法确认版本")
                require(doc != "PCB" or uid == board_id, "PCB 标识与清单不一致")
                docs.add((doc, uid))
                continue
            require(doc is not None, "PCB 缺少文档头")
            if (doc, kind) not in selected:
                continue
            key = doc, uid, kind, field(head["id"])
            require(key not in seen, "PCB 有重复修订记录，请先导出独立快照")
            seen.add(key)
            require(value not in ("", '""'), "板上存在删除记录，无法确定引脚归属")
            data = read_json(value)
            require(isinstance(data, dict), "PCB 记录无效")
            yield (*key, data)
    require(("PCB", board_id) in docs, "工程缺少匹配的 PCB 文档")


def reference(path, board_id):
    components, defaults = set(), {}
    attrs, footprints = defaultdict(dict), defaultdict(dict)
    mapping = {}
    for doc, uid, kind, eid, body in pcb_rows(path, board_id):
        if doc == "FOOTPRINT":
            footprints[uid][eid] = body["num"]
        elif doc == "DEVICE":
            require(eid == "META", "PCB 器件库元数据不明确")
            defaults[uid] = body["attributes"].get("Footprint")
        elif kind == "COMPONENT":
            require(body.get("pinSwap", False) is False, "暂不支持 PCB 引脚互换标记")
            components.add(eid)
        elif kind == "ATTR" and body["key"] in ("Designator", "Footprint", "Device"):
            target = attrs[field(body["parentId"])]
            require(body["key"] not in target, "PCB 元件关键属性重复")
            target[body["key"]] = field(body["value"])
        elif kind == "PAD_NET":
            row = read_json(eid)
            require(isinstance(row, list) and len(row) == 4 and row[0] == kind,
                    "焊盘网络记录缺少四段键")
            key = tuple(field(x) for x in row[1:])
            net = body["padNet"]
            require(isinstance(net, str) and (not net or field(net)), "焊盘网名无效")
            require(key not in mapping, "实体焊盘存在重复网络分配")
            mapping[key] = net
    require(components and components == set(attrs), "PCB 元件与属性不能逐一对应")
    refs = {host: a["Designator"] for host, a in attrs.items()}
    require(len(refs) == len(set(refs.values())), "PCB 位号重复")
    pins, physical = {}, len(mapping)
    for host, a in attrs.items():
        # Instance footprint overrides the default. Resolve missing attributes
        # only from this file and verify every pad number and local pad ID.
        fid = field(a.get("Footprint", defaults.get(a.get("Device"))))
        require(footprints.get(fid), "无法解析内嵌封装")
        for local, number in footprints[fid].items():
            key = host, field(number), local
            require(key in mapping, "封装焊盘和 PAD_NET 分配记录不对应")
            net = mapping.pop(key)
            pin = refs[host], number
            require(pins.setdefault(pin, net) == net, "同一逻辑脚的多个焊盘分属不同网络")
    require(not mapping, "存在无法匹配的 PAD_NET 记录")
    return pins, len(components), physical
