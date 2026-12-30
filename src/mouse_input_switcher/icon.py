"""Icono del programa dibujado con Pillow: un monitor con dos flechas de cambio."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

_FRAME = (236, 239, 244, 255)
_SCREEN = (32, 150, 140, 255)
# Pantalla gris: cambio automático desactivado (modo portátil).
_SCREEN_PORTABLE = (112, 120, 130, 255)
_ARROW = (255, 255, 255, 255)


def make_icon(size: int = 64, portable: bool = False) -> Image.Image:
    # Se dibuja a 4x y se reduce para que los bordes salgan suaves.
    big = size * 4
    s = big / 64
    image = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    def box(x0, y0, x1, y1):
        return [round(x0 * s), round(y0 * s), round(x1 * s), round(y1 * s)]

    def points(*coords):
        return [(round(x * s), round(y * s)) for x, y in coords]

    draw.rounded_rectangle(box(3, 6, 61, 46), radius=round(6 * s), fill=_FRAME)
    draw.rounded_rectangle(
        box(7, 10, 57, 42), radius=round(3 * s), fill=_SCREEN_PORTABLE if portable else _SCREEN
    )
    draw.rectangle(box(28, 46, 36, 53), fill=_FRAME)
    draw.rounded_rectangle(box(18, 53, 46, 58), radius=round(2 * s), fill=_FRAME)

    # Flecha superior hacia la derecha y flecha inferior hacia la izquierda.
    draw.rectangle(box(15, 18, 40, 22), fill=_ARROW)
    draw.polygon(points((39, 13), (49, 20), (39, 27)), fill=_ARROW)
    draw.rectangle(box(24, 30, 49, 34), fill=_ARROW)
    draw.polygon(points((25, 25), (15, 32), (25, 39)), fill=_ARROW)

    return image.resize((size, size), Image.LANCZOS)


def save_ico(path: Path) -> None:
    """Guarda el icono en .ico con varios tamaños, para el ejecutable."""
    path.parent.mkdir(parents=True, exist_ok=True)
    make_icon(256).save(path, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (256, 256)])
