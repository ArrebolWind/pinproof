"""Offline file workflow. All file choices stay in the calling process."""

from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
import tempfile

from .connect import connect
from .model import FormatError
from .planner import build_plan, planner_html
from .reader import decode, load_project
from .render import FIELD_LABELS, html_report, unexpected_groups
from .review import compare


@dataclass(frozen=True)
class Result:
    data: dict
    html: str
    title: str
    detail: str


def schematic_names(path):
    """Read only the selected manifest, leaving ambiguous names unselected."""
    if path.suffix.lower() == ".esch2":
        return ()
    if path.suffix.lower() != ".eprj3":
        raise FormatError("请选择 .eprj3 工程清单或 .esch2 图页。")
    try:
        doc = decode(path.read_text(encoding="utf-8-sig"))
        if doc["format"] != "folder":
            raise FormatError("仅支持文件夹工程。请先在 EDA 中另存为文件夹工程。")
        names = [s["name"] for s in doc["profile"]["schematics"].values()]
    except (KeyError, TypeError, AttributeError) as exc:
        raise FormatError("无法读取原理图列表，请核对工程清单。") from exc
    if not names or not all(isinstance(n, str) and n.strip() and n.isprintable() for n in names):
        raise FormatError("原理图名称为空或无效。")
    if len(names) != len(set(names)):
        raise FormatError("工程含重名原理图，无法唯一选择。")
    return tuple(sorted(names))


def name_choices(source, candidate):
    """Match explicit sub-schematics only where the project needs disambiguation."""
    old = schematic_names(source) if source else ()
    new = schematic_names(candidate) if candidate else ()
    if max(len(old), len(new)) <= 1:
        return ()
    if source and candidate:
        shared = tuple(sorted(set(old) & set(new)))
        if not shared:
            raise FormatError("两个版本没有同名的可选原理图，请检查工程或改选单页。")
        return shared
    return old or new


def plan_page(source, schematic=None):
    old = connect(load_project(source, schematic))
    return planner_html(old, build_plan(old, []))


def brief_changes(groups, old):
    """Short labels on the desktop. The saved HTML retains all values and pins."""
    labels = []
    for group in groups[:2]:
        item = group[0]
        key, field = item["pin"], item["field"]
        if len(group) > 1:
            key = old.pins[key].ref
        before, after = item["from"], item["to"]
        if field in ("net", "value", "part", "role", "mpn") and len(before or "") + len(after or "") < 17:
            empty = "无名网" if field == "net" else "空值"
            prefix = FIELD_LABELS[field] + " " if field in ("mpn", "part") else ""
            labels.append(f"{key}  {prefix}{before or empty} → {after or empty}")
        else:
            labels.append(f"{key} · {FIELD_LABELS.get(field, field)}")
    return "    ".join(labels) + ("  …" if len(groups) > 2 else "")


def review_files(source, candidate, plan=None, schematic=None, strict_names=False):
    source, candidate = Path(source), Path(candidate)
    if source.samefile(candidate):
        raise FormatError("两个版本指向同一文件，请另选新版。")
    if source.suffix.lower() != candidate.suffix.lower():
        raise FormatError("两个版本都要选工程清单，或都选单页图纸。")
    pages = set()
    old = connect(load_project(source, schematic, seen_pages=pages))
    new = connect(load_project(candidate, schematic, seen_pages=pages))
    findings, data = compare(old, new, plan, strict_names)
    intent = data.get("intent")
    html = html_report(old, new, findings, strict_names, intent=intent)
    if intent is not None:
        missed, extra = len(intent["missing"]), intent["unexpected"]
        groups = unexpected_groups(extra, old, new)
        count = missed + len(groups)
        detail = (f'已完成 {len(intent["expected"])} 条    漏改 {missed} 条    '
                  f'计划外 {len(extra)} 条')
        if "baseline" not in intent:
            detail += "    清单未锁定完整基准"
        if groups:
            detail += "\n" + brief_changes(groups, old)
    else:
        count = sum(f.blocking for f in findings)
        detail = (f"共 {len(findings)} 条变更，含 {len(findings)-count} 条提示。"
                  + ("已严格核对网名。" if strict_names else "普通改名仅提示。"))
    if data["status"] == "review":
        title = f"{count} 项待复核"
    else:
        title = "符合改动清单" if intent is not None else "未发现阻断项"
    return Result(data, html, title, detail)


def review_board(source):
    from .board import check_board, KINDS, overview, title
    from .board_view import board_html

    data = check_board(source)
    lines = [overview(data)]
    if data["issues"]:
        item = data["issues"][0]
        lines.append(f'{item["page"]} · {KINDS[item["kind"]]} · 涉及 {len(item["pins"])} 只脚')
    else:
        lines.append("仅核页内网络分配，未检查跨页连接和实际铜线。")
    return Result(data, board_html(data), title(data), "\n".join(lines))


def compare_files(source, candidate, plan=None, schematic=None, strict_names=False):
    result = review_files(source, candidate, plan, schematic, strict_names)
    return result.data, result.html


def new_text(path, text):
    # Exclusive creation also rejects an existing symlink or a simultaneous save.
    with path.open("x", encoding="utf-8", newline="\n") as out:
        out.write(text)


def make_report(folder, data, html):
    """Export only on request. Each report has its own directory."""
    payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    with tempfile.TemporaryDirectory(dir=folder, prefix=".pinproof-") as tmp:
        stage = Path(tmp) / "report"
        stage.mkdir()
        new_text(stage / "review.json", payload)
        new_text(stage / "review.html", html)
        suffix = Path(tmp).name.removeprefix(".pinproof-")
        name = datetime.now().strftime("PinProof-%Y%m%d-%H%M%S-") + suffix
        directory = Path(folder) / name
        if directory.exists() or directory.is_symlink():
            raise FileExistsError("报告目录已存在，请重新保存。")
        stage.rename(directory)
    return directory / "review.html"


def demo_files(root, fixed=False):
    """Use the same real EDA parser fixtures and checked-in plan as the CLI."""
    from examples import intent_replay as demo

    directory = root / "inputs"
    if not directory.exists():
        demo.sample_inputs(directory)
    plan = Path(demo.__file__).with_name(demo.PLAN)
    return (directory / "base" / "lamp.eprj3",
            directory / ("fixed" if fixed else "extra") / "lamp.eprj3", plan)
