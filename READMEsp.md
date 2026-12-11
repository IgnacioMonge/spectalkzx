<a id="top"></a>

<p align="center">
  <img src="images/spectalkzx-banner.png" alt="SpecTalkZX" width="90%">
</p>

<h3 align="center">IRC en 64 columnas para el ZX Spectrum, el Spectrum Next y el cartucho Spectranext</h3>

<p align="center">
  <a href="https://github.com/IgnacioMonge/SpecTalkZX/releases/latest"><strong>Descargar</strong></a>
  &nbsp;·&nbsp; <a href="#install"><strong>Instalación</strong></a>
  &nbsp;·&nbsp; <a href="#start"><strong>Inicio rápido</strong></a>
  &nbsp;·&nbsp; <a href="#commands"><strong>Comandos</strong></a>
  &nbsp;·&nbsp; <a href="CHANGELOG.md"><strong>Historial de cambios</strong></a>
</p>

<p align="center">
  <sub><a href="README.md">English</a> · <strong>Español</strong> · <a href="READMEfr.md">Français</a> · <a href="READMEde.md">Deutsch</a> · <a href="READMEzh.md">简体中文</a> · <a href="READMEja.md">日本語</a> · <a href="READMEpl.md">Polski</a></sub>
</p>

<p align="center">
  <img src="images/readme/iris-platforms.gif" width="100%" alt="Classic ZX, Spectrum Next y Spectranext en un carrusel: la plataforma del frente, con su nombre debajo, muestra el chat, la vista dividida, la bandeja de menciones, Acerca de, Novedades y los temas antes de que gire la siguiente">
</p>

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

Esta guía cubre **1.5.0 Iris**. [Descargar la última versión estable](https://github.com/IgnacioMonge/SpecTalkZX/releases/latest).

**Primeros pasos** · [Novedades](#whats-new) · [Recorrido](#tour) · [Requisitos](#requirements) · [Instalación](#install) · [Inicio rápido](#start)<br>
**Uso de SpecTalkZX** · [Interfaz](#interface) · [Teclado](#keyboard) · [IRC](#irc) · [Acceso a servicios](#login) · [Comandos](#commands) · [Configuración](#config)<br>
**Referencia** · [Límites de Spectranext](#spectranext) · [Compilación](#build) · [Solución de problemas](#help) · [Licencia](#credits)

<a id="whats-new"></a>

## Novedades de Iris

<table>
  <tr>
    <td width="50%" align="center">
      <img src="images/readme/iris-split.gif" width="100%" alt="Dos paneles de canal reciben mensajes en paralelo; la marca del panel activo pasa de uno a otro"><br>
      <strong>Vista dividida</strong> · Spectranext · <code>!split</code>
    </td>
    <td width="50%" align="center">
      <img src="images/readme/iris-inbox.gif" width="100%" alt="Una mención hace parpadear el sobre en la barra de estado; la bandeja muestra las menciones recientes"><br>
      <strong>Bandeja de menciones</strong> · Spectranext · <code>!inbox</code>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="images/readme/iris-next-themes.gif" width="100%" alt="La misma conversación en los cuatro temas, desde la cabecera de la plataforma hasta Alto"><br>
      <strong>Cuatro temas</strong> · Spectrum Next · <code>!theme 1</code>–<code>4</code>
    </td>
    <td width="50%" align="center">
      <img src="images/readme/iris-fonts.gif" width="100%" alt="La misma conversación en Alto, alternando entre las fuentes Spectalk y Bow Commander"><br>
      <strong>Dos fuentes para el chat</strong> · Spectranext · <code>!font bow</code>
    </td>
  </tr>
</table>

1. **Vista dividida.** Con dos ventanas abiertas, pulsa **Caps Shift + 4** o escribe `!split` para seguir ambas conversaciones en paralelo. Cada panel se desplaza por separado. Con **Caps Shift + 3** pasas a escribir en el otro sin perder el borrador.

2. **Bandeja de menciones.** Un sobre parpadea cuando alguien te menciona en un canal. Abre `!inbox` para leer las menciones recientes y pulsa el número de la ventana del canal para volver a la conversación.

3. **Historial del servidor en la ventana `0`.** Aquí se reúnen los avisos del servidor y de los servicios de la red. Un `+` indica que hay actividad sin leer. Al volver a la ventana `0` puedes releer hasta 13 líneas. Las respuestas a comandos como `/whois` siguen en la ventana desde la que hiciste la consulta.

4. **Chat de 64 columnas más rápido.** Iris dibuja el texto más deprisa y procesa mejor los mensajes que llegan mientras se desplaza la conversación. Se nota especialmente en canales con mucho tráfico.

5. **Memoria paginada en 48K, 128K y Spectrum Next.** Classic se distribuye ahora en dos compilaciones. La compilación **48K** precarga al arrancar los módulos, las fuentes, la ayuda y los dos globos en la RAM del divMMC, así que una sesión normal ya no lee nada más de la SD. Con 256 KiB o más, el fichero de recursos `SPECTALK.DAT` completo también queda en la RAM del divMMC. La compilación **128K** precarga los módulos y `SPECTALK.DAT` completo en los bancos de RAM del propio Spectrum. En el **Next**, Triton ejecutaba ocho módulos directamente desde páginas de la MMU. Iris amplía esa cifra a diez. Los tres usan RAM paginada para la bandeja de menciones y el historial del servidor.

6. **Alto y nuevas cabeceras.** Alto, el cuarto tema, combina una cabecera rayada con un chat monocromo. Las tres plataformas estrenan cabecera. El Next nativo tiene un diseño propio en Layer 2 con un separador arcoíris y una esfera que indica el estado de la conexión.

7. **Una segunda fuente para el chat.** Elige la letra de Bow Commander con `!font bow` o vuelve a la original con `!font spectalk`. Ambas muestran `á é í ó ú ñ Ñ ¿` en los mensajes recibidos. `!save` guarda la elección.

> [!TIP]
> ¿Vienes de Triton? Puedes conservar la configuración y los marcadores. Classic tiene un ZIP para 48K y otro para 128K: instala juntos el programa, el OVL y el DAT de uno de ellos. En Spectranext, instala los tres de la misma versión. En el Next nativo basta el NEX. [Historial completo de cambios](CHANGELOG.md).

<a id="tour"></a>

## Un recorrido por Iris

El tema 1 muestra la cabecera propia de cada plataforma. Los temas 2, 3 y 4 son The Terminal, The Commander y Alto. Puedes combinar cualquiera de los cuatro temas con la fuente que prefieras. Al cambiar de fuente se borra el panel de chat activo.

<table>
  <tr>
    <td width="33%" align="center">
      <a href="images/iris-classic-theme.png"><img src="images/iris-classic-theme.png" width="100%" alt="Chat bajo la cabecera de Classic con sus cuatro franjas inclinadas"></a><br>
      <strong>Classic ZX</strong>
    </td>
    <td width="33%" align="center">
      <a href="images/iris-next-theme.png"><img src="images/iris-next-theme.png" width="100%" alt="Chat en negro con una línea arcoíris y la zona de escritura en azul oscuro"></a><br>
      <strong>Spectrum Next</strong>
    </td>
    <td width="33%" align="center">
      <a href="images/iris-spectranext-theme.png"><img src="images/iris-spectranext-theme.png" width="100%" alt="Chat bajo la cabecera de Spectranext"></a><br>
      <strong>Spectranext</strong>
    </td>
  </tr>
</table>

Abre `!about` para ver la Tierra en rotación o `!changelog` para leer las novedades de Iris desde el Spectrum.

<table>
  <tr>
    <td width="50%" align="center">
      <img src="images/readme/iris-about.gif" width="100%" alt="Gira el globo wireframe del tema The Terminal y después el globo en color del tema 1"><br>
      <strong>Acerca de</strong> · Spectranext · <code>!about</code>
    </td>
    <td width="50%" align="center">
      <img src="images/readme/iris-next-about.gif" width="100%" alt="La Tierra fotográfica gira sobre el campo de estrellas en Layer 2 en Spectrum Next"><br>
      <strong>Acerca de</strong> · Spectrum Next · <code>!about</code>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <a href="images/iris-next-changelog.png"><img src="images/iris-next-changelog.png" width="100%" alt="Retrato de Iris junto a las novedades de la versión en Spectrum Next"></a><br>
      <strong>Novedades</strong> · Spectrum Next · <code>!changelog</code>
    </td>
    <td width="50%" align="center">
      <img src="images/readme/iris-next-split.gif" width="100%" alt="Dos paneles de canal en Spectrum Next se llenan con los mensajes según llegan"><br>
      <strong>Vista dividida</strong> · Spectrum Next · <code>!split</code>
    </td>
  </tr>
</table>

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

<a id="requirements"></a>

## Qué necesitas

| Plataforma | Ordenador | Almacenamiento | Red |
|---|---|---|---|
| Classic 48K | ZX Spectrum 48K o compatible | Arranca desde la SD del divMMC con esxDOS. El divMMC requiere al menos 128 KiB de RAM propia | UART compatible con ZX-Uno, como la de divTIESUS, con un ESP8266 con ESP-AT a 115200 baudios |
| Classic 128K | ZX Spectrum 128K, +2, +2A, +3 o compatible | Arranca desde la SD del divMMC con esxDOS | Igual que Classic 48K |
| Next nativo | ZX Spectrum Next con NextZXOS/esxDOS | Tarjeta SD para el NEX y `/SYS/CONFIG` o `/SYS` escribible | ESP interno configurado |
| Spectranext | Modelo de ZX Spectrum compatible con el cartucho Spectranext | XFS local del cartucho para configuración y marcadores | Wi-Fi del cartucho; firmware `1.0` o posterior |

Cada compilación de Classic utiliza <code>SpecTalkZX.tap</code>, <code>SPECTALK.OVL</code> y
<code>SPECTALK.DAT</code>. Conserva los tres ficheros de la misma versión y de la misma compilación: los de 48K y 128K no se mezclan.
Next nativo utiliza un único <code>SPECTALK.NEX</code> autónomo. Spectranext
instala sus ficheros desde la web en el almacenamiento del cartucho; sus
<code>SPECTALK.TAP</code>, <code>SPECTALK.OVL</code> y
<code>SPECTALK.DAT</code> también deben ser de la misma versión.

<a id="install"></a>

## Instalación

### ZX Classic / divMMC

1. Descarga el ZIP **Classic 48K** para un 48K, o el ZIP **Classic 128K** para un
   128K, +2, +2A o +3, desde la
   [última versión publicada](https://github.com/IgnacioMonge/SpecTalkZX/releases/latest).
2. Copia <code>SpecTalkZX.tap</code>, <code>SPECTALK.OVL</code> y
   <code>SPECTALK.DAT</code> al mismo directorio de la tarjeta SD.
3. Configura el puente ESP-AT a **115200 baudios**. Las credenciales Wi-Fi se
   pueden preparar con [NetManZX](https://github.com/IgnacioMonge/NetManZX) o
   una herramienta ESP-AT equivalente. Si el ESP tiene desactivado el control
   de flujo CTS, el primer intento de arranque muestra `FAIL`; pulsa una tecla y
   el reintento lo activa para la sesión.
4. Carga <code>SpecTalkZX.tap</code>, espera al indicador de red y conecta a
   IRC.

### Spectrum Next nativo

1. Descarga el ZIP de **Spectrum Next** desde la
   [última versión publicada](https://github.com/IgnacioMonge/SpecTalkZX/releases/latest).
2. Configura el ESP interno del Spectrum Next para la red Wi-Fi deseada.
3. Copia <code>SPECTALK.NEX</code> a la tarjeta SD del Next.
4. Ejecútalo desde el navegador de NextZXOS. La configuración y los marcadores
   se guardan en <code>/SYS/CONFIG</code>, con <code>/SYS</code> como alternativa.

### Cartucho Spectranext

Ambas opciones requieren firmware del cartucho `1.0` o posterior y conexión Wi-Fi.
Con un firmware anterior SpecTalkZX se detiene al arrancar con
`FIRMWARE OUTDATED: SEE README`; actualiza antes el firmware del cartucho.
La configuración y los marcadores se guardan siempre en el XFS local, en <code>/CFG</code>.

**Arrancar desde la web.** No se instala nada y siempre obtienes la versión
publicada.

1. En el menú de Spectranext, selecciona **Load Resource URL** e introduce:
   <code>https://ignaciomonge.github.io/spectalkzx/</code>.
2. SpecTalkZX arranca tras una breve pantalla de carga; cualquier tecla la salta.

**Instalar para usarlo sin la web.**

1. Selecciona **Load Resource URL** e introduce:
   <code>https://ignaciomonge.github.io/spectalkzx/install/</code>.
2. El instalador guiado valida el paquete, escribe
   <code>SPECTALK.TAP</code>, <code>SPECTALK.OVL</code>,
   <code>SPECTALK.DAT</code> y <code>SPCTX.ZX</code> en el XFS local, y
   arranca el cliente.
3. En adelante inicia <code>SPCTX.ZX</code> desde el XFS local. Para actualizar,
   vuelve a ejecutar el instalador; se conservan <code>/CFG/SPECTALK.CFG</code> y
   los cinco marcadores.

<a id="start"></a>

## Inicio rápido

```text
/nick TuNick
/server irc.libera.chat 6667
/join #spectrum
```

Configuración inicial útil:

```text
!theme 1
!timestamps smart
!notif on
!nickcolor on
!save
```

Para guardar una sesión completa, abre `!bm`. En el gestor de marcadores, **ARRIBA/ABAJO** selecciona una ranura, **S** guarda la sesión actual, **A** la marca para el arranque, **ENTER** conecta, **D** borra y **BREAK** guarda y sale. **A** alterna autoconexión, autoconexión con autojoin y desactivado para el próximo arranque. También funciona estando conectado, sin cambiar la sesión actual.

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

<a id="interface"></a>

## Uso de SpecTalkZX

En la barra de estado verás tu nick, la ventana activa, la red, los modos, el número de usuarios, la hora, el indicador de ausencia y el estado de la conexión. La ventana `0` es la del servidor. Las ventanas `1` a `9` alojan canales o conversaciones privadas. Puedes saltar a cualquiera con `/0` a `/9` o `!0` a `!9`. Los nombres de canal admiten hasta 21 caracteres, incluido el prefijo `#` o `&`. Si el nombre es más largo, aparece un error. Si el servidor te obliga a entrar en uno de ellos, el cliente sale del canal.

**Durante la conversación.** Los avisos de la fila inferior usan la letra pequeña Ikkle-4. Pulsa **ENTER** sobre el aviso de un privado para abrir la conversación. Las menciones de los canales se guardan en `!inbox` durante la sesión. **BREAK** cierra la bandeja y al desconectar se vacía.

**Al leer el chat.** Usa `!nickcolor` para distinguir los nicks por su color, `!timestamps` para ocultar la hora, mostrarla siempre o usar el modo inteligente y `!divider` para separar los mensajes de distintos canales. En la vista dividida, las horas y los minutos van uno debajo del otro en el margen de cada panel. La cabecera resaltada indica dónde se enviará tu próximo mensaje.

<a id="keyboard"></a>

### Controles de teclado

| Tecla | Acción |
|-------|--------|
| **ENTER** | Enviar mensaje, ejecutar comando o aceptar una acción |
| **EDIT** | Abre o cierra el selector de canales. `!` indica una mención y `+`, otra actividad sin leer. |
| **VIDEO INV** (Caps Shift + 4) | Activa o desactiva la vista dividida (`!split`) |
| **VIDEO NORM** (Caps Shift + 3) | En vista dividida, cambia el panel activo. Con EDIT abierto, conserva el canal resaltado. ENTER lo abre en el panel activo. |
| **DELETE** | Borrar el carácter anterior |
| **IZQUIERDA/DERECHA** | Mover el cursor o la selección |
| **ARRIBA/ABAJO** | Recorrer el historial de comandos o seleccionar una fila |
| **Symbol Shift + IZQUIERDA/DERECHA** | Movimiento por palabras |
| **Symbol Shift + DELETE** | Borrar palabra anterior |
| **BREAK** | Cerrar una notificación, cancelar la paginación (también tras 75 a 90 segundos sin pulsar) o salir de una pantalla |
| **ENTER en notificación privada** | Abrir la conversación con el remitente |

<a id="irc"></a>

## Comportamiento IRC

- Soporta el flujo IRC habitual: `JOIN`, `PART`, `QUIT`, `NICK`, `PRIVMSG`, `NOTICE`, `TOPIC`, `MODE`, `KICK`, `WHO`, `WHOIS`, `LIST` y `NAMES`.
- Soporta CTCP `VERSION`, `PING`, `TIME` y `ACTION`. Tras una respuesta,
  las peticiones CTCP siguientes no la reciben durante 2 o 3 segundos.
- Los avisos IRC de otros usuarios se muestran como `-nick- mensaje` y llevan hora si la tienes activada.
- NickServ se puede usar manualmente con `/id` o automáticamente con `nickpass=`, que se envía tras el MOTD.
- `nickserv=` permite fijar el nick del servicio si la red no usa el nombre estándar `NickServ`.
- Los amigos se siguen con `!friend`; los resultados de JOIN/NAMES generan notificaciones compactas.
- Los nicks ignorados se gestionan con `/ignore`, incluido el borrado con `-nick`.
- El estado de ausencia admite `/away` manual y `!autoaway` por inactividad.
- La comprobación periódica detecta desconexiones silenciosas y continúa durante About.
- El nick propio admite hasta 17 caracteres. `/nick` recorta los nombres más largos; un nick más largo puesto con `/raw` en un servidor que lo permita no se reconoce como propio (tus JOIN, PART, KICK y MODE) hasta reconectar.
- `!countsync` ayuda a mantener los contadores de usuarios durante sesiones largas.

<a id="login"></a>

### Acceso a servicios

Identifícate como siempre en cualquier red y SpecTalkZX aprende cómo lo has hecho:

```text
/msg NickServ IDENTIFY cuenta clave
/msg NiCK IDENTIFY cuenta clave
/msg Q@CServe.quakenet.org AUTH cuenta clave
```

- **Detección.** Un mensaje privado cuya primera palabra es `IDENTIFY`, `AUTH`
  o `LOGIN`, en mayúsculas o minúsculas, es un acceso, tanto si lo escribes con
  `/msg` como en la ventana privada del servicio. Se envía sin mostrar la
  contraseña en pantalla. `/login servicio comando [argumentos]` hace lo mismo
  con cualquier otra palabra de comando.
- **Confirmación.** Lo confirma el servidor, no el texto del servicio: el modo
  `+r` en tu nick (UnrealIRCd, InspIRCd, ircu, Hybrid, IRC-Hispano) o el
  numeric `900` (Solanum, Libera). Una contraseña rechazada no produce
  ninguno, así que nunca se guarda. Hasta entonces el acceso queda pendiente,
  y `!save` y `S:STORE` lo rechazan.
- **Guardado.** Un acceso confirmado se guarda automáticamente: en el marcador
  desde el que se cargó, o en la configuración actual tras una conexión manual
  con `/server`, donde `S:STORE` puede asociarlo a un marcador. Si falla la
  escritura, se informa y queda pendiente de un `!save` manual.
- **Siguiente conexión.** El acceso guardado, o `nickpass=`, se envía una vez después
  del MOTD. El autojoin espera a `+r` o `900`, o 5 segundos si no llega ninguno.
- **Reintentos.** Un acceso nuevo sustituye al pendiente, así que una contraseña mal
  escrita se corrige al momento. Un acceso pendiente se descarta al desconectar (o con
  un `/id` demasiado largo para guardarlo) y vuelve el acceso que había antes, si lo
  había, para la conexión siguiente. El último confirmado también permanece en disco.
- **Límites.** Un destino de servicio de hasta 31 caracteres y un comando de
  hasta 63; se rechazan canales, varios destinos y el carácter `|`. El comando
  se repite literalmente y se guarda en texto plano en la configuración y los
  marcadores, así que solo funcionan credenciales reutilizables. No se admiten
  SASL, CertFP ni códigos OTP/TOTP cambiantes. `/pass` gestiona por separado
  la contraseña del servidor IRC; `/raw` no enseña un acceso al cliente.
- `/id` y `nickpass=` siguen disponibles como ruta clásica de IDENTIFY.

<a id="commands"></a>

## Referencia de comandos

### Comandos locales

| Comando | Alias | Descripción |
|---------|-------|-------------|
| `!help` | `!h` | Muestra ayuda |
| `!status` | `!s` | Conexión, latencia, tiempo activo y ventanas |
| `!init` | `!i` | Reinicia la conexión de red |
| `!config` | `!cfg` | Muestra todos los ajustes |
| `!theme N` | | Cambia tema `1`, `2`, `3` o `4` |
| `!font NOMBRE` | | Cambia la fuente principal, `spectalk` (por defecto) o `bow`; limpia el panel activo y `!save` la conserva |
| `!about` | | Pantalla About animada |
| `!changelog` | | Pantalla What's New |
| `!bookmarks` | `!bm` | Gestor de marcadores IRC |
| `!inbox` | | Consulta menciones recientes; sobre = pendientes; `0`–`9` abre una ventana |
| `!split` | `!sp` | Ventana actual a la izquierda (activa), anterior a la derecha; selector, `/0-9` y `/close` actúan en el panel activo; requiere dos ventanas |
| `!save` | `!sv` | Guarda configuración y sesión |
| `!autoconnect` | `!ac` | Alterna la conexión automática al servidor |
| `!autojoin` | | Alterna la entrada automática a canales guardados |
| `!tz` | | Muestra o fija la zona `-12`..`+12`; `rtc` usa un RTC local compatible |
| `!timestamps` | `!ts` | Cambia las marcas de tiempo entre off/on/smart |
| `!notif` | `!nf` | Alterna notificaciones |
| `!beep` | | Alterna el sonido de mención |
| `!click` | | Alterna el sonido de las teclas |
| `!traffic` | | Muestra u oculta mensajes JOIN/PART/QUIT |
| `!divider` | | Alterna separadores de contexto |
| `!countsync` | `!cs` | Alterna la resincronización de contadores |
| `!autoaway` | `!aa` | Activa la ausencia tras N minutos; `0` la desactiva |
| `!friend` | | Lista, añade o quita amigos seguidos |
| `!nickcolor` | `!nc` | Alterna colores por nick |
| `!clear` | `!cls` | Limpia el área de chat |

Los comandos de activación sin argumento alternan su estado; también aceptan `on`/`off`/`1`/`0`.
`!timestamps` añade `smart`.

### Comandos IRC

| Comando | Alias | Descripción |
|---------|-------|-------------|
| `/server [host [puerto]\|host:puerto]` | `/connect` | Sin argumentos muestra el estado o reconecta; con argumentos conecta al servidor indicado |
| `/nick [nombre]` | | Muestra o cambia nick |
| `/pass [password\|clear\|none]` | | Consulta si hay contraseña, prepara una para la próxima conexión o bórrala con `clear`/`none` |
| `/id [password]` | | Identifica con NickServ o servicio configurado |
| `/login servicio comando [argumentos]` | | Envía un comando de acceso a un servicio; `+r` o `900` del servidor lo confirma |
| `/join canal\|#canal\|&canal` | `/j` | Entra en un canal sin prefijo o con `#` o `&` |
| `/part [#canal\|&canal] [mensaje]` | `/p` | Sale del canal actual o del canal `#`/`&` indicado |
| `/msg nick texto` | `/m` | Envía un mensaje privado |
| `/reply texto` | | Responde al último mensaje privado recibido |
| `/notice destino texto` | | Envía un aviso IRC |
| `/query nick` | `/q` | Abre una conversación privada |
| `/close` | | Cierra la conversación privada o sale del canal actual |
| `/quit [mensaje]` | | Desconecta con confirmación |
| `/me accion` | | Envía una acción CTCP |
| `/away [mensaje]` | | Activa o desactiva el estado de ausencia |
| `/raw comando` | | Envía un comando IRC sin modificar |
| `/whois nick` | `/wi` | Muestra WHOIS |
| `/who [canal\|nick]` | | Busca usuarios; sin argumentos usa el canal actual |
| `/list patron` | `/ls` | Lista canales |
| `/names [#canal\|&canal]` | | Lista paginada del canal actual o del indicado |
| `/topic [#canal] [texto]` | | Muestra o cambia el tema; canal y texto son opcionales |
| `/mode [opciones]` | | Muestra o cambia modos IRC |
| `/search #patron\|nick` | | Busca canales LIST con `#patron` o usuarios WHO con `nick` |
| `/ignore [nick]` | | Lista, añade o quita nicks ignorados (`-nick`) |
| `/kick nick [razon]` | `/k` | Expulsa del canal actual |
| `/channels` | `/w` | Lista ventanas abiertas |
| `/0`..`/9` | | Cambia a una ventana numerada |

`/pass contraseña` prepara la contraseña para la próxima conexión, incluso a otro
host o puerto elegido con `/server`. El cliente envía el comando IRC `PASS`
durante el registro. La contraseña queda ligada a ese host y puerto. Cambiar
cualquiera de los dos borra la contraseña heredada, salvo que prepares otra con
`/pass` antes. Al seleccionar un marcador se carga su propia contraseña y se sustituye cualquier contraseña preparada.

El nombre del servidor admite hasta 31 caracteres. El puerto admite hasta cinco
dígitos decimales y, si se omite, se usa el 6667.

Las formas numéricas `!0`..`!9` y `/0`..`/9` seleccionan directamente las ventanas numeradas.

Consulta [Acceso a servicios](#login) para ver cómo `/login`
aprende y repite un acceso.

<a id="config"></a>

## Configuración

SpecTalkZX guarda la configuración actual con `!save`. Classic y Next nativo
cargan `SPECTALK.CFG` desde `/SYS/CONFIG/`, con `/SYS/` como alternativa.
Spectranext carga `/CFG/SPECTALK.CFG` desde el XFS local del cartucho.

Copia [SPECTALK.CFG.example](SPECTALK.CFG.example) como `SPECTALK.CFG` para
partir de una configuración editable.

```ini
nick=MiNick
server=irc.libera.chat
port=6667
pass=
nickpass=miPasswordNickServ
nickserv=NickServ
autoconnect=1
autojoin=1
channels=#spectrum,#zx
theme=1
font=spectalk
timestamps=2
autoaway=15
beep=1
click=1
traffic=1
divider=1
countsync=1
tz=1
notif=1
nickcolor=1
friends=Amigo1,Amigo2
ignores=NickPesado
```

<details>
<summary><strong>Todos los ajustes soportados</strong></summary>

| Ajuste | Valores | Notas |
|--------|---------|-------|
| `nick` | Nick IRC | Nick por defecto |
| `server` | Nombre de host o IP | Servidor IRC |
| `port` | Puerto decimal | El puerto IRC predeterminado es `6667` |
| `pass` | Texto o vacío | Contraseña del servidor |
| `nickpass` | Texto o vacío | Contraseña de NickServ para `/id` e identificación automática |
| `authcmd` | Texto | Comando de `/login` confirmado, escrito por SpecTalkZX en texto plano; un valor vacío se ignora |
| `nickserv` | Nick o vacío | Nombre del servicio en redes no estándar |
| `autoconnect` | `0`/`1` | Conectar al servidor guardado al arrancar |
| `autojoin` | `0`/`1` | Entrar en `channels` tras el registro IRC |
| `bookmark` | `0`, `1`–`5`, `128`–`133` | Selección de arranque guardada con **A**; tiene prioridad sobre el perfil actual |
| `channels` | Canales separados por coma | Lista de canales para restaurar la sesión |
| `theme` | `1`, `2`, `3`, `4` | Tema de color |
| `font` | `spectalk`, `bow` | Fuente principal, leída al arrancar; otro valor usa `spectalk` |
| `timestamps` | `0`, `1`, `2` | Off, on, smart |
| `beep` | `0`/`1` | Sonido de mención |
| `click` | `0`/`1` | Sonido de las teclas |
| `traffic` | `0`/`1` | Mostrar JOIN/PART/QUIT |
| `divider` | `0`/`1` | Separadores de contexto de canal |
| `countsync` | `0`/`1` | Resincronización de contadores durante periodos inactivos |
| `notif` | `0`/`1` | Notificaciones en fila inferior |
| `nickcolor` | `0`/`1` | Colores por nick. Sin la clave decide el tema; `!theme` aplica la opción del tema nuevo |
| `autoaway` | `0`-`60` | Minutos de inactividad, `0` desactiva |
| `tz` | `-12`..`+12` o `rtc` | Desfase SNTP o RTC local cuando sea compatible |
| `tzlast` | `-12`..`+12` | Última zona numérica usada al salir de RTC |
| `friends` | Nicks separados por coma | Hasta cinco amigos seguidos |
| `ignores` | Nicks separados por coma | Hasta cinco nicks ignorados |

</details>

Ajustes destacables:

- `bookmark=1`–`5` selecciona el servidor guardado para arrancar; `129`–`133` añade autojoin. `128` desactiva ambos; ausente o `0` utiliza la configuración habitual. **BREAK** guarda la selección de **A**. Si falta el marcador elegido, no hay conexión automática. Los comandos explícitos `!autoconnect` o `!autojoin` vuelven al perfil actual.
- `autoconnect=1` conecta al servidor guardado al arrancar.
- `!save` conserva hasta nueve canales en `channels=`, incluso cuando la configuración supera los 512 bytes.
- `autojoin=1` reenvía `channels=` tras el registro IRC y la espera de NickServ, si hace falta.
- En Classic y Next nativo, `tz=rtc` usa un RTC local detectado. Spectranext
  no expone RTC al Z80: usa UDP/SNTP y, si se selecciona `rtc`, vuelve a
  `tzlast`.
- `divider=0` oculta futuros separadores de contexto.
- `countsync=0` desactiva el refresco de contadores durante periodos inactivos.
- `friends=` e `ignores=` admiten hasta cinco nicks cada uno.

Los marcadores usan `/SYS/CONFIG/SPTBM1.CFG` a `SPTBM5.CFG` en Classic y Next
nativo, con `/SYS/SPTBM1.CFG` a `SPTBM5.CFG` como alternativa si falta
`/SYS/CONFIG`. Spectranext usa `/CFG/SPTBM1.CFG` a
`SPTBM5.CFG`.

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

<a id="spectranext"></a>

## Límites de Spectranext

- IRC usa texto plano en el puerto configurado. El cartucho expone TLS solo en
  su servicio fijo del puerto 443, por lo que no hay IRC TLS en el puerto 6697.
- El cartucho no expone RTC al Z80. Spectranext utiliza UDP/SNTP; `tz=rtc`
  vuelve a la última zona numérica guardada en `tzlast`.
- SpecTalkZX utiliza una sola conexión del cartucho cada vez. La sincronización
  del reloj se realiza antes de abrir la conexión IRC.
- La configuración y los marcadores se guardan en XFS. Si se corta la
  alimentación durante una escritura, el fichero puede quedar incompleto.

<a id="build"></a>

## Compilación desde el código fuente

Requisitos: z88dk con soporte SDCC, GNU Make, Python 3.10 o posterior y un
conjunto de herramientas de shell compatible con POSIX. En Windows, w64devkit
incluye Make y las utilidades necesarias. Pillow >=9.1 es necesario para las
herramientas de imagen y las comprobaciones previas. Instálalo para el intérprete seleccionado mediante `PYTHON`:

```sh
export PYTHON=python3.10
"$PYTHON" -m pip install -r requirements-build.txt
make check NO_COLOR=1
```

```sh
# Classic 48K (igual que make classic48)
make NO_COLOR=1

# Classic 128K
make classic128 NO_COLOR=1

# Spectrum Next nativo
make next NO_COLOR=1

# Spectranext y su recurso para arrancar desde la web en build/spectranext-direct/
make spectranext NO_COLOR=1 SPXN_DIR=/ruta/a/Spectranext/driver
make spectranext-direct NO_COLOR=1 SPXN_DIR=/ruta/a/Spectranext/driver

# Compilaciones de publicación
make release NO_COLOR=1
make release NO_COLOR=1 PLATFORM=classic128
make release NO_COLOR=1 PLATFORM=next
make release NO_COLOR=1 PLATFORM=spectranext SPXN_DIR=/ruta/a/Spectranext/driver
```

Salidas:

- `build/SpecTalkZX.tap`
- `build/SPECTALK.OVL`
- `build/SPECTALK.DAT`
- `build/SPECTALK.NEX` con `make next` (imagen autónoma para Next nativo)
- `build/spectranext-direct/` con `make spectranext-direct` (`boot.zx`, TAP,
  OVL, DAT y listado, listos para alojar por HTTPS)

Las dos compilaciones de Classic usan los mismos nombres de TAP, OVL y DAT:
copia los ficheros de una a otro sitio antes de compilar la otra.

El objetivo Spectranext también necesita el directorio `driver` del
**SDK de SpectraNext v1.0.0**, seleccionado con `SPXN_DIR`.

<a id="help"></a>

## Solución de problemas

| Problema | Comprobar |
|---|---|
| El indicador Classic permanece rojo | Alimentación, cableado y 115200 baudios del puente ESP-AT |
| El arranque Classic muestra `FAIL` una vez | Pulsa una tecla: el reintento activa el control de flujo CTS del ESP para la sesión |
| No se detecta Spectranext | Cartucho presente y `/CFG` disponible en XFS local |
| Spectranext muestra `FIRMWARE OUTDATED: SEE README` | Actualiza el firmware del cartucho a `1.0` o posterior |
| La red está lista pero IRC no conecta | Credenciales Wi-Fi, nombre del servidor y puerto IRC en texto plano |
| El arranque se detiene en esxDOS/DAT | divMMC montado y los tres ficheros juntos de la misma compilación |
| Fallan la ayuda, About o los marcadores | Falta `SPECTALK.OVL` o `SPECTALK.DAT`, o pertenece a otra compilación |
| Todos los comandos responden `Unknown command`, o los mensajes salen vacíos o ilegibles | El programa y `SPECTALK.DAT` no son de la misma compilación: instala de nuevo todos los ficheros de una misma versión |
| Spectranext: algunos mensajes salen vacíos pero los comandos funcionan, y el Inbox o la vista dividida no están disponibles | El cartucho no concedió sus páginas de memoria, lo que puede ocurrir tras varios reinicios: prueba a apagar y encender el Spectrum |
| Spectranext no arranca o no se instala | Firmware `1.0` o posterior, Wi-Fi conectado y **Load Resource URL** con `https://ignaciomonge.github.io/spectalkzx/` (o `/install/`) |
| El reloj sigue en `00:00` | Acceso SNTP y zona numérica; Classic y Next nativo también admiten `!tz rtc` |
| Falla NickServ | Usa `/id`, `nickpass=` o un nombre de servicio alternativo en `nickserv=` |
| Demasiados JOIN/PART | Alterna `!traffic` |
| Se desajustan los contadores | Mantén `!countsync` o ejecuta `/names` |
| Los acentos se ven mal | El chat admite tildes españolas y `ñ`/`Ñ` desde UTF-8 o Latin-1; otros caracteres y la barra de notificaciones se simplifican |
| `/reply` no tiene destino | Primero debe recibirse un PM para recordar su remitente |

<a id="credits"></a>

## Licencia y créditos

SpecTalkZX es software libre publicado bajo **GNU General Public License
v2.0**.

Incluye código derivado de:

- Cliente IRC **BitchZX**.
- Descompresor ZX0 de Einar Saukas para los gráficos del Next nativo. [Licencia BSD de tres cláusulas](release/about_earth/ZX0-LICENSE.txt).
- Controlador UART de **Nihirash**.
- Mini fuente **Ikkle-4** de Jack Oatley.
- La fuente principal `bow`, adaptada de la fuente 4×8 de **Bow Commander**
  (Shrek / MB Maniax, 2026), incluida en el navegador del firmware
  Spectranext 1.3; dominio público.

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

<p align="center">
  <strong>M. Ignacio Monge Garcia</strong> · 2025–2026<br>
  <em>Conectando el ZX Spectrum a IRC desde 2025.</em><br>
  <sub><a href="#top">Volver arriba</a></sub>
</p>
