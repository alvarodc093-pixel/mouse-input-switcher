"""¿Está alguien usando el PC? Decide si un encendido de la consola es de verdad.

Por la red no se distingue que alguien encienda la consola de que se conecte sola en
reposo. Lo que sí cambia es la persona: quien la enciende tiene el mando en la mano y no
está tocando el ratón ni el teclado del PC. Si se está usando el PC, la consola que
aparece en la red casi seguro que se ha conectado sola, y cambiar cortaría la imagen.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes

SWITCH = "switch"
WAIT = "wait"
GIVE_UP = "give_up"


class WakeGate:
    """Ventana tras aparecer la consola: se cambia en cuanto el PC queda sin usar.

    - Si al aparecer la consola llevas ``idle_needed`` segundos sin tocar ratón ni teclado
      y no hay nada a pantalla completa, se cambia al momento.
    - Si estás usando el PC, se espera: si lo sueltas antes de ``window`` segundos (has
      cogido el mando), se cambia; si no, se deja estar.
    """

    def __init__(self, idle_needed: float = 3.0, window: float = 15.0) -> None:
        self.idle_needed = idle_needed
        self.window = window
        self._deadline: float | None = None

    @property
    def pending(self) -> bool:
        return self._deadline is not None

    def start(self, now: float) -> None:
        self._deadline = now + self.window

    def cancel(self) -> None:
        self._deadline = None

    def check(self, now: float, idle_seconds: float, busy: bool) -> str:
        if self._deadline is None:
            return GIVE_UP
        if idle_seconds >= self.idle_needed and not busy:
            self._deadline = None
            return SWITCH
        if now >= self._deadline:
            self._deadline = None
            return GIVE_UP
        return WAIT


class _LastInputInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def idle_seconds() -> float:
    """Segundos desde la última vez que se tocó el ratón o el teclado (GetLastInputInfo)."""
    info = _LastInputInfo(ctypes.sizeof(_LastInputInfo))
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    now = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
    return ((now - info.dwTime) & 0xFFFFFFFF) / 1000


# SHQueryUserNotificationState: 2 pantalla completa, 3 juego Direct3D, 4 presentación.
_BUSY_STATES = {2, 3, 4}


def fullscreen_busy() -> bool:
    """True si hay un juego, un vídeo o una presentación a pantalla completa."""
    state = ctypes.c_int(0)
    try:
        if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state)) != 0:
            return False
    except OSError:
        return False
    return state.value in _BUSY_STATES
