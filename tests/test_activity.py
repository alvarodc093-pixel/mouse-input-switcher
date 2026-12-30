from mouse_input_switcher.activity import GIVE_UP, SWITCH, WAIT, WakeGate


def test_con_el_pc_sin_usar_cambia_al_momento():
    gate = WakeGate(idle_needed=3, window=15)
    gate.start(0)
    assert gate.check(0, idle_seconds=40, busy=False) == SWITCH
    assert not gate.pending


def test_si_sueltas_el_raton_para_coger_el_mando_cambia():
    gate = WakeGate(idle_needed=3, window=15)
    gate.start(0)
    assert gate.check(0, idle_seconds=1, busy=False) == WAIT
    assert gate.check(2, idle_seconds=3, busy=False) == SWITCH


def test_si_sigues_usando_el_pc_no_cambia():
    gate = WakeGate(idle_needed=3, window=15)
    gate.start(0)
    for t in range(15):
        assert gate.check(t, idle_seconds=0.5, busy=False) == WAIT
    assert gate.check(15, idle_seconds=0.5, busy=False) == GIVE_UP
    assert not gate.pending


def test_con_un_juego_o_video_a_pantalla_completa_no_cambia():
    gate = WakeGate(idle_needed=3, window=15)
    gate.start(0)
    assert gate.check(0, idle_seconds=60, busy=True) == WAIT
    assert gate.check(15, idle_seconds=75, busy=True) == GIVE_UP


def test_cancelada_no_cambia():
    gate = WakeGate()
    gate.start(0)
    gate.cancel()
    assert gate.check(1, idle_seconds=60, busy=False) == GIVE_UP
