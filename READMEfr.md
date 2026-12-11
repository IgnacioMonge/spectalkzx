<a id="top"></a>

<p align="center">
  <img src="images/spectalkzx-banner.png" alt="SpecTalkZX" width="90%">
</p>

<h3 align="center">IRC en 64 colonnes pour le ZX Spectrum, le Spectrum Next et la cartouche Spectranext</h3>

<p align="center">
  <a href="https://github.com/IgnacioMonge/SpecTalkZX/releases/latest"><strong>Télécharger</strong></a>
  &nbsp;·&nbsp; <a href="#install"><strong>Installation</strong></a>
  &nbsp;·&nbsp; <a href="#start"><strong>Démarrage rapide</strong></a>
  &nbsp;·&nbsp; <a href="#commands"><strong>Commandes</strong></a>
  &nbsp;·&nbsp; <a href="CHANGELOG.md"><strong>Journal des modifications</strong></a>
</p>

<p align="center">
  <sub><a href="README.md">English</a> · <a href="READMEsp.md">Español</a> · <strong>Français</strong> · <a href="READMEde.md">Deutsch</a> · <a href="READMEzh.md">简体中文</a> · <a href="READMEja.md">日本語</a> · <a href="READMEpl.md">Polski</a></sub>
</p>

<p align="center">
  <img src="images/readme/iris-platforms.gif" width="100%" alt="Classic ZX, Spectrum Next et Spectranext en carrousel : la plateforme au premier plan, nommée en dessous, montre la discussion, la vue partagée, la boîte des mentions, À propos, les Nouveautés et les thèmes avant que la suivante passe devant">
</p>

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

Ce guide couvre **1.5.0 Iris**. [Télécharger la dernière version stable](https://github.com/IgnacioMonge/SpecTalkZX/releases/latest).

**Pour commencer** · [Nouveautés](#whats-new) · [Visite guidée](#tour) · [Prérequis](#requirements) · [Installation](#install) · [Démarrage rapide](#start)<br>
**Utiliser SpecTalkZX** · [Interface](#interface) · [Clavier](#keyboard) · [IRC](#irc) · [Identification aux services](#login) · [Commandes](#commands) · [Configuration](#config)<br>
**Référence** · [Limites de Spectranext](#spectranext) · [Compilation](#build) · [Dépannage](#help) · [Licence](#credits)

<a id="whats-new"></a>

## Nouveautés d’Iris

<table>
  <tr>
    <td width="50%" align="center">
      <img src="images/readme/iris-split.gif" width="100%" alt="Deux volets de canal reçoivent des messages côte à côte ; l’indicateur du volet actif passe de l’un à l’autre"><br>
      <strong>Vue partagée</strong> · Spectranext · <code>!split</code>
    </td>
    <td width="50%" align="center">
      <img src="images/readme/iris-inbox.gif" width="100%" alt="Une mention fait clignoter l’enveloppe dans la barre d’état ; la boîte des mentions liste les mentions récentes"><br>
      <strong>Boîte des mentions</strong> · Spectranext · <code>!inbox</code>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="images/readme/iris-next-themes.gif" width="100%" alt="La même discussion dans les quatre thèmes, de la bannière de la plateforme jusqu’à Alto"><br>
      <strong>Quatre thèmes</strong> · Spectrum Next · <code>!theme 1</code>–<code>4</code>
    </td>
    <td width="50%" align="center">
      <img src="images/readme/iris-fonts.gif" width="100%" alt="La même discussion dans Alto, en alternant entre les polices Spectalk et Bow Commander"><br>
      <strong>Deux polices de discussion</strong> · Spectranext · <code>!font bow</code>
    </td>
  </tr>
</table>

1. **Vue partagée.** Avec deux fenêtres ouvertes, appuyez sur **Caps Shift + 4** ou tapez `!split` pour suivre les deux conversations côte à côte. Chaque volet défile indépendamment. Appuyez sur **Caps Shift + 3** pour changer le volet dans lequel vous écrivez tout en conservant votre brouillon.

2. **Boîte des mentions.** Une enveloppe clignotante vous signale que quelqu’un vous a mentionné dans un canal. Ouvrez `!inbox` pour lire les mentions récentes, puis appuyez sur le numéro de fenêtre du canal pour revenir dans la conversation.

3. **Historique du serveur dans la fenêtre `0`.** Les avis du serveur et des services du réseau s’y regroupent. Un `+` signale une activité non lue. Revenez à la fenêtre `0` pour relire jusqu’à 13 lignes de sortie récente. Les réponses aux commandes comme `/whois` restent dans la fenêtre d’où vous les avez demandées.

4. **Discussion en 64 colonnes plus rapide.** Iris affiche le texte plus vite et suit mieux le rythme des messages entrants pendant le défilement de l’écran, surtout dans les canaux très actifs.

5. **Mémoire paginée sur 48K, 128K et Spectrum Next.** Classic est désormais proposé en deux builds. Le build **48K** précharge au démarrage les modules, les polices, l’aide et les deux globes dans la RAM du divMMC : une session normale ne lit ensuite plus rien sur la SD. Avec 256 KiB ou plus, l’intégralité du fichier de ressources `SPECTALK.DAT` reste aussi dans la RAM du divMMC. Le build **128K** précharge les modules et l’intégralité de `SPECTALK.DAT` dans les banques de RAM du Spectrum lui-même. Le **Next** exécute désormais dix modules directement depuis des pages MMU, contre huit dans Triton. Les trois conservent la boîte des mentions et l’historique du serveur en RAM paginée.

6. **Alto et nouvelles bannières de plateforme.** Alto, le quatrième thème, associe un en-tête rayé à un affichage de discussion monochrome. Les trois plateformes ont de nouvelles bannières. Le Next natif a son propre design en Layer 2, avec un séparateur arc-en-ciel et un indicateur de connexion en forme de sphère.

7. **Une seconde police de discussion.** Choisissez le lettrage de Bow Commander avec `!font bow` ou revenez à l’original avec `!font spectalk`. Les deux affichent `á é í ó ú ñ Ñ ¿` dans les messages reçus. `!save` mémorise votre choix.

> [!TIP]
> Vous venez de Triton ? Gardez votre configuration et vos favoris. Classic a un ZIP 48K et un ZIP 128K : installez le programme, l’OVL et le DAT d’un seul d’entre eux. Sur Spectranext, installez les trois fichiers d’une même version. Le Next natif tient en un seul NEX. [Journal complet des modifications](CHANGELOG.md).

<a id="tour"></a>

## Visite guidée d’Iris

Le thème 1 utilise la bannière propre à chaque plateforme. Les thèmes 2, 3 et 4 sont The Terminal, The Commander et Alto. Vous pouvez utiliser l’une ou l’autre police de discussion avec n’importe quel thème. Changer de police efface le volet de discussion actif.

<table>
  <tr>
    <td width="33%" align="center">
      <a href="images/iris-classic-theme.png"><img src="images/iris-classic-theme.png" width="100%" alt="Discussion sous la bannière Classic et ses quatre bandes obliques"></a><br>
      <strong>Classic ZX</strong>
    </td>
    <td width="33%" align="center">
      <a href="images/iris-next-theme.png"><img src="images/iris-next-theme.png" width="100%" alt="Zone de discussion noire avec un séparateur arc-en-ciel et une ligne de saisie bleu foncé"></a><br>
      <strong>Spectrum Next</strong>
    </td>
    <td width="33%" align="center">
      <a href="images/iris-spectranext-theme.png"><img src="images/iris-spectranext-theme.png" width="100%" alt="Discussion sous la bannière Spectranext"></a><br>
      <strong>Spectranext</strong>
    </td>
  </tr>
</table>

Ouvrez `!about` pour voir le globe en rotation ou `!changelog` pour les points forts de la version Iris.

<table>
  <tr>
    <td width="50%" align="center">
      <img src="images/readme/iris-about.gif" width="100%" alt="Le globe en fil de fer du thème The Terminal tourne, puis le globe en couleur du thème 1"><br>
      <strong>À propos</strong> · Spectranext · <code>!about</code>
    </td>
    <td width="50%" align="center">
      <img src="images/readme/iris-next-about.gif" width="100%" alt="La Terre photographique tourne devant le champ d’étoiles en Layer 2 sur Spectrum Next"><br>
      <strong>À propos</strong> · Spectrum Next · <code>!about</code>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <a href="images/iris-next-changelog.png"><img src="images/iris-next-changelog.png" width="100%" alt="Portrait d’Iris à côté des points forts de la version sur Spectrum Next"></a><br>
      <strong>Nouveautés</strong> · Spectrum Next · <code>!changelog</code>
    </td>
    <td width="50%" align="center">
      <img src="images/readme/iris-next-split.gif" width="100%" alt="Deux volets de canal sur Spectrum Next se remplissent des messages à mesure qu’ils arrivent"><br>
      <strong>Vue partagée</strong> · Spectrum Next · <code>!split</code>
    </td>
  </tr>
</table>

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

<a id="requirements"></a>

## Ce qu’il vous faut

| Cible | Ordinateur | Stockage | Réseau |
|---|---|---|---|
| Classic 48K | ZX Spectrum 48K ou compatible | Démarre depuis le stockage SD divMMC/esxDOS. Le divMMC doit disposer d’au moins 128 KiB de RAM propre | UART compatible ZX-Uno, comme divTIESUS, avec un ESP8266 sous ESP-AT à 115200 bauds |
| Classic 128K | ZX Spectrum 128K, +2, +2A, +3 ou compatible | Démarre depuis le stockage SD divMMC/esxDOS | Comme Classic 48K |
| Next natif | ZX Spectrum Next avec NextZXOS/esxDOS | Carte SD pour le NEX et `/SYS/CONFIG` ou `/SYS` accessible en écriture | ESP interne configuré |
| Spectranext | Modèle de ZX Spectrum pris en charge par la cartouche Spectranext | XFS local de la cartouche pour la configuration et les favoris | Wi-Fi de la cartouche ; firmware `1.0` ou ultérieur |

Chaque build Classic utilise <code>SpecTalkZX.tap</code>, <code>SPECTALK.OVL</code> et
<code>SPECTALK.DAT</code>. Les trois fichiers doivent provenir de la même version et du même build : ne mélangez pas les fichiers 48K et 128K.
Le Next natif utilise un unique <code>SPECTALK.NEX</code> autonome. Spectranext installe
depuis le web les fichiers correspondants dans le stockage de la cartouche ; ses
<code>SPECTALK.TAP</code>, <code>SPECTALK.OVL</code> et
<code>SPECTALK.DAT</code> doivent eux aussi provenir de la même version.

<a id="install"></a>

## Installation

### Classic ZX / divMMC

1. Téléchargez le ZIP **Classic 48K** pour un 48K, ou le ZIP **Classic 128K** pour
   un 128K, +2, +2A ou +3, depuis la
   [dernière version publiée](https://github.com/IgnacioMonge/SpecTalkZX/releases/latest).
2. Copiez <code>SpecTalkZX.tap</code>, <code>SPECTALK.OVL</code> et
   <code>SPECTALK.DAT</code> dans le même répertoire de la carte SD.
3. Configurez le pont ESP-AT à **115200 bauds**. Les identifiants Wi-Fi peuvent
   être préparés avec [NetManZX](https://github.com/IgnacioMonge/NetManZX) ou un
   outil de configuration ESP-AT équivalent. Si le contrôle de flux CTS est
   désactivé sur l’ESP, la première tentative de démarrage affiche `FAIL` ;
   appuyez sur une touche et la nouvelle tentative l’active pour la session.
4. Chargez <code>SpecTalkZX.tap</code>, attendez l’indicateur réseau et
   connectez-vous à IRC.

### Spectrum Next natif

1. Téléchargez le ZIP **Spectrum Next** depuis la
   [dernière version publiée](https://github.com/IgnacioMonge/SpecTalkZX/releases/latest).
2. Configurez l’ESP interne du Spectrum Next pour le réseau Wi-Fi souhaité.
3. Copiez <code>SPECTALK.NEX</code> sur la carte SD du Next.
4. Lancez-le depuis le navigateur de NextZXOS. La configuration et les favoris
   sont écrits dans <code>/SYS/CONFIG</code>, avec <code>/SYS</code> comme repli.

### Cartouche Spectranext

Les deux options nécessitent le firmware de cartouche `1.0` ou ultérieur et une
connexion Wi-Fi. Avec un firmware plus ancien, SpecTalkZX s’arrête au démarrage avec
`FIRMWARE OUTDATED: SEE README` ; mettez d’abord à jour le firmware de la cartouche.
La configuration et les favoris restent toujours dans le XFS local, sous <code>/CFG</code>.

**Lancer depuis le web.** Rien n’est installé, et vous obtenez toujours la version
publiée.

1. Dans le menu Spectranext, sélectionnez **Load Resource URL** et saisissez :
   <code>https://ignaciomonge.github.io/spectalkzx/</code>.
2. SpecTalkZX démarre après un court écran de chargement ; n’importe quelle touche le passe.

**Installer pour l’utiliser sans le web.**

1. Sélectionnez **Load Resource URL** et saisissez :
   <code>https://ignaciomonge.github.io/spectalkzx/install/</code>.
2. L’installateur guidé valide le paquet, écrit
   <code>SPECTALK.TAP</code>, <code>SPECTALK.OVL</code>,
   <code>SPECTALK.DAT</code> et <code>SPCTX.ZX</code> dans le XFS local, puis
   lance le client.
3. Ensuite, démarrez <code>SPCTX.ZX</code> depuis le XFS local. Pour mettre à jour,
   relancez l’installateur ; <code>/CFG/SPECTALK.CFG</code> et les cinq fichiers
   de favoris sont conservés.

<a id="start"></a>

## Démarrage rapide

```text
/nick YourNick
/server irc.libera.chat 6667
/join #spectrum
```

Premiers réglages utiles :

```text
!theme 1
!timestamps smart
!notif on
!nickcolor on
!save
```

Pour sauvegarder une session complète, ouvrez `!bm`. Dans les favoris : **UP/DOWN** sélectionne un emplacement, **S** sauvegarde l’instantané actuel du serveur et des canaux, **A** le marque pour le démarrage, **ENTER** se connecte, **D** supprime et **BREAK** sauvegarde et quitte. **A** alterne entre connexion automatique, connexion automatique avec autojoin, et désactivé pour le prochain démarrage ; cela fonctionne aussi pendant une connexion, sans modifier la session en cours.

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

<a id="interface"></a>

## Utiliser SpecTalkZX

La barre d’état affiche votre pseudo, la fenêtre active, le réseau, les modes, le nombre d’utilisateurs, l’heure, l’indicateur d’absence et l’état de la connexion. La fenêtre `0` appartient au serveur. Les fenêtres `1`–`9` contiennent des canaux ou des conversations privées. Basculez directement avec `/0`–`/9` ou `!0`–`!9`. Les noms de canal peuvent compter jusqu’à 21 caractères, `#` ou `&` initial compris. Un nom plus long produit une erreur. Si un serveur vous force à rejoindre un tel canal, le client le quitte.

**Pendant la discussion.** Les notifications de la ligne du bas utilisent la petite police Ikkle-4. Appuyez sur **ENTER** sur une notification de message privé pour ouvrir la conversation. Les mentions dans les canaux s’accumulent dans `!inbox` pour la session en cours. **BREAK** ferme la boîte des mentions, et la déconnexion la vide.

**Lire la discussion.** Utilisez `!nickcolor` pour des couleurs par pseudo, `!timestamps` pour un horodatage désactivé, activé ou intelligent, et `!divider` pour les séparateurs entre canaux. En vue partagée, l’horodatage s’empile à côté de chaque volet. L’en-tête mis en évidence indique où ira votre prochain message.

<a id="keyboard"></a>

### Commandes au clavier

| Touche | Action |
|-----|--------|
| **ENTER** | Envoyer le message, exécuter la commande ou valider une action |
| **EDIT** | Ouvrir ou fermer le sélecteur de canaux. `!` signale une mention et `+` une autre activité non lue. |
| **INV VIDEO** (Caps Shift + 4) | Activer ou désactiver la vue partagée (`!split`) |
| **TRUE VIDEO** (Caps Shift + 3) | En vue partagée, activer l’autre volet. Avec EDIT ouvert, l’onglet mis en évidence reste sélectionné. ENTER l’ouvre dans le volet actif. |
| **DELETE** | Supprimer le caractère avant le curseur |
| **LEFT/RIGHT** | Déplacer le curseur ou la sélection |
| **UP/DOWN** | Historique des commandes ou sélection de ligne |
| **Symbol Shift + LEFT/RIGHT** | Déplacer le curseur mot par mot |
| **Symbol Shift + DELETE** | Supprimer le mot précédent |
| **BREAK** | Fermer une notification, annuler la pagination (aussi après 75 à 90 secondes sans appui sur une touche) ou quitter un écran secondaire |
| **ENTER sur une notification de MP** | Ouvrir une conversation privée avec l’expéditeur |

<a id="irc"></a>

## Comportement IRC

- Prend en charge le fonctionnement IRC habituel : `JOIN`, `PART`, `QUIT`, `NICK`, `PRIVMSG`, `NOTICE`, `TOPIC`, `MODE`, `KICK`, `WHO`, `WHOIS`, `LIST` et `NAMES`.
- Prend en charge CTCP `VERSION`, `PING`, `TIME` et `ACTION`. Après une réponse,
  les requêtes CTCP suivantes n’en reçoivent aucune pendant 2 à 3 secondes.
- Les avis des autres utilisateurs apparaissent sous la forme `-nick- message`, avec l’horodatage s’il est activé.
- NickServ peut être utilisé manuellement avec `/id` ou automatiquement avec `nickpass=`, envoyé après le MOTD.
- `nickserv=` permet de remplacer le pseudo du service lorsqu’un réseau n’utilise pas le nom standard `NickServ`.
- Les amis sont suivis via `!friend` ; les résultats JOIN/NAMES génèrent des notifications compactes.
- Les pseudos ignorés se gèrent avec `/ignore`, y compris le retrait avec `-nick`.
- L’état d’absence prend en charge `/away` manuel et `!autoaway` en cas d’inactivité.
- Les vérifications de connexion détectent les déconnexions silencieuses et restent actives pendant l’écran About.
- Le pseudo est limité à 17 caractères. `/nick` raccourcit les noms plus longs ; un pseudo plus long défini avec `/raw` sur un serveur qui l’accepte n’est pas reconnu comme le vôtre (vos JOIN, PART, KICK et MODE) jusqu’à la reconnexion.
- Lors des longues sessions, le nombre d’utilisateurs des canaux reste plus stable grâce au traitement de NAMES et à l’option `!countsync`.

<a id="login"></a>

### Identification aux services

Identifiez-vous comme d’habitude sur n’importe quel réseau et SpecTalkZX apprend comment vous l’avez fait :

```text
/msg NickServ IDENTIFY account secret
/msg NiCK IDENTIFY account secret
/msg Q@CServe.quakenet.org AUTH account secret
```

- **Détection.** Un message privé dont le premier mot est `IDENTIFY`, `AUTH` ou
  `LOGIN`, en majuscules ou en minuscules, est une identification, que vous le
  tapiez avec `/msg` ou dans la fenêtre privée du service. Il est envoyé sans
  afficher le mot de passe à l’écran. `/login service command [arguments]` fait
  de même pour tout autre mot de commande.
- **Confirmation.** C’est le serveur, et non le texte du service, qui la confirme : le mode
  utilisateur `+r` sur votre pseudo (UnrealIRCd, InspIRCd, ircu, Hybrid, IRC-Hispano) ou le
  numérique `900` (Solanum, Libera). Un mot de passe refusé ne produit ni l’un ni l’autre ; il
  n’est donc jamais sauvegardé. D’ici là, l’identification reste en attente, et `!save` comme
  `S:STORE` dans les favoris la refusent.
- **Sauvegarde.** Une identification confirmée est sauvegardée automatiquement :
  dans le favori depuis lequel elle a été chargée, ou dans la configuration
  actuelle après une connexion manuelle avec `/server`, où `S:STORE` peut la lier
  à un favori. Une écriture en échec est signalée et laissée à un `!save` manuel.
- **Connexion suivante.** L’identification sauvegardée, ou `nickpass=`, est envoyée une fois
  après le MOTD. L’autojoin attend `+r` ou `900`, ou 5 secondes si aucun des deux n’arrive.
- **Nouvelle tentative.** Une nouvelle identification remplace celle en attente, ce qui permet de
  corriger aussitôt un mot de passe mal tapé. Une identification en attente est abandonnée à la
  déconnexion (ou par un `/id` trop long pour être stocké), et l’identification utilisée auparavant,
  s’il y en avait une, revient pour la connexion suivante. La dernière identification confirmée reste aussi sur le disque.
- **Limites.** Une seule destination de service de 31 caractères au maximum et une commande de
  63 au maximum ; les canaux, les destinations multiples et `|` sont refusés. La commande est
  rejouée telle quelle et stockée en clair dans les fichiers de configuration et de favoris :
  seuls des identifiants réutilisables fonctionnent donc. SASL, CertFP et les codes OTP/TOTP
  changeants ne sont pas pris en charge. `/pass` gère séparément le mot de passe du serveur IRC ;
  `/raw` n’apprend pas d’identification de service au client.
- `/id` et `nickpass=` restent disponibles comme voie IDENTIFY classique.

<a id="commands"></a>

## Référence des commandes

### Commandes locales

| Commande | Alias | Description |
|---------|-------|-------------|
| `!help` | `!h` | Afficher l’aide des commandes |
| `!status` | `!s` | Afficher la connexion, la latence, la durée de fonctionnement et l’état des fenêtres |
| `!init` | `!i` | Redémarrer la connexion réseau |
| `!config` | `!cfg` | Afficher tous les réglages actuels |
| `!theme N` | | Changer de thème : `1`, `2`, `3` ou `4` |
| `!font NAME` | | Changer de police principale : `spectalk` (par défaut) ou `bow` ; efface la zone de discussion active, `!save` la conserve |
| `!about` | | Écran About animé |
| `!changelog` | | Écran What's New |
| `!bookmarks` | `!bm` | Ouvrir le gestionnaire de favoris IRC |
| `!inbox` | | Lire les mentions récentes ; enveloppe = non lues ; `0`–`9` ouvre une fenêtre |
| `!split` | `!sp` | Vue partagée : la fenêtre actuelle à gauche (active), la précédente à droite ; le sélecteur, `/0-9` et `/close` agissent sur le volet actif ; nécessite deux fenêtres |
| `!save` | `!sv` | Sauvegarder la configuration et la session en cours |
| `!autoconnect` | `!ac` | Activer/désactiver la connexion au serveur au démarrage |
| `!autojoin` | | Activer/désactiver le retour dans les canaux sauvegardés après l’enregistrement |
| `!tz` | | Afficher/définir le fuseau horaire `-12`..`+12` ; `rtc` utilise une RTC locale prise en charge |
| `!timestamps` | `!ts` | Passer d’un mode d’horodatage à l’autre : off/on/smart |
| `!notif` | `!nf` | Activer/désactiver les notifications |
| `!beep` | | Activer/désactiver le son de mention |
| `!click` | | Activer/désactiver le clic des touches |
| `!traffic` | | Activer/désactiver les messages de présence JOIN/PART/QUIT |
| `!divider` | | Activer/désactiver les séparateurs de contexte entre canaux |
| `!countsync` | `!cs` | Activer/désactiver la resynchronisation du nombre d’utilisateurs en période d’inactivité |
| `!autoaway` | `!aa` | Absence automatique après N minutes, `0` la désactive |
| `!friend` | | Lister les amis suivis ou activer/désactiver leur suivi |
| `!nickcolor` | `!nc` | Activer/désactiver les couleurs par pseudo |
| `!clear` | `!cls` | Effacer la zone de discussion |

Sans argument, les commandes à bascule inversent leur état ; elles acceptent `on`/`off`/`1`/`0`.
`!timestamps` accepte aussi `smart`.

### Commandes IRC

| Commande | Alias | Description |
|---------|-------|-------------|
| `/server [host [port]\|host:port]` | `/connect` | Sans argument : afficher l’état ou se reconnecter au serveur sauvegardé ; sinon, se connecter à l’hôte indiqué |
| `/nick [name]` | | Afficher ou définir le pseudo |
| `/pass [password\|clear\|none]` | | Afficher l’état du mot de passe, définir celui de la prochaine connexion ou le supprimer avec `clear`/`none` |
| `/id [password]` | | S’identifier auprès de NickServ ou du pseudo de service configuré |
| `/login service command [arguments]` | | Envoyer une commande d’identification à un service ; `+r` ou `900` du serveur la confirme |
| `/join channel\|#channel\|&channel` | `/j` | Rejoindre un canal sans préfixe ou préfixé par `#` ou `&` |
| `/part [#channel\|&channel] [message]` | `/p` | Quitter le canal actuel ou le canal `#`/`&` indiqué |
| `/msg nick text` | `/m` | Envoyer un message privé |
| `/reply text` | | Répondre à l’expéditeur du dernier MP |
| `/notice target text` | | Envoyer un NOTICE IRC |
| `/query nick` | `/q` | Ouvrir une fenêtre de conversation privée |
| `/close` | | Fermer la conversation privée actuelle ou quitter le canal actuel |
| `/quit [message]` | | Se déconnecter, avec demande de confirmation |
| `/me action` | | Envoyer un CTCP ACTION |
| `/away [message]` | | Définir ou effacer l’absence |
| `/raw command` | | Envoyer une commande IRC brute |
| `/whois nick` | `/wi` | Afficher les informations WHOIS |
| `/who [channel\|nick]` | | Rechercher des utilisateurs ; par défaut, dans le canal actuel |
| `/list pattern` | `/ls` | Lister les canaux |
| `/names [#channel\|&channel]` | | Grille paginée des utilisateurs du canal actuel ou indiqué |
| `/topic [#channel] [text]` | | Afficher/définir le sujet ; la cible et le texte sont facultatifs |
| `/mode [args]` | | Afficher/définir les modes du canal ou de la cible |
| `/search #pattern\|nick` | | Rechercher des canaux via LIST avec `#pattern` ou des utilisateurs via WHO avec `nick` |
| `/ignore [nick]` | | Lister, ajouter ou retirer des pseudos ignorés (`-nick`) |
| `/kick nick [reason]` | `/k` | Expulser du canal actuel |
| `/channels` | `/w` | Lister les fenêtres ouvertes |
| `/0`..`/9` | | Passer à une fenêtre numérotée |

`/pass password` prépare le mot de passe pour la prochaine connexion, y compris vers
un nouvel hôte ou port choisi avec `/server`. Le client envoie `PASS` IRC pendant
l’enregistrement. Le mot de passe appartient ensuite à cet hôte et à ce port.
Changer l’un ou l’autre efface le mot de passe hérité, sauf si vous en préparez d’abord un autre avec `/pass`.
Sélectionner un favori charge son propre mot de passe, qui remplace tout mot de passe préparé.

Les noms de serveur saisis manuellement peuvent compter jusqu’à 31 caractères. Le
port accepte jusqu’à cinq chiffres décimaux et vaut 6667 par défaut.

Les formes numériques `!0`..`!9` et `/0`..`/9` sélectionnent directement les fenêtres numérotées.

Voir [Identification aux services](#login) pour savoir comment `/login` apprend
et rejoue une identification.

<a id="config"></a>

## Configuration

SpecTalkZX écrit la configuration actuelle avec `!save`. Classic et le Next natif
chargent `SPECTALK.CFG` depuis `/SYS/CONFIG/`, avec `/SYS/` comme repli.
Spectranext charge `/CFG/SPECTALK.CFG` depuis le XFS local de la cartouche.

Copiez [SPECTALK.CFG.example](SPECTALK.CFG.example) sous le nom `SPECTALK.CFG`
pour partir d’une configuration modifiable.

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
<summary><strong>Tous les réglages pris en charge</strong></summary>

| Réglage | Valeurs | Remarques |
|---------|--------|-------|
| `nick` | Pseudo IRC | Pseudo par défaut |
| `server` | Nom d’hôte/IP | Serveur IRC |
| `port` | Port décimal | Le port IRC par défaut est `6667` |
| `pass` | Texte ou vide | Mot de passe du serveur |
| `nickpass` | Texte ou vide | Mot de passe NickServ pour `/id` / l’identification automatique |
| `authcmd` | Texte | Commande `/login` confirmée, écrite en clair par SpecTalkZX ; une valeur vide est ignorée |
| `nickserv` | Pseudo ou vide | Pseudo de service de remplacement, pour les réseaux non standard |
| `autoconnect` | `0`/`1` | Se connecter au serveur sauvegardé au démarrage |
| `autojoin` | `0`/`1` | Rejoindre les `channels` sauvegardés après l’enregistrement IRC |
| `bookmark` | `0`, `1`–`5`, `128`–`133` | Choix de démarrage sauvegardé par **A** ; prime sur le profil actuel au démarrage |
| `channels` | Canaux séparés par des virgules | Liste des canaux pour restaurer la session |
| `theme` | `1`, `2`, `3`, `4` | Thème de couleurs |
| `font` | `spectalk`, `bow` | Police principale, lue au démarrage ; toute autre valeur utilise `spectalk` |
| `timestamps` | `0`, `1`, `2` | Off, on, smart |
| `beep` | `0`/`1` | Son de mention |
| `click` | `0`/`1` | Son de clic des touches |
| `traffic` | `0`/`1` | Affichage du trafic JOIN/PART/QUIT |
| `divider` | `0`/`1` | Séparateurs de contexte entre canaux |
| `countsync` | `0`/`1` | Resynchronisation du nombre d’utilisateurs en période d’inactivité |
| `notif` | `0`/`1` | Notifications de la ligne du bas |
| `nickcolor` | `0`/`1` | Couleurs par pseudo. Sans ce réglage, le thème décide ; `!theme` applique le choix du nouveau thème |
| `autoaway` | `0`-`60` | Minutes d’inactivité, `0` désactive |
| `tz` | `-12`..`+12` ou `rtc` | Décalage SNTP numérique ou RTC locale, si prise en charge |
| `tzlast` | `-12`..`+12` | Dernier fuseau numérique utilisé en quittant le mode RTC |
| `friends` | Pseudos séparés par des virgules | Jusqu’à cinq amis suivis |
| `ignores` | Pseudos séparés par des virgules | Jusqu’à cinq pseudos ignorés |

</details>

Réglages notables :

- `bookmark=1`–`5` sélectionne un serveur sauvegardé pour le démarrage ; `129`–`133` active aussi l’autojoin. `128` désactive les deux ; s’il est absent ou à `0`, la configuration ordinaire s’applique. **A** sauvegarde ce choix avec **BREAK**. Si le favori sélectionné est introuvable, aucune connexion automatique n’a lieu. Les commandes explicites `!autoconnect` ou `!autojoin` ramènent au profil actuel.
- `autoconnect=1` se connecte au serveur sauvegardé au démarrage.
- `!save` conserve jusqu’à neuf noms de canaux dans `channels=`, y compris lorsque la configuration dépasse 512 octets.
- `autojoin=1` rejoue la liste `channels=` sauvegardée après l’enregistrement IRC et après tout délai de grâce NickServ nécessaire.
- Sur Classic et le Next natif, `tz=rtc` utilise une RTC locale détectée. Spectranext
  n’a pas de RTC visible depuis le Z80 : il utilise UDP/SNTP et se replie de `rtc` sur
  `tzlast`.
- `divider=0` masque les futurs séparateurs de contexte entre canaux.
- `countsync=0` désactive le rafraîchissement du nombre d’utilisateurs en période d’inactivité après de longues sessions.
- `friends=` et `ignores=` contiennent chacun jusqu’à cinq pseudos.

Les fichiers de favoris sont `/SYS/CONFIG/SPTBM1.CFG` à `SPTBM5.CFG` sur Classic
et le Next natif, avec repli sur `/SYS/SPTBM1.CFG` à `SPTBM5.CFG` lorsque
`/SYS/CONFIG` est absent. Spectranext utilise `/CFG/SPTBM1.CFG` à
`SPTBM5.CFG`.

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

<a id="spectranext"></a>

## Limites de Spectranext

- IRC passe en clair sur le port configuré du serveur. La cartouche n’expose TLS
  que sur son service fixe du port 443 ; IRC en TLS sur le port 6697 est donc indisponible.
- La cartouche n’expose aucune RTC aux logiciels Z80. Spectranext utilise UDP/SNTP ;
  `tz=rtc` se replie sur le dernier fuseau numérique stocké dans `tzlast`.
- SpecTalkZX utilise une seule connexion réseau de la cartouche à la fois. La
  synchronisation de l’horloge a lieu avant l’ouverture de la connexion IRC.
- La configuration et les favoris sont sauvegardés dans XFS. Une coupure de courant
  pendant une écriture peut laisser le fichier incomplet.

<a id="build"></a>

## Compiler depuis les sources

Prérequis : z88dk avec prise en charge de SDCC, GNU Make, Python 3.10 ou plus récent,
et un ensemble d’outils shell compatibles POSIX. Sous Windows, w64devkit fournit Make
et les utilitaires shell nécessaires. Pillow >=9.1 est requis pour les outils d’image
et les vérifications préalables. Installez-le pour l’interpréteur choisi par `PYTHON` :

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

Fichiers produits :

- `build/SpecTalkZX.tap`
- `build/SPECTALK.OVL`
- `build/SPECTALK.DAT`
- `build/SPECTALK.NEX` avec `make next` (image Next native autonome)
- `build/spectranext-direct/` avec `make spectranext-direct` (`boot.zx`, TAP,
  OVL, DAT et listing, prêts à être hébergés en HTTPS)

Les deux builds Classic utilisent les mêmes noms de TAP, OVL et DAT : copiez
les fichiers de l’un ailleurs avant de compiler l’autre.

La cible Spectranext nécessite aussi le répertoire `driver` du
**SDK SpectraNext v1.0.0**, sélectionné avec `SPXN_DIR`.

<a id="help"></a>

## Dépannage

| Problème | À vérifier |
|---|---|
| L’indicateur Classic reste rouge | Câblage, alimentation et 115200 bauds du pont ESP-AT |
| Le démarrage Classic affiche `FAIL` une fois | Appuyez sur une touche : la nouvelle tentative active le contrôle de flux CTS de l’ESP pour la session |
| La cartouche Spectranext n’est pas détectée | Cartouche présente et `/CFG` du XFS local disponible |
| Spectranext affiche `FIRMWARE OUTDATED: SEE README` | Mettez à jour le firmware de la cartouche en `1.0` ou ultérieur |
| L’indicateur est prêt mais IRC ne se connecte pas | Identifiants Wi-Fi, nom d’hôte et port IRC en clair |
| Le démarrage s’arrête sur esxDOS/DAT | divMMC Classic monté ; les trois fichiers ensemble et issus d’une même compilation |
| Aide, About ou favoris en échec | `SPECTALK.OVL` ou `SPECTALK.DAT` manquant ou périmé |
| Toutes les commandes répondent `Unknown command`, ou les messages sont vides ou illisibles | Le programme et `SPECTALK.DAT` ne proviennent pas de la même compilation : réinstallez tous les fichiers d’une même version |
| Spectranext : certains messages sont vides mais les commandes fonctionnent, et la boîte des mentions ou la vue partagée est indisponible | La cartouche n’a pas accordé ses pages mémoire, ce qui peut arriver après plusieurs redémarrages : essayez d’éteindre puis de rallumer le Spectrum |
| Spectranext ne démarre pas ou ne s’installe pas | Firmware `1.0` ou ultérieur, Wi-Fi connecté, et **Load Resource URL** `https://ignaciomonge.github.io/spectalkzx/` (ou `/install/`) |
| L’horloge reste à `00:00` | Accès SNTP et fuseau numérique ; Classic et le Next natif peuvent aussi utiliser `!tz rtc` |
| L’identification NickServ échoue | Utilisez `/id`, `nickpass=` ou le remplacement `nickserv=` |
| Trop de bruit JOIN/PART | Basculez `!traffic` |
| Le nombre d’utilisateurs des canaux dérive | Gardez `!countsync` activé ou lancez `/names` |
| Le texte accentué s’affiche mal | La discussion prend en charge les accents espagnols et `ñ`/`Ñ` en UTF-8 ou Latin-1 ; les autres caractères et les notifications utilisent des formes simplifiées |
| `/reply` n’a pas de cible | Recevez d’abord un MP pour que son expéditeur soit mémorisé |

<a id="credits"></a>

## Licence et crédits

SpecTalkZX est un logiciel libre distribué sous la **GNU General Public License
v2.0**.

Inclut du code dérivé de :

- Le client IRC **BitchZX**.
- Le décodeur ZX0 d’Einar Saukas pour les illustrations du Next natif. [Licence BSD à 3 clauses](release/about_earth/ZX0-LICENSE.txt).
- Le travail sur le pilote UART de **Nihirash**.
- La mini-police **Ikkle-4** de Jack Oatley.
- La police principale `bow`, adaptée de la police 4×8 de **Bow Commander**
  (Shrek / MB Maniax, 2026), telle que fournie dans le navigateur du firmware
  Spectranext 1.3 ; domaine public.

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

<p align="center">
  <strong>M. Ignacio Monge Garcia</strong> · 2025–2026<br>
  <em>Le ZX Spectrum connecté à IRC depuis 2025.</em><br>
  <sub><a href="#top">Retour en haut</a></sub>
</p>
