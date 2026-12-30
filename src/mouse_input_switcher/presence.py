"""Comprueba por la red si la consola está encendida.

Encendida, la Nintendo Switch contesta a los ping sin parar (unos 3 ms en una red
doméstica); en reposo deja de contestar. Se pregunta solo al pulsar el botón, para no
cambiar a una entrada sin imagen.

Por qué no se cambia solo cuando se enciende: en reposo la consola se conecta a la red
cada 10-20 minutos (descargas, avisos), a veces durante más de un minuto, y contesta
exactamente igual que encendida. Tampoco el monitor dice si hay señal en el HDMI mientras
muestra otra entrada. Sin una señal fiable, cambiar solo cortaba la imagen del PC en
falso; por eso el cambio lo decide siempre una pulsación.
"""

from __future__ import annotations

import ctypes
import logging
import re
import socket
import struct
import subprocess
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes

log = logging.getLogger(__name__)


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
