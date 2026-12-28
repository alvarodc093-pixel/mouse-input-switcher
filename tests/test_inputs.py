import pytest

from mouse_input_switcher.inputs import (
    default_inputs,
    input_name,
    normalize_code,
    parse_capabilities,
    parse_code,
)

# Cadenas reales leídas de dos monitores por DDC/CI.
ASUS_PG27AQDM = (
    "(prot(monitor)type(lcd)model(PG27AQDM)cmds(01 02 03 07 0C E3 F3)vcp(02 03 04 08 10 12 "
    "14(05 06 08 0B) 16 18 1A 52 60(11 12 0F) 62 8D(01 02) 8A CC(01 02 03 04) "
    "DC(01 02 03 04 05 06 07 08 09) DF DC(01 02 03 04 05 06 07 08 09) DF D6(00 01 02 03 04) "
    "E0(00 01 02 03 04 05) FC FD FF )mswhql(1)mccs_ver(2.0)asset_eep(32)mpu_ver(01))"
)
SIN_MODELO = (
    "(prot(monitor)type(lcd)MStarcmds(01 02 03 07 0C E3 F3)vcp(02 04 05 08 10 12 14(05 08 0B "
    "0C) 16 18 1A 52 60( 11 12 0F) AA(01 02) AC AE B2 B6 C6 C8 C9 D6(01 04 05) DC(00 02 03 05 ) "
    "DF FD)mccs_ver(2.1)mswhql(1))"
)


def test_lee_modelo_y_entradas():
    caps = parse_capabilities(ASUS_PG27AQDM)
    assert caps.model == "PG27AQDM"
    assert caps.inputs == [0x11, 0x12, 0x0F]
    assert caps.vcp[0x14] == [0x05, 0x06, 0x08, 0x0B]
    assert caps.vcp[0x10] == []


def test_monitor_sin_modelo():
    caps = parse_capabilities(SIN_MODELO)
    assert caps.model == ""
    assert caps.inputs == [0x11, 0x12, 0x0F]


def test_cadena_vacia_o_rota():
    assert parse_capabilities("").inputs == []
    assert parse_capabilities("(prot(monitor)vcp(60(11 12").model == ""


def test_monitor_que_no_anuncia_la_entrada():
    assert parse_capabilities("(vcp(10 12))").inputs == []


@pytest.mark.parametrize(
    ("texto", "codigo"),
    [
        ("HDMI-1", 0x11),
        ("hdmi2", 0x12),
        ("HDMI", 0x11),
        ("DisplayPort-1", 0x0F),
        ("dp", 0x0F),
        ("DP2", 0x10),
        ("0x11", 0x11),
        ("17", 0x11),
        (0x12, 0x12),
    ],
)
def test_parse_code(texto, codigo):
    assert parse_code(texto) == codigo


@pytest.mark.parametrize("texto", ["sega", "0", "0x1FF", ""])
def test_parse_code_rechaza(texto):
    with pytest.raises(ValueError):
        parse_code(texto)


def test_nombres():
    assert input_name(0x11) == "HDMI-1"
    assert input_name(0x1B) == "Entrada 0x1B"


def test_codigo_repetido_en_el_byte_alto():
    assert normalize_code(0x0F0F) == 0x0F
    assert normalize_code(0x11) == 0x11


def test_entradas_por_defecto_desde_el_pc():
    assert default_inputs([0x11, 0x12, 0x0F], current=0x0F) == (0x0F, 0x11)
    assert default_inputs([0x11, 0x12, 0x0F], current=0x11) == (0x11, 0x12)


def test_entradas_por_defecto_sin_lectura():
    assert default_inputs([0x11, 0x12, 0x0F], current=None) == (0x0F, 0x11)
    assert default_inputs([0x03, 0x01], current=None) == (0x03, 0x01)


def test_entradas_por_defecto_sin_alternativa():
    assert default_inputs([0x0F], current=0x0F) is None
    assert default_inputs([], current=None) is None
