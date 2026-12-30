"""Aviso en pantalla propio, para cuando las notificaciones de Windows están apagadas.

Una ventanita sin bordes, encima de todo, abajo en el centro de la pantalla principal, que
desaparece sola. No coge el foco, así que no interrumpe lo que se esté haciendo.
"""

from __future__ import annotations

import logging
import threading
import winreg

log = logging.getLogger(__name__)

_BACKGROUND = "#20262e"
_TEXT = "#ffffff"
_ACCENT = "#20968c"


def toasts_enabled() -> bool:
    """False si el usuario ha apagado las notificaciones de Windows para todo el sistema."""
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\PushNotifications"
        ) as key:
            value, _ = winreg.QueryValueEx(key, "ToastEnabled")
    except OSError:
        return True  # sin el valor, Windows las tiene encendidas
    return value != 0


def show(message: str, seconds: float = 2.5) -> None:
    threading.Thread(target=_run, args=(message, seconds), name="aviso", daemon=True).start()


def _run(message: str, seconds: float) -> None:
    try:
        import tkinter as tk

        root = tk.Tk()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.attributes("-alpha", 0.94)
        root.configure(bg=_ACCENT)
        frame = tk.Frame(root, bg=_BACKGROUND, padx=26, pady=16)
        frame.pack(padx=(4, 0), pady=0)  # franja de color a la izquierda
        tk.Label(
            frame,
            text=message,
            bg=_BACKGROUND,
            fg=_TEXT,
            font=("Segoe UI", 16),
            wraplength=520,
            justify="left",
        ).pack()
        root.update_idletasks()
        width, height = root.winfo_reqwidth(), root.winfo_reqheight()
        x = (root.winfo_screenwidth() - width) // 2
        y = root.winfo_screenheight() - height - 110
        root.geometry(f"+{x}+{y}")
        root.after(int(seconds * 1000), root.destroy)
        root.mainloop()
    except Exception:
        log.exception("No se ha podido mostrar el aviso en pantalla")
