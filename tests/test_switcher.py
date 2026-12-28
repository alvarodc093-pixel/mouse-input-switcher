import pytest

from mouse_input_switcher.switcher import InputSwitcher, SwitchError

DP, HDMI1, HDMI2 = 0x0F, 0x11, 0x12


class FakeMonitor:
    def __init__(self, current=DP, readable=True, accepts=True):
        self.current = current
        self.readable = readable
        self.accepts = accepts
        self.writes = []
        self.reads = 0

    def get_input(self):
        self.reads += 1
        return self.current if self.readable else None

    def set_input(self, code):
        self.writes.append(code)
        if self.accepts:
            self.current = code
        return self.accepts


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


def make(monitor, clock=None):
    return InputSwitcher(monitor, pc_input=DP, console_input=HDMI1, clock=clock or Clock())


def test_del_pc_a_la_consola_y_vuelta():
    clock = Clock()
    monitor = FakeMonitor(current=DP)
    switcher = make(monitor, clock)
    assert switcher.toggle() == HDMI1
    clock.now += 5
    assert switcher.toggle() == DP
    assert monitor.writes == [HDMI1, DP]


def test_desde_otra_entrada_va_a_la_consola():
    assert make(FakeMonitor(current=HDMI2)).toggle() == HDMI1


def test_ignora_la_doble_pulsacion():
    clock = Clock()
    monitor = FakeMonitor()
    switcher = make(monitor, clock)
    assert switcher.toggle() == HDMI1
    clock.now += 0.4
    assert switcher.toggle() is None
    clock.now += 1.2
    assert switcher.toggle() == DP
    assert monitor.writes == [HDMI1, DP]


def test_si_no_se_puede_leer_usa_la_ultima_entrada():
    clock = Clock()
    monitor = FakeMonitor(readable=False)
    switcher = make(monitor, clock)
    assert switcher.toggle() == HDMI1
    clock.now += 5
    assert switcher.toggle() == DP


def test_vuelve_al_pc_aunque_el_monitor_conteste_mal():
    # El PG27AQDM, mostrando la consola, puede decir que sigue en DisplayPort.
    clock = Clock()
    monitor = FakeMonitor()
    switcher = make(monitor, clock)
    assert switcher.toggle() == HDMI1
    monitor.current = DP
    clock.now += 5
    assert switcher.toggle() == DP


def test_cambio_hecho_desde_el_monitor():
    clock = Clock()
    monitor = FakeMonitor()
    switcher = make(monitor, clock)
    switcher.toggle()
    monitor.current = DP  # alguien vuelve al PC con el botón del monitor
    clock.now += 5
    assert switcher.toggle() == DP  # no cambia nada
    clock.now += 5
    assert switcher.toggle() == HDMI1


def test_consola_puesta_desde_el_monitor():
    monitor = FakeMonitor(current=HDMI1)
    assert make(monitor).toggle() == DP


def test_error_si_el_monitor_rechaza_la_orden():
    clock = Clock()
    monitor = FakeMonitor(accepts=False)
    switcher = make(monitor, clock)
    with pytest.raises(SwitchError):
        switcher.toggle()
    # Un fallo no activa la espera: se puede reintentar enseguida.
    monitor.accepts = True
    assert switcher.toggle() == HDMI1


def test_cambio_directo():
    monitor = FakeMonitor()
    assert make(monitor).switch_to(HDMI2) == HDMI2
    assert monitor.current == HDMI2


def test_entradas_iguales():
    with pytest.raises(ValueError):
        InputSwitcher(FakeMonitor(), pc_input=DP, console_input=DP)


def test_una_sola_orden_por_pulsacion():
    clock = Clock()
    monitor = FakeMonitor()
    switcher = make(monitor, clock)
    switcher.sync()
    for _ in range(4):
        clock.now += 5
        switcher.toggle()
    assert monitor.reads == 1
    assert monitor.writes == [HDMI1, DP, HDMI1, DP]


def test_sync_parte_de_la_entrada_real():
    monitor = FakeMonitor(current=HDMI1)
    switcher = make(monitor)
    switcher.sync()
    assert switcher.toggle() == DP


def test_sync_sin_respuesta_no_borra_lo_sabido():
    clock = Clock()
    monitor = FakeMonitor()
    switcher = make(monitor, clock)
    switcher.toggle()
    monitor.readable = False
    switcher.sync()
    clock.now += 5
    assert switcher.toggle() == DP
