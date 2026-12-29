"""CLI exit codes: 0 acceptable, 1 review needed, 2 unsupported or invalid."""

import argparse
import json
from pathlib import Path
import sys

from . import __version__
from .audit import snapshot, TITLES
from .connect import connect
from .review import compare
from .model import FormatError
from .reader import load_project
from .reference import load_reference, verify


def arguments(args):
    parser = argparse.ArgumentParser(prog="pinproof", description="嘉立创 EDA 文件夹工程改版复核")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name, help_ in [("inspect", "读取原理图连接"), ("compare", "复核改版前后的引脚分组"),
                        ("plan", "基于旧图制作带基准标识的改动清单"),
                        ("verify", "与独立整理的逐脚网名表核对")]:
        command = commands.add_parser(name, help=help_)
        command.add_argument("source", type=Path, help="文件夹工程 .eprj3 或单页 .esch2")
        if name == "verify":
            command.add_argument("reference", type=Path, help="归一化对照表 JSON")
        if name == "plan":
            command.add_argument("--rename", action="append", nargs=2, metavar=("原网", "新网"),
                                 help="把指定命名网的全部引脚列入改名计划，可重复指定")
            command.add_argument("--html", type=Path, help="另存基准图的离线清单编辑器")
        if name == "compare":
            command.add_argument("candidate", type=Path, help="待核对版本")
            command.add_argument("--strict-names", action="store_true", help="普通改名也阻断")
            command.add_argument("--intent", type=Path, action="append", metavar="PLAN.json",
                                 help="逐脚核对改动清单，漏改及计划外变更均阻断")
            command.add_argument("--html", type=Path, help="另存离线报告 (.html)")
        command.add_argument("--schematic", help="多原理图工程中指定一份原理图的名称")
        command.add_argument("--json", type=Path, help="另存结构化结果 (.json)")
    board = commands.add_parser("board", help="逐页核对原理图与 PCB 焊盘网络分配")
    board.add_argument("source", type=Path, help="同一文件夹工程的 .eprj3 清单")
    board.add_argument("--json", type=Path, help="另存结构化结果 (.json)")
    board.add_argument("--html", type=Path, help="另存离线报告 (.html)")
    return parser.parse_args(args)


def write_new(files):
    for path, suffix, _ in files:
        if path.suffix.lower() != suffix or not path.parent.is_dir():
            raise FormatError(f"请指定已有目录下的新 {suffix} 文件")
        if path.exists() or path.is_symlink():
            raise FormatError(f"输出已存在，请换文件名：{path.name}")
    for path, _, content in files:
        with path.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(content)


def summary(nl):
    refs = len({p.ref for p in nl.pins.values()})
    return f"{nl.circuit.name} · {refs} 器件 · {len(nl.pins)} 引脚 · {len(nl.nets)} 网络"


def location(nl, key, index):
    if key not in nl.pins:
        return "无"
    p = nl.pins[key].at
    return f"{index[key].name or '无名网'} @ {p.sheet} ({p.x}, {p.y})"


def intent_summary(intent):
    def show(value):
        if value is None:
            return "不存在"
        return value or "（空）"

    yield ("已核对基准 " + intent["baseline"][:12] if intent.get("baseline") else
           "未锁定完整基准 · 仅校验逐项原值，建议用 plan 创建清单")
    for group, label in (("expected", "已完成"), ("missing", "漏改"), ("unexpected", "计划外")):
        for item in intent[group]:
            yield (f"[{label}] {item['pin']} · {item['field']}  "
                   f"{show(item['from'])} → {show(item['to'])}")
    status = int(bool(intent["missing"] or intent["unexpected"]))
    yield (f"{'REVIEW' if status else 'PASS'}  已完成 {len(intent['expected'])} 项 · "
           f"漏改 {len(intent['missing'])} 项 · 计划外 {len(intent['unexpected'])} 项 · 退出码 {status}")


def run_board(args):
    from .board import check_board, KINDS, title, overview

    root = args.source.resolve().parent
    if any(p and p.resolve().is_relative_to(root) for p in (args.html, args.json)):
        raise FormatError("请把对照报告保存在工程目录之外")
    data = check_board(args.source)
    outputs = []
    if args.json:
        outputs.append((args.json, ".json", json.dumps(data, ensure_ascii=False, indent=2) + "\n"))
    if args.html:
        from .board_view import board_html
        outputs.append((args.html, ".html", board_html(data)))
    write_new(outputs)
    status = int(data["status"] == "review")
    print(overview(data))
    for item in data["issues"][:12]:
        print(f'[{item["page"]} · {KINDS[item["kind"]]}]  {len(item["pins"])} 只脚')
        first = sorted(item["pins"], key=lambda r: r["schematic"] == r["pcb"])
        for row in first[:4]:
            print(f'  {row["ref"]}.{row["number"]}  原理图 {row["schematic"] or "未命名"}'
                  f'  PCB {row["pcb"] or "未分配"}  ({row["x"]}, {row["y"]})')
        if len(first) > 4:
            print(f"  另有 {len(first)-4} 只脚，详见 --html 或 --json 报告")
    if len(data["issues"]) > 12:
        print("仅显示前 12 组，完整列表请用 --html 或 --json 输出")
    print(f'{title(data)} · 未核跨页关系及铜连接 · 退出码 {status}')
    return status


def main(argv=None):
    args = arguments(argv)
    try:
        if args.action == "board":
            return run_board(args)
        old = connect(load_project(args.source, args.schematic))
        outputs, lines = [], []
        if args.action == "inspect":
            data = snapshot(old)
            lines.append(summary(old))
            for n in old.nets:
                lines.append(f"  {n.name or '无名网'}  {'  '.join(n.pins)}")
            status = 0
        elif args.action == "plan":
            from .planner import build_plan, planner_html
            if not args.json and not args.html:
                raise FormatError("plan 请用 --json 输出清单，或用 --html 输出离线编辑器")
            data = build_plan(old, args.rename or [])
            if args.html:
                outputs.append((args.html, ".html", planner_html(old, data)))
            lines.extend([summary(old), f"基准标识  {data['baseline']}"])
            lines.append(f"计划改动 {len(data['changes'])} 项" if data["changes"]
                         else "空清单，核对时任何变化都需要复核")
            if args.html:
                lines.append(f"打开 {args.html.name} 选择改动并下载清单")
            status = 0
        elif args.action == "verify":
            data = verify(old, load_reference(args.reference))
            status = int(data["status"] == "review")
            lines.append(summary(old))
            lines.append(f"对照表  {data['expected_pins']} 引脚 · {data['parts']} 器件核对料号")
            if data["mpns"]:
                lines.append(f"另有 {data['mpns']} 个器件核对厂商型号")
            lines.extend(data["differences"])
            lines.append(f"{'REVIEW' if status else 'PASS'}  {len(data['differences'])} 处差异 · 退出码 {status}")
        else:
            if args.intent and len(args.intent) != 1:
                raise FormatError("仅可指定一份 --intent 改动清单")
            new = connect(load_project(args.candidate, args.schematic))
            findings, data = compare(old, new, args.intent[0] if args.intent else None, args.strict_names)
            if args.html:
                from .render import html_report
                options = {"intent": data["intent"]} if args.intent else {}
                outputs.append((args.html, ".html", html_report(old, new, findings, args.strict_names, **options)))
            status = int(data["status"] == "review")
            lines.extend([f"基准  {summary(old)}", f"改版  {summary(new)}"])
            if args.intent:
                lines.extend(intent_summary(data["intent"]))
            else:
                blocking = sum(f.blocking for f in findings)
                left, right = old.by_pin(), new.by_pin()
                for f in findings:
                    lines.append(f"[{'复核' if f.blocking else '提示'} · {TITLES[f.code]}] {f.message}")
                    for key in f.pins[:6]:
                        lines.append(f"  {key}  {location(old, key, left)} → {location(new, key, right)}")
                    if len(f.pins) > 6:
                        lines.append(f"  另有 {len(f.pins) - 6} 个引脚，完整列表见 --json 或 --html")
                lines.append(f"{'REVIEW' if status else 'PASS'}  {blocking} 项待复核 · "
                             f"{len(findings) - blocking} 条提示 · 退出码 {status}")
        if args.json:
            outputs.append((args.json, ".json", json.dumps(data, ensure_ascii=False, indent=2) + "\n"))
        write_new(outputs)
        print("\n".join(lines))
        return status
    except (OSError, ValueError, RecursionError) as exc:
        print(f"ERROR  无法判定 · {exc} · 退出码 2", file=sys.stderr)
        return 2


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    raise SystemExit(main())
