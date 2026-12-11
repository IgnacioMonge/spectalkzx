<a id="top"></a>

<p align="center">
  <img src="images/spectalkzx-banner.png" alt="SpecTalkZX" width="90%">
</p>

<h3 align="center">IRC w 64 kolumnach dla ZX Spectrum, Spectrum Next i kartridża Spectranext</h3>

<p align="center">
  <a href="https://github.com/IgnacioMonge/SpecTalkZX/releases/latest"><strong>Pobierz</strong></a>
  &nbsp;·&nbsp; <a href="#install"><strong>Instalacja</strong></a>
  &nbsp;·&nbsp; <a href="#start"><strong>Szybki start</strong></a>
  &nbsp;·&nbsp; <a href="#commands"><strong>Polecenia</strong></a>
  &nbsp;·&nbsp; <a href="CHANGELOG.md"><strong>Lista zmian</strong></a>
</p>

<p align="center">
  <sub><a href="README.md">English</a> · <a href="READMEsp.md">Español</a> · <a href="READMEfr.md">Français</a> · <a href="READMEde.md">Deutsch</a> · <a href="READMEzh.md">简体中文</a> · <a href="READMEja.md">日本語</a> · <strong>Polski</strong></sub>
</p>

<p align="center">
  <img src="images/readme/iris-platforms.gif" width="100%" alt="Classic ZX, Spectrum Next i Spectranext na karuzeli: platforma z przodu, podpisana poniżej, pokazuje czat, widok dzielony, skrzynkę wzmianek, About, What’s New i motywy, po czym do przodu obraca się następna">
</p>

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

Ten przewodnik dotyczy wersji **1.5.0 Iris**. [Pobierz najnowsze stabilne wydanie](https://github.com/IgnacioMonge/SpecTalkZX/releases/latest).

**Na początek** · [Co nowego](#whats-new) · [Przegląd](#tour) · [Wymagania](#requirements) · [Instalacja](#install) · [Szybki start](#start)<br>
**Korzystanie ze SpecTalkZX** · [Interfejs](#interface) · [Klawiatura](#keyboard) · [IRC](#irc) · [Logowanie do usług](#login) · [Polecenia](#commands) · [Konfiguracja](#config)<br>
**Dokumentacja** · [Ograniczenia Spectranext](#spectranext) · [Kompilacja](#build) · [Rozwiązywanie problemów](#help) · [Licencja](#credits)

<a id="whats-new"></a>

## Co nowego w Iris

<table>
  <tr>
    <td width="50%" align="center">
      <img src="images/readme/iris-split.gif" width="100%" alt="Dwa panele kanałów odbierają wiadomości obok siebie; znacznik aktywnego panelu przeskakuje między nimi"><br>
      <strong>Widok dzielony</strong> · Spectranext · <code>!split</code>
    </td>
    <td width="50%" align="center">
      <img src="images/readme/iris-inbox.gif" width="100%" alt="Wzmianka sprawia, że koperta na pasku stanu miga; skrzynka pokazuje ostatnie wzmianki"><br>
      <strong>Skrzynka wzmianek</strong> · Spectranext · <code>!inbox</code>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="images/readme/iris-next-themes.gif" width="100%" alt="Ta sama rozmowa w czterech motywach, od banera platformy po Alto"><br>
      <strong>Cztery motywy</strong> · Spectrum Next · <code>!theme 1</code>–<code>4</code>
    </td>
    <td width="50%" align="center">
      <img src="images/readme/iris-fonts.gif" width="100%" alt="Ta sama rozmowa w motywie Alto, z przełączaniem między czcionkami Spectalk i Bow Commander"><br>
      <strong>Dwie czcionki czatu</strong> · Spectranext · <code>!font bow</code>
    </td>
  </tr>
</table>

1. **Widok dzielony.** Gdy masz otwarte dwa okna, naciśnij **Caps Shift + 4** lub wpisz `!split`, aby śledzić obie rozmowy obok siebie. Każdy panel przewija się niezależnie. Naciśnij **Caps Shift + 3**, aby przełączyć panel, w którym piszesz, bez utraty wpisywanego tekstu.

2. **Skrzynka wzmianek.** Migająca koperta oznacza, że ktoś wspomniał o tobie na kanale. Otwórz `!inbox`, aby przeczytać ostatnie wzmianki, a potem naciśnij numer okna kanału, aby wrócić do rozmowy.

3. **Historia serwera w oknie `0`.** Trafiają tu komunikaty serwera i usług sieciowych. `+` oznacza nieprzeczytaną aktywność. Wróć do okna `0`, aby przeczytać do 13 ostatnich linii. Odpowiedzi na polecenia takie jak `/whois` zostają w oknie, w którym je wydano.

4. **Szybszy czat w 64 kolumnach.** Iris szybciej rysuje tekst i lepiej nadąża za przychodzącymi wiadomościami podczas przewijania ekranu, zwłaszcza na ruchliwych kanałach.

5. **Pamięć stronicowana na 48K, 128K i Spectrum Next.** Classic ma teraz dwie wersje. Wersja **48K** przy starcie wczytuje z wyprzedzeniem moduły, czcionki, pomoc i oba globusy do pamięci RAM divMMC, więc zwykła sesja nie odczytuje już nic z karty SD. Przy 256 KiB lub więcej cały plik zasobów `SPECTALK.DAT` także pozostaje w RAM divMMC. Wersja **128K** wczytuje z wyprzedzeniem moduły i cały plik `SPECTALK.DAT` do własnych banków RAM Spectrum. **Next** wykonuje teraz dziesięć modułów bezpośrednio ze stron MMU, wobec ośmiu w Triton. Wszystkie trzy przechowują skrzynkę wzmianek i historię serwera w bankowanej pamięci RAM.

6. **Alto i nowe banery platform.** Alto, czwarty motyw, łączy nagłówek w paski z monochromatycznym wyświetlaniem czatu. Wszystkie trzy platformy mają nowe banery. Natywny Next ma własny projekt w Layer 2, tęczowy separator i kulisty wskaźnik połączenia.

7. **Druga czcionka czatu.** Wybierz krój Bow Commander poleceniem `!font bow` albo wróć do oryginalnego poleceniem `!font spectalk`. Obie czcionki wyświetlają `á é í ó ú ñ Ñ ¿` w przychodzących wiadomościach. `!save` zapamiętuje twój wybór.

> [!TIP]
> Aktualizujesz z wersji Triton? Zachowaj konfigurację i zakładki. Classic ma osobne archiwa ZIP dla 48K i 128K: zainstaluj program, OVL i DAT z jednego z nich. Na Spectranext zainstaluj wszystkie trzy pliki z tego samego wydania. Natywny Next to jeden plik NEX. [Pełna lista zmian](CHANGELOG.md).

<a id="tour"></a>

## Przegląd Iris

Motyw 1 używa banera właściwego dla każdej platformy. Motywy 2, 3 i 4 to The Terminal, The Commander i Alto. Każdej z czcionek czatu możesz używać z dowolnym motywem. Zmiana czcionki czyści aktywny panel czatu.

<table>
  <tr>
    <td width="33%" align="center">
      <a href="images/iris-classic-theme.png"><img src="images/iris-classic-theme.png" width="100%" alt="Czat pod banerem Classic z czterema ukośnymi paskami"></a><br>
      <strong>Classic ZX</strong>
    </td>
    <td width="33%" align="center">
      <a href="images/iris-next-theme.png"><img src="images/iris-next-theme.png" width="100%" alt="Czarny obszar czatu z tęczowym separatorem i ciemnoniebieską linią wprowadzania"></a><br>
      <strong>Spectrum Next</strong>
    </td>
    <td width="33%" align="center">
      <a href="images/iris-spectranext-theme.png"><img src="images/iris-spectranext-theme.png" width="100%" alt="Czat pod banerem Spectranext"></a><br>
      <strong>Spectranext</strong>
    </td>
  </tr>
</table>

Otwórz `!about`, aby zobaczyć obracający się globus, albo `!changelog`, aby zobaczyć najważniejsze zmiany wydania Iris.

<table>
  <tr>
    <td width="50%" align="center">
      <img src="images/readme/iris-about.gif" width="100%" alt="Siatkowy globus motywu The Terminal obraca się, a po nim kolorowy globus motywu 1"><br>
      <strong>About</strong> · Spectranext · <code>!about</code>
    </td>
    <td width="50%" align="center">
      <img src="images/readme/iris-next-about.gif" width="100%" alt="Fotograficzna Ziemia obraca się na tle gwiazd w Layer 2 na Spectrum Next"><br>
      <strong>About</strong> · Spectrum Next · <code>!about</code>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <a href="images/iris-next-changelog.png"><img src="images/iris-next-changelog.png" width="100%" alt="Portret Iris obok najważniejszych zmian wydania na Spectrum Next"></a><br>
      <strong>What’s New</strong> · Spectrum Next · <code>!changelog</code>
    </td>
    <td width="50%" align="center">
      <img src="images/readme/iris-next-split.gif" width="100%" alt="Dwa panele kanałów na Spectrum Next zapełniają się nadchodzącymi wiadomościami"><br>
      <strong>Widok dzielony</strong> · Spectrum Next · <code>!split</code>
    </td>
  </tr>
</table>

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

<a id="requirements"></a>

## Czego potrzebujesz

| Platforma | Komputer | Pamięć masowa | Sieć |
|---|---|---|---|
| Classic 48K | ZX Spectrum 48K lub kompatybilny | Start z karty SD divMMC/esxDOS. divMMC wymaga co najmniej 128 KiB własnej pamięci RAM | UART zgodny z ZX-Uno, np. divTIESUS, z ESP8266 z oprogramowaniem ESP-AT przy 115200 bodów |
| Classic 128K | ZX Spectrum 128K, +2, +2A, +3 lub kompatybilny | Start z karty SD divMMC/esxDOS | Jak Classic 48K |
| Natywny Next | ZX Spectrum Next z NextZXOS/esxDOS | Karta SD na plik NEX oraz zapisywalny katalog `/SYS/CONFIG` lub `/SYS` | Skonfigurowany wewnętrzny moduł ESP |
| Spectranext | Model ZX Spectrum obsługiwany przez kartridż Spectranext | Lokalny XFS kartridża na konfigurację i zakładki | Wi-Fi kartridża; firmware `1.0` lub nowszy |

Każda wersja Classic używa plików <code>SpecTalkZX.tap</code>, <code>SPECTALK.OVL</code> i
<code>SPECTALK.DAT</code>. Wszystkie trzy pliki muszą pochodzić z tego samego wydania i tej samej wersji: nie mieszaj plików 48K i 128K.
Natywny Next używa jednego samodzielnego pliku <code>SPECTALK.NEX</code>. Spectranext instaluje
pasujące pliki w pamięci kartridża ze strony WWW; jego pliki
<code>SPECTALK.TAP</code>, <code>SPECTALK.OVL</code> i
<code>SPECTALK.DAT</code> także muszą pochodzić z tego samego wydania.

<a id="install"></a>

## Instalacja

### Classic ZX / divMMC

1. Pobierz archiwum ZIP **Classic 48K** dla 48K lub **Classic 128K** dla 128K,
   +2, +2A albo +3 z
   [najnowszego opublikowanego wydania](https://github.com/IgnacioMonge/SpecTalkZX/releases/latest).
2. Skopiuj <code>SpecTalkZX.tap</code>, <code>SPECTALK.OVL</code> i
   <code>SPECTALK.DAT</code> do tego samego katalogu na karcie SD.
3. Skonfiguruj mostek ESP-AT na **115200 bodów**. Dane logowania do Wi-Fi możesz
   przygotować za pomocą [NetManZX](https://github.com/IgnacioMonge/NetManZX) lub
   równoważnego narzędzia do konfiguracji ESP-AT. Jeśli ESP ma wyłączoną kontrolę
   przepływu CTS, pierwsza próba startu zgłasza `FAIL`; naciśnij klawisz, a ponowna
   próba włączy ją na czas sesji.
4. Wczytaj <code>SpecTalkZX.tap</code>, zaczekaj na wskaźnik sieci i połącz się
   z IRC.

### Natywny Spectrum Next

1. Pobierz archiwum ZIP **Spectrum Next** z
   [najnowszego opublikowanego wydania](https://github.com/IgnacioMonge/SpecTalkZX/releases/latest).
2. Skonfiguruj wewnętrzny moduł ESP w Spectrum Next dla wybranej sieci Wi-Fi.
3. Skopiuj <code>SPECTALK.NEX</code> na kartę SD Nexta.
4. Uruchom go z przeglądarki NextZXOS. Konfiguracja i zakładki są zapisywane
   w <code>/SYS/CONFIG</code>, a zapasowo w <code>/SYS</code>.

### Kartridż Spectranext

Obie metody wymagają firmware kartridża `1.0` lub nowszego oraz połączenia Wi-Fi.
Ze starszym firmware SpecTalkZX zatrzymuje się przy starcie z komunikatem
`FIRMWARE OUTDATED: SEE README`; najpierw zaktualizuj firmware kartridża.
Konfiguracja i zakładki zawsze pozostają w lokalnym XFS, w katalogu <code>/CFG</code>.

**Uruchamianie ze strony WWW.** Nic nie jest instalowane, a zawsze dostajesz opublikowane
wydanie.

1. W menu Spectranext wybierz **Load Resource URL** i wpisz:
   <code>https://ignaciomonge.github.io/spectalkzx/</code>.
2. SpecTalkZX uruchamia się po krótkim ekranie ładowania; dowolny klawisz go pomija.

**Instalacja do użytku bez strony WWW.**

1. Wybierz **Load Resource URL** i wpisz:
   <code>https://ignaciomonge.github.io/spectalkzx/install/</code>.
2. Instalator z przewodnikiem sprawdza pakiet, zapisuje
   <code>SPECTALK.TAP</code>, <code>SPECTALK.OVL</code>,
   <code>SPECTALK.DAT</code> i <code>SPCTX.ZX</code> w lokalnym XFS, a następnie
   uruchamia klienta.
3. Później uruchamiaj <code>SPCTX.ZX</code> z lokalnego XFS. Aby zaktualizować, uruchom
   instalator ponownie; <code>/CFG/SPECTALK.CFG</code> i pięć plików zakładek
   zostaje zachowanych.

<a id="start"></a>

## Szybki start

```text
/nick YourNick
/server irc.libera.chat 6667
/join #spectrum
```

Przydatne ustawienia na początek:

```text
!theme 1
!timestamps smart
!notif on
!nickcolor on
!save
```

Aby zapisać całą sesję, otwórz `!bm`. W zakładkach: **UP/DOWN** wybiera slot, **S** zapisuje migawkę bieżącego serwera/kanału, **A** oznacza go do użycia przy starcie, **ENTER** łączy, **D** usuwa, a **BREAK** zapisuje i wychodzi. **A** przełącza cyklicznie zachowanie przy następnym starcie: automatyczne łączenie, automatyczne łączenie z automatycznym dołączaniem i wyłączone; działa też w trakcie połączenia, nie zmieniając bieżącej sesji.

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

<a id="interface"></a>

## Korzystanie ze SpecTalkZX

Pasek stanu pokazuje twój nick, aktywne okno, sieć, tryby, liczbę użytkowników, zegar, wskaźnik nieobecności i stan połączenia. Okno `0` należy do serwera. Okna `1`–`9` mieszczą kanały lub rozmowy prywatne. Przełączaj się bezpośrednio za pomocą `/0`–`/9` lub `!0`–`!9`. Nazwy kanałów mogą mieć do 21 znaków, łącznie z początkowym `#` lub `&`. Dłuższe nazwy powodują błąd. Jeśli serwer wymusi dołączenie do takiego kanału, klient go opuszcza.

**Podczas rozmowy.** Powiadomienia w dolnym wierszu używają małej czcionki Ikkle-4. Naciśnij **ENTER** na powiadomieniu o prywatnej wiadomości, aby otworzyć rozmowę. Wzmianki z kanałów trafiają do `!inbox` na czas bieżącej sesji. **BREAK** zamyka skrzynkę, a rozłączenie ją opróżnia.

**Czytanie czatu.** Użyj `!nickcolor`, aby nadać każdemu nickowi własny kolor, `!timestamps`, aby wyłączyć, włączyć lub ustawić inteligentne znaczniki czasu, oraz `!divider`, aby włączyć separatory kanałów. W widoku dzielonym znaczniki czasu układają się pionowo obok każdego panelu. Podświetlony nagłówek pokazuje, dokąd trafi twoja następna wiadomość.

<a id="keyboard"></a>

### Sterowanie klawiaturą

| Klawisz | Działanie |
|-----|--------|
| **ENTER** | Wyślij wiadomość, wykonaj polecenie lub zatwierdź akcję |
| **EDIT** | Otwórz lub zamknij selektor kanałów. `!` oznacza wzmiankę, a `+` inną nieprzeczytaną aktywność. |
| **INV VIDEO** (Caps Shift + 4) | Włącz lub wyłącz widok dzielony (`!split`) |
| **TRUE VIDEO** (Caps Shift + 3) | W widoku dzielonym przenieś fokus na drugi panel. Gdy EDIT jest otwarty, podświetlona karta pozostaje zaznaczona. ENTER otwiera ją w aktywnym panelu. |
| **DELETE** | Usuń znak przed kursorem |
| **LEFT/RIGHT** | Przesuń kursor lub zaznaczenie |
| **UP/DOWN** | Historia poleceń lub wybór wiersza |
| **Symbol Shift + LEFT/RIGHT** | Przesuwanie kursora o całe słowa |
| **Symbol Shift + DELETE** | Usuń poprzednie słowo |
| **BREAK** | Zamknij powiadomienie, anuluj stronicowanie (także po 75 do 90 sekundach bez naciśnięcia klawisza) lub opuść ekran pomocniczy |
| **ENTER na powiadomieniu o prywatnej wiadomości** | Otwórz rozmowę prywatną z nadawcą |

<a id="irc"></a>

## Obsługa IRC

- Obsługuje typową pracę z IRC: `JOIN`, `PART`, `QUIT`, `NICK`, `PRIVMSG`, `NOTICE`, `TOPIC`, `MODE`, `KICK`, `WHO`, `WHOIS`, `LIST` i `NAMES`.
- Obsługuje CTCP `VERSION`, `PING`, `TIME` i `ACTION`. Po udzieleniu odpowiedzi kolejne
  żądania CTCP przez 2 do 3 sekund nie dostają żadnej odpowiedzi.
- Komunikaty NOTICE od innych użytkowników wyświetlają się jako `-nick- message`, ze znacznikiem czasu, jeśli jest włączony.
- Z NickServ można korzystać ręcznie przez `/id` lub automatycznie przez `nickpass=`, wysyłane po MOTD.
- `nickserv=` pozwala zastąpić nick usługi, gdy sieć nie używa standardowej nazwy `NickServ`.
- Znajomi są obserwowani przez `!friend`; wyniki JOIN/NAMES generują zwięzłe powiadomienia.
- Ignorowanymi nickami zarządza się przez `/ignore`, łącznie z usuwaniem za pomocą `-nick`.
- Stan nieobecności obsługuje ręczne `/away` i automatyczne `!autoaway` przy bezczynności.
- Kontrola połączenia wykrywa ciche rozłączenia i działa również podczas ekranu About.
- Własny nick może mieć najwyżej 17 znaków. `/nick` skraca dłuższe nazwy; dłuższy nick ustawiony przez `/raw` na serwerze, który na to pozwala, nie jest rozpoznawany jako własny (twoje JOIN, PART, KICK i MODE) aż do ponownego połączenia.
- W długich sesjach liczby użytkowników kanałów są stabilniejsze dzięki obsłudze NAMES i opcjonalnemu `!countsync`.

<a id="login"></a>

### Logowanie do usług

Zidentyfikuj się jak zwykle w dowolnej sieci, a SpecTalkZX nauczy się twojego sposobu logowania:

```text
/msg NickServ IDENTIFY account secret
/msg NiCK IDENTIFY account secret
/msg Q@CServe.quakenet.org AUTH account secret
```

- **Wykrywanie.** Prywatna wiadomość, której pierwszym słowem jest `IDENTIFY`, `AUTH` lub
  `LOGIN`, pisane dowolną wielkością liter, jest logowaniem, niezależnie od tego, czy wpiszesz ją przez `/msg`, czy
  w oknie rozmowy z usługą. Jest wysyłana bez pokazywania hasła na ekranie.
  `/login service command [arguments]` robi to samo dla dowolnego innego słowa
  polecenia.
- **Potwierdzenie.** Potwierdza je serwer, a nie treść odpowiedzi usługi: tryb
  użytkownika `+r` na twoim nicku (UnrealIRCd, InspIRCd, ircu, Hybrid, IRC-Hispano) lub
  kod numeryczny `900` (Solanum, Libera). Odrzucone hasło nie daje żadnego z nich, więc
  nigdy nie zostanie zapisane. Do tego czasu logowanie jest oczekujące, a `!save` i
  `S:STORE` w zakładkach je odrzucają.
- **Zapisywanie.** Potwierdzone logowanie jest zapisywane automatycznie: w zakładce, z której
  je wczytano, albo w bieżącej konfiguracji po ręcznym połączeniu przez `/server`,
  gdzie `S:STORE` może powiązać je z zakładką. Nieudany zapis jest zgłaszany i
  pozostawiony do ręcznego `!save`.
- **Następne połączenie.** Zapisane logowanie albo `nickpass=` jest wysyłane raz po
  MOTD. Automatyczne dołączanie czeka na `+r` lub `900` albo 5 sekund, jeśli żadne z nich nie nadejdzie.
- **Ponawianie.** Nowe logowanie zastępuje oczekujące, więc błędnie wpisane hasło można
  od razu poprawić. Oczekujące logowanie jest porzucane po rozłączeniu (lub przez
  `/id` zbyt długie, by je zapisać), a logowanie używane wcześniej, jeśli było, wraca
  przy następnym połączeniu. Ostatnie potwierdzone logowanie pozostaje też na dysku.
- **Ograniczenia.** Jeden cel usługi o długości do 31 znaków i polecenie o długości
  do 63; kanały, wiele celów i `|` są odrzucane. Polecenie jest
  odtwarzane dosłownie i zapisywane jawnym tekstem w plikach konfiguracji i
  zakładek, więc działają tylko dane logowania wielokrotnego użytku. SASL, CertFP i zmienne kody OTP/TOTP
  nie są obsługiwane. `/pass` obsługuje hasło serwera IRC osobno;
  `/raw` nie uczy logowania do usługi.
- `/id` i `nickpass=` pozostają dostępne jako klasyczna ścieżka IDENTIFY.

<a id="commands"></a>

## Spis poleceń

### Polecenia lokalne

| Polecenie | Alias | Opis |
|---------|-------|-------------|
| `!help` | `!h` | Pokaż pomoc poleceń |
| `!status` | `!s` | Pokaż stan połączenia, opóźnienie, czas działania i stan okien |
| `!init` | `!i` | Uruchom ponownie połączenie sieciowe |
| `!config` | `!cfg` | Pokaż wszystkie bieżące ustawienia |
| `!theme N` | | Przełącz motyw `1`, `2`, `3` lub `4` |
| `!font NAME` | | Przełącz główną czcionkę: `spectalk` (domyślna) lub `bow`; czyści aktywny obszar czatu, `!save` zapamiętuje wybór |
| `!about` | | Animowany ekran About |
| `!changelog` | | Ekran What's New |
| `!bookmarks` | `!bm` | Otwórz menedżera zakładek IRC |
| `!inbox` | | Czytaj ostatnie wzmianki; koperta = nieprzeczytane; `0`–`9` otwiera okno |
| `!split` | `!sp` | Widok dzielony: bieżące okno po lewej (aktywne), poprzednie po prawej; selektor kanałów, `/0-9` i `/close` działają na aktywny panel; wymaga dwóch okien |
| `!save` | `!sv` | Zapisz konfigurację i bieżącą sesję |
| `!autoconnect` | `!ac` | Przełącz łączenie z serwerem przy starcie |
| `!autojoin` | | Przełącz ponowne dołączanie do zapisanych kanałów po rejestracji |
| `!tz` | | Pokaż/ustaw strefę czasową `-12`..`+12`; `rtc` używa obsługiwanego lokalnego RTC |
| `!timestamps` | `!ts` | Przełączaj cyklicznie tryby znaczników czasu: wył./wł./inteligentne |
| `!notif` | `!nf` | Przełącz powiadomienia |
| `!beep` | | Przełącz dźwięk wzmianki |
| `!click` | | Przełącz klikanie klawiszy |
| `!traffic` | | Przełącz komunikaty obecności JOIN/PART/QUIT |
| `!divider` | | Przełącz separatory kontekstu kanałów |
| `!countsync` | `!cs` | Przełącz resynchronizację liczby użytkowników w bezczynności |
| `!autoaway` | `!aa` | Automatyczna nieobecność po N minutach, `0` wyłącza |
| `!friend` | | Wyświetl lub przełącz obserwowanych znajomych |
| `!nickcolor` | `!nc` | Przełącz kolory nicków |
| `!clear` | `!cls` | Wyczyść obszar czatu |

Polecenia przełączające bez argumentu zmieniają stan na przeciwny; przyjmują `on`/`off`/`1`/`0`.
`!timestamps` przyjmuje też `smart`.

### Polecenia IRC

| Polecenie | Alias | Opis |
|---------|-------|-------------|
| `/server [host [port]\|host:port]` | `/connect` | Bez argumentów: pokaż stan lub połącz ponownie z zapisanym serwerem; w przeciwnym razie połącz z podanym hostem |
| `/nick [name]` | | Pokaż lub ustaw nick |
| `/pass [password\|clear\|none]` | | Pokaż stan hasła, ustaw hasło na następne połączenie lub usuń je przez `clear`/`none` |
| `/id [password]` | | Zidentyfikuj się w NickServ lub u skonfigurowanego nicka usługi |
| `/login service command [arguments]` | | Wyślij polecenie logowania do usługi; potwierdza je `+r` lub `900` serwera |
| `/join channel\|#channel\|&channel` | `/j` | Dołącz do kanału bez prefiksu lub z prefiksem `#` albo `&` |
| `/part [#channel\|&channel] [message]` | `/p` | Opuść bieżący lub wskazany kanał `#`/`&` |
| `/msg nick text` | `/m` | Wyślij prywatną wiadomość |
| `/reply text` | | Odpowiedz ostatniemu nadawcy prywatnej wiadomości |
| `/notice target text` | | Wyślij IRC NOTICE |
| `/query nick` | `/q` | Otwórz okno rozmowy prywatnej |
| `/close` | | Zamknij bieżącą rozmowę prywatną lub opuść bieżący kanał |
| `/quit [message]` | | Rozłącz, z zabezpieczeniem w postaci potwierdzenia |
| `/me action` | | Wyślij CTCP ACTION |
| `/away [message]` | | Ustaw lub wyczyść nieobecność |
| `/raw command` | | Wyślij surowe polecenie IRC |
| `/whois nick` | `/wi` | Pokaż informacje WHOIS |
| `/who [channel\|nick]` | | Szukaj użytkowników; domyślnie w bieżącym kanale |
| `/list pattern` | `/ls` | Wyświetl listę kanałów |
| `/names [#channel\|&channel]` | | Stronicowana siatka użytkowników bieżącego lub wskazanego kanału |
| `/topic [#channel] [text]` | | Pokaż/ustaw temat; cel i tekst są opcjonalne |
| `/mode [args]` | | Pokaż/ustaw tryby kanału lub celu |
| `/search #pattern\|nick` | | Szukaj kanałów przez LIST z `#pattern` lub użytkowników przez WHO z `nick` |
| `/ignore [nick]` | | Wyświetl, dodaj lub usuń ignorowane nicki (`-nick`) |
| `/kick nick [reason]` | `/k` | Wyrzuć z bieżącego kanału |
| `/channels` | `/w` | Wyświetl otwarte okna |
| `/0`..`/9` | | Przełącz na okno o danym numerze |

`/pass password` przygotowuje hasło na następne połączenie, także z nowym
hostem lub portem wybranym przez `/server`. Klient wysyła IRC `PASS` podczas
rejestracji. Hasło należy wtedy do tego hosta i portu. Zmiana
któregokolwiek z nich czyści odziedziczone hasło, chyba że najpierw przygotujesz inne przez `/pass`.
Wybranie zakładki wczytuje jej własne hasło, zastępując wcześniej przygotowane.

Ręcznie wpisane nazwy serwerów mogą mieć do 31 znaków. Port przyjmuje do
pięciu cyfr dziesiętnych i domyślnie wynosi 6667.

Formy numeryczne `!0`..`!9` i `/0`..`/9` bezpośrednio wybierają okna o danym numerze.

Zobacz [Logowanie do usług](#login), aby dowiedzieć się, jak `/login` uczy się
logowania i je odtwarza.

<a id="config"></a>

## Konfiguracja

SpecTalkZX zapisuje bieżącą konfigurację poleceniem `!save`. Classic i natywny
Next wczytują `SPECTALK.CFG` z `/SYS/CONFIG/`, a zapasowo z `/SYS/`.
Spectranext wczytuje `/CFG/SPECTALK.CFG` z lokalnego XFS kartridża.

Skopiuj [SPECTALK.CFG.example](SPECTALK.CFG.example) jako `SPECTALK.CFG`, aby zacząć
od edytowalnej konfiguracji.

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
<summary><strong>Wszystkie obsługiwane ustawienia</strong></summary>

| Ustawienie | Wartości | Uwagi |
|---------|--------|-------|
| `nick` | Nick IRC | Domyślny nick |
| `server` | Nazwa hosta/IP | Serwer IRC |
| `port` | Port dziesiętnie | Domyślny port IRC to `6667` |
| `pass` | Tekst lub puste | Hasło serwera |
| `nickpass` | Tekst lub puste | Hasło NickServ dla `/id` / automatycznej identyfikacji |
| `authcmd` | Tekst | Potwierdzone polecenie `/login`, zapisywane przez SpecTalkZX jawnym tekstem; pusta wartość jest ignorowana |
| `nickserv` | Nick lub puste | Zastąpienie nicka usługi dla niestandardowych sieci |
| `autoconnect` | `0`/`1` | Połącz z zapisanym serwerem przy starcie |
| `autojoin` | `0`/`1` | Dołącz do zapisanych `channels` po rejestracji IRC |
| `bookmark` | `0`, `1`–`5`, `128`–`133` | Wybór startowy zapisany przez **A**; przy uruchomieniu ma pierwszeństwo przed bieżącym profilem |
| `channels` | Kanały rozdzielone przecinkami | Lista kanałów do przywrócenia sesji |
| `theme` | `1`, `2`, `3`, `4` | Motyw kolorystyczny |
| `font` | `spectalk`, `bow` | Główna czcionka, wczytywana przy starcie; inne wartości oznaczają `spectalk` |
| `timestamps` | `0`, `1`, `2` | Wył., wł., inteligentne |
| `beep` | `0`/`1` | Dźwięk wzmianki |
| `click` | `0`/`1` | Dźwięk klikania klawiszy |
| `traffic` | `0`/`1` | Wyświetlanie ruchu JOIN/PART/QUIT |
| `divider` | `0`/`1` | Separatory kontekstu kanałów |
| `countsync` | `0`/`1` | Resynchronizacja liczby użytkowników w bezczynności |
| `notif` | `0`/`1` | Powiadomienia w dolnym wierszu |
| `nickcolor` | `0`/`1` | Kolory nicków. Bez tego decyduje motyw; `!theme` stosuje wybór nowego motywu |
| `autoaway` | `0`-`60` | Minuty bezczynności, `0` wyłącza |
| `tz` | `-12`..`+12` lub `rtc` | Liczbowe przesunięcie SNTP lub lokalny RTC tam, gdzie jest obsługiwany |
| `tzlast` | `-12`..`+12` | Ostatnia liczbowa strefa czasowa, używana po wyjściu z trybu RTC |
| `friends` | Nicki rozdzielone przecinkami | Do pięciu obserwowanych znajomych |
| `ignores` | Nicki rozdzielone przecinkami | Do pięciu ignorowanych nicków |

</details>

Ważniejsze ustawienia:

- `bookmark=1`–`5` wybiera zapisany serwer do użycia przy starcie; `129`–`133` dodatkowo włącza automatyczne dołączanie. `128` wyłącza oba; brak wartości lub `0` oznacza zwykłą konfigurację. **A** zapisuje ten wybór po naciśnięciu **BREAK**. Jeśli wybrana zakładka nie istnieje, automatyczne połączenie nie nastąpi. Jawne polecenia `!autoconnect` lub `!autojoin` przywracają bieżący profil.
- `autoconnect=1` łączy z zapisanym serwerem przy starcie.
- `!save` zachowuje do dziewięciu nazw kanałów w `channels=`, także gdy konfiguracja przekracza 512 bajtów.
- `autojoin=1` odtwarza zapisaną listę `channels=` po rejestracji IRC i po ewentualnym wymaganym okresie karencji NickServ.
- Na Classic i natywnym Next `tz=rtc` używa wykrytego lokalnego RTC. Spectranext
  nie ma RTC widocznego dla Z80: używa UDP/SNTP i przechodzi z `rtc` na
  `tzlast`.
- `divider=0` ukrywa przyszłe separatory kontekstu kanałów.
- `countsync=0` wyłącza odświeżanie liczby użytkowników w bezczynności po długich sesjach.
- `friends=` i `ignores=` mieszczą po pięć nicków.

Pliki zakładek to od `/SYS/CONFIG/SPTBM1.CFG` do `SPTBM5.CFG` na Classic
i natywnym Next, a zapasowo od `/SYS/SPTBM1.CFG` do `SPTBM5.CFG`, gdy
brak `/SYS/CONFIG`. Spectranext używa plików od `/CFG/SPTBM1.CFG` do
`SPTBM5.CFG`.

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

<a id="spectranext"></a>

## Ograniczenia Spectranext

- IRC używa jawnego tekstu na skonfigurowanym porcie serwera. Kartridż udostępnia TLS
  tylko w swojej usłudze na stałym porcie 443, więc IRC przez TLS na porcie 6697 jest niedostępny.
- Kartridż nie udostępnia RTC oprogramowaniu Z80. Spectranext używa UDP/SNTP;
  `tz=rtc` przechodzi na ostatnią liczbową strefę czasową zapisaną w `tzlast`.
- SpecTalkZX używa naraz tylko jednego połączenia sieciowego kartridża. Synchronizacja
  zegara odbywa się przed otwarciem połączenia IRC.
- Konfiguracja i zakładki są zapisywane w XFS. Utrata zasilania podczas zapisu może
  pozostawić plik niekompletny.

<a id="build"></a>

## Kompilacja ze źródeł

Wymagania: z88dk z obsługą SDCC, GNU Make, Python 3.10 lub nowszy oraz
zestaw narzędzi powłoki zgodny z POSIX. W systemie Windows wymagane narzędzia Make i powłoki
zapewnia w64devkit. Pillow >=9.1 jest wymagany przez narzędzia graficzne i
kontrole wstępne. Zainstaluj go dla interpretera wybranego przez `PYTHON`:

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

Wyniki kompilacji:

- `build/SpecTalkZX.tap`
- `build/SPECTALK.OVL`
- `build/SPECTALK.DAT`
- `build/SPECTALK.NEX` z `make next` (samodzielny obraz dla natywnego Next)
- `build/spectranext-direct/` z `make spectranext-direct` (`boot.zx`, TAP,
  OVL, DAT i listing, gotowe do udostępnienia przez HTTPS)

Obie wersje Classic używają tych samych nazw TAP, OVL i DAT: skopiuj pliki
jednej wersji gdzie indziej przed kompilacją drugiej.

Wersja Spectranext wymaga też katalogu `driver` z
**SpectraNext v1.0.0 SDK**, wskazanego przez `SPXN_DIR`.

<a id="help"></a>

## Rozwiązywanie problemów

| Problem | Co sprawdzić |
|---|---|
| Wskaźnik Classic pozostaje czerwony | Okablowanie mostka ESP-AT, zasilanie i 115200 bodów |
| Start Classic raz pokazuje `FAIL` | Naciśnij klawisz: ponowna próba włącza kontrolę przepływu CTS w ESP na czas sesji |
| Kartridż Spectranext nie jest wykrywany | Kartridż jest włożony, a lokalny XFS `/CFG` jest dostępny |
| Spectranext pokazuje `FIRMWARE OUTDATED: SEE README` | Zaktualizuj firmware kartridża do `1.0` lub nowszego |
| Wskaźnik jest gotowy, ale IRC się nie łączy | Dane logowania Wi-Fi, nazwa hosta i port IRC bez szyfrowania |
| Start zatrzymuje się na esxDOS/DAT | divMMC (Classic) zamontowany; wszystkie trzy pliki razem i z jednej kompilacji |
| Pomoc/About/zakładki nie działają | Brak `SPECTALK.OVL` lub `SPECTALK.DAT` albo plik jest nieaktualny |
| Każde polecenie odpowiada `Unknown command` albo wiadomości są puste lub zniekształcone | Program i `SPECTALK.DAT` nie pochodzą z tej samej kompilacji: zainstaluj ponownie wszystkie pliki jednego wydania |
| Spectranext: część wiadomości jest pusta, ale polecenia działają, a skrzynka lub widok dzielony są niedostępne | Kartridż nie przydzielił swoich stron pamięci, co może się zdarzyć po kilku restartach: spróbuj wyłączyć i ponownie włączyć Spectrum |
| Spectranext nie uruchamia się lub nie instaluje | Firmware `1.0` lub nowszy, połączone Wi-Fi oraz **Load Resource URL** `https://ignaciomonge.github.io/spectalkzx/` (lub `/install/`) |
| Zegar stoi na `00:00` | Dostęp do SNTP i liczbowa strefa czasowa; Classic i natywny Next mogą też użyć `!tz rtc` |
| Identyfikacja w NickServ się nie udaje | Użyj `/id`, `nickpass=` lub zastąpienia `nickserv=` |
| Za dużo komunikatów JOIN/PART | Przełącz `!traffic` |
| Liczba użytkowników kanału się rozjeżdża | Pozostaw włączone `!countsync` lub wykonaj `/names` |
| Tekst z akcentami wygląda dziwnie | Czat obsługuje hiszpańskie litery z akcentami oraz `ñ`/`Ñ` z UTF-8 lub Latin-1; inne znaki i powiadomienia mają uproszczoną postać |
| `/reply` nie ma adresata | Najpierw odbierz prywatną wiadomość, aby jej nadawca został zapamiętany |

<a id="credits"></a>

## Licencja i podziękowania

SpecTalkZX to wolne oprogramowanie wydane na licencji **GNU General Public License
v2.0**.

Zawiera kod pochodzący z:

- klienta IRC **BitchZX**.
- dekodera ZX0 autorstwa Einara Saukasa, używanego w grafice natywnego Next. [Licencja BSD 3-Clause](release/about_earth/ZX0-LICENSE.txt).
- prac nad sterownikiem UART autorstwa **Nihirash**.
- małej czcionki **Ikkle-4** autorstwa Jacka Oatleya.
- głównej czcionki `bow`, zaadaptowanej z czcionki 4×8 programu **Bow Commander**
  (Shrek / MB Maniax, 2026), dostarczanej w przeglądarce firmware Spectranext
  1.3; domena publiczna.

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

<p align="center">
  <strong>M. Ignacio Monge Garcia</strong> · 2025–2026<br>
  <em>Łączy ZX Spectrum z IRC od 2025 roku.</em><br>
  <sub><a href="#top">Powrót na górę</a></sub>
</p>
