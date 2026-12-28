from mouse_input_switcher.mouse import (
    WM_MBUTTONDOWN,
    WM_MBUTTONUP,
    WM_XBUTTONDOWN,
    WM_XBUTTONUP,
    MouseTrigger,
    classify,
)

WM_LBUTTONDOWN = 0x0201
WM_MOUSEMOVE = 0x0200
X1 = 1 << 16
X2 = 2 << 16


def test_classify():
    assert classify(WM_XBUTTONDOWN, X1) == ("x1", True)
    assert classify(WM_XBUTTONUP, X2) == ("x2", False)
    assert classify(WM_MBUTTONDOWN, 0) == ("middle", True)
    assert classify(WM_MBUTTONUP, 0) == ("middle", False)


def test_classify_ignora_el_resto():
    assert classify(WM_LBUTTONDOWN, 0) is None
    assert classify(WM_MOUSEMOVE, 0) is None
    assert classify(WM_XBUTTONDOWN, 3 << 16) is None


def make(button="x1", suppress=True):
    presses = []
    trigger = MouseTrigger(lambda: presses.append(1))
    trigger.button = button
    trigger.suppress = suppress
    return trigger, presses


def test_pulsar_el_boton_elegido():
    trigger, presses = make()
    assert trigger.handle(WM_XBUTTONDOWN, X1) is True
    assert trigger.handle(WM_XBUTTONUP, X1) is True
    assert presses == [1]


def test_otro_boton_pasa_sin_tocar():
    trigger, presses = make()
    assert trigger.handle(WM_XBUTTONDOWN, X2) is False
    assert trigger.handle(WM_XBUTTONUP, X2) is False
    assert trigger.handle(WM_LBUTTONDOWN, 0) is False
    assert presses == []


def test_sin_bloquear_la_accion_normal():
    trigger, presses = make(suppress=False)
    assert trigger.handle(WM_XBUTTONDOWN, X1) is False
    assert trigger.handle(WM_XBUTTONUP, X1) is False
    assert presses == [1]


def test_sin_boton_configurado():
    trigger, presses = make(button=None)
    assert trigger.handle(WM_XBUTTONDOWN, X1) is False
    assert presses == []


def test_elegir_boton_pulsandolo():
    trigger, presses = make(button=None)
    chosen = []
    trigger.capture_next(chosen.append)
    assert trigger.handle(WM_MBUTTONDOWN, 0) is True
    assert trigger.handle(WM_MBUTTONUP, 0) is True
    assert chosen == ["middle"]
    assert presses == []
    # La captura es de una sola pulsación.
    assert trigger.handle(WM_MBUTTONDOWN, 0) is False


def test_cancelar_la_captura():
    trigger, _ = make()
    chosen = []
    trigger.capture_next(chosen.append)
    trigger.capture_next(None)
    trigger.handle(WM_XBUTTONDOWN, X2)
    assert chosen == []
