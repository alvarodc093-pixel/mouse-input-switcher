"""Acceso a los monitores por DDC/CI con la API de Windows (dxva2.dll).

DDC/CI es el canal por el que el PC habla con el monitor a través del propio cable de
vídeo (DisplayPort o HDMI). Es lo que permite cambiar el brillo o la entrada sin tocar los
botones del monitor.
"""

from __future__ import annotations

import ctypes
import json
import logging
import time
from ctypes import wintypes
from dataclasses import dataclass, field
from pathlib import Path

from .inputs import VCP_INPUT_SOURCE, Capabilities, normalize_code, parse_capabilities

log = logging.getLogger(__name__)

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_dxva2 = ctypes.WinDLL("dxva2", use_last_error=True)


class _PhysicalMonitor(ctypes.Structure):
    _fields_ = [
        ("hPhysicalMonitor", wintypes.HANDLE),
        ("szPhysicalMonitorDescription", wintypes.WCHAR * 128),
    ]


class _MonitorInfoEx(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
        ("szDevice", wintypes.WCHAR * 32),
    ]


class _DisplayDevice(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("DeviceName", wintypes.WCHAR * 32),
        ("DeviceString", wintypes.WCHAR * 128),
        ("StateFlags", wintypes.DWORD),
        ("DeviceID", wintypes.WCHAR * 128),
        ("DeviceKey", wintypes.WCHAR * 128),
    ]


_MonitorEnumProc = ctypes.WINFUNCTYPE(
    wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM
)

_user32.EnumDisplayMonitors.argtypes = [
    wintypes.HDC,
    ctypes.POINTER(wintypes.RECT),
    _MonitorEnumProc,
    wintypes.LPARAM,
]
_user32.EnumDisplayDevicesW.argtypes = [
    wintypes.LPCWSTR,
    wintypes.DWORD,
    ctypes.POINTER(_DisplayDevice),
    wintypes.DWORD,
]
_user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MonitorInfoEx)]
_dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR.argtypes = [
    wintypes.HMONITOR,
    ctypes.POINTER(wintypes.DWORD),
]
_dxva2.GetPhysicalMonitorsFromHMONITOR.argtypes = [
    wintypes.HMONITOR,
    wintypes.DWORD,
    ctypes.POINTER(_PhysicalMonitor),
]
_dxva2.DestroyPhysicalMonitor.argtypes = [wintypes.HANDLE]
_dxva2.GetCapabilitiesStringLength.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
_dxva2.CapabilitiesRequestAndCapabilitiesReply.argtypes = [
    wintypes.HANDLE,
    ctypes.c_char_p,
    wintypes.DWORD,
]
_dxva2.GetVCPFeatureAndVCPFeatureReply.argtypes = [
    wintypes.HANDLE,
    wintypes.BYTE,
    ctypes.c_void_p,
    ctypes.POINTER(wintypes.DWORD),
    ctypes.POINTER(wintypes.DWORD),
]
_dxva2.SetVCPFeature.argtypes = [wintypes.HANDLE, wintypes.BYTE, wintypes.DWORD]

# El bus DDC es lento y a veces no contesta a la primera.
_ATTEMPTS = 3
_RETRY_DELAY = 0.1


# Cadenas de capacidades ya leídas, por identificador de hardware del monitor (el código
# de fabricante y modelo de su EDID, como AUS27FD). Leerla por DDC/CI cuesta hasta 3 s en
# algunos monitores y no cambia, así que se guarda entre arranques.
_capabilities_cache: dict[str, str] = {}
_cache_changed = False


def load_capabilities_cache(path: Path) -> None:
    global _cache_changed
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if isinstance(data, dict):
        _capabilities_cache.update({str(k): str(v) for k, v in data.items()})
    _cache_changed = False


def save_capabilities_cache(path: Path) -> None:
    global _cache_changed
    if not _cache_changed:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_capabilities_cache, indent=2) + "\n", encoding="utf-8")
    _cache_changed = False


def _hardware_id(device: str, index: int) -> str:
    """``MONITOR\\AUS27FD\\{...}\\0003`` -> ``AUS27FD``. Es instantáneo: lo da Windows."""
    info = _DisplayDevice()
    info.cb = ctypes.sizeof(_DisplayDevice)
    if not _user32.EnumDisplayDevicesW(device, index, ctypes.byref(info), 0):
        return ""
    parts = info.DeviceID.split("\\")
    return parts[1] if len(parts) > 1 else ""


def _retry(call) -> bool:
    for attempt in range(_ATTEMPTS):
        if call():
            return True
        if attempt < _ATTEMPTS - 1:
            time.sleep(_RETRY_DELAY)
    return False


@dataclass
class Monitor:
    """Un monitor físico al que se puede hablar por DDC/CI."""

    handle: int
    description: str
    device: str
    hardware_id: str = ""
    _caps: Capabilities | None = field(default=None, repr=False)

    @property
    def capabilities(self) -> Capabilities:
        """Cadena de capacidades leída del monitor (tarda ~1 s, así que se guarda)."""
        if self._caps is None:
            self._caps = self._read_capabilities()
        return self._caps

    @property
    def key(self) -> str:
        """Identificador estable para la configuración: el modelo o el nombre de pantalla."""
        return self.capabilities.model or self.device

    @property
    def name(self) -> str:
        model = self.capabilities.model
        return f"{model} ({self.device})" if model else f"{self.description} ({self.device})"

    def _read_capabilities(self) -> Capabilities:
        global _cache_changed
        cached = _capabilities_cache.get(self.hardware_id) if self.hardware_id else None
        if cached:
            return parse_capabilities(cached)
        raw = self._request_capabilities()
        if raw and self.hardware_id:
            _capabilities_cache[self.hardware_id] = raw
            _cache_changed = True
        return parse_capabilities(raw)

    def _request_capabilities(self) -> str:
        length = wintypes.DWORD()
        handle = self.handle
        if not _retry(lambda: _dxva2.GetCapabilitiesStringLength(handle, ctypes.byref(length))):
            log.info("%s no devuelve su cadena de capacidades", self.device)
            return ""
        buffer = ctypes.create_string_buffer(length.value)
        if not _retry(
            lambda: _dxva2.CapabilitiesRequestAndCapabilitiesReply(self.handle, buffer, length)
        ):
            return ""
        return buffer.value.decode("ascii", errors="replace")

    def get_input(self) -> int | None:
        """Entrada activa, o None si el monitor no contesta."""
        current, maximum = wintypes.DWORD(), wintypes.DWORD()
        ok = _retry(
            lambda: _dxva2.GetVCPFeatureAndVCPFeatureReply(
                self.handle, VCP_INPUT_SOURCE, None, ctypes.byref(current), ctypes.byref(maximum)
            )
        )
        return normalize_code(current.value) if ok else None

    def set_input(self, code: int) -> bool:
        """Cambia la entrada. Devuelve False si el monitor no acepta la orden."""
        return _retry(lambda: _dxva2.SetVCPFeature(self.handle, VCP_INPUT_SOURCE, code))

    def close(self) -> None:
        if self.handle:
            _dxva2.DestroyPhysicalMonitor(self.handle)
            self.handle = 0


def list_monitors() -> list[Monitor]:
    """Todos los monitores físicos conectados. Hay que cerrarlos con :func:`close_all`."""
    monitors: list[Monitor] = []

    def visit(hmonitor, _hdc, _rect, _data):
        info = _MonitorInfoEx()
        info.cbSize = ctypes.sizeof(_MonitorInfoEx)
        device = info.szDevice if _user32.GetMonitorInfoW(hmonitor, ctypes.byref(info)) else ""
        count = wintypes.DWORD()
        if not _dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR(hmonitor, ctypes.byref(count)):
            return True
        physical = (_PhysicalMonitor * count.value)()
        if not _dxva2.GetPhysicalMonitorsFromHMONITOR(hmonitor, count.value, physical):
            return True
        for index, item in enumerate(physical):
            monitors.append(
                Monitor(
                    handle=item.hPhysicalMonitor,
                    description=item.szPhysicalMonitorDescription,
                    device=device.replace("\\\\.\\", ""),
                    hardware_id=_hardware_id(device, index),
                )
            )
        return True

    _user32.EnumDisplayMonitors(None, None, _MonitorEnumProc(visit), 0)
    return monitors


def close_all(monitors: list[Monitor]) -> None:
    for monitor in monitors:
        monitor.close()


def pick_monitor(monitors: list[Monitor], wanted: str = "") -> Monitor | None:
    """El monitor guardado en la configuración o, si no hay, el primero que cambia de entrada.

    Entre los que admiten varias entradas se prefiere uno que diga su modelo, porque así se
    reconoce aunque cambie el orden de las pantallas en Windows.
    """
    if wanted:
        for monitor in monitors:
            if wanted.lower() in (monitor.key.lower(), monitor.device.lower()):
                return monitor
    capable = [m for m in monitors if len(m.capabilities.inputs) >= 2]
    with_model = [m for m in capable if m.capabilities.model]
    if with_model:
        return with_model[0]
    return capable[0] if capable else None
