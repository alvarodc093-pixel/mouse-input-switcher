import json

from mouse_input_switcher.config import Config, load, save


def test_ida_y_vuelta(tmp_path):
    path = tmp_path / "config.json"
    config = Config(monitor="PG27AQDM", pc_input=0x0F, console_input=0x11, mouse_button="x2")
    save(config, path)
    assert load(path) == config


def test_guarda_las_entradas_por_su_nombre(tmp_path):
    path = tmp_path / "config.json"
    save(Config(pc_input=0x0F, console_input=0x11), path)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["pc_input"] == "DisplayPort-1"
    assert data["console_input"] == "HDMI-1"


def test_sin_fichero_usa_la_de_fabrica(tmp_path):
    assert load(tmp_path / "no-existe.json") == Config()


def test_fichero_roto(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{ esto no es json", encoding="utf-8")
    assert load(path) == Config()
    path.write_text("[1, 2]", encoding="utf-8")
    assert load(path) == Config()


def test_valores_editados_a_mano(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "console_input": "hdmi2",
                "pc_input": "patata",
                "mouse_button": "left",
                "clave_vieja": 1,
            }
        ),
        encoding="utf-8",
    )
    config = load(path)
    assert config.console_input == 0x12
    assert config.pc_input is None
    assert config.mouse_button is None
