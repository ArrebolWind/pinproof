"""Replay an LED net rename through the real PinProof CLI on synthetic inputs."""

import argparse
import json
from pathlib import Path
import subprocess
import sys

if __package__:
    from .generate import build, dump
else:
    from generate import build, dump


ROOT = Path(__file__).resolve().parents[1]
PLAN = "intent-rename.json"
SHEET = "sch/Status/P1.esch2"
GROUPS = ("expected", "missing", "unexpected")
SCENARIOS = (
    # Output stem, explanation, baseline, candidate, exit code, group counts.
    ("01-missing", "尚未改名", "base", "base", 1, (0, 3, 0)),
    ("02-renamed", "仅按计划改名", "base", "rename", 0, (3, 0, 0)),
    ("03-typo", "错拼为 LED_INN", "base", "typo", 1, (0, 3, 3)),
    ("04-extra", "改名正确，但 R1 变为 10 kΩ 且 TP2.1 断开", "base", "extra", 1, (3, 0, 3)),
    ("05-fixed", "恢复 1 kΩ 和 TP2.1 连线，保留新网名", "base", "fixed", 0, (3, 0, 0)),
    ("06-stale", "改用已更名的基准，旧清单过期", "fixed", "rename", 2, None),
)


def variant(inputs, source, name, edits):
    """Append newer records to a new fixture, retaining the edit history."""
    original, target = inputs / source, inputs / name
    manifest = json.loads((original / "lamp.eprj3").read_text(encoding="utf-8"))
    manifest["name"] = name
    lines = (original / SHEET).read_text(encoding="utf-8").splitlines()
    latest = {}
    ticket = 0
    for line in lines:
        head, body = line.split("||", 1)
        header = json.loads(head)
        ticket = max(ticket, header["ticket"])
        if header.get("id") in edits:
            latest[header["id"]] = (header, json.loads(body.removesuffix("|")))
    for key, changes in edits.items():
        header, record = latest[key]
        ticket += 1
        lines.append(dump({**header, "ticket": ticket}) + "||" + dump({**record, **changes}) + "|")
    (target / SHEET).parent.mkdir(parents=True)
    (target / "lamp.eprj3").write_text(dump(manifest), encoding="utf-8")
    (target / SHEET).write_text("\n".join(lines), encoding="utf-8", newline="\n")


def sample_inputs(inputs):
    """Fresh synthetic examples shared with the offline desktop demo."""
    build(inputs)
    variant(inputs, "rename", "typo", {"anode:NET": {"value": "LED_INN"}})
    variant(inputs, "rename", "extra", {"R1:Value": {"value": "10k"}, "out-1": {"startY": 32}})
    variant(inputs, "extra", "fixed", {"R1:Value": {"value": "1k"}, "out-1": {"startY": 20}})


def prepare(out):
    inputs = out / "inputs"
    sample_inputs(inputs)
    result = subprocess.run(
        [sys.executable, "-B", "-m", "pinproof", "plan", inputs / "base/lamp.eprj3",
         "--rename", "LED_A", "LED_IN", "--json", out / PLAN, "--html", out / "plan.html"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=False,
    )
    if result.returncode or not (out / "plan.html").is_file():
        raise ValueError("基准改名计划未能生成")
    expected = json.loads(Path(__file__).with_name(PLAN).read_text(encoding="utf-8"))
    if json.loads((out / PLAN).read_text(encoding="utf-8")) != expected:
        raise ValueError("由旧图生成的计划与独立保存的预期不一致")


def run_case(out, log, stem, title, before, after, code, wanted):
    base, candidate = (f"inputs/{name}/lamp.eprj3" for name in (before, after))
    report, page = out / (stem + ".json"), out / (stem + ".html")
    result = subprocess.run(
        [sys.executable, "-B", "-m", "pinproof", "compare", out / base, out / candidate,
         "--intent", out / PLAN, "--json", report, "--html", page],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=False,
    )
    # The replay commands omit output flags so they also work after reports exist.
    log.write(f'\n## {stem} · {title}\n')
    log.write(f'python -B -m pinproof compare "$out/{base}" "$out/{candidate}" --intent "$out/{PLAN}"\n')
    if result.returncode != code or "Traceback" in result.stderr:
        raise ValueError(f"{stem} 预期退出码 {code}，实际 {result.returncode}")

    row = {"id": stem, "title": title, "baseline": base, "candidate": candidate,
           "exit_code": result.returncode, "expected_exit": code, "counts": None}
    if wanted is None:
        if ("清单与基准不一致" not in result.stderr or result.stdout or report.exists() or page.exists()):
            raise ValueError(f"{stem} 未正确拒绝过期清单")
        row["error"] = stem + ".txt"
        (out / row["error"]).write_text(result.stderr, encoding="utf-8", newline="\n")
        detail = f"无法判定，未出具报告 · {row['error']}"
    else:
        data = json.loads(report.read_text(encoding="utf-8"))
        counts = tuple(len(data["intent"][group]) for group in GROUPS)
        status = "review" if code else "pass"
        if (counts != wanted or data["status"] != status or result.stderr
                or f'<body class="{status}">' not in page.read_text(encoding="utf-8")):
            raise ValueError(f"{stem} 报告与验收要求不符，预期 {wanted}，实际 {counts}")
        row.update(counts=dict(zip(GROUPS, counts)), html=page.name, json=report.name)
        detail = f"已完成 {counts[0]} · 漏改 {counts[1]} · 计划外 {counts[2]} · {page.name} / {report.name}"
    line = f"{stem}  {title}\n  退出码 {result.returncode} · {detail}"
    print(line)
    log.write(result.stdout + result.stderr + line + "\n")
    return row


def main():
    parser = argparse.ArgumentParser(description="用合成原理图复演一次逐脚改名核验")
    parser.add_argument("--out", type=Path, default=Path("out/intent"), help="新目录，默认 out/intent")
    destination = parser.parse_args().out
    out = destination.absolute()
    try:
        out.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        print("输出目录已存在，未改动原文件。请用 --out 指定新目录。", file=sys.stderr)
        return 2
    except OSError:
        print("无法新建输出目录，请检查路径和写入权限。", file=sys.stderr)
        return 2

    goal = "仅将 D1.1、R1.2、TP1.1 所在的 LED_A 改名为 LED_IN，其他连接和器件值维持原状。"
    print(goal)
    print("报告目录 · out/intent" if destination == Path("out/intent") else "报告保存在 --out 指定的新目录。")
    print("逐脚计数，R1 的阻值改变会涉及 R1.1 和 R1.2 两项。")
    try:
        prepare(out)
        with (out / "session.txt").open("x", encoding="utf-8", newline="\n") as log:
            log.write(goal + "\n在项目根目录用 PowerShell 重跑。若使用 --out，请替换下一行的目录。\n")
            log.write("$out = 'out/intent'\n")
            cases = [run_case(out, log, *case) for case in SCENARIOS]
        summary = {"goal": goal, "plan": PLAN, "cases": cases}
        (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                                          encoding="utf-8", newline="\n")
    except ValueError as exc:
        print(f"复演失败 · {exc}", file=sys.stderr)
        return 1
    except (KeyError, OSError, TypeError):
        print("复演失败，请检查示例输入、输出目录权限及报告格式。", file=sys.stderr)
        return 1
    print(f"{len(cases)}/{len(SCENARIOS)} 次核验符合预期 · session.txt · summary.json")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    raise SystemExit(main())
