"""Compare sheet-local connectivity with the PAD_NET records of a saved board.

No PCB-derived name feeds back into schematic reconstruction. Every mismatch
reports the entire connected component, without blaming a particular endpoint.
"""

from collections import Counter, defaultdict
from pathlib import Path

from .connect import Components, connect
from .model import Circuit, FormatError
from .padnet import fingerprint, inputs, reference, require
from .reader import sheet_file

KINDS = {"name": "网名不一致", "split": "PCB 侧分开", "merge": "PCB 侧合并",
         "rewire": "分组交叉"}


def same_label(sch, pcb):
    # Automatic $-names have no independent counterpart on an unlabeled wire.
    return sch == pcb or (not sch and pcb.startswith("$"))


def compare_page(nl, pads):
    """Return local differences. pads must contain exactly this page's pins."""
    by_key = {key: (p.ref, p.number) for key, p in nl.pins.items()}
    require(by_key and len(set(by_key.values())) == len(by_key)
            and all(key == pin.key for key, pin in nl.pins.items()), "图页引脚标识不唯一")
    require(set(pads) == set(by_key.values()), "PCB 和图页引脚无法一一对应")
    require(all(isinstance(v, str) and (not v or v.strip() and v.isprintable())
                for v in pads.values()), "焊盘网络名称无效")
    pages = {p.at.sheet for p in nl.pins.values()}
    require(len(pages) == 1, "页内核对一次只接受一个图页")
    page = next(iter(pages))

    # A schematic net contributes one edge to every member. Join pins that
    # also share a nonempty PCB net. Each component is one review decision.
    graph = Components(nl.pins)
    origin, first = {}, {}
    for k, net in enumerate(nl.nets):
        require(net.pins, "原理图连接组为空")
        for key in net.pins:
            require(key in by_key and key not in origin, "连接组内有重复或未知引脚")
            origin[key] = k
            graph.join(key, net.pins[0])
            label = pads[by_key[key]]
            if label:
                graph.join(key, first.setdefault(label, key))
    require(len(origin) == len(nl.pins), "原理图连接组未覆盖全部引脚")
    groups = defaultdict(list)
    for key in sorted(nl.pins, key=by_key.get):
        groups[graph.root(key)].append(key)
    issues = []
    for keys in groups.values():
        left = {origin[key] for key in keys}
        right = {pads[by_key[key]] or by_key[key] for key in keys}
        if len(left) == len(right) == 1:
            if all(same_label(nl.nets[origin[k]].name, pads[by_key[k]]) for k in keys):
                continue
            kind = "name"
        elif len(left) == 1:
            kind = "split"
        elif len(right) == 1:
            kind = "merge"
        else:
            kind = "rewire"
        pins, group_ids = [], {}
        for key in keys:
            p = nl.pins[key]
            pins.append({"ref": p.ref, "number": p.number,
                         "schematic": nl.nets[origin[key]].name, "pcb": pads[by_key[key]],
                         "group": group_ids.setdefault(origin[key], len(group_ids) + 1),
                         "x": p.at.x, "y": p.at.y})
        issues.append({"kind": kind, "page": page, "schematic_groups": len(left),
                       "pcb_groups": len(right), "pins": pins})
    return issues


def _check(source):
    manifest, pcb, uid, pages = inputs(source.parent)
    require(source == manifest, "所选清单与工程入口不一致")
    files = (manifest, pcb, *pages)
    digest = fingerprint(files)
    pads, parts, physical = reference(pcb, uid)
    seen, issues, labels = set(), [], Counter()
    groups = matched_groups = 0
    for path, sid in pages.items():
        actual_id, sheet = sheet_file(path)
        require(actual_id == sid, f"{sheet.name} 图页标识与清单不同")
        nl = connect(Circuit(sheet.name, (sheet,), False))
        local = {}
        for net in nl.nets:
            for key in net.pins:
                pin = nl.pins[key]
                pair = (pin.ref, pin.number)
                require(pair not in seen, f"{sheet.name} 引脚 {key} 在多页出现")
                require(pair in pads, f"{sheet.name} 的 {key} 在 PCB 上找不到对应焊盘")
                seen.add(pair)
                name = local[pair] = pads[pair]
                if name == net.name:
                    labels["explicit" if name else "empty"] += 1
                elif same_label(net.name, name):
                    labels["automatic"] += 1
                else:
                    labels["different"] += 1
        batch = compare_page(nl, local)
        issues.extend(batch)
        groups += len(nl.nets)
        matched_groups += len(nl.nets) - sum(i["schematic_groups"] for i in batch)
    extra = sorted(pads.keys() - seen)
    require(all(not pads[key] for key in extra), "PCB 有已分配网络的引脚在原理图中缺失")
    require({ref for ref, _ in seen} == {ref for ref, _ in pads}, "原理图与 PCB 的位号不完整")
    require(digest == fingerprint(files), "检查期间工程已变化，请保存完毕后重试")
    return {"status": "review" if issues else "pass", "scope": "page-local",
            "source_set_sha256": digest, "cross_page_checked": False,
            "copper_checked": False, "pages": len(pages), "components": parts,
            "schematic_pins": len(seen), "physical_pads": physical,
            "pcb_logical_pins": len(pads), "schematic_groups": groups,
            "matched_groups": matched_groups, "pcb_only_empty_pins": len(extra),
            "names": {k: labels[k] for k in ("explicit", "automatic", "empty", "different")},
            "issues": issues}


def check_board(selected):
    path = Path(selected)
    if path.suffix.lower() != ".eprj3" or not path.is_file() or path.is_symlink():
        raise FormatError("请选择文件夹工程中的 .eprj3 清单，保留同级的 sch 和 pcb 文件夹。")
    try:
        return _check(path.resolve(strict=True))
    except FormatError:
        raise
    except OSError as exc:
        raise FormatError("无法读取工程文件，请检查清单及对应的图页和 PCB 是否完整。") from exc
    except (ValueError, TypeError, KeyError, AttributeError, IndexError, ArithmeticError,
            RecursionError, RuntimeError) as exc:
        raise FormatError("无法解析完整的工程配对、引脚或焊盘记录，请检查文件格式。") from exc


def title(data):
    n = len(data["issues"])
    return f"页内有 {n} 组差异" if n else "页内未发现差异"


def overview(data):
    return (f'{data["pages"]} 页 · {data["schematic_pins"]:,} 个原理图引脚 · '
            f'{data["physical_pads"]:,} 个实体焊盘')
