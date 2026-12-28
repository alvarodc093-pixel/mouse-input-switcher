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


class InputDevice(Protocol):
    def get_input(self) -> int | None: ...

    def set_input(self, code: int) -> bool: ...


class InputSwitcher:
    """Decide a qué entrada ir con cada pulsación y evita las dobles pulsaciones.

    Se vuelve al PC si el monitor dice estar en la consola o si la última orden fue ir a
    la consola; en cualquier otro caso se va a la consola.

    No basta con preguntar al monitor: algunos (como el ASUS PG27AQDM) contestan mal a la
    lectura de la entrada mientras muestran la señal de otra fuente, y la pulsación de
    vuelta repetiría la consola. Si alguien vuelve al PC con el botón del monitor, la
    siguiente pulsación manda el PC otra vez (no cambia nada) y la de después, la consola.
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

    def next_input(self) -> int:
        current = self.device.get_input()
        log.info("El monitor dice estar en %s", "?" if current is None else hex(current))
        if self.console_input in (current, self._last_known):
            return self.pc_input
        return self.console_input

    def toggle(self) -> int | None:
        """Cambia a la otra entrada. Devuelve None si la pulsación llega demasiado pronto.

        El monitor tarda un par de segundos en cambiar de entrada; una segunda pulsación
        dentro de ``cooldown`` segundos se ignora para que no deshaga la primera.
        """
        with self._lock:
            now = self._clock()
            if self._last_switch is not None and now - self._last_switch < self.cooldown:
                return None
            target = self.next_input()
            self._apply(target)
            self._last_switch = now
            return target

    def switch_to(self, code: int) -> int:
        with self._lock:
            self._apply(code)
            self._last_switch = self._clock()
            return code

    def _apply(self, code: int) -> None:
        if not self.device.set_input(code):
            raise SwitchError(f"El monitor no ha aceptado la entrada 0x{code:02X}")
        self._last_known = code
