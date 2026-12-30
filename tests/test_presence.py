import pytest

from mouse_input_switcher import presence
from mouse_input_switcher.presence import (
    CONFIRMED,
    LOST,
    WAKE,
    WAKE_CONFIRMED,
    ConsoleProbe,
    WakeDetector,
    normalize_mac,
    parse_arp_table,
)

MAC = "aa-bb-cc-dd-ee-ff"


class FakeNetwork:
    """Una red de mentira: qué IP contesta al ping, de quién es cada IP y la tabla ARP."""

    def __init__(self, monkeypatch, online=(), owners=None, arp=None, arp_after_sweep=None):
        self.online = set(online)
        self.owners = owners or {}
        self.arp = dict(arp or {})
        self.arp_after_sweep = arp_after_sweep
        self.pings = []
        self.sweeps = 0
        monkeypatch.setattr(presence, "ping", self.ping)
        monkeypatch.setattr(presence, "mac_of", lambda ip: self.owners.get(ip))
        monkeypatch.setattr(presence, "arp_table", lambda: dict(self.arp))
        monkeypatch.setattr(presence, "sweep", self.sweep)
        monkeypatch.setattr(presence, "local_prefix", lambda: "192.168.1")

    def ping(self, ip, timeout_ms=400):
        self.pings.append(ip)
        return ip in self.online

    def sweep(self, prefix):
        self.sweeps += 1
        if self.arp_after_sweep is not None:
            self.arp.update(self.arp_after_sweep)


def test_encendida_en_su_ip_de_siempre(monkeypatch):
    net = FakeNetwork(monkeypatch, online={"192.168.1.50"}, owners={"192.168.1.50": MAC})
    assert ConsoleProbe(MAC, "192.168.1.50").is_on()
    assert net.pings == ["192.168.1.50"]
    assert net.sweeps == 0


def test_en_reposo_no_contesta(monkeypatch):
    net = FakeNetwork(monkeypatch, arp={"192.168.1.50": MAC})
    assert not ConsoleProbe(MAC, "192.168.1.50").is_on()
    assert net.sweeps == 1  # busca por si ha cambiado de IP, pero no aparece


def test_la_ip_es_ahora_de_otro_aparato(monkeypatch):
    FakeNetwork(monkeypatch, online={"192.168.1.50"}, owners={"192.168.1.50": "11-22-33-44-55-66"})
    assert not ConsoleProbe(MAC, "192.168.1.50").is_on()


def test_ha_cambiado_de_ip_y_la_encuentra(monkeypatch):
    seen = []
    FakeNetwork(
        monkeypatch,
        online={"192.168.1.77"},
        owners={"192.168.1.77": MAC},
        arp_after_sweep={"192.168.1.77": MAC},
    )
    probe = ConsoleProbe(MAC, "192.168.1.50", on_ip=seen.append)
    assert probe.is_on()
    assert probe.ip == "192.168.1.77"
    assert seen == ["192.168.1.77"]


def test_sin_ip_conocida_la_saca_de_la_tabla_arp(monkeypatch):
    net = FakeNetwork(
        monkeypatch,
        online={"192.168.1.77"},
        owners={"192.168.1.77": MAC},
        arp={"192.168.1.77": MAC},
    )
    assert ConsoleProbe(MAC).is_on()
    assert net.sweeps == 0


def test_normalize_mac():
    assert normalize_mac("AA-BB-CC-DD-EE-FF") == "aa-bb-cc-dd-ee-ff"
    assert normalize_mac("aa:bb:cc:dd:ee:ff") == "aa-bb-cc-dd-ee-ff"
    with pytest.raises(ValueError):
        normalize_mac("e0-ef")


def test_parse_arp_table():
    text = """
Interfaz: 192.168.1.10 --- 0xe
  Dirección de Internet          Dirección física      Tipo
  192.168.1.1           11-22-33-44-55-66     dinámico
  192.168.1.50          AA-BB-CC-DD-EE-FF     dinámico
  192.168.1.255         ff-ff-ff-ff-ff-ff     estático
"""
    assert parse_arp_table(text) == {
        "192.168.1.1": "11-22-33-44-55-66",
        "192.168.1.50": "aa-bb-cc-dd-ee-ff",
    }


def test_confirma_la_mac_con_la_tabla_arp_sin_preguntar_a_la_red(monkeypatch):
    FakeNetwork(monkeypatch, online={"192.168.1.50"}, arp={"192.168.1.50": MAC})
    monkeypatch.setattr(presence, "mac_of", lambda ip: pytest.fail("SendARP es lento"))
    assert ConsoleProbe(MAC, "192.168.1.50").is_on()


def run(detector, samples, step=0.5, start=0.0):
    """samples: cadena de '1' (contesta) y '0' (no contesta), una muestra cada ``step``."""
    events = []
    for i, s in enumerate(samples):
        t = start + i * step
        event = detector.feed(t, s == "1")
        if event:
            events.append((t, event))
    return events, start + len(samples) * step


def asleep_detector(minutes=4):
    """Detector que ha visto la consola encendida y luego dormida ``minutes`` minutos."""
    d = WakeDetector()
    _, t = run(d, "1" * 10)
    _, t = run(d, "0" * int(minutes * 120), start=t)
    assert d.asleep
    return d, t


def test_reposo_profundo_cambia_en_cuanto_contesta():
    d, t = asleep_detector(minutes=4)
    events, _ = run(d, "1" * 20, start=t)
    assert events == [(t, WAKE), (t + 6.0, CONFIRMED)]


def test_visita_corta_en_reposo_profundo_se_deshace():
    d, t = asleep_detector(minutes=10)
    events, t2 = run(d, "1" * 7 + "0" * 10, start=t)  # 3 s contestando
    assert [e for _, e in events] == [WAKE, LOST]
    assert d.asleep and d.deep
    # El siguiente encendido de verdad vuelve a ser inmediato.
    events, _ = run(d, "1" * 20, start=t2)
    assert [e for _, e in events] == [WAKE, CONFIRMED]


def test_recien_dormida_cambia_tras_6_s_sin_saltos():
    d, t = asleep_detector(minutes=1)
    assert not d.deep
    events, _ = run(d, "1" * 20, start=t)
    assert events == [(t + 6.0, WAKE_CONFIRMED)]


def test_visita_corta_recien_dormida_no_hace_nada():
    d, t = asleep_detector(minutes=0.75)  # a los 45 s, como a las 18:10
    events, _ = run(d, "1" * 7 + "0" * 10, start=t)
    assert events == []


def test_al_arrancar_con_la_consola_dormida_es_inmediato_a_los_30_s():
    d = WakeDetector()
    _, t = run(d, "0" * 61)  # 30 s sin contestar desde que arranca
    assert d.deep
    events, _ = run(d, "1" * 4, start=t)
    assert events == [(t, WAKE)]


def test_pings_sueltos_perdidos_no_son_falsa_alarma():
    d, t = asleep_detector()
    events, _ = run(d, "1101110111011101110", start=t)
    assert [e for _, e in events] == [WAKE, CONFIRMED]


def test_si_ya_estaba_encendida_al_arrancar_no_cambia():
    d = WakeDetector()
    events, _ = run(d, "1" * 100)
    assert events == []


def test_un_solo_aviso_por_encendido():
    d, t = asleep_detector()
    events, t = run(d, "1" * 200, start=t)
    assert [e for _, e in events] == [WAKE, CONFIRMED]
    _, t = run(d, "0" * 480, start=t)
    events, _ = run(d, "1" * 20, start=t)
    assert [e for _, e in events] == [WAKE, CONFIRMED]


def test_silencio_corto_no_es_reposo():
    d = WakeDetector()
    _, t = run(d, "1" * 10)
    _, t = run(d, "0" * 20, start=t)  # 10 s
    events, _ = run(d, "1" * 20, start=t)
    assert events == []
