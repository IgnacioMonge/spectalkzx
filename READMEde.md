<a id="top"></a>

<p align="center">
  <img src="images/spectalkzx-banner.png" alt="SpecTalkZX" width="90%">
</p>

<h3 align="center">IRC in 64 Spalten für den ZX Spectrum, den Spectrum Next und die Spectranext-Cartridge</h3>

<p align="center">
  <a href="https://github.com/IgnacioMonge/SpecTalkZX/releases/latest"><strong>Download</strong></a>
  &nbsp;·&nbsp; <a href="#install"><strong>Installation</strong></a>
  &nbsp;·&nbsp; <a href="#start"><strong>Schnellstart</strong></a>
  &nbsp;·&nbsp; <a href="#commands"><strong>Befehle</strong></a>
  &nbsp;·&nbsp; <a href="CHANGELOG.md"><strong>Änderungsprotokoll</strong></a>
</p>

<p align="center">
  <sub><a href="README.md">English</a> · <a href="READMEsp.md">Español</a> · <a href="READMEfr.md">Français</a> · <strong>Deutsch</strong> · <a href="READMEzh.md">简体中文</a> · <a href="READMEja.md">日本語</a> · <a href="READMEpl.md">Polski</a></sub>
</p>

<p align="center">
  <img src="images/readme/iris-platforms.gif" width="100%" alt="Classic ZX, Spectrum Next und Spectranext im Karussell: Die vordere Plattform, darunter benannt, zeigt Chat, geteilte Ansicht, Erwähnungs-Postfach, Über, Neuerungen und die Themes, dann dreht sich die nächste nach vorn">
</p>

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

Diese Anleitung behandelt **1.5.0 Iris**. [Neueste stabile Version herunterladen](https://github.com/IgnacioMonge/SpecTalkZX/releases/latest).

**Erste Schritte** · [Neuerungen](#whats-new) · [Rundgang](#tour) · [Voraussetzungen](#requirements) · [Installation](#install) · [Schnellstart](#start)<br>
**SpecTalkZX benutzen** · [Oberfläche](#interface) · [Tastatur](#keyboard) · [IRC](#irc) · [Dienst-Anmeldung](#login) · [Befehle](#commands) · [Konfiguration](#config)<br>
**Referenz** · [Grenzen von Spectranext](#spectranext) · [Kompilieren](#build) · [Fehlerbehebung](#help) · [Lizenz](#credits)

<a id="whats-new"></a>

## Neu in Iris

<table>
  <tr>
    <td width="50%" align="center">
      <img src="images/readme/iris-split.gif" width="100%" alt="Zwei Kanalbereiche empfangen Nachrichten nebeneinander; die Fokusmarke wechselt zwischen ihnen"><br>
      <strong>Geteilte Ansicht</strong> · Spectranext · <code>!split</code>
    </td>
    <td width="50%" align="center">
      <img src="images/readme/iris-inbox.gif" width="100%" alt="Eine Erwähnung lässt den Umschlag in der Statusleiste blinken; das Erwähnungs-Postfach listet die letzten Erwähnungen"><br>
      <strong>Erwähnungs-Postfach</strong> · Spectranext · <code>!inbox</code>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="images/readme/iris-next-themes.gif" width="100%" alt="Derselbe Chat in den vier Themes, vom Plattform-Banner bis Alto"><br>
      <strong>Vier Themes</strong> · Spectrum Next · <code>!theme 1</code>–<code>4</code>
    </td>
    <td width="50%" align="center">
      <img src="images/readme/iris-fonts.gif" width="100%" alt="Derselbe Chat in Alto, im Wechsel zwischen den Schriften Spectalk und Bow Commander"><br>
      <strong>Zwei Chat-Schriften</strong> · Spectranext · <code>!font bow</code>
    </td>
  </tr>
</table>

1. **Geteilte Ansicht.** Wenn zwei Fenster offen sind, drücke **Caps Shift + 4** oder tippe `!split`, um beide Unterhaltungen nebeneinander zu verfolgen. Jeder Bereich scrollt unabhängig. Mit **Caps Shift + 3** wechselst du den Bereich, in dem du schreibst, und behältst deinen Entwurf.

2. **Erwähnungs-Postfach.** Ein blinkender Umschlag zeigt dir, dass dich jemand in einem Kanal erwähnt hat. Öffne `!inbox`, um die letzten Erwähnungen zu lesen, und drücke dann die Fensternummer des Kanals, um zurück in die Unterhaltung zu springen.

3. **Serververlauf in Fenster `0`.** Hier sammeln sich Meldungen des Servers und der Netzwerkdienste. Ein `+` markiert ungelesene Aktivität. Kehre zu Fenster `0` zurück, um bis zu 13 Zeilen der letzten Ausgaben zu lesen. Antworten auf Befehle wie `/whois` bleiben in dem Fenster, in dem du sie angefordert hast.

4. **Schnellerer 64-Spalten-Chat.** Iris zeichnet Text schneller und hält beim Scrollen besser mit eingehenden Nachrichten mit, besonders in belebten Kanälen.

5. **Speicher-Paging auf 48K, 128K und Spectrum Next.** Classic gibt es jetzt als zwei Builds. Der **48K**-Build lädt beim Start Module, Schriften, die Hilfe und beide Globen in das RAM des divMMC vor, sodass eine normale Sitzung danach nichts mehr von der SD-Karte liest. Mit 256 KiB oder mehr bleibt auch die gesamte Ressourcendatei `SPECTALK.DAT` im divMMC-RAM. Der **128K**-Build lädt die Module und die gesamte `SPECTALK.DAT` in die eigenen RAM-Bänke des Spectrum vor. Der **Next** führt jetzt zehn Module direkt aus MMU-Seiten aus, statt acht in Triton. Alle drei halten das Erwähnungs-Postfach und den Serververlauf in gebanktem RAM.

6. **Alto und neue Plattform-Banner.** Alto, das vierte Theme, kombiniert eine gestreifte Kopfzeile mit einer monochromen Chat-Anzeige. Alle drei Plattformen haben neue Banner. Der native Next hat ein eigenes Design in Layer 2, eine Regenbogen-Trennlinie und eine Kugel als Verbindungsanzeige.

7. **Eine zweite Chat-Schrift.** Wähle die Schrift von Bow Commander mit `!font bow` oder kehre mit `!font spectalk` zur ursprünglichen zurück. Beide zeigen `á é í ó ú ñ Ñ ¿` in eingehenden Nachrichten an. `!save` merkt sich deine Wahl.

> [!TIP]
> Du kommst von Triton? Behalte deine Konfiguration und deine Lesezeichen. Für Classic gibt es getrennte ZIPs für 48K und 128K: Installiere Programm, OVL und DAT aus einem davon. Installiere auf Spectranext alle drei aus derselben Version. Für den nativen Next gibt es eine einzige NEX-Datei. [Vollständiges Änderungsprotokoll](CHANGELOG.md).

<a id="tour"></a>

## Ein Rundgang durch Iris

Theme 1 nutzt das eigene Banner jeder Plattform. Die Themes 2, 3 und 4 heißen The Terminal, The Commander und Alto. Du kannst jede der beiden Chat-Schriften mit jedem Theme verwenden. Ein Schriftwechsel leert den aktiven Chat-Bereich.

<table>
  <tr>
    <td width="33%" align="center">
      <a href="images/iris-classic-theme.png"><img src="images/iris-classic-theme.png" width="100%" alt="Chat unter dem Classic-Banner mit seinen vier schrägen Streifen"></a><br>
      <strong>Classic ZX</strong>
    </td>
    <td width="33%" align="center">
      <a href="images/iris-next-theme.png"><img src="images/iris-next-theme.png" width="100%" alt="Schwarzer Chat-Bereich mit Regenbogen-Trennlinie und dunkelblauer Eingabezeile"></a><br>
      <strong>Spectrum Next</strong>
    </td>
    <td width="33%" align="center">
      <a href="images/iris-spectranext-theme.png"><img src="images/iris-spectranext-theme.png" width="100%" alt="Chat unter dem Spectranext-Banner"></a><br>
      <strong>Spectranext</strong>
    </td>
  </tr>
</table>

Öffne `!about` für den rotierenden Globus oder `!changelog` für die Highlights der Version Iris.

<table>
  <tr>
    <td width="50%" align="center">
      <img src="images/readme/iris-about.gif" width="100%" alt="Der Drahtgitterglobus des Themes The Terminal dreht sich, danach der Farbglobus von Theme 1"><br>
      <strong>Über</strong> · Spectranext · <code>!about</code>
    </td>
    <td width="50%" align="center">
      <img src="images/readme/iris-next-about.gif" width="100%" alt="Die fotografische Erde dreht sich vor dem Sternenfeld in Layer 2 auf dem Spectrum Next"><br>
      <strong>Über</strong> · Spectrum Next · <code>!about</code>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <a href="images/iris-next-changelog.png"><img src="images/iris-next-changelog.png" width="100%" alt="Porträt von Iris neben den Highlights der Version auf dem Spectrum Next"></a><br>
      <strong>Neuerungen</strong> · Spectrum Next · <code>!changelog</code>
    </td>
    <td width="50%" align="center">
      <img src="images/readme/iris-next-split.gif" width="100%" alt="Zwei Kanalbereiche auf dem Spectrum Next füllen sich mit eintreffenden Nachrichten"><br>
      <strong>Geteilte Ansicht</strong> · Spectrum Next · <code>!split</code>
    </td>
  </tr>
</table>

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

<a id="requirements"></a>

## Was du brauchst

| Zielplattform | Computer | Speichermedium | Netzwerk |
|---|---|---|---|
| Classic 48K | ZX Spectrum 48K oder kompatibel | Startet vom SD-Speicher des divMMC unter esxDOS. Der divMMC benötigt mindestens 128 KiB eigenes RAM | ZX-Uno-kompatibler UART, etwa divTIESUS, mit einem ESP8266 unter ESP-AT bei 115200 Baud |
| Classic 128K | ZX Spectrum 128K, +2, +2A, +3 oder kompatibel | Startet vom SD-Speicher des divMMC unter esxDOS | Wie Classic 48K |
| Nativer Next | ZX Spectrum Next mit NextZXOS/esxDOS | SD-Karte für die NEX und beschreibbares `/SYS/CONFIG` oder `/SYS` | Konfigurierter interner ESP |
| Spectranext | Von der Spectranext-Cartridge unterstütztes Modell des ZX Spectrum | Lokales XFS der Cartridge für Konfiguration und Lesezeichen | WLAN der Cartridge; Firmware `1.0` oder neuer |

Jeder Classic-Build verwendet <code>SpecTalkZX.tap</code>, <code>SPECTALK.OVL</code> und
<code>SPECTALK.DAT</code>. Alle drei Dateien müssen aus derselben Version und demselben Build stammen: 48K- und 128K-Dateien lassen sich nicht mischen.
Der native Next verwendet eine einzige, eigenständige <code>SPECTALK.NEX</code>. Spectranext
installiert die passenden Dateien aus dem Web in den Speicher der Cartridge; auch deren
<code>SPECTALK.TAP</code>, <code>SPECTALK.OVL</code> und
<code>SPECTALK.DAT</code> müssen aus derselben Version stammen.

<a id="install"></a>

## Installation

### Classic ZX / divMMC

1. Lade für einen 48K das ZIP **Classic 48K** oder für einen 128K, +2, +2A oder +3
   das ZIP **Classic 128K** aus der
   [neuesten veröffentlichten Version](https://github.com/IgnacioMonge/SpecTalkZX/releases/latest) herunter.
2. Kopiere <code>SpecTalkZX.tap</code>, <code>SPECTALK.OVL</code> und
   <code>SPECTALK.DAT</code> in dasselbe Verzeichnis auf der SD-Karte.
3. Stelle die ESP-AT-Brücke auf **115200 Baud** ein. WLAN-Zugangsdaten lassen sich
   mit [NetManZX](https://github.com/IgnacioMonge/NetManZX) oder einem
   gleichwertigen ESP-AT-Einrichtungswerkzeug vorbereiten. Ist auf dem ESP die
   CTS-Flusskontrolle deaktiviert, meldet der erste Startversuch `FAIL`; drücke
   eine Taste, und der erneute Versuch aktiviert sie für die Sitzung.
4. Lade <code>SpecTalkZX.tap</code>, warte auf die Netzwerkanzeige und verbinde dich
   mit IRC.

### Nativer Spectrum Next

1. Lade das ZIP **Spectrum Next** aus der
   [neuesten veröffentlichten Version](https://github.com/IgnacioMonge/SpecTalkZX/releases/latest) herunter.
2. Konfiguriere den internen ESP des Spectrum Next für das gewünschte WLAN.
3. Kopiere <code>SPECTALK.NEX</code> auf die SD-Karte des Next.
4. Starte die Datei aus dem Browser von NextZXOS. Konfiguration und Lesezeichen
   werden unter <code>/SYS/CONFIG</code> gespeichert, mit <code>/SYS</code> als Ausweichort.

### Spectranext-Cartridge

Beide Varianten benötigen Cartridge-Firmware `1.0` oder neuer und eine WLAN-Verbindung.
Mit älterer Firmware hält SpecTalkZX beim Start mit
`FIRMWARE OUTDATED: SEE README` an; aktualisiere zuerst die Firmware der Cartridge.
Konfiguration und Lesezeichen bleiben immer im lokalen XFS unter <code>/CFG</code>.

**Aus dem Web starten.** Es wird nichts installiert, und du bekommst immer die
veröffentlichte Version.

1. Wähle im Spectranext-Menü **Load Resource URL** und gib ein:
   <code>https://ignaciomonge.github.io/spectalkzx/</code>.
2. SpecTalkZX startet nach einem kurzen Ladebildschirm; eine beliebige Taste überspringt ihn.

**Für die Nutzung ohne Web installieren.**

1. Wähle **Load Resource URL** und gib ein:
   <code>https://ignaciomonge.github.io/spectalkzx/install/</code>.
2. Der geführte Installer prüft das Paket, schreibt
   <code>SPECTALK.TAP</code>, <code>SPECTALK.OVL</code>,
   <code>SPECTALK.DAT</code> und <code>SPCTX.ZX</code> ins lokale XFS und
   startet dann den Client.
3. Starte danach <code>SPCTX.ZX</code> aus dem lokalen XFS. Zum Aktualisieren führst
   du den Installer erneut aus; <code>/CFG/SPECTALK.CFG</code> und die fünf
   Lesezeichendateien bleiben erhalten.

<a id="start"></a>

## Schnellstart

```text
/nick YourNick
/server irc.libera.chat 6667
/join #spectrum
```

Sinnvolle erste Einstellungen:

```text
!theme 1
!timestamps smart
!notif on
!nickcolor on
!save
```

Um eine vollständige Sitzung zu speichern, öffne `!bm`. In den Lesezeichen: **UP/DOWN** wählt einen Platz, **S** speichert den aktuellen Schnappschuss von Server und Kanälen, **A** markiert ihn für den Start, **ENTER** verbindet, **D** löscht und **BREAK** speichert und beendet. **A** wechselt für den nächsten Start zwischen automatischem Verbinden, automatischem Verbinden mit Autojoin und aus; es funktioniert auch während einer bestehenden Verbindung, ohne die aktuelle Sitzung zu ändern.

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

<a id="interface"></a>

## SpecTalkZX benutzen

Die Statusleiste zeigt deinen Nick, das aktive Fenster, das Netzwerk, die Modi, die Benutzerzahl, die Uhrzeit, die Abwesenheitsanzeige und den Verbindungsstatus. Fenster `0` gehört dem Server. Die Fenster `1`–`9` enthalten Kanäle oder private Chats. Wechsle direkt mit `/0`–`/9` oder `!0`–`!9`. Kanalnamen dürfen bis zu 21 Zeichen lang sein, einschließlich des führenden `#` oder `&`. Längere Namen erzeugen einen Fehler. Zwingt dich ein Server, einen solchen Kanal zu betreten, verlässt der Client ihn wieder.

**Beim Chatten.** Benachrichtigungen in der untersten Zeile verwenden die kleine Schrift Ikkle-4. Drücke **ENTER** auf einer Benachrichtigung über eine private Nachricht, um die Unterhaltung zu öffnen. Erwähnungen in Kanälen sammeln sich für die aktuelle Sitzung in `!inbox`. **BREAK** schließt das Erwähnungs-Postfach, und beim Trennen der Verbindung wird es geleert.

**Den Chat lesen.** Verwende `!nickcolor` für Farben pro Nick, `!timestamps` für Zeitstempel aus, an oder smart und `!divider` für Trennlinien zwischen Kanälen. In der geteilten Ansicht stehen die Zeitstempel gestapelt neben jedem Bereich. Die hervorgehobene Kopfzeile zeigt, wohin deine nächste Nachricht geht.

<a id="keyboard"></a>

### Tastaturbelegung

| Taste | Aktion |
|-----|--------|
| **ENTER** | Nachricht senden, Befehl ausführen oder eine Aktion bestätigen |
| **EDIT** | Kanalauswahl öffnen oder schließen. `!` markiert eine Erwähnung und `+` andere ungelesene Aktivität. |
| **INV VIDEO** (Caps Shift + 4) | Geteilte Ansicht ein- oder ausschalten (`!split`) |
| **TRUE VIDEO** (Caps Shift + 3) | In der geteilten Ansicht den anderen Bereich fokussieren. Bei geöffnetem EDIT bleibt der hervorgehobene Tab ausgewählt. ENTER öffnet ihn im fokussierten Bereich. |
| **DELETE** | Zeichen vor dem Cursor löschen |
| **LEFT/RIGHT** | Cursor oder Auswahl bewegen |
| **UP/DOWN** | Befehlsverlauf oder Zeilenauswahl |
| **Symbol Shift + LEFT/RIGHT** | Cursor wortweise bewegen |
| **Symbol Shift + DELETE** | Vorheriges Wort löschen |
| **BREAK** | Benachrichtigung schließen, Blättern abbrechen (auch nach 75 bis 90 Sekunden ohne Tastendruck) oder einen Nebenbildschirm verlassen |
| **ENTER auf einer PN-Benachrichtigung** | Privaten Chat mit dem Absender öffnen |

<a id="irc"></a>

## IRC-Verhalten

- Unterstützt den üblichen IRC-Ablauf: `JOIN`, `PART`, `QUIT`, `NICK`, `PRIVMSG`, `NOTICE`, `TOPIC`, `MODE`, `KICK`, `WHO`, `WHOIS`, `LIST` und `NAMES`.
- Unterstützt CTCP `VERSION`, `PING`, `TIME` und `ACTION`. Nach einer Antwort
  bleiben weitere CTCP-Anfragen 2 bis 3 Sekunden lang unbeantwortet.
- Notices anderer Benutzer erscheinen als `-nick- message`, mit Zeitstempel, wenn aktiviert.
- NickServ lässt sich manuell mit `/id` oder automatisch mit `nickpass=` nutzen, das nach dem MOTD gesendet wird.
- `nickserv=` kann den Nick des Dienstes überschreiben, wenn ein Netzwerk nicht die Standardbezeichnung `NickServ` verwendet.
- Freunde werden über `!friend` beobachtet; JOIN/NAMES-Ergebnisse erzeugen kompakte Benachrichtigungen.
- Ignorierte Nicks werden mit `/ignore` verwaltet, einschließlich Entfernen mit `-nick`.
- Der Abwesenheitsstatus unterstützt manuelles `/away` und `!autoaway` bei Inaktivität.
- Verbindungsprüfungen erkennen stille Verbindungsabbrüche und bleiben auch während About aktiv.
- Der eigene Nick ist auf 17 Zeichen begrenzt. `/nick` kürzt längere Namen; ein längerer, per `/raw` gesetzter Nick wird auf Servern, die ihn erlauben, bis zum erneuten Verbinden nicht als eigener erkannt (eigene JOIN-, PART-, KICK- und MODE-Zeilen).
- In langen Sitzungen bleiben die Benutzerzahlen der Kanäle dank NAMES-Verarbeitung und optionalem `!countsync` stabiler.

<a id="login"></a>

### Dienst-Anmeldung

Melde dich in jedem Netzwerk wie gewohnt an, und SpecTalkZX lernt, wie du es gemacht hast:

```text
/msg NickServ IDENTIFY account secret
/msg NiCK IDENTIFY account secret
/msg Q@CServe.quakenet.org AUTH account secret
```

- **Erkennung.** Eine private Nachricht, deren erstes Wort `IDENTIFY`, `AUTH` oder
  `LOGIN` ist, in beliebiger Groß- und Kleinschreibung, gilt als Anmeldung, egal ob
  du sie mit `/msg` oder im Query-Fenster des Dienstes tippst. Sie wird gesendet,
  ohne das Passwort auf dem Bildschirm anzuzeigen. `/login service command [arguments]`
  macht dasselbe für jedes andere Befehlswort.
- **Bestätigung.** Die Bestätigung kommt vom Server, nicht vom Wortlaut des Dienstes: der
  Benutzermodus `+r` auf deinem Nick (UnrealIRCd, InspIRCd, ircu, Hybrid, IRC-Hispano) oder
  der Numeric `900` (Solanum, Libera). Ein abgelehntes Passwort erzeugt keines von beiden und
  wird daher nie gespeichert. Bis dahin ist die Anmeldung ausstehend, und `!save` sowie
  `S:STORE` in den Lesezeichen lehnen sie ab.
- **Speichern.** Eine bestätigte Anmeldung wird automatisch gespeichert: in das Lesezeichen,
  aus dem sie geladen wurde, oder nach einer manuellen Verbindung mit `/server` in die aktuelle
  Konfiguration, wo `S:STORE` sie mit einem Lesezeichen verknüpfen kann. Ein fehlgeschlagener
  Schreibvorgang wird gemeldet und bleibt einem manuellen `!save` überlassen.
- **Nächste Verbindung.** Die gespeicherte Anmeldung oder `nickpass=` wird einmal nach dem MOTD
  gesendet. Autojoin wartet auf `+r` oder `900`, oder 5 Sekunden, falls keines von beiden kommt.
- **Erneuter Versuch.** Eine neue Anmeldung ersetzt eine ausstehende, sodass sich ein vertipptes
  Passwort sofort korrigieren lässt. Eine ausstehende Anmeldung wird beim Trennen verworfen (oder
  durch ein `/id`, das zu lang zum Speichern ist), und die zuvor verwendete Anmeldung, falls vorhanden,
  gilt wieder für die nächste Verbindung. Die zuletzt bestätigte bleibt außerdem auf dem Datenträger erhalten.
- **Grenzen.** Ein Dienstziel mit bis zu 31 Zeichen und ein Befehl mit bis zu 63;
  Kanäle, mehrere Ziele und `|` werden abgelehnt. Der Befehl wird wörtlich
  wiederholt und im Klartext in Konfigurations- und Lesezeichendateien gespeichert,
  daher funktionieren nur wiederverwendbare Zugangsdaten. SASL, CertFP und
  wechselnde OTP/TOTP-Codes werden nicht unterstützt. `/pass` regelt das Passwort
  des IRC-Servers separat; `/raw` bringt dem Client keine Dienst-Anmeldung bei.
- `/id` und `nickpass=` bleiben als klassischer IDENTIFY-Weg verfügbar.

<a id="commands"></a>

## Befehlsreferenz

### Lokale Befehle

| Befehl | Alias | Beschreibung |
|---------|-------|-------------|
| `!help` | `!h` | Befehlshilfe anzeigen |
| `!status` | `!s` | Verbindung, Latenz, Laufzeit und Fensterstatus anzeigen |
| `!init` | `!i` | Netzwerkverbindung neu starten |
| `!config` | `!cfg` | Alle aktuellen Einstellungen anzeigen |
| `!theme N` | | Theme `1`, `2`, `3` oder `4` wählen |
| `!font NAME` | | Hauptschrift `spectalk` (Standard) oder `bow` wählen; leert den fokussierten Chat-Bereich, `!save` behält sie bei |
| `!about` | | Animierter Bildschirm „About“ |
| `!changelog` | | Bildschirm „What's New“ |
| `!bookmarks` | `!bm` | IRC-Lesezeichenverwaltung öffnen |
| `!inbox` | | Letzte Erwähnungen lesen; Umschlag = ungelesen; `0`–`9` öffnet ein Fenster |
| `!split` | `!sp` | Geteilte Ansicht: aktuelles Fenster links (fokussiert), vorheriges rechts; Kanalauswahl, `/0-9` und `/close` wirken auf den fokussierten Bereich; erfordert zwei Fenster |
| `!save` | `!sv` | Konfiguration und aktuelle Sitzung speichern |
| `!autoconnect` | `!ac` | Serververbindung beim Start ein-/ausschalten |
| `!autojoin` | | Erneutes Betreten gespeicherter Kanäle nach der Registrierung ein-/ausschalten |
| `!tz` | | Zeitzone `-12`..`+12` anzeigen/setzen; `rtc` nutzt eine unterstützte lokale RTC |
| `!timestamps` | `!ts` | Zeitstempelmodi off/on/smart durchschalten |
| `!notif` | `!nf` | Benachrichtigungen ein-/ausschalten |
| `!beep` | | Erwähnungston ein-/ausschalten |
| `!click` | | Tastenklick ein-/ausschalten |
| `!traffic` | | JOIN/PART/QUIT-Meldungen ein-/ausschalten |
| `!divider` | | Kontext-Trennlinien zwischen Kanälen ein-/ausschalten |
| `!countsync` | `!cs` | Resynchronisierung der Benutzerzahl im Leerlauf ein-/ausschalten |
| `!autoaway` | `!aa` | Automatisch abwesend nach N Minuten, `0` deaktiviert |
| `!friend` | | Beobachtete Freunde auflisten oder ein-/austragen |
| `!nickcolor` | `!nc` | Farben pro Nick ein-/ausschalten |
| `!clear` | `!cls` | Chat-Bereich leeren |

Umschaltbefehle ohne Argument wechseln ihren Zustand; sie akzeptieren `on`/`off`/`1`/`0`.
`!timestamps` akzeptiert zusätzlich `smart`.

### IRC-Befehle

| Befehl | Alias | Beschreibung |
|---------|-------|-------------|
| `/server [host [port]\|host:port]` | `/connect` | Ohne Argumente: Status anzeigen oder erneut mit dem gespeicherten Server verbinden; sonst mit dem angegebenen Host verbinden |
| `/nick [name]` | | Nick anzeigen oder setzen |
| `/pass [password\|clear\|none]` | | Passwortstatus anzeigen, Passwort für die nächste Verbindung setzen oder mit `clear`/`none` entfernen |
| `/id [password]` | | Bei NickServ oder dem konfigurierten Dienst-Nick identifizieren |
| `/login service command [arguments]` | | Anmeldebefehl an einen Dienst senden; `+r` oder `900` vom Server bestätigt ihn |
| `/join channel\|#channel\|&channel` | `/j` | Kanal ohne Präfix oder mit Präfix `#` bzw. `&` betreten |
| `/part [#channel\|&channel] [message]` | `/p` | Aktuellen oder angegebenen `#`/`&`-Kanal verlassen |
| `/msg nick text` | `/m` | Private Nachricht senden |
| `/reply text` | | Dem Absender der letzten PN antworten |
| `/notice target text` | | IRC-NOTICE senden |
| `/query nick` | `/q` | Privates Query-Fenster öffnen |
| `/close` | | Aktuelles Query schließen oder aktuellen Kanal verlassen |
| `/quit [message]` | | Verbindung trennen, mit Sicherheitsabfrage |
| `/me action` | | CTCP ACTION senden |
| `/away [message]` | | Abwesenheit setzen oder aufheben |
| `/raw command` | | Rohen IRC-Befehl senden |
| `/whois nick` | `/wi` | WHOIS-Informationen anzeigen |
| `/who [channel\|nick]` | | Benutzer suchen; standardmäßig im aktuellen Kanal |
| `/list pattern` | `/ls` | Kanäle auflisten |
| `/names [#channel\|&channel]` | | Seitenweises Raster der Benutzer im aktuellen oder angegebenen Kanal |
| `/topic [#channel] [text]` | | Topic anzeigen/setzen; Ziel und Text sind optional |
| `/mode [args]` | | Modi des Kanals oder Ziels anzeigen/setzen |
| `/search #pattern\|nick` | | Kanäle per LIST mit `#pattern` oder Benutzer per WHO mit `nick` suchen |
| `/ignore [nick]` | | Ignorierte Nicks auflisten, hinzufügen oder entfernen (`-nick`) |
| `/kick nick [reason]` | `/k` | Aus dem aktuellen Kanal kicken |
| `/channels` | `/w` | Offene Fenster auflisten |
| `/0`..`/9` | | Zu einem nummerierten Fenster wechseln |

`/pass password` bereitet das Passwort für die nächste Verbindung vor, auch für einen
neuen Host oder Port, der mit `/server` gewählt wurde. Der Client sendet während der
Registrierung IRC-`PASS`. Das Passwort gehört dann zu diesem Host und Port. Ändert
sich eines davon, wird das geerbte Passwort gelöscht, sofern du nicht vorher mit `/pass` ein anderes vorbereitest.
Die Auswahl eines Lesezeichens lädt dessen eigenes Passwort und ersetzt ein vorbereitetes.

Manuell eingegebene Servernamen dürfen bis zu 31 Zeichen enthalten. Der Port
akzeptiert bis zu fünf Dezimalziffern; Standard ist 6667.

Die numerischen Formen `!0`..`!9` und `/0`..`/9` wählen nummerierte Fenster direkt aus.

Unter [Dienst-Anmeldung](#login) steht, wie `/login` eine Anmeldung lernt und
wiederholt.

<a id="config"></a>

## Konfiguration

SpecTalkZX schreibt die aktuelle Konfiguration mit `!save`. Classic und der native
Next laden `SPECTALK.CFG` aus `/SYS/CONFIG/`, mit `/SYS/` als Ausweichort.
Spectranext lädt `/CFG/SPECTALK.CFG` aus dem lokalen XFS der Cartridge.

Kopiere [SPECTALK.CFG.example](SPECTALK.CFG.example) als `SPECTALK.CFG`, um
mit einer bearbeitbaren Konfiguration zu beginnen.

```ini
nick=MyNick
server=irc.libera.chat
port=6667
pass=
nickpass=myNickServPassword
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
friends=Friend1,Friend2
ignores=NoisyNick
```

<details>
<summary><strong>Alle unterstützten Einstellungen</strong></summary>

| Einstellung | Werte | Hinweise |
|---------|--------|-------|
| `nick` | IRC-Nick | Standard-Nick |
| `server` | Hostname/IP | IRC-Server |
| `port` | Dezimaler Port | Der Standard-IRC-Port ist `6667` |
| `pass` | Text oder leer | Serverpasswort |
| `nickpass` | Text oder leer | NickServ-Passwort für `/id` / automatische Identifizierung |
| `authcmd` | Text | Bestätigter `/login`-Befehl, von SpecTalkZX im Klartext geschrieben; ein leerer Wert wird ignoriert |
| `nickserv` | Nick oder leer | Abweichender Dienst-Nick für Netzwerke ohne Standardbenennung |
| `autoconnect` | `0`/`1` | Beim Start mit dem gespeicherten Server verbinden |
| `autojoin` | `0`/`1` | Gespeicherte `channels` nach der IRC-Registrierung betreten |
| `bookmark` | `0`, `1`–`5`, `128`–`133` | Mit **A** gespeicherte Startwahl; hat beim Start Vorrang vor dem aktuellen Profil |
| `channels` | Kommagetrennte Kanäle | Kanalliste zur Wiederherstellung der Sitzung |
| `theme` | `1`, `2`, `3`, `4` | Farb-Theme |
| `font` | `spectalk`, `bow` | Hauptschrift, wird beim Start gelesen; andere Werte verwenden `spectalk` |
| `timestamps` | `0`, `1`, `2` | Aus, an, smart |
| `beep` | `0`/`1` | Erwähnungston |
| `click` | `0`/`1` | Tastenklick |
| `traffic` | `0`/`1` | Anzeige von JOIN/PART/QUIT |
| `divider` | `0`/`1` | Kontext-Trennlinien zwischen Kanälen |
| `countsync` | `0`/`1` | Resynchronisierung der Benutzerzahl im Leerlauf |
| `notif` | `0`/`1` | Benachrichtigungen in der untersten Zeile |
| `nickcolor` | `0`/`1` | Farben pro Nick. Ohne diese Einstellung entscheidet das Theme; `!theme` übernimmt die Wahl des neuen Themes |
| `autoaway` | `0`-`60` | Minuten Inaktivität, `0` deaktiviert |
| `tz` | `-12`..`+12` oder `rtc` | Numerischer SNTP-Versatz oder lokale RTC, wo unterstützt |
| `tzlast` | `-12`..`+12` | Zuletzt genutzte numerische Zeitzone beim Verlassen des RTC-Modus |
| `friends` | Kommagetrennte Nicks | Bis zu fünf beobachtete Freunde |
| `ignores` | Kommagetrennte Nicks | Bis zu fünf ignorierte Nicks |

</details>

Wichtige Einstellungen:

- `bookmark=1`–`5` wählt einen gespeicherten Server für den Start; `129`–`133` aktiviert zusätzlich Autojoin. `128` deaktiviert beides; fehlt der Wert oder ist er `0`, gilt die normale Konfiguration. **A** speichert diese Wahl mit **BREAK**. Fehlt das gewählte Lesezeichen, findet keine automatische Verbindung statt. Explizite Befehle `!autoconnect` oder `!autojoin` kehren zum aktuellen Profil zurück.
- `autoconnect=1` verbindet beim Start mit dem gespeicherten Server.
- `!save` behält bis zu neun Kanalnamen in `channels=`, auch wenn die Konfiguration 512 Byte überschreitet.
- `autojoin=1` betritt die Kanäle der gespeicherten Liste `channels=` nach der IRC-Registrierung und nach einer eventuell nötigen NickServ-Wartezeit erneut.
- Auf Classic und dem nativen Next nutzt `tz=rtc` eine erkannte lokale RTC. Spectranext
  hat keine für den Z80 sichtbare RTC: Es nutzt UDP/SNTP und weicht von `rtc` auf
  `tzlast` aus.
- `divider=0` blendet künftige Kontext-Trennlinien zwischen Kanälen aus.
- `countsync=0` deaktiviert die Aktualisierung der Benutzerzahl im Leerlauf nach langen Sitzungen.
- `friends=` und `ignores=` fassen je bis zu fünf Nicks.

Lesezeichendateien sind `/SYS/CONFIG/SPTBM1.CFG` bis `SPTBM5.CFG` auf Classic
und dem nativen Next, mit `/SYS/SPTBM1.CFG` bis `SPTBM5.CFG` als Ausweichort, wenn
`/SYS/CONFIG` fehlt. Spectranext verwendet `/CFG/SPTBM1.CFG` bis
`SPTBM5.CFG`.

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

<a id="spectranext"></a>

## Grenzen von Spectranext

- IRC läuft im Klartext über den konfigurierten Server-Port. Die Cartridge bietet TLS
  nur für ihren festen Dienst auf Port 443 an, daher ist IRC über TLS auf Port 6697 nicht verfügbar.
- Die Cartridge stellt Z80-Software keine RTC bereit. Spectranext nutzt UDP/SNTP;
  `tz=rtc` weicht auf die letzte numerische Zeitzone aus, die in `tzlast` gespeichert ist.
- SpecTalkZX nutzt jeweils nur eine Netzwerkverbindung der Cartridge. Die Uhr wird
  synchronisiert, bevor die IRC-Verbindung geöffnet wird.
- Konfiguration und Lesezeichen werden im XFS gespeichert. Ein Stromausfall während
  eines Schreibvorgangs kann die Datei unvollständig hinterlassen.

<a id="build"></a>

## Aus dem Quellcode kompilieren

Voraussetzungen: z88dk mit SDCC-Unterstützung, GNU Make, Python 3.10 oder neuer und ein
POSIX-kompatibler Satz von Shell-Werkzeugen. Unter Windows stellt w64devkit das nötige
Make und die Shell-Werkzeuge bereit. Pillow >=9.1 wird für die Bildwerkzeuge und die
Vorabprüfungen benötigt. Installiere es für den mit `PYTHON` gewählten Interpreter:

```sh
export PYTHON=python3.10
"$PYTHON" -m pip install -r requirements-build.txt
make check NO_COLOR=1
```

```sh
# Classic 48K (same as make classic48)
make NO_COLOR=1

# Classic 128K
make classic128 NO_COLOR=1

# Native Spectrum Next
make next NO_COLOR=1

# Spectranext, and its run-from-the-web resource in build/spectranext-direct/
make spectranext NO_COLOR=1 SPXN_DIR=/path/to/Spectranext/driver
make spectranext-direct NO_COLOR=1 SPXN_DIR=/path/to/Spectranext/driver

# Release builds
make release NO_COLOR=1
make release NO_COLOR=1 PLATFORM=classic128
make release NO_COLOR=1 PLATFORM=next
make release NO_COLOR=1 PLATFORM=spectranext SPXN_DIR=/path/to/Spectranext/driver
```

Build-Ergebnisse:

- `build/SpecTalkZX.tap`
- `build/SPECTALK.OVL`
- `build/SPECTALK.DAT`
- `build/SPECTALK.NEX` aus `make next` (eigenständiges Image für den nativen Next)
- `build/spectranext-direct/` aus `make spectranext-direct` (`boot.zx`, TAP,
  OVL, DAT und Listing, bereit zum Hosten über HTTPS)

Beide Classic-Builds verwenden dieselben Namen für TAP, OVL und DAT: Kopiere
die Dateien des einen weg, bevor du den anderen erstellst.

Das Spectranext-Ziel benötigt außerdem das Verzeichnis `driver` aus dem
**SpectraNext v1.0.0 SDK**, ausgewählt mit `SPXN_DIR`.

<a id="help"></a>

## Fehlerbehebung

| Problem | Prüfen |
|---|---|
| Classic-Anzeige bleibt rot | Verkabelung, Stromversorgung und 115200 Baud der ESP-AT-Brücke |
| Classic-Start zeigt einmal `FAIL` | Eine Taste drücken: Der erneute Versuch aktiviert die CTS-Flusskontrolle des ESP für die Sitzung |
| Spectranext-Cartridge wird nicht erkannt | Cartridge vorhanden und `/CFG` im lokalen XFS verfügbar |
| Spectranext zeigt `FIRMWARE OUTDATED: SEE README` | Firmware der Cartridge auf `1.0` oder neuer aktualisieren |
| Anzeige ist bereit, aber IRC verbindet nicht | WLAN-Zugangsdaten, Hostname und unverschlüsselter IRC-Port |
| Start bleibt bei esxDOS/DAT stehen | divMMC des Classic eingebunden; alle drei Dateien zusammen und aus demselben Build |
| Hilfe/About/Lesezeichen schlagen fehl | `SPECTALK.OVL` oder `SPECTALK.DAT` fehlt oder ist veraltet |
| Jeder Befehl antwortet mit `Unknown command`, oder Nachrichten sind leer oder verstümmelt | Programm und `SPECTALK.DAT` stammen nicht aus demselben Build: installiere alle Dateien einer Version neu |
| Spectranext: Manche Nachrichten sind leer, aber Befehle funktionieren, und das Erwähnungs-Postfach oder die geteilte Ansicht ist nicht verfügbar | Die Cartridge hat ihre Speicherseiten nicht bereitgestellt, was nach mehreren Neustarts passieren kann: Versuche, den Spectrum aus- und wieder einzuschalten |
| Spectranext startet oder installiert nicht | Firmware `1.0` oder neuer, WLAN verbunden und **Load Resource URL** `https://ignaciomonge.github.io/spectalkzx/` (oder `/install/`) |
| Uhr bleibt bei `00:00` | SNTP-Zugang und numerische Zeitzone; Classic und der native Next können auch `!tz rtc` nutzen |
| NickServ-Identifizierung schlägt fehl | `/id`, `nickpass=` oder die Überschreibung `nickserv=` verwenden |
| Zu viel JOIN/PART-Rauschen | `!traffic` umschalten |
| Benutzerzahlen der Kanäle weichen ab | `!countsync` aktiviert lassen oder `/names` ausführen |
| Akzente sehen seltsam aus | Der Chat unterstützt spanische Akzente und `ñ`/`Ñ` aus UTF-8 oder Latin-1; andere Zeichen und Benachrichtigungen werden vereinfacht dargestellt |
| `/reply` hat kein Ziel | Zuerst eine PN empfangen, damit sich SpecTalkZX den Absender merken kann |

<a id="credits"></a>

## Lizenz und Danksagungen

SpecTalkZX ist freie Software unter der **GNU General Public License
v2.0**.

Enthält Code, der auf Folgendem basiert:

- IRC-Client **BitchZX**.
- ZX0-Decoder von Einar Saukas für die Grafiken des nativen Next. [BSD-3-Clause-Lizenz](release/about_earth/ZX0-LICENSE.txt).
- UART-Treiberarbeit von **Nihirash**.
- Mini-Schrift **Ikkle-4** von Jack Oatley.
- Die Hauptschrift `bow`, adaptiert aus der 4×8-Schrift von **Bow Commander**
  (Shrek / MB Maniax, 2026), wie sie im Browser der Spectranext-Firmware 1.3
  enthalten ist; gemeinfrei.

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

<p align="center">
  <strong>M. Ignacio Monge Garcia</strong> · 2025–2026<br>
  <em>Verbindet den ZX Spectrum seit 2025 mit IRC.</em><br>
  <sub><a href="#top">Nach oben</a></sub>
</p>
