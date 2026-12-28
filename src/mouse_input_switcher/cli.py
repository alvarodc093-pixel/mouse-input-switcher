"""Línea de comandos. Sin argumentos abre el programa en la bandeja del sistema.

Las órdenes sirven para probar el monitor y para lanzar el cambio desde otros programas
(una macro de Razer Synapse, Logitech G Hub, un Stream Deck o un acceso directo).
"""

from __future__ import annotations

import argparse
import ctypes
import sys

from . import APP_NAME, __version__


def _attach_console() -> None:
    """El .exe no tiene consola propia; si se lanza desde una terminal, escribe en ella."""
    if sys.stdout is not None:
        return
    if ctypes.windll.kernel32.AttachConsole(-1):  # ATTACH_PARENT_PROCESS
        sys.stdout = open("CONOUT$", "w", encoding="utf-8")
        sys.stderr = sys.stdout


def _list() -> int:
    from . import ddc
    from .inputs import input_name

    monitors = ddc.list_monitors()
    try:
        if not monitors:
            print("No se ha encontrado ningún monitor.")
            return 1
        chosen = ddc.pick_monitor(monitors)
        for monitor in monitors:
            current = monitor.get_input()
            inputs = ", ".join(input_name(c) for c in monitor.capabilities.inputs)
            mark = "*" if monitor is chosen else " "
            print(f"{mark} {monitor.name}")
            print(f"    clave para --monitor: {monitor.key}")
            print(f"    entrada activa: {input_name(current) if current else 'no contesta'}")
            print(f"    entradas que anuncia: {inputs or 'ninguna (sin DDC/CI o sin la 0x60)'}")
        print("\n* el monitor que se usa por defecto")
        return 0
    finally:
        ddc.close_all(monitors)


def _with_monitor(name: str | None, action) -> int:
    from . import config as cfg
    from . import ddc

    config = cfg.load()
    monitors = ddc.list_monitors()
    try:
        monitor = ddc.pick_monitor(monitors, name or config.monitor)
        if monitor is None:
            print("No hay ningún monitor que cambie de entrada por DDC/CI.", file=sys.stderr)
            return 1
        return action(monitor, config)
    finally:
        ddc.close_all(monitors)


def _set(entry: str, monitor_name: str | None) -> int:
    from .inputs import input_name, parse_code

    try:
        code = parse_code(entry)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2

    def run(monitor, config):
        if not monitor.set_input(code):
            print(f"{monitor.name} no ha aceptado {input_name(code)}.", file=sys.stderr)
            return 1
        print(f"{monitor.name}: {input_name(code)}")
        return 0

    return _with_monitor(monitor_name, run)


def _toggle(monitor_name: str | None) -> int:
    from .inputs import default_inputs, input_name
    from .switcher import InputSwitcher, SwitchError

    def run(monitor, config):
        pc, console = config.pc_input, config.console_input
        if pc is None or console is None or pc == console:
            defaults = default_inputs(monitor.capabilities.inputs, monitor.get_input())
            if defaults is None:
                print("No sé entre qué entradas alternar.", file=sys.stderr)
                return 1
            pc, console = defaults
        try:
            target = InputSwitcher(monitor, pc, console).toggle()
        except SwitchError as error:
            print(error, file=sys.stderr)
            return 1
        print(f"{monitor.name}: {input_name(target)}")
        return 0

    return _with_monitor(monitor_name, run)


def main(argv: list[str] | None = None) -> int:
    _attach_console()
    parser = argparse.ArgumentParser(
        prog="mouse-input-switcher",
        description=f"{APP_NAME}: cambia la entrada del monitor con un botón del ratón. "
        "Sin opciones se queda en la bandeja del sistema.",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--list", action="store_true", help="muestra los monitores y sus entradas")
    group.add_argument("--set", metavar="ENTRADA", help="cambia a una entrada: HDMI-1, DP, 0x11…")
    group.add_argument("--toggle", action="store_true", help="alterna una vez entre PC y consola")
    parser.add_argument("--monitor", help="modelo o pantalla (DISPLAY1); por defecto el detectado")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    args = parser.parse_args(argv)

    if args.list:
        return _list()
    if args.set:
        return _set(args.set, args.monitor)
    if args.toggle:
        return _toggle(args.monitor)

    from .app import main as run_tray

    run_tray()
    return 0
