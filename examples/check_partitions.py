"""Randomized cross-check of the diagnosis decision against a direct partition oracle."""

from random import Random

from pinproof.audit import audit
from pinproof.model import Circuit, Net, Netlist, Pin, Point


def build(groups):
    buckets, pins = {}, {}
    for idx, group in enumerate(groups):
        ref, number = "U" + str(idx // 2), str(idx % 2 + 1)
        pin = Pin(ref, number, "", "", Point("P", 0, 0))
        buckets.setdefault(group, []).append(pin.key)
        pins[pin.key] = pin
    nets = tuple(Net("", tuple(sorted(keys))) for keys in buckets.values())
    return Netlist(Circuit("synthetic", (), False), pins, nets)


def check(count=20000):
    rng = Random(916)
    changed = 0
    for n in range(count):
        a = [rng.randrange(3) for _ in range(rng.randrange(2, 11))]
        b = a.copy()
        for _ in range(rng.randrange(5)):
            b[rng.randrange(len(b))] = rng.randrange(3)
        baseline, candidate = build(a), build(b)
        expected = {net.pins for net in baseline.nets} != {net.pins for net in candidate.nets}
        observed = any(f.blocking for f in audit(baseline, candidate, strict_names=True))
        if observed != expected:
            raise AssertionError((n, a, b, observed))
        changed += int(expected)
    print(f"groups={count} changed={changed} identical={count - changed} mismatches=0")


if __name__ == "__main__":
    check()
