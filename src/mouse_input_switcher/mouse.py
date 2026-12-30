"""Escucha un botón del ratón en todo el sistema con un gancho de bajo nivel de Windows.

pynput instala el gancho (``WH_MOUSE_LL``) y llama a ``_filter`` con cada mensaje del
ratón antes de que llegue a las aplicaciones. Ahí se reconoce el botón elegido y, si se
pide, se bloquea para que no haga también su acción normal.

El filtro corre dentro del gancho de Windows: tiene que volver enseguida o Windows quita
el gancho. Por eso solo avisa con callbacks rápidos (meter una tarea en una cola) y el
cambio de entrada, que tarda, se hace en otro hilo.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

log = logging.getLogger(__name__)

WM_MBUTTONDOWN = 0x0207
WM_MBUTTONUP = 0x0208
WM_XBUTTONDOWN = 0x020B
WM_XBUTTONUP = 0x020C
_XBUTTONS = {1: "x1", 2: "x2"}

# Los botones izquierdo y derecho no se ofrecen: bloquearlos dejaría el ratón inservible.
BUTTON_LABELS = {
    "middle": "Botón central (rueda)",
    "x1": "Lateral trasero (X1, «atrás»)",
    "x2": "Lateral delantero (X2, «adelante»)",
}


def classify(msg: int, mouse_data: int) -> tuple[str, bool] | None:
    """Traduce un mensaje del gancho a (botón, pulsado) si es un botón que se puede usar."""
    if msg in (WM_MBUTTONDOWN, WM_MBUTTONUP):
        return "middle", msg == WM_MBUTTONDOWN
    if msg in (WM_XBUTTONDOWN, WM_XBUTTONUP):
        button = _XBUTTONS.get((mouse_data >> 16) & 0xFFFF)
        if button:
            return button, msg == WM_XBUTTONDOWN
    return None


class MouseTrigger:
    """Llama a ``on_press`` cada vez que se pulsa el botón configurado."""

    def __init__(self, on_press: Callable[[], None]) -> None:
        self.button: str | None = None
        self.suppress = True
        self._on_press = on_press
        self._capture: Callable[[str], None] | None = None
        self._swallowed: set[str] = set()
        self._lock = threading.Lock()
        self._listener = None

    def start(self) -> None:
        from pynput import mouse

        self._listener = mouse.Listener(win32_event_filter=self._filter)
        self._listener.start()

    def stop(self) -> None:
        if self._listener is not None:
            self._listener.stop()
            self._listener = None

    def capture_next(self, callback: Callable[[str], None] | None) -> None:
        """La próxima pulsación de un botón válido se pasa a ``callback`` y no se ejecuta.

        Sirve para elegir el botón pulsándolo. ``None`` cancela la espera.
        """
        with self._lock:
            self._capture = callback

    def handle(self, msg: int, mouse_data: int) -> bool:
        """Procesa un mensaje. Devuelve True si hay que bloquearlo."""
        hit = classify(msg, mouse_data)
        if hit is None:
            return False
        button, pressed = hit

        if not pressed:
            # La suelta de un botón cuya pulsación se bloqueó también se bloquea.
            if button in self._swallowed:
                self._swallowed.discard(button)
                return True
            return False

        with self._lock:
            capture, self._capture = self._capture, None
        if capture is not None:
            self._swallowed.add(button)
            capture(button)
            return True

        if button == self.button:
            self._on_press()
            if self.suppress:
                self._swallowed.add(button)
                return True
        return False

    def _filter(self, msg, data) -> bool:
        if self.handle(msg, data.mouseData):
            self._listener.suppress_event()
        return True


class DoublePress:
    """Distingue una pulsación de dos seguidas (botón del ratón o atajo).

    Una pulsación llama a ``on_single`` pasados ``window`` segundos, si no llega otra
    antes; dos seguidas llaman a ``on_double`` al momento.
    """

    def __init__(
        self,
        on_single: Callable[[], None],
        on_double: Callable[[], None],
        window: float = 0.35,
        timer_factory: Callable[[float, Callable[[], None]], threading.Timer] = threading.Timer,
    ) -> None:
        self.on_single = on_single
        self.on_double = on_double
        self.window = window
        self._timer_factory = timer_factory
        self._timer = None
        self._lock = threading.Lock()

    def press(self) -> None:
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
                double = True
            else:
                self._timer = self._timer_factory(self.window, self._fire)
                self._timer.daemon = True
                self._timer.start()
                double = False
        if double:
            self.on_double()

    def _fire(self) -> None:
        with self._lock:
            if self._timer is None:
                return
            self._timer = None
        self.on_single()
