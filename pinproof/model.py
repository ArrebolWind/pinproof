"""Small immutable geometry and netlist types. Coordinates are in sheet units."""

from dataclasses import dataclass


class FormatError(ValueError):
    """Cannot establish connectivity with sufficient confidence."""


@dataclass(frozen=True, order=True)
class Point:
    sheet: str
    x: int | float
    y: int | float


@dataclass(frozen=True)
class Pin:
    ref: str
    number: str
    role: str
    part: str
    at: Point
    value: str = ""
    mpn: str = ""

    @property
    def key(self):
        return self.ref + "." + self.number

    def require_identity(self, ref, number):
        # A dotted key is kept for readable existing reports. It is not an
        # injective encoding of the two original fields (U1.A + 1 vs U1 + A.1).
        if (self.ref, self.number) != (ref, number):
            raise FormatError(f"引脚标记 {self.key} 对应不同的位号和脚号，无法一一核对")


@dataclass(frozen=True)
class Wire:
    name: str
    lines: tuple[tuple[Point, Point], ...]


@dataclass(frozen=True)
class Sheet:
    name: str
    pins: tuple[Pin, ...]
    wires: tuple[Wire, ...]
    flags: tuple[tuple[Point, str], ...]


@dataclass(frozen=True)
class Circuit:
    name: str
    sheets: tuple[Sheet, ...]
    cross_page: bool


@dataclass(frozen=True)
class Net:
    name: str
    pins: tuple[str, ...]


@dataclass
class Netlist:
    circuit: Circuit
    pins: dict[str, Pin]
    nets: tuple[Net, ...]

    def by_pin(self):
        return {key: net for net in self.nets for key in net.pins}
