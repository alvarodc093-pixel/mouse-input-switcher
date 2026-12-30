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
| Cambiar de entrada | Lo mismo que el botón. También con clic izquierdo en el icono. Doble pulsación del botón: activa o desactiva el cambio automático. |
| Ir a la consola / Volver al PC | Cambio directo a una entrada. |
| Botón del ratón | Rueda, X1 o X2. «Elegir pulsándolo…» guarda el siguiente botón que pulses. |
| Bloquear su acción normal | Que el botón solo cambie la entrada y no haga además «atrás». |
| Entrada de la consola / del PC | Las entradas que anuncia el monitor. |
| Monitor | Solo aparece si hay varios monitores que cambian de entrada. |
| Cambiar solo al encender la consola | Ver más abajo; necesita la MAC de la consola. |
| Ir a la consola solo si está encendida | Ver más abajo; necesita la MAC de la consola. |
| Iniciar con Windows | Lo añade al arranque del usuario. |

Los botones izquierdo y derecho no se ofrecen a propósito: bloquearlos dejaría el ratón
inservible.

### Ratones con más botones

Los ratones gaming (Razer, Logitech…) mandan los botones extra como pulsaciones de teclado
configuradas en su software. Para usar uno de esos botones:

1. Pon un atajo en la configuración, por ejemplo `"hotkey": "<ctrl>+<alt>+<f12>"`.
2. En Razer Synapse o Logitech G Hub, asigna ese atajo al botón que quieras.

## Solo a la consola si está encendida

Con la MAC de la consola en la configuración, el botón **solo cambia a la consola si está
encendida**. Si está apagada o en reposo, la pantalla no se toca (cambiar a un HDMI sin
señal deja el monitor en negro) y sale un aviso. Volver al PC no se condiciona nunca.

Al pulsar, el programa (`presence.py`) hace un ping a la consola con la API de Windows
(`IcmpSendEcho`) y confirma en la tabla ARP que esa IP sigue siendo de la consola, por si
el router se la ha dado a otro aparato. Encendida, todo tarda unos 25 ms. Si no contesta,
la busca por su MAC en la red (~1 s), por si ha cambiado de IP.

La MAC está en la Switch, en Configuración de la consola → Internet → «Dirección MAC». La
IP la busca y la guarda el programa. «Ir a la consola» en el menú cambia siempre, sin
comprobar nada.

## Cambio automático al encender la consola

Con «Cambiar solo al encender la consola» marcado en el menú, el monitor pasa solo a la
Switch cuando la enciendes con el mando, sin tocar el ratón.

El programa vigila la consola por la red (ping unas 3 veces por segundo). El problema es
que **por la red no se distingue un encendido de verdad de una conexión en reposo**:

- En reposo, la Switch se conecta sola a la red **cada 10-20 minutos** (descargas, avisos),
  a veces durante más de 5 minutos, y contesta exactamente igual que encendida (~3 ms).
  Tampoco ayuda probar conexiones: su cortafuegos no contesta a ningún puerto TCP ni UDP,
  ni encendida ni en reposo.
- El monitor no dice si hay señal en el HDMI mientras muestra otra entrada: se leyeron por
  DDC/CI todos sus códigos VCP con la consola encendida y apagada, y no cambia ninguno.

La versión 1.1 cambiaba en cuanto la consola contestaba, y en el uso real cortaba la
imagen del PC varias veces cada noche. Lo que sí distingue los dos casos es la persona:
**quien enciende la consola tiene el mando en la mano y no está usando el PC**. Así que,
cuando la consola aparece en la red (`activity.py`):

- Si llevas **3 s sin tocar el ratón ni el teclado** y no hay nada a pantalla completa
  (un juego, un vídeo), cambia al momento: unos 2-3 s después de pulsar el botón del mando.
- Si estás usando el PC, espera: si lo sueltas en los **15 s siguientes**, cambia; si
  sigues usándolo, no hace nada (era la consola conectándose sola).
- Si cambia y la consola se calla enseguida (una conexión corta en reposo), vuelve al PC.

Queda un caso: si la consola se conecta sola justo mientras miras la pantalla sin tocar
nada, cambiará y volverá al PC al callarse la consola.

### Jugar en portátil: doble pulsación

El PC tampoco puede saber si la consola está en el dock o en la mano: usa la misma
conexión Wi-Fi en los dos casos, el ping sale casi igual (~3 ms) y el monitor no indica si
le llega imagen por el HDMI (sus códigos VCP son idénticos con imagen y sin ella). Si se
enciende fuera del dock, el monitor cambiaría a un HDMI sin imagen.

Por eso, **dos pulsaciones rápidas del botón (o del atajo) activan o desactivan el cambio
automático**, con un aviso de Windows: antes de sacar la consola, doble pulsación («modo
portátil»); al volver a dejarla en el dock, otra. Una pulsación sigue cambiando de entrada,
tras esperar 0,35 s por si llega la segunda.

En modo portátil, la pantalla del icono de la bandeja se pone gris. Si las notificaciones
de Windows están apagadas, los avisos salen igualmente en un mensaje propio abajo en el
centro de la pantalla, que desaparece solo.

Con un cable de red en el dock sí se podría distinguir: conectada por cable, la consola usa
otra MAC distinta a la del Wi-Fi, y bastaría con vigilar esa.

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
  "console_mac": "aa-bb-cc-dd-ee-ff",
  "only_when_console_on": true,
  "auto_switch": true,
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
├── presence.py   detecta por la red si la consola está encendida
├── osd.py        aviso en pantalla si las notificaciones de Windows están apagadas
├── activity.py   si se está usando el PC (ratón, teclado, pantalla completa)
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
