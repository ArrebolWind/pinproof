"""Replay the public CLI examples. Run once in a fresh clone from its root."""

from pathlib import Path
import subprocess
import sys

from generate import build


def run():
    out = Path("out/replay")
    build(out)
    baseline = (out / "base" / "lamp.eprj3").as_posix()
    scenarios = [
        ("inspect", 0, ["inspect", baseline]),
        ("verify", 0, ["verify", baseline, "examples/expected.json"]),
    ]
    for name, code in [("reverse", 1), ("open", 1), ("merge", 1), ("mixed", 1),
                       ("rename", 0), ("repair", 0), ("unsupported", 2)]:
        command = ["compare", baseline, (out / name / "lamp.eprj3").as_posix()]
        if name == "mixed":
            command += ["--html", "out/replay/mixed.html", "--json", "out/replay/mixed.json"]
        scenarios.append((name, code, command))
        if name == "rename":
            scenarios.append(("strict", 1, command + ["--strict-names"]))
    with (out / "session.txt").open("x", encoding="utf8", newline="\n") as log:
        for name, expected, args in scenarios:
            result = subprocess.run([sys.executable, "-m", "pinproof", *args], capture_output=True,
                                    text=True, encoding="utf-8", check=False)
            log.write(f"## {name}\n$ python -m pinproof {' '.join(args)}\n")
            log.write(result.stdout + result.stderr + f"[exit {result.returncode}]\n\n")
            print(f"{name:12} {result.returncode} / {expected}")
            if result.returncode != expected:
                raise SystemExit(f"{name}: unexpected status, see out/replay/session.txt")
    print("OK  out/replay/session.txt  out/replay/mixed.html  out/replay/mixed.json")


if __name__ == "__main__":
    run()
