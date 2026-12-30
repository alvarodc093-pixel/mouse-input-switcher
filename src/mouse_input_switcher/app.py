"""Aplicación de la bandeja del sistema: une el monitor, el ratón y el menú.

Hilos:
- el de pystray, que atiende el icono y el menú;
- el del gancho del ratón (pynput), que solo mete tareas en la cola;
- el trabajador, que saca las tareas de la cola y habla con el monitor, porque una orden
  DDC/CI tarda decenas de milisegundos y no puede bloquear el ratón ni el menú.
"""

from __future__ import annotations

import ctypes
import logging
import os
import queue
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

import pystray
from pystray import Menu, MenuItem

from . import APP_NAME, __version__, activity, autostart, ddc, osd, presence
from . import config as cfg
from .icon import make_icon
from .inputs import default_inputs, input_name
from .mouse import BUTTON_LABELS, DoublePress, MouseTrigger
from .switcher import ConsoleOff, InputSwitcher, SwitchError

log = logging.getLogger(__name__)

CAPTURE_SECONDS = 15
WAKE_CHECK_SECONDS = 0.5
# Al iniciar sesión, el monitor puede tardar en contestar: 24 intentos cada 5 s (2 min).
CONNECT_ATTEMPTS = 24
CONNECT_RETRY_SECONDS = 5


class App:
    def __init__(self, config_path: Path | None = None) -> None:
        self.config_path = config_path or cfg.default_path()
        self.first_run = not self.config_path.exists()
        self.config = cfg.load(self.config_path)
        self.monitors: list[ddc.Monitor] = []
        self.monitor: ddc.Monitor | None = None
        self.switcher: InputSwitcher | None = None
        self.tasks: queue.Queue = queue.Queue()
        # Una pulsación cambia de entrada; dos seguidas activan o desactivan el cambio
        # automático (para jugar en portátil: el PC no puede saber si la consola está en
        # el dock).
        self.presses = DoublePress(
            on_single=lambda: self.tasks.put(("toggle",)),
            on_double=lambda: self.tasks.put(("auto_toggle",)),
        )
        self.mouse = MouseTrigger(on_press=self.presses.press)
        self.hotkeys = None
        self.probe: presence.ConsoleProbe | None = None
        self.watcher: presence.ConsoleWatcher | None = None
        self.gate = activity.WakeGate()
        self._wake_event: str | None = None
        self._auto_pending = False
        self._portable_icon = False
        self._capture_id = 0
        self.icon = pystray.Icon(
            "MouseInputSwitcher", make_icon(64), APP_NAME, menu=Menu(self._menu_items)
        )

    # ------------------------------------------------------------------ ciclo de vida

    def run(self) -> None:
        self.icon.run(setup=self._setup)

    def _setup(self, icon: pystray.Icon) -> None:
        icon.visible = True
        threading.Thread(target=self._worker, name="trabajador", daemon=True).start()
        self.tasks.put(("start",))

    def _worker(self) -> None:
        while True:
            task = self.tasks.get()
            if task is None:
                return
            kind, *args = task
            try:
                getattr(self, f"_do_{kind}")(*args)
            except Exception:
                log.exception("Fallo en la tarea %s", kind)
                self.notify("Algo ha fallado. Los detalles están en app.log.")

    def _do_start(self) -> None:
        # Primero el ratón y el atajo: buscar el monitor tarda unos segundos (hay que leer
        # la cadena de capacidades de cada pantalla) y una pulsación en ese rato se queda en
        # la cola hasta que esté listo, en vez de perderse.
        self._apply_mouse_settings()
        self.mouse.start()
        self._start_hotkey()
        log.info("Arrancado (versión %s): escuchando el ratón y el atajo", __version__)
        self._update_probe()
        self._update_watcher()
        self._do_connect(1)

    def _do_connect(self, attempt: int) -> None:
        """Busca el monitor. Al iniciar sesión puede no contestar aún: se reintenta."""
        connected = self.connect()
        self._refresh()
        if not connected:
            if attempt < CONNECT_ATTEMPTS:
                log.info("Monitor no disponible (intento %d); reintento", attempt)
                timer = threading.Timer(
                    CONNECT_RETRY_SECONDS, lambda: self.tasks.put(("connect", attempt + 1))
                )
                timer.daemon = True
                timer.start()
                return
            self.notify(
                "No encuentro un monitor que cambie de entrada por DDC/CI. "
                "Comprueba que DDC/CI está activado en el menú del monitor."
            )
        elif self.first_run:
            button = BUTTON_LABELS.get(self.config.mouse_button or "", "el icono de la bandeja")
            self.notify(
                f"Listo. {button} cambia entre {input_name(self.switcher.pc_input)} (PC) y "
                f"{input_name(self.switcher.console_input)} (consola). "
                "Se cambia desde el icono de la bandeja."
            )
            self.first_run = False

    def quit(self) -> None:
        self.mouse.stop()
        if self.watcher is not None:
            self.watcher.stop()
        if self.hotkeys is not None:
            self.hotkeys.stop()
        self.tasks.put(None)
        ddc.close_all(self.monitors)
        self.icon.stop()

    # ------------------------------------------------------------------ monitor

    def connect(self) -> bool:
        """Busca el monitor y prepara el conmutador. Vale también para reconectar."""
        cache = cfg.config_dir() / "capabilities.json"
        ddc.load_capabilities_cache(cache)
        ddc.close_all(self.monitors)
        self.monitors = ddc.list_monitors()
        self.monitor = ddc.pick_monitor(self.monitors, self.config.monitor)
        ddc.save_capabilities_cache(cache)
        self.switcher = None
        if self.monitor is None:
            log.warning("Ningún monitor admite el cambio de entrada por DDC/CI")
            return False

        changed = self.config.monitor != self.monitor.key
        self.config.monitor = self.monitor.key
        pc, console = self.config.pc_input, self.config.console_input
        if pc is None or console is None or pc == console:
            start = pc if pc is not None else self.monitor.get_input()
            defaults = default_inputs(self.monitor.capabilities.inputs, start)
            if defaults is None:
                log.warning("%s no anuncia entradas a las que cambiar", self.monitor.name)
                return False
            pc, console = defaults
            self.config.pc_input, self.config.console_input = pc, console
            changed = True
        if changed:
            self.save()

        self.switcher = InputSwitcher(self.monitor, pc, console)
        self.switcher.sync()
        log.info(
            "Monitor %s: PC %s, consola %s", self.monitor.name, input_name(pc), input_name(console)
        )
        return True

    def _switch(self, action) -> int | None:
        """Ejecuta un cambio; si falla, reconecta una vez (el monitor pudo desconectarse)."""
        if self.switcher is None and not self.connect():
            self.notify("No hay ningún monitor al que cambiar la entrada.")
            return None
        try:
            return action(self.switcher)
        except SwitchError:
            log.info("El monitor no contesta; lo busco de nuevo")
        if not self.connect():
            self.notify("El monitor ha dejado de contestar por DDC/CI.")
            return None
        try:
            return action(self.switcher)
        except SwitchError:
            self.notify("El monitor no ha aceptado el cambio de entrada.")
            return None

    def _do_toggle(self) -> None:
        """Botón del ratón o atajo: a la consola solo si está encendida; al PC, siempre."""
        self._auto_pending = False
        self.gate.cancel()
        check = self.probe.is_on if self._gate_console() else None
        try:
            target = self._switch(lambda s: s.toggle(console_ready=check))
        except ConsoleOff:
            log.info("La consola no contesta: no cambio")
            self.notify("La consola está apagada o en reposo: sigo en el PC.")
            return
        self._after_switch(target)

    # ------------------------------------------------------------------ consola por la red

    def _gate_console(self) -> bool:
        return self.config.only_when_console_on and self.probe is not None

    def _update_probe(self) -> None:
        """Prepara la comprobación de la consola si hay una MAC configurada."""
        self.probe = None
        if not self.config.console_mac:
            return
        try:
            self.probe = presence.ConsoleProbe(
                self.config.console_mac, self.config.console_ip, on_ip=self._do_console_ip
            )
        except ValueError:
            self.notify(f"La MAC de la consola «{self.config.console_mac}» no es válida.")
            return
        if self.config.only_when_console_on:
            log.info("Solo se irá a la consola si contesta en la red (%s)", self.probe.mac)

    def _do_console_ip(self, ip: str) -> None:
        self.config.console_ip = ip
        if self.probe is not None:
            self.probe.ip = ip
        self.save()

    def _update_watcher(self) -> None:
        """Arranca o para la vigilancia de la consola según la configuración."""
        wanted = self.config.auto_switch and self.probe is not None
        if wanted and self.watcher is None:
            self.watcher = presence.ConsoleWatcher(
                self.probe.mac,
                self.config.console_ip,
                on_event=lambda event: self.tasks.put(("console_event", event)),
                on_ip=lambda ip: self.tasks.put(("console_ip", ip)),
            )
            self.watcher.start()
            log.info("Vigilando la consola %s", self.probe.mac)
        elif not wanted and self.watcher is not None:
            self.watcher.stop()
            self.watcher = None
            self.gate.cancel()

    def _do_console_event(self, event: str) -> None:
        """La consola aparece en la red: se cambia solo si no se está usando el PC."""
        if event in (presence.WAKE, presence.WAKE_CONFIRMED):
            self._auto_pending = False
            if self.switcher is not None and not self.switcher.on_pc():
                return
            self._wake_event = event
            self.gate.start(time.monotonic())
            self._do_wake_check()
        elif event == presence.LOST:
            self.gate.cancel()
            # Era la consola conectándose sola en reposo: se vuelve al PC si nadie ha
            # tocado nada desde el cambio automático.
            if self._auto_pending and self.switcher is not None and not self.switcher.on_pc():
                self._switch(lambda s: s.switch_to(s.pc_input))
                log.info("Falsa alarma: vuelvo al PC")
            self._auto_pending = False
        elif event == presence.CONFIRMED:
            self._auto_pending = False

    def _do_wake_check(self) -> None:
        idle = activity.idle_seconds()
        busy = activity.fullscreen_busy()
        decision = self.gate.check(time.monotonic(), idle, busy)
        if decision == activity.WAIT:
            timer = threading.Timer(WAKE_CHECK_SECONDS, lambda: self.tasks.put(("wake_check",)))
            timer.daemon = True
            timer.start()
        elif decision == activity.GIVE_UP:
            log.info("Consola en la red, pero se está usando el PC: no cambio")
        elif self.switcher is not None and self.switcher.on_pc():
            target = self._switch(lambda s: s.switch_to(s.console_input))
            if target is not None:
                # Solo un cambio inmediato puede ser una falsa alarma que haya que deshacer.
                self._auto_pending = self._wake_event == presence.WAKE
                log.info("Cambio automático a %s (PC sin usar %.0f s)", input_name(target), idle)
                if self.config.notify_on_switch:
                    self.notify(f"Consola encendida: {input_name(target)}")

    def _do_set(self, code: int) -> None:
        self._auto_pending = False
        self.gate.cancel()
        target = self._switch(lambda s: s.switch_to(code))
        self._after_switch(target)

    def _after_switch(self, target: int | None) -> None:
        if target is None:
            return
        log.info("Entrada cambiada a %s", input_name(target))
        if self.config.notify_on_switch:
            self.notify(f"Entrada: {input_name(target)}")

    # ------------------------------------------------------------------ ratón y teclado

    def _apply_mouse_settings(self) -> None:
        self.mouse.button = self.config.mouse_button
        self.mouse.suppress = self.config.suppress_button

    def _start_hotkey(self) -> None:
        if not self.config.hotkey:
            return
        from pynput import keyboard

        try:
            keys = keyboard.HotKey.parse(self.config.hotkey)
        except ValueError:
            self.notify(f"El atajo «{self.config.hotkey}» no es válido.")
            return
        hotkey = keyboard.HotKey(keys, self.presses.press)

        # No se usa keyboard.GlobalHotKeys porque descarta las teclas inyectadas, y así
        # llegan las que manda el software del ratón (Razer Synapse, Logitech G Hub…)
        # cuando se le asigna el atajo a un botón.
        def on_press(key):
            hotkey.press(self.hotkeys.canonical(key))

        def on_release(key):
            hotkey.release(self.hotkeys.canonical(key))

        self.hotkeys = keyboard.Listener(on_press=on_press, on_release=on_release)
        self.hotkeys.start()

    def _do_bind(self, button: str) -> None:
        self.config.mouse_button = button
        self._apply_mouse_settings()
        self.save()
        self._refresh()
        self.notify(f"Guardado: {BUTTON_LABELS[button]} cambia la entrada.")

    def _start_capture(self) -> None:
        self._capture_id += 1
        capture_id = self._capture_id
        self.mouse.capture_next(lambda button: self.tasks.put(("bind", button)))
        self.notify(
            "Pulsa ahora el botón del ratón que quieras usar: la rueda o uno de los laterales."
        )

        def expire():
            if self._capture_id == capture_id:
                self.mouse.capture_next(None)

        timer = threading.Timer(CAPTURE_SECONDS, expire)
        timer.daemon = True
        timer.start()

    # ------------------------------------------------------------------ menú

    def _menu_items(self):
        c = self.config
        ready = self.switcher is not None
        pc = input_name(c.pc_input) if c.pc_input is not None else "?"
        console = input_name(c.console_input) if c.console_input is not None else "?"
        supported = self.monitor.capabilities.inputs if self.monitor else []
        capable = [m for m in self.monitors if len(m.capabilities.inputs) >= 2]

        items = [
            MenuItem("Cambiar de entrada", self._task("toggle"), default=True, enabled=ready),
            MenuItem(f"Ir a la consola ({console})", self._set_input_now("console"), enabled=ready),
            MenuItem(f"Volver al PC ({pc})", self._set_input_now("pc"), enabled=ready),
            Menu.SEPARATOR,
            MenuItem(
                "Botón del ratón",
                Menu(
                    MenuItem("Elegir pulsándolo…", self._action(self._start_capture)),
                    Menu.SEPARATOR,
                    *[
                        MenuItem(
                            label,
                            self._set_option("mouse_button", button),
                            checked=self._is_option("mouse_button", button),
                            radio=True,
                        )
                        for button, label in BUTTON_LABELS.items()
                    ],
                    MenuItem(
                        "Ninguno",
                        self._set_option("mouse_button", None),
                        checked=self._is_option("mouse_button", None),
                        radio=True,
                    ),
                    Menu.SEPARATOR,
                    MenuItem(
                        "Bloquear su acción normal",
                        self._flip_option("suppress_button"),
                        checked=self._is_option("suppress_button", True),
                    ),
                ),
            ),
            MenuItem(
                "Entrada de la consola",
                Menu(*self._input_choices("console_input", supported)),
                enabled=bool(supported),
            ),
            MenuItem(
                "Entrada del PC",
                Menu(*self._input_choices("pc_input", supported)),
                enabled=bool(supported),
            ),
        ]
        if len(capable) > 1:
            items.append(
                MenuItem(
                    "Monitor",
                    Menu(
                        *[
                            MenuItem(
                                m.name,
                                self._choose_monitor(m.key),
                                checked=self._is_option("monitor", m.key),
                                radio=True,
                            )
                            for m in capable
                        ]
                    ),
                )
            )
        items += [
            Menu.SEPARATOR,
            MenuItem(
                "Cambiar solo al encender la consola",
                self._action(self._toggle_auto_switch),
                checked=self._is_option("auto_switch", True),
                enabled=self.probe is not None,
            ),
            MenuItem(
                "Ir a la consola solo si está encendida",
                self._flip_option("only_when_console_on"),
                checked=self._is_option("only_when_console_on", True),
                enabled=self.probe is not None,
            ),
            MenuItem(
                "Avisar en cada cambio",
                self._flip_option("notify_on_switch"),
                checked=self._is_option("notify_on_switch", True),
            ),
            MenuItem(
                "Iniciar con Windows",
                self._action(self._toggle_autostart),
                checked=lambda item: autostart.is_enabled(),
            ),
            MenuItem("Abrir la configuración", self._action(self._open_config)),
            MenuItem(f"Salir ({APP_NAME} {__version__})", self._action(self.quit)),
        ]
        return items

    def _input_choices(self, field: str, supported: list[int]) -> list[MenuItem]:
        return [
            MenuItem(
                input_name(code),
                self._set_input_option(field, code),
                checked=self._is_option(field, code),
                radio=True,
            )
            for code in supported
        ]

    # Fábricas de acciones: pystray mira cuántos argumentos tiene cada callable, así que
    # se crean funciones de (icon, item) en vez de lambdas con valores por defecto.

    def _action(self, function):
        def action(icon, item):
            function()

        return action

    def _task(self, *task):
        return self._action(lambda: self.tasks.put(task))

    def _set_input_now(self, which: str):
        def run():
            code = self.config.pc_input if which == "pc" else self.config.console_input
            if code is not None:
                self.tasks.put(("set", code))

        return self._action(run)

    def _is_option(self, field: str, value):
        def checked(item):
            return getattr(self.config, field) == value

        return checked

    def _set_option(self, field: str, value):
        def run():
            setattr(self.config, field, value)
            self._apply_mouse_settings()
            self.save()
            self._refresh()

        return self._action(run)

    def _flip_option(self, field: str):
        def run():
            setattr(self.config, field, not getattr(self.config, field))
            self._apply_mouse_settings()
            self.save()
            self._refresh()

        return self._action(run)

    def _set_input_option(self, field: str, code: int):
        def run():
            other = "pc_input" if field == "console_input" else "console_input"
            if getattr(self.config, other) == code:
                # Elegir para la consola la entrada del PC (o al revés) las intercambia.
                setattr(self.config, other, getattr(self.config, field))
            setattr(self.config, field, code)
            self.save()
            self.switcher = InputSwitcher(
                self.monitor, self.config.pc_input, self.config.console_input
            )
            self._refresh()

        return self._action(run)

    def _choose_monitor(self, key: str):
        def run():
            if self.config.monitor == key:
                return
            self.config.monitor = key
            self.config.pc_input = self.config.console_input = None
            self.tasks.put(("reconnect",))

        return self._action(run)

    def _do_reconnect(self) -> None:
        self.connect()
        self._refresh()

    def _toggle_auto_switch(self) -> None:
        self.config.auto_switch = not self.config.auto_switch
        self.save()
        self._update_watcher()
        self._refresh()

    def _do_auto_toggle(self) -> None:
        """Doble pulsación: activa o desactiva el cambio automático y lo avisa."""
        if self.probe is None:
            self.notify("El cambio automático necesita la MAC de la consola en la configuración.")
            return
        self._toggle_auto_switch()
        log.info("Cambio automático %s", "activado" if self.config.auto_switch else "desactivado")
        if self.config.auto_switch:
            self.notify("Cambio automático activado: consola en el dock.")
        else:
            self.notify("Cambio automático desactivado: modo portátil.")

    def _toggle_autostart(self) -> None:
        if autostart.is_enabled():
            autostart.disable()
        else:
            autostart.enable()
        self._refresh()

    def _open_config(self) -> None:
        self.save()
        os.startfile(self.config_path)  # abre el JSON con el editor del usuario

    # ------------------------------------------------------------------ utilidades

    def save(self) -> None:
        cfg.save(self.config, self.config_path)

    def notify(self, message: str) -> None:
        log.info("Aviso: %s", message)
        if not osd.toasts_enabled():
            # Con las notificaciones de Windows apagadas, el aviso no llegaría.
            osd.show(message)
            return
        try:
            self.icon.notify(message, APP_NAME)
        except Exception:
            log.exception("No se ha podido mostrar el aviso")

    def _refresh(self) -> None:
        if self.switcher is not None and self.monitor is not None:
            title = (
                f"{APP_NAME}\n{self.monitor.capabilities.model or self.monitor.device}: "
                f"PC {input_name(self.switcher.pc_input)} ⇄ "
                f"consola {input_name(self.switcher.console_input)}"
            )
        else:
            title = f"{APP_NAME}\nSin monitor compatible"
        portable = self.probe is not None and not self.config.auto_switch
        if portable:
            title += "\nModo portátil: sin cambio automático"
        if portable != self._portable_icon:
            self._portable_icon = portable
            self.icon.icon = make_icon(64, portable=portable)
        self.icon.title = title[:127]
        self.icon.update_menu()


def _setup_logging() -> None:
    folder = cfg.config_dir()
    folder.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        folder / "app.log", maxBytes=256_000, backupCount=1, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])


def _already_running() -> bool:
    """Un mutex con nombre evita tener dos copias escuchando el mismo botón."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    # El identificador se guarda en el módulo para que el mutex viva lo que el proceso.
    global _MUTEX
    _MUTEX = kernel32.CreateMutexW(None, False, "Local\\MouseInputSwitcher")
    return ctypes.get_last_error() == 183  # ERROR_ALREADY_EXISTS


_MUTEX = None


def main() -> None:
    _setup_logging()
    if _already_running():
        log.info("Ya hay otra copia abierta; salgo")
        return
    App().run()
