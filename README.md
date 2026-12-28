<img src="assets/icon.png" width="72" align="right" alt="Icono">

# Mouse Input Switcher

[![CI](https://github.com/alvarodc093-pixel/mouse-input-switcher/actions/workflows/ci.yml/badge.svg)](https://github.com/alvarodc093-pixel/mouse-input-switcher/actions/workflows/ci.yml)

Cambia la entrada de vídeo del monitor con un botón del ratón. Una pulsación y el monitor
pasa del PC a la consola; otra, y vuelve al PC. Sin buscar a tientas el botón de detrás de
la pantalla.

Nació de un problema concreto: el PC va por DisplayPort y la Nintendo Switch por HDMI al
mismo monitor, y cada vez que quería jugar tenía que meter la mano detrás del monitor y
navegar por su menú para cambiar de entrada. Ahora lo hace el botón lateral del ratón.

## Cómo funciona

Los monitores aceptan órdenes del PC por el propio cable de vídeo mediante **DDC/CI**, el
mismo canal que usan las aplicaciones que cambian el brillo. La entrada activa es la
función **VCP 0x60** del estándar MCCS de VESA, y el monitor anuncia en su cadena de
capacidades qué entradas admite (por ejemplo `60(11 12 0F)`: HDMI-1, HDMI-2 y
DisplayPort-1).

```
botón del ratón ──► gancho del ratón (WH_MOUSE_LL) ──► cola ──► hilo de trabajo
                                                                    │
                                         ¿la última orden fue la consola? → PC
                                         ¿si no?                          → consola
                                                                    │
                                          SetVCPFeature(0x60, entrada) por DDC/CI
```

- El programa vive en la **bandeja del sistema**, junto al reloj, y no tiene ventana.
- Un **gancho de bajo nivel** de Windows ve el botón antes que las aplicaciones y puede
  bloquearlo, para que el botón «atrás» no haga también retroceder el navegador.
- Antes de cada cambio **pregunta al monitor** (~60 ms): si dice estar en la entrada del
  PC, va a la consola; si dice cualquier otra cosa, vuelve al PC. No se compara con la
  entrada de la consola porque el PG27AQDM, mostrando la Switch por HDMI-1, contesta
  HDMI-2. Tampoco basta con recordar dónde se dejó: el monitor vuelve solo al PC cuando la
  Switch se duerme y se queda sin señal.
- **Arranca en menos de medio segundo.** Escucha el ratón antes de buscar el monitor y
  guarda la cadena de capacidades de cada monitor (que el PG27AQDM tarda 2,7 s en mandar)
  por su identificador de hardware. Si al iniciar sesión el monitor aún no contesta, lo
  reintenta durante dos minutos.
- La orden DDC/CI va en un **hilo aparte**: tarda decenas de milisegundos y el gancho del
  ratón tiene que contestar al instante o Windows lo desactiva.
- Una segunda pulsación en menos de 1,5 s se ignora, porque el monitor tarda en cambiar
  y una doble pulsación desharía la primera.

**¿Y cómo vuelve al PC si la pantalla ya muestra la consola?** El PC sigue conectado por
su cable aunque el monitor no lo muestre, y la mayoría de monitores siguen escuchando
DDC/CI por él. Probado en un ASUS ROG Swift PG27AQDM: la orden de vuelta funciona estando
en HDMI.

## Instalación

**Con el ejecutable:** descarga `MouseInputSwitcher.exe` de
[Releases](https://github.com/alvarodc093-pixel/mouse-input-switcher/releases) y ábrelo.
No necesita instalación ni permisos de administrador. Windows SmartScreen puede avisar
porque el ejecutable no está firmado: «Más información» → «Ejecutar de todas formas».

**Desde el código** (Python 3.10 o superior):

```powershell
git clone https://github.com/alvarodc093-pixel/mouse-input-switcher
cd mouse-input-switcher
python -m venv .venv
.venv\Scripts\pip install -e .
.venv\Scripts\pythonw -m mouse_input_switcher
```

Requisito: **DDC/CI activado en el menú del monitor** (suele venir activado de fábrica).

## Uso

Al abrirlo por primera vez detecta el monitor y toma la entrada activa como la del PC y
el primer HDMI como la de la consola. El botón por defecto es el **lateral trasero (X1)**.
Todo se cambia desde el menú del icono de la bandeja (clic derecho):

| Opción | Qué hace |
|---|---|
| Cambiar de entrada | Lo mismo que el botón. También con clic izquierdo en el icono. |
| Ir a la consola / Volver al PC | Cambio directo a una entrada. |
| Botón del ratón | Rueda, X1 o X2. «Elegir pulsándolo…» guarda el siguiente botón que pulses. |
| Bloquear su acción normal | Que el botón solo cambie la entrada y no haga además «atrás». |
| Entrada de la consola / del PC | Las entradas que anuncia el monitor. |
| Monitor | Solo aparece si hay varios monitores que cambian de entrada. |
| Iniciar con Windows | Lo añade al arranque del usuario. |

Los botones izquierdo y derecho no se ofrecen a propósito: bloquearlos dejaría el ratón
inservible.

### Ratones con más botones

Los ratones gaming (Razer, Logitech…) mandan los botones extra como pulsaciones de teclado
configuradas en su software. Para usar uno de esos botones:

1. Pon un atajo en la configuración, por ejemplo `"hotkey": "<ctrl>+<alt>+<f12>"`.
2. En Razer Synapse o Logitech G Hub, asigna ese atajo al botón que quieras.

## Cambio automático al encender la consola

Opcionalmente, el monitor cambia solo a la Switch cuando la enciendes con el mando, sin
tocar el ratón. El sonido de encendido sale por el monitor, así que el PC no lo oye; lo que
sí ve es la red:

- **En reposo** la Switch deja de contestar a los ping. **Encendida** contesta sin parar,
  y empieza unos 2 s después de pulsar el botón del mando.
- En reposo hace **visitas cortas a la red** (3-6 s contestando) para mirar
  notificaciones, sobre todo en los primeros minutos después de dormirla.

Medido con un registro de ping cada 0,25 s mientras se encendía y dormía la consola:

| | Visita corta en reposo | Encendido |
|---|---|---|
| Contesta | ~3 s y se calla | sin parar hasta dormirla |
| Primera respuesta | — | ~2 s después de pulsar el botón |

Con eso, el programa (`presence.py`) hace ping a la consola unas 3 veces por segundo con
la API de Windows (`IcmpSendEcho`, sin lanzar procesos):

- **Si lleva más de 3 minutos dormida** (lo normal), cambia en cuanto contesta: unos 2-3 s
  después de pulsar el botón. Si era una visita corta y se vuelve a callar antes de 6 s,
  devuelve el monitor al PC.
- **Si se acaba de dormir**, cuando las visitas cortas son frecuentes, espera a que conteste
  6 s seguidos antes de cambiar, para no hacer saltar la pantalla.
- Solo cambia si el monitor está en el PC, y antes comprueba con `SendARP` que la IP
  sigue siendo de la consola (por su MAC), por si el router se la ha dado a otro aparato.

Para activarlo, pon la MAC de la consola en la configuración (en la Switch:
Configuración de la consola → Internet → «Dirección MAC») y marca «Cambiar solo al
encender la consola» en el menú. La IP la busca y la guarda el programa.

## Configuración

Se guarda en `%APPDATA%\MouseInputSwitcher\config.json` («Abrir la configuración» en el
menú) y se puede editar a mano:

```json
{
  "monitor": "PG27AQDM",
  "pc_input": "DisplayPort-1",
  "console_input": "HDMI-1",
  "mouse_button": "x1",
  "suppress_button": true,
  "hotkey": null,
  "notify_on_switch": false,
  "auto_switch": true,
  "console_mac": "aa-bb-cc-dd-ee-ff",
  "console_ip": "192.168.1.50"
}
```

Las entradas admiten nombres (`HDMI-2`, `DisplayPort-1`, `DP`) o códigos MCCS (`0x12`).
El registro de lo que hace el programa está en `app.log`, en la misma carpeta.

## Línea de comandos

```powershell
MouseInputSwitcher.exe --list              # monitores, entrada activa y entradas admitidas
MouseInputSwitcher.exe --set HDMI-1        # cambia a una entrada
MouseInputSwitcher.exe --toggle            # alterna una vez entre PC y consola
MouseInputSwitcher.exe --set DP --monitor DISPLAY5
```

`--toggle` sirve para lanzar el cambio desde un Stream Deck, una macro o un acceso directo.

## Problemas conocidos

- **No encuentra el monitor:** activa DDC/CI en el menú del monitor. Algunos monitores lo
  desactivan en modos de ahorro de energía. Los conectados por algunos docks o
  adaptadores USB-C no pasan DDC/CI.
- **Cambia a la consola pero no vuelve:** ese monitor deja de escuchar DDC/CI por la
  entrada que no está mostrando. En ese caso solo se puede volver con su botón.
- **El monitor no anuncia la función 0x60:** puede funcionar igual; pon las entradas a
  mano en `config.json` y prueba con `--set`.

## Estructura

```
src/mouse_input_switcher/
├── inputs.py     códigos MCCS y lectura de la cadena de capacidades
├── ddc.py        acceso a los monitores con dxva2.dll (ctypes)
├── switcher.py   a qué entrada ir y control de dobles pulsaciones
├── mouse.py      gancho del ratón, botón elegido y bloqueo de su acción
├── config.py     configuración en JSON
├── presence.py   detección por la red del encendido de la consola
├── autostart.py  arranque con Windows (clave Run del usuario)
├── app.py        bandeja del sistema, menú e hilos
├── icon.py       icono dibujado con Pillow
└── cli.py        línea de comandos
```

La lógica (entradas, conmutador, ratón y configuración) está separada del hardware y se
prueba con un monitor y un reloj simulados:

```powershell
pip install -e ".[dev]"
pytest
python scripts/build.py   # genera dist/MouseInputSwitcher.exe
```

Al subir una etiqueta `vX.Y.Z`, GitHub Actions pasa las pruebas, genera el ejecutable y
lo publica en Releases.

## Licencia

MIT
