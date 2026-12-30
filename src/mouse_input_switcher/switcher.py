"""Alterna el monitor entre la entrada del PC y la de la consola."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Protocol

log = logging.getLogger(__name__)


class SwitchError(RuntimeError):
    """El monitor no ha aceptado el cambio de entrada."""


class ConsoleOff(RuntimeError):
    """Se ha pedido ir a la consola, pero está apagada o en reposo."""


class InputDevice(Protocol):
    def get_input(self) -> int | None: ...

    def set_input(self, code: int) -> bool: ...


class InputSwitcher:
    """Decide a qué entrada ir con cada pulsación y evita las dobles pulsaciones.

    Antes de cada cambio pregunta al monitor (~60 ms): si dice estar en la entrada del PC,
    se va a la consola; si dice cualquier otra cosa, se vuelve al PC.

    No se compara con la entrada de la consola porque algunos monitores contestan mal
    mientras la muestran (el ASUS PG27AQDM, mostrando HDMI-1, dice HDMI-2), pero la del PC
    sí la dicen bien. Y no basta con recordar dónde se dejó: el monitor vuelve solo al PC
    cuando la consola se duerme y se queda sin señal. Si el monitor no contesta, se usa la
    última entrada conocida.
    """

    def __init__(
        self,
        device: InputDevice,
        pc_input: int,
        console_input: int,
        cooldown: float = 1.5,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if pc_input == console_input:
            raise ValueError("La entrada del PC y la de la consola tienen que ser distintas")
        self.device = device
        self.pc_input = pc_input
        self.console_input = console_input
        self.cooldown = cooldown
        self._clock = clock
        self._last_switch: float | None = None
        self._last_known: int | None = None
        self._lock = threading.Lock()

    def sync(self) -> None:
        """Lee la entrada activa del monitor para saber de dónde se parte."""
        current = self.device.get_input()
        log.info("El monitor dice estar en %s", "?" if current is None else hex(current))
        with self._lock:
            if current is not None:
                self._last_known = current

    def on_pc(self) -> bool:
        """True si el monitor muestra el PC (o, si no contesta, si se dejó en el PC)."""
        current = self.device.get_input()
        if current is None:
            return self._last_known != self.console_input
        self._last_known = current
        return current == self.pc_input

    def next_input(self) -> int:
        return self.console_input if self.on_pc() else self.pc_input

    def toggle(self, console_ready: Callable[[], bool] | None = None) -> int | None:
        """Cambia a la otra entrada. Devuelve None si la pulsación llega demasiado pronto.

        El monitor tarda un par de segundos en cambiar de entrada; una segunda pulsación
        dentro de ``cooldown`` segundos se ignora para que no deshaga la primera.

        Con ``console_ready``, solo se va a la consola si devuelve True; si no, se lanza
        ConsoleOff y la pantalla no se toca. Volver al PC no se condiciona nunca.
        """
        with self._lock:
            now = self._clock()
            if self._last_switch is not None and now - self._last_switch < self.cooldown:
                return None
            target = self.next_input()
            if target == self.console_input and console_ready is not None and not console_ready():
                raise ConsoleOff("La consola está apagada o en reposo")
            self._apply(target)
            self._last_switch = now
            return target

    @property
    def current(self) -> int | None:
        """Entrada en la que se dejó el monitor (None si aún no se sabe)."""
        return self._last_known

    def switch_to(self, code: int) -> int:
        with self._lock:
            self._apply(code)
            self._last_switch = self._clock()
            return code

    def _apply(self, code: int) -> None:
        if not self.device.set_input(code):
            raise SwitchError(f"El monitor no ha aceptado la entrada 0x{code:02X}")
        self._last_known = code
