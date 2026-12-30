"""Configuración del programa, guardada como JSON en %APPDATA%."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from .inputs import input_name, parse_code

log = logging.getLogger(__name__)

MOUSE_BUTTONS = ("middle", "x1", "x2")


def config_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(base) / "MouseInputSwitcher"


def default_path() -> Path:
    return config_dir() / "config.json"


@dataclass
class Config:
    # Modelo del monitor (o nombre de pantalla, como DISPLAY1). Vacío: se detecta solo.
    monitor: str = ""
    # Entradas como códigos MCCS; en el fichero se guardan con su nombre ("HDMI-1").
    pc_input: int | None = None
    console_input: int | None = None
    # Botón del ratón que cambia la entrada: "middle", "x1", "x2" o None.
    mouse_button: str | None = "x1"
    # Que el botón no haga además su acción normal (por ejemplo, "atrás" en el navegador).
    suppress_button: bool = True
    # Atajo de teclado opcional en formato pynput, por ejemplo "<ctrl>+<alt>+s".
    hotkey: str | None = None
    # Aviso de Windows en cada cambio (los errores se avisan siempre).
    notify_on_switch: bool = False
    # MAC de la consola: con ella, el botón solo va a la consola si contesta en la red
    # (encendida). Sin MAC, el botón cambia siempre.
    console_mac: str | None = None
    only_when_console_on: bool = True
    # Cambiar solo a la consola al encenderla, si no se está usando el PC.
    auto_switch: bool = False
    # Última IP en la que se vio la consola (se actualiza sola).
    console_ip: str | None = None

    def to_json(self) -> dict:
        data = asdict(self)
        for key in ("pc_input", "console_input"):
            if data[key] is not None:
                data[key] = input_name(data[key])
        return data

    @classmethod
    def from_json(cls, data: dict) -> Config:
        known = {f.name for f in fields(cls)}
        values = {k: v for k, v in data.items() if k in known}
        config = cls(**values)
        for key in ("pc_input", "console_input"):
            raw = getattr(config, key)
            if raw is None:
                continue
            try:
                setattr(config, key, parse_code(raw))
            except ValueError:
                log.warning("Entrada no válida en la configuración (%s=%r)", key, raw)
                setattr(config, key, None)
        if config.mouse_button not in (*MOUSE_BUTTONS, None):
            log.warning("Botón del ratón no válido: %r", config.mouse_button)
            config.mouse_button = None
        return config


def load(path: Path | None = None) -> Config:
    """Lee la configuración. Si el fichero no existe o está roto, vuelve a la de fábrica."""
    path = path or default_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Config()
    except (OSError, ValueError) as error:
        log.warning("No se ha podido leer %s (%s); uso la configuración de fábrica", path, error)
        return Config()
    if not isinstance(data, dict):
        return Config()
    return Config.from_json(data)


def save(config: Config, path: Path | None = None) -> None:
    path = path or default_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(config.to_json(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    temporary.replace(path)
