import json

from mouse_input_switcher import ddc

CAPS = "(prot(monitor)model(PG27AQDM)vcp(10 60(11 12 0F)))"


def test_capacidades_desde_la_cache_sin_hablar_con_el_monitor(tmp_path, monkeypatch):
    path = tmp_path / "capabilities.json"
    path.write_text(json.dumps({"AUS27FD": CAPS}), encoding="utf-8")
    ddc.load_capabilities_cache(path)

    def no_ddc(self):
        raise AssertionError("no tendría que leer por DDC/CI")

    monkeypatch.setattr(ddc.Monitor, "_request_capabilities", no_ddc)
    monitor = ddc.Monitor(handle=0, description="", device="DISPLAY1", hardware_id="AUS27FD")
    assert monitor.capabilities.model == "PG27AQDM"
    assert monitor.capabilities.inputs == [0x11, 0x12, 0x0F]


def test_guarda_lo_leido_por_ddc(tmp_path, monkeypatch):
    monkeypatch.setattr(ddc.Monitor, "_request_capabilities", lambda self: CAPS)
    monitor = ddc.Monitor(handle=0, description="", device="DISPLAY2", hardware_id="NUEVO01")
    assert monitor.capabilities.model == "PG27AQDM"
    path = tmp_path / "capabilities.json"
    ddc.save_capabilities_cache(path)
    assert json.loads(path.read_text(encoding="utf-8"))["NUEVO01"] == CAPS


def test_sin_identificador_no_se_guarda(monkeypatch):
    monkeypatch.setattr(ddc.Monitor, "_request_capabilities", lambda self: CAPS)
    monitor = ddc.Monitor(handle=0, description="", device="DISPLAY3")
    assert monitor.capabilities.inputs == [0x11, 0x12, 0x0F]
    assert "" not in ddc._capabilities_cache


def test_cache_rota(tmp_path):
    path = tmp_path / "capabilities.json"
    path.write_text("no es json", encoding="utf-8")
    ddc.load_capabilities_cache(path)  # no falla
