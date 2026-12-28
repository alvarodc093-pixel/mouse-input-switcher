"""Códigos de entrada del estándar MCCS y lectura de la cadena de capacidades del monitor.

La entrada activa de un monitor es la función VCP 0x60 ("Input Source") del estándar MCCS
de VESA. El monitor anuncia qué valores admite en su cadena de capacidades, por ejemplo
``vcp(... 60(11 12 0F) ...)``: HDMI-1, HDMI-2 y DisplayPort-1.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

VCP_INPUT_SOURCE = 0x60

INPUT_NAMES: dict[int, str] = {
    0x01: "VGA-1",
    0x02: "VGA-2",
    0x03: "DVI-1",
    0x04: "DVI-2",
    0x05: "Compuesto-1",
    0x06: "Compuesto-2",
    0x07: "S-Video-1",
    0x08: "S-Video-2",
    0x09: "Sintonizador-1",
    0x0A: "Sintonizador-2",
    0x0B: "Sintonizador-3",
    0x0C: "Componente-1",
    0x0D: "Componente-2",
    0x0E: "Componente-3",
    0x0F: "DisplayPort-1",
    0x10: "DisplayPort-2",
    0x11: "HDMI-1",
    0x12: "HDMI-2",
}

_DISPLAYPORT = (0x0F, 0x10)
_HDMI = (0x11, 0x12)


def input_name(code: int) -> str:
    """Nombre legible de un código de entrada, o su valor hexadecimal si no es estándar."""
    return INPUT_NAMES.get(code, f"Entrada 0x{code:02X}")


def normalize_code(raw: int) -> int:
    """Algunos monitores repiten el código en el byte alto (0x0F0F); solo vale el bajo."""
    return raw & 0xFF


def parse_code(text: str | int) -> int:
    """Convierte "HDMI-1", "hdmi1", "0x11" o "17" en el código de entrada."""
    if isinstance(text, int):
        return text
    value = text.strip()
    wanted = re.sub(r"[\s_-]", "", value).lower()
    for code, name in INPUT_NAMES.items():
        if re.sub(r"[\s_-]", "", name).lower() == wanted:
            return code
    aliases = {"dp": 0x0F, "dp1": 0x0F, "dp2": 0x10, "hdmi": 0x11}
    if wanted in aliases:
        return aliases[wanted]
    try:
        code = int(value, 0)
    except ValueError:
        raise ValueError(f"Entrada desconocida: {text!r}") from None
    if not 0 < code <= 0xFF:
        raise ValueError(f"Código de entrada fuera de rango: {text!r}")
    return code


@dataclass(frozen=True)
class Capabilities:
    """Lo que interesa de la cadena de capacidades: el modelo y las funciones VCP."""

    model: str = ""
    vcp: dict[int, list[int]] = field(default_factory=dict)

    @property
    def inputs(self) -> list[int]:
        """Entradas que el monitor dice admitir en la función 0x60."""
        return list(self.vcp.get(VCP_INPUT_SOURCE, []))


def _top_level_groups(caps: str) -> dict[str, str]:
    """Separa ``(prot(monitor)model(X)vcp(...))`` en {"prot": "monitor", "model": "X", ...}."""
    text = caps.strip()
    if text.startswith("(") and text.endswith(")"):
        text = text[1:-1]
    groups: dict[str, str] = {}
    i = 0
    while i < len(text):
        match = re.compile(r"([A-Za-z_]+)\(").match(text, i)
        if not match:
            i += 1
            continue
        start = match.end()
        depth, j = 1, start
        while j < len(text) and depth:
            if text[j] == "(":
                depth += 1
            elif text[j] == ")":
                depth -= 1
            j += 1
        groups.setdefault(match.group(1).lower(), text[start : j - 1])
        i = j
    return groups


def _parse_vcp(body: str) -> dict[int, list[int]]:
    """``02 10 60(11 12 0F) D6(01 04)`` -> {0x02: [], 0x10: [], 0x60: [0x11, 0x12, 0x0F], ...}"""
    features: dict[int, list[int]] = {}
    last: int | None = None
    for token in re.finditer(r"\(([^()]*)\)|([0-9A-Fa-f]{2})", body):
        values, code = token.groups()
        if code is not None:
            last = int(code, 16)
            features.setdefault(last, [])
        elif last is not None:
            features[last] = [int(v, 16) for v in values.split()]
    return features


def parse_capabilities(caps: str) -> Capabilities:
    """Lee el modelo y las funciones VCP de la cadena de capacidades del monitor."""
    groups = _top_level_groups(caps)
    return Capabilities(
        model=groups.get("model", "").strip(),
        vcp=_parse_vcp(groups.get("vcp", "")),
    )


def default_inputs(supported: list[int], current: int | None) -> tuple[int, int] | None:
    """Elige (entrada del PC, entrada de la consola) para la primera configuración.

    El programa arranca en el PC, así que la entrada activa es la del PC. La de la consola
    es el primer HDMI distinto; si no hay, la primera otra entrada que admita el monitor.
    """
    if len(supported) < 2:
        return None
    if current in supported:
        pc = current
    else:
        pc = next((c for c in supported if c in _DISPLAYPORT), supported[0])
    others = [c for c in supported if c != pc]
    console = next((c for c in others if c in _HDMI), others[0])
    return pc, console
