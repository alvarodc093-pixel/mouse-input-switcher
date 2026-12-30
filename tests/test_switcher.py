import pytest

from mouse_input_switcher.switcher import ConsoleOff, InputSwitcher, SwitchError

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


def test_desde_otra_entrada_vuelve_al_pc():
    # Cualquier entrada que no sea la del PC cuenta como consola (ver el PG27AQDM).
    assert make(FakeMonitor(current=HDMI2)).toggle() == DP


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


def test_sync_sin_respuesta_no_borra_lo_sabido():
    clock = Clock()
    monitor = FakeMonitor()
    switcher = make(monitor, clock)
    switcher.toggle()
    monitor.readable = False
    switcher.sync()
    clock.now += 5
    assert switcher.toggle() == DP


def test_vuelve_al_pc_aunque_el_monitor_conteste_mal():
    # El PG27AQDM, mostrando la consola por HDMI-1, dice estar en HDMI-2.
    clock = Clock()
    monitor = FakeMonitor()
    switcher = make(monitor, clock)
    assert switcher.toggle() == HDMI1
    monitor.current = HDMI2
    clock.now += 5
    assert switcher.toggle() == DP


def test_monitor_que_vuelve_solo_al_pc():
    # La consola se duerme y el monitor, sin señal, vuelve solo a DisplayPort.
    clock = Clock()
    monitor = FakeMonitor()
    switcher = make(monitor, clock)
    switcher.toggle()
    monitor.current = DP
    assert switcher.on_pc()
    clock.now += 5
    assert switcher.toggle() == HDMI1


def test_on_pc_sin_respuesta_usa_lo_ultimo():
    monitor = FakeMonitor()
    switcher = make(monitor)
    switcher.toggle()
    monitor.readable = False
    assert not switcher.on_pc()


def test_no_va_a_la_consola_si_esta_apagada():
    monitor = FakeMonitor(current=DP)
    switcher = make(monitor)
    with pytest.raises(ConsoleOff):
        switcher.toggle(console_ready=lambda: False)
    assert monitor.writes == []
    # La pulsación rechazada no cuenta para el tiempo de espera entre cambios.
    assert switcher.toggle(console_ready=lambda: True) == HDMI1


def test_volver_al_pc_no_pregunta_por_la_consola():
    monitor = FakeMonitor(current=HDMI2)  # el PG27AQDM mostrando la consola
    asked = []
    switcher = make(monitor)
    assert switcher.toggle(console_ready=lambda: asked.append(1) or False) == DP
    assert asked == []
