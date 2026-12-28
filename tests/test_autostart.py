from mouse_input_switcher.autostart import launch_command


def test_ejecutable_empaquetado():
    exe = r"C:\Apps\MouseInputSwitcher.exe"
    assert launch_command(exe, frozen=True) == f'"{exe}"'


def test_desde_python_usa_pythonw_sin_consola():
    command = launch_command(r"C:\proyecto\.venv\Scripts\python.exe", frozen=False)
    assert command == r'"C:\proyecto\.venv\Scripts\pythonw.exe" -m mouse_input_switcher'


def test_ya_con_pythonw():
    command = launch_command(r"C:\Python\pythonw.exe", frozen=False)
    assert command == r'"C:\Python\pythonw.exe" -m mouse_input_switcher'
