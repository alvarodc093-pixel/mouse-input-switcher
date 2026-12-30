"""Detecta por la red que la consola está encendida.

En reposo, la Nintendo Switch deja de contestar a los ping casi del todo; encendida,
contesta sin parar. Medido en una red doméstica:

- empieza a contestar unos 2 s después de pulsar el botón del mando;
- en reposo se conecta sola a la red (descargas, avisos) cada 10-20 minutos, a veces
  durante más de 5 minutos, y entonces contesta exactamente igual que encendida (~3 ms, y
  con el mismo cortafuegos que no deja pasar ninguna conexión TCP ni UDP);
- se calla unos 10 s después de ponerla en reposo.

Por la red no se distingue un encendido de esas conexiones en reposo: ``WakeDetector``
avisa de que ha aparecido, y la aplicación decide si cambia mirando si se está usando el
PC (``activity.py``). ``ConsoleProbe`` contesta al momento si está encendida, para el
botón del ratón.

Dos modos según cuánto lleve dormida:

- Reposo profundo (más de ``deep_seconds``, lo normal): aviso ``WAKE`` en cuanto contesta.
  Si se calla antes de ``confirm_seconds``, ``LOST``; si sigue contestando, ``CONFIRMED``.
- Recién dormida (entre ``sleep_seconds`` y ``deep_seconds``): se espera a que conteste
  ``confirm_seconds`` seguidos (``WAKE_CONFIRMED``).

Al arrancar el programa no se sabe cuánto lleva dormida; si no contesta en
``sleep_seconds``, lo normal es que lleve horas, y se toma como reposo profundo.
"""

from __future__ import annotations

import ctypes
import logging
import re
import socket
import struct
import subprocess
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes

log = logging.getLogger(__name__)


WAKE = "wake"
WAKE_CONFIRMED = "wake_confirmed"
CONFIRMED = "confirmed"
LOST = "lost"


class WakeDetector:
    """Convierte la serie de ping (contesta / no contesta) en avisos de encendido.

    No sabe nada de redes: recibe muestras con su hora, así que se prueba con horas
    inventadas.
    """

    def __init__(
        self,
        sleep_seconds: float = 30,
        deep_seconds: float = 180,
        confirm_seconds: float = 6,
        lost_after: float = 2.0,
    ) -> None:
        self.sleep_seconds = sleep_seconds
        self.deep_seconds = deep_seconds
        self.confirm_seconds = confirm_seconds
        # Encendida también se pierde algún ping suelto (huecos de hasta ~1,1 s medidos):
        # solo un silencio más largo corta una racha o cuenta como que se ha vuelto a dormir.
        self.lost_after = lost_after
        self.asleep = False
        self.deep = False
        self.pending = False
        self._last_reply: float | None = None
        self._silent_since: float | None = None
        self._streak_start: float | None = None
        self._wake_at: float | None = None

    def feed(self, now: float, replied: bool) -> str | None:
        """Añade una muestra. Devuelve WAKE, WAKE_CONFIRMED, CONFIRMED, LOST o None."""
        if not replied:
            never_seen = self._last_reply is None
            if self._silent_since is None:
                self._silent_since = now if never_seen else self._last_reply
            silent = now - self._silent_since
            if silent >= self.lost_after:
                self._streak_start = None
                if self.pending:
                    self.pending = False
                    return LOST
            if silent >= self.sleep_seconds:
                self.asleep = True
                if never_seen or silent >= self.deep_seconds:
                    self.deep = True
            return None

        if self._streak_start is None:
            self._streak_start = now
        self._last_reply = now
        self._silent_since = None
        if not self.asleep:
            return None
        if self.deep and not self.pending:
            self.pending = True
            self._wake_at = now
            return WAKE
        if self.pending:
            if now - self._wake_at >= self.confirm_seconds:
                self._awake()
                return CONFIRMED
            return None
        if now - self._streak_start >= self.confirm_seconds:
            self._awake()
            return WAKE_CONFIRMED
        return None

    def _awake(self) -> None:
        self.asleep = self.deep = self.pending = False


# ---------------------------------------------------------------------------- red


def normalize_mac(mac: str) -> str:
    """``AA:BB:CC:DD:EE:FF`` o ``aa-bb-cc-dd-ee-ff`` -> ``aa-bb-cc-dd-ee-ff``."""
    digits = re.sub(r"[^0-9a-fA-F]", "", mac).lower()
    if len(digits) != 12:
        raise ValueError(f"Dirección MAC no válida: {mac!r}")
    return "-".join(digits[i : i + 2] for i in range(0, 12, 2))


def parse_arp_table(text: str) -> dict[str, str]:
    """Salida de ``arp -a`` -> {ip: mac} de las entradas dinámicas."""
    pattern = r"(\d+\.\d+\.\d+\.\d+)\s+([0-9a-fA-F]{2}(?:-[0-9a-fA-F]{2}){5})\s+din"
    return {ip: mac.lower() for ip, mac in re.findall(pattern, text)}


def arp_table() -> dict[str, str]:
    result = subprocess.run(
        ["arp", "-a"],
        # Sin consola (el .exe), stdin no es válido y hay que darle uno explícito.
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return parse_arp_table(result.stdout)


def ip_of(mac: str) -> str | None:
    wanted = normalize_mac(mac)
    for ip, found in arp_table().items():
        if found == wanted:
            return ip
    return None


_iphlpapi = ctypes.WinDLL("iphlpapi", use_last_error=True)
_iphlpapi.IcmpCreateFile.restype = wintypes.HANDLE
_iphlpapi.IcmpCloseHandle.argtypes = [wintypes.HANDLE]
_iphlpapi.IcmpSendEcho.argtypes = [
    wintypes.HANDLE,
    wintypes.ULONG,
    ctypes.c_void_p,
    wintypes.WORD,
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.DWORD,
    wintypes.DWORD,
]
_iphlpapi.IcmpSendEcho.restype = wintypes.DWORD
_iphlpapi.SendARP.argtypes = [
    wintypes.ULONG,
    wintypes.ULONG,
    ctypes.c_void_p,
    ctypes.POINTER(wintypes.ULONG),
]
_PAYLOAD = b"mis"


def mac_of(ip: str) -> str | None:
    """MAC del aparato que tiene esa IP, preguntando por ARP (SendARP), o None."""
    address = struct.unpack("<I", socket.inet_aton(ip))[0]
    buffer = (ctypes.c_ubyte * 8)()
    length = wintypes.ULONG(6)
    if _iphlpapi.SendARP(address, 0, buffer, ctypes.byref(length)) != 0:
        return None
    return "-".join(f"{b:02x}" for b in buffer[: length.value])


def ping(ip: str, timeout_ms: int = 400) -> bool:
    """Un ping con la API de Windows (IcmpSendEcho), sin lanzar ping.exe."""
    address = struct.unpack("<I", socket.inet_aton(ip))[0]
    handle = _iphlpapi.IcmpCreateFile()
    try:
        reply = ctypes.create_string_buffer(256)
        count = _iphlpapi.IcmpSendEcho(
            handle, address, _PAYLOAD, len(_PAYLOAD), None, reply, len(reply), timeout_ms
        )
        # ICMP_ECHO_REPLY: Address (4 bytes) y Status (4 bytes); 0 es IP_SUCCESS.
        return count > 0 and struct.unpack_from("<I", reply, 4)[0] == 0
    finally:
        _iphlpapi.IcmpCloseHandle(handle)


def sweep(network_prefix: str) -> None:
    """Ping a toda la subred /24 para que Windows apunte las MAC en su tabla ARP."""
    with ThreadPoolExecutor(max_workers=64) as pool:
        list(pool.map(lambda i: ping(f"{network_prefix}.{i}", 300), range(1, 255)))


def local_prefix() -> str | None:
    """Los tres primeros números de la IP del PC en la red local (192.168.1)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))  # no envía nada: solo elige la interfaz
            return probe.getsockname()[0].rsplit(".", 1)[0]
    except OSError:
        return None


class ConsoleWatcher:
    """Hilo que hace ping a la consola y avisa cuando se enciende."""

    INTERVAL = 0.1
    TIMEOUT_MS = 250
    FIND_EVERY = 60  # segundos entre búsquedas de la IP mientras no se conoce

    def __init__(
        self,
        mac: str,
        known_ip: str | None,
        on_event: Callable[[str], None],
        on_ip: Callable[[str], None],
    ) -> None:
        self.mac = normalize_mac(mac)
        self.ip = known_ip
        self._on_event = on_event
        self._on_ip = on_ip
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="consola", daemon=True)
        self.detector = WakeDetector()

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _find_ip(self) -> None:
        ip = ip_of(self.mac)
        if ip is None:
            prefix = local_prefix()
            if prefix:
                sweep(prefix)
                ip = ip_of(self.mac)
        if ip and ip != self.ip:
            log.info("Consola encontrada en %s", ip)
            self.ip = ip
            self._on_ip(ip)

    def _is_console(self) -> bool:
        """La IP puede haber pasado a otro aparato: se comprueba la MAC antes de actuar."""
        return (arp_table().get(self.ip) or mac_of(self.ip)) == self.mac

    def _run(self) -> None:
        # Un fallo puntual (la red, un adaptador que cambia) no puede dejar sin vigilancia
        # el resto de la sesión: se apunta y se sigue.
        while not self._stop.is_set():
            try:
                self._loop()
            except Exception:
                log.exception("Fallo vigilando la consola; sigo")
                self._stop.wait(5)

    def _loop(self) -> None:
        next_find = 0.0
        was_asleep = self.detector.asleep
        while not self._stop.is_set():
            now = time.monotonic()
            if self.ip is None:
                if now >= next_find:
                    self._find_ip()
                    next_find = now + self.FIND_EVERY
                if self.ip is None:
                    self._stop.wait(1)
                    continue
            event = self.detector.feed(time.monotonic(), ping(self.ip, self.TIMEOUT_MS))
            if self.detector.asleep != was_asleep:
                was_asleep = self.detector.asleep
                log.info("Consola %s", "en reposo" if was_asleep else "despierta")
            if event in (WAKE, WAKE_CONFIRMED) and not self._is_console():
                log.info("%s ya no es la consola; la busco de nuevo", self.ip)
                self.detector.pending = False
                self.ip = None
                next_find = 0.0
            elif event is not None:
                log.info("Consola: %s", event)
                self._on_event(event)
            self._stop.wait(self.INTERVAL)


class ConsoleProbe:
    """Dice si la consola está encendida, buscándola por su MAC si ha cambiado de IP."""

    PING_TRIES = 2
    TIMEOUT_MS = 300

    def __init__(
        self,
        mac: str,
        known_ip: str | None = None,
        on_ip: Callable[[str], None] | None = None,
    ) -> None:
        self.mac = normalize_mac(mac)
        self.ip = known_ip
        self._on_ip = on_ip

    def is_on(self) -> bool:
        # Lo normal: la IP de siempre contesta (unos milisegundos).
        if self.ip and self._answers(self.ip):
            return True
        # Puede haber cambiado de IP: primero la tabla ARP de Windows y, si no está,
        # un ping a toda la subred (~1 s) para que aparezca.
        for refresh in (False, True):
            if refresh:
                prefix = local_prefix()
                if not prefix:
                    break
                sweep(prefix)
            ip = ip_of(self.mac)
            if ip and ip != self.ip and self._answers(ip):
                log.info("Consola encontrada en %s", ip)
                self.ip = ip
                if self._on_ip is not None:
                    self._on_ip(ip)
                return True
        return False

    def _answers(self, ip: str) -> bool:
        """Contesta al ping y es de verdad la consola (la IP pudo pasar a otro aparato)."""
        if not any(ping(ip, self.TIMEOUT_MS) for _ in range(self.PING_TRIES)):
            return False
        # Tras un ping que contesta, la tabla ARP de Windows tiene esa IP al día (~20 ms);
        # SendARP pregunta a la red y puede tardar más de un segundo.
        return (arp_table().get(ip) or mac_of(ip)) == self.mac
