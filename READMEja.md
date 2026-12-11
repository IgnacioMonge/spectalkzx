<a id="top"></a>

<p align="center">
  <img src="images/spectalkzx-banner.png" alt="SpecTalkZX" width="90%">
</p>

<h3 align="center">ZX Spectrum、Spectrum Next、Spectranext カートリッジ向けの 64 カラム IRC</h3>

<p align="center">
  <a href="https://github.com/IgnacioMonge/SpecTalkZX/releases/latest"><strong>ダウンロード</strong></a>
  &nbsp;·&nbsp; <a href="#install"><strong>インストール</strong></a>
  &nbsp;·&nbsp; <a href="#start"><strong>クイックスタート</strong></a>
  &nbsp;·&nbsp; <a href="#commands"><strong>コマンド</strong></a>
  &nbsp;·&nbsp; <a href="CHANGELOG.md"><strong>変更履歴</strong></a>
</p>

<p align="center">
  <sub><a href="README.md">English</a> · <a href="READMEsp.md">Español</a> · <a href="READMEfr.md">Français</a> · <a href="READMEde.md">Deutsch</a> · <a href="READMEzh.md">简体中文</a> · <strong>日本語</strong> · <a href="READMEpl.md">Polski</a></sub>
</p>

<p align="center">
  <img src="images/readme/iris-platforms.gif" width="100%" alt="Classic ZX、Spectrum Next、Spectranext のカルーセル。手前のプラットフォーム（下に名前を表示）がチャット、分割表示、メンション受信箱、About、What’s New、各テーマを見せ、次のプラットフォームが手前に回る">
</p>

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

このガイドは **1.5.0 Iris** を対象としています。[最新の安定版をダウンロード](https://github.com/IgnacioMonge/SpecTalkZX/releases/latest)できます。

**はじめに** · [新機能](#whats-new) · [ツアー](#tour) · [動作環境](#requirements) · [インストール](#install) · [クイックスタート](#start)<br>
**SpecTalkZX の使い方** · [画面](#interface) · [キーボード](#keyboard) · [IRC](#irc) · [サービスログイン](#login) · [コマンド](#commands) · [設定](#config)<br>
**リファレンス** · [Spectranext の制限](#spectranext) · [ビルド](#build) · [トラブルシューティング](#help) · [ライセンス](#credits)

<a id="whats-new"></a>

## Iris の新機能

<table>
  <tr>
    <td width="50%" align="center">
      <img src="images/readme/iris-split.gif" width="100%" alt="2 つのチャンネルペインが並んでメッセージを受信し、フォーカスタグがその間を移動する"><br>
      <strong>分割表示</strong> · Spectranext · <code>!split</code>
    </td>
    <td width="50%" align="center">
      <img src="images/readme/iris-inbox.gif" width="100%" alt="メンションでステータスバーの封筒が点滅し、受信箱に最近のメンションが並ぶ"><br>
      <strong>メンション受信箱</strong> · Spectranext · <code>!inbox</code>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="images/readme/iris-next-themes.gif" width="100%" alt="プラットフォームのバナーから Alto まで、同じチャットを 4 つのテーマで表示"><br>
      <strong>4 つのテーマ</strong> · Spectrum Next · <code>!theme 1</code>–<code>4</code>
    </td>
    <td width="50%" align="center">
      <img src="images/readme/iris-fonts.gif" width="100%" alt="Alto テーマの同じチャットで、Spectalk と Bow Commander のフォントを切り替える"><br>
      <strong>2 つのチャットフォント</strong> · Spectranext · <code>!font bow</code>
    </td>
  </tr>
</table>

1. **分割表示**。2 つのウィンドウを開いているときに **Caps Shift + 4** を押すか `!split` と入力すると、2 つの会話を並べて追えます。各ペインは個別にスクロールします。**Caps Shift + 3** を押すと入力先のペインが切り替わり、入力中の下書きはそのまま残ります。

2. **メンション受信箱**。封筒が点滅しているときは、誰かがチャンネルであなたにメンションしたという意味です。`!inbox` を開いて最近のメンションを読み、そのチャンネルのウィンドウ番号を押すと会話に戻れます。

3. **ウィンドウ `0` のサーバー履歴**。サーバーとネットワークサービスのノーティスはここに集まります。`+` は未読のアクティビティを示します。ウィンドウ `0` に戻ると、最近の出力を最大 13 行読めます。`/whois` などのコマンドへの応答は、そのコマンドを実行したウィンドウに残ります。

4. **より高速な 64 カラムチャット**。Iris はテキストの描画が速くなり、画面のスクロール中も受信メッセージに追いつきやすくなりました。特に混雑したチャンネルで効果があります。

5. **48K、128K、Spectrum Next でのページングメモリ**。Classic は 2 つのビルドに分かれました。**48K** ビルドは起動時に、モジュール、フォント、ヘルプ、両方の地球儀を divMMC RAM にプリロードします。そのため通常のセッションでは、その後 SD から何も読み込みません。256 KiB 以上あれば、`SPECTALK.DAT` リソースファイル全体も divMMC RAM に保持します。**128K** ビルドはモジュールと `SPECTALK.DAT` 全体を Spectrum 自身の RAM バンクにプリロードします。**Next** は MMU ページから直接実行するモジュールが、Triton の 8 個から 10 個に増えました。3 つとも、メンション受信箱とサーバー履歴をバンク RAM に保持します。

6. **Alto と新しいプラットフォームバナー**。4 番目のテーマ Alto は、ストライプのヘッダーとモノクロのチャット表示を組み合わせています。3 つのプラットフォームすべてに新しいバナーが付きました。ネイティブ Next には、独自の Layer 2 デザイン、虹色の区切り線、球体の接続インジケーターがあります。

7. **2 つ目のチャットフォント**。`!font bow` で Bow Commander の書体を選ぶか、`!font spectalk` で元のフォントに戻せます。どちらのフォントも、受信メッセージ内の `á é í ó ú ñ Ñ ¿` を表示します。`!save` で選択が記憶されます。

> [!TIP]
> Triton からアップグレードしますか？設定とブックマークはそのまま使えます。Classic には 48K 用と 128K 用の ZIP があります。どちらか一方の ZIP からプログラム、OVL、DAT をインストールしてください。Spectranext では、同じリリースの 3 つのファイルをインストールしてください。ネイティブ Next は 1 つの NEX で提供されます。[完全な変更履歴](CHANGELOG.md)。

<a id="tour"></a>

## Iris ツアー

テーマ 1 は各プラットフォーム独自のバナーを使います。テーマ 2、3、4 はそれぞれ The Terminal、The Commander、Alto です。どちらのチャットフォントも、どのテーマと組み合わせても使えます。フォントを変更すると、アクティブなチャットペインがクリアされます。

<table>
  <tr>
    <td width="33%" align="center">
      <a href="images/iris-classic-theme.png"><img src="images/iris-classic-theme.png" width="100%" alt="4 本の斜めストライプが入った Classic バナーの下のチャット"></a><br>
      <strong>Classic ZX</strong>
    </td>
    <td width="33%" align="center">
      <a href="images/iris-next-theme.png"><img src="images/iris-next-theme.png" width="100%" alt="虹色の区切り線と濃紺の入力行がある黒いチャット領域"></a><br>
      <strong>Spectrum Next</strong>
    </td>
    <td width="33%" align="center">
      <a href="images/iris-spectranext-theme.png"><img src="images/iris-spectranext-theme.png" width="100%" alt="Spectranext バナーの下のチャット"></a><br>
      <strong>Spectranext</strong>
    </td>
  </tr>
</table>

`!about` で回転する地球儀を、`!changelog` で Iris リリースのハイライトを表示できます。

<table>
  <tr>
    <td width="50%" align="center">
      <img src="images/readme/iris-about.gif" width="100%" alt="The Terminal テーマのワイヤーフレーム地球儀が回転し、続いてテーマ 1 のカラー地球儀が表示される"><br>
      <strong>About</strong> · Spectranext · <code>!about</code>
    </td>
    <td width="50%" align="center">
      <img src="images/readme/iris-next-about.gif" width="100%" alt="Spectrum Next の Layer 2 の星空の前で写真の地球が回る"><br>
      <strong>About</strong> · Spectrum Next · <code>!about</code>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <a href="images/iris-next-changelog.png"><img src="images/iris-next-changelog.png" width="100%" alt="Spectrum Next でリリースのハイライトの横に Iris の肖像"></a><br>
      <strong>What’s New</strong> · Spectrum Next · <code>!changelog</code>
    </td>
    <td width="50%" align="center">
      <img src="images/readme/iris-next-split.gif" width="100%" alt="Spectrum Next の 2 つのチャンネルペインに、届いたメッセージが次々に表示される"><br>
      <strong>分割表示</strong> · Spectrum Next · <code>!split</code>
    </td>
  </tr>
</table>

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

<a id="requirements"></a>

## 必要なもの

| ターゲット | コンピューター | ストレージ | ネットワーク |
|---|---|---|---|
| Classic 48K | ZX Spectrum 48K または互換機 | divMMC/esxDOS の SD ストレージから起動。divMMC 自体に 128 KiB 以上の RAM が必要 | divTIESUS など ZX-Uno 互換の UART と、115200 ボーで ESP-AT を実行する ESP8266 |
| Classic 128K | ZX Spectrum 128K、+2、+2A、+3 または互換機 | divMMC/esxDOS の SD ストレージから起動 | Classic 48K と同じ |
| ネイティブ Next | NextZXOS/esxDOS 搭載の ZX Spectrum Next | NEX 用の SD カードと、書き込み可能な `/SYS/CONFIG` または `/SYS` | 設定済みの内蔵 ESP |
| Spectranext | Spectranext カートリッジが対応する ZX Spectrum 機種 | 設定とブックマーク用の、カートリッジのローカル XFS | カートリッジの Wi-Fi。ファームウェア `1.0` 以降 |

Classic の各ビルドは <code>SpecTalkZX.tap</code>、<code>SPECTALK.OVL</code> と
<code>SPECTALK.DAT</code> を使います。3 つのファイルはすべて同じリリースの同じビルドのものを使ってください。48K と 128K のファイルは混在できません。ネイティブ Next
は自己完結型の <code>SPECTALK.NEX</code> 1 つを使います。Spectranext
は Web から対応するファイルをカートリッジのストレージにインストールします。その
<code>SPECTALK.TAP</code>、<code>SPECTALK.OVL</code> と
<code>SPECTALK.DAT</code> も同じリリースのものでなければなりません。

<a id="install"></a>

## インストール

### Classic ZX / divMMC

1. [最新の公開リリース](https://github.com/IgnacioMonge/SpecTalkZX/releases/latest)から ZIP をダウンロードします。48K には
   **Classic 48K**、128K、+2、+2A、+3 には **Classic 128K** を使います。
2. <code>SpecTalkZX.tap</code>、<code>SPECTALK.OVL</code> と
   <code>SPECTALK.DAT</code> を SD カードの同じディレクトリにコピーします。
3. ESP-AT ブリッジを **115200 ボー** に設定します。Wi-Fi の認証情報は
   [NetManZX](https://github.com/IgnacioMonge/NetManZX) または同等の ESP-AT
   設定ツールで準備できます。ESP の CTS フロー制御が無効になっている場合、最初の起動試行では
   `FAIL` と表示されます。キーを押すと、再試行によってこのセッションの CTS
   フロー制御が有効になります。
4. <code>SpecTalkZX.tap</code> を読み込み、ネットワークインジケーターを待ってから
   IRC に接続します。

### ネイティブ Spectrum Next

1. [最新の公開リリース](https://github.com/IgnacioMonge/SpecTalkZX/releases/latest)から **Spectrum Next**
   の ZIP をダウンロードします。
2. Spectrum Next の内蔵 ESP を、使用する Wi-Fi ネットワーク用に設定します。
3. <code>SPECTALK.NEX</code> を Next の SD カードにコピーします。
4. NextZXOS のブラウザーから起動します。設定とブックマークは
   <code>/SYS/CONFIG</code> に書き込まれ、フォールバック先は <code>/SYS</code> です。

### Spectranext カートリッジ

どちらの方法でも、カートリッジのファームウェア `1.0` 以降と Wi-Fi 接続が必要です。古いファームウェアでは SpecTalkZX
は起動時に
`FIRMWARE OUTDATED: SEE README` と表示して停止します。先にカートリッジのファームウェアを更新してください。設定とブックマークは常にローカル XFS
の <code>/CFG</code> に保存されます。

**Web から実行**。何もインストールせず、
常に公開中のリリースを使えます。

1. Spectranext のメニューで **Load Resource URL** を選び、次を入力します：
   <code>https://ignaciomonge.github.io/spectalkzx/</code>。
2. 短い読み込み画面の後に SpecTalkZX が起動します。いずれかのキーで読み込み画面をスキップできます。

**インストールして Web なしで使う**。

1. **Load Resource URL** を選び、次を入力します：
   <code>https://ignaciomonge.github.io/spectalkzx/install/</code>。
2. ガイド付きインストーラーがパッケージを検証して
   <code>SPECTALK.TAP</code>、<code>SPECTALK.OVL</code>、
   <code>SPECTALK.DAT</code> と <code>SPCTX.ZX</code> をローカル
   XFS に書き込み、クライアントを起動します。
3. 以降はローカル XFS から <code>SPCTX.ZX</code> を起動します。更新するには、インストーラーをもう一度実行します。
   <code>/CFG/SPECTALK.CFG</code>
   と 5 つのブックマークファイルは保持されます。

<a id="start"></a>

## クイックスタート

```text
/nick YourNick
/server irc.libera.chat 6667
/join #spectrum
```

最初に設定しておくと便利な項目：

```text
!theme 1
!timestamps smart
!notif on
!nickcolor on
!save
```

セッション全体を保存するには `!bm` を開きます。ブックマーク画面では、**UP/DOWN** でスロットを選択、**S** で現在のサーバー/チャンネルのスナップショットを保存、**A** で起動時に使うよう指定、**ENTER** で接続、**D** で削除、**BREAK** で保存して終了します。**A** を押すたびに、次回起動時の動作が「自動接続」「自動接続と自動参加」「オフ」の順に切り替わります。接続中でも使え、現在のセッションは変わりません。

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

<a id="interface"></a>

## SpecTalkZX の使い方

ステータスバーには、ニックネーム、アクティブなウィンドウ、ネットワーク、モード、ユーザー数、時計、離席インジケーター、接続状態が表示されます。ウィンドウ `0` はサーバー用です。ウィンドウ `1`–`9` にはチャンネルやプライベートチャットが入ります。`/0`–`/9` または `!0`–`!9` で直接切り替えられます。チャンネル名は先頭の `#` または `&` を含めて最大 21 文字です。それより長い名前はエラーになります。サーバーがそのようなチャンネルへの参加を強制した場合、クライアントはそのチャンネルから退出します。

**チャット中**。最下行の通知には小さな Ikkle-4 フォントを使います。プライベートメッセージの通知で **ENTER** を押すと会話が開きます。チャンネルでのメンションは、現在のセッションの間 `!inbox` に集まります。**BREAK** で受信箱が閉じ、切断すると受信箱は空になります。

**チャットを読む**。ニックネームごとの色分けには `!nickcolor`、タイムスタンプのオフ/オン/スマートには `!timestamps`、チャンネル区切り線には `!divider` を使います。分割表示では、タイムスタンプが各ペインの横に縦に積まれて表示されます。ハイライトされたヘッダーは、次のメッセージの送信先を示します。

<a id="keyboard"></a>

### キーボード操作

| キー | 動作 |
|-----|--------|
| **ENTER** | メッセージの送信、コマンドの実行、または操作の決定 |
| **EDIT** | チャンネルセレクターを開閉します。`!` はメンション、`+` はその他の未読アクティビティを示します。 |
| **INV VIDEO** (Caps Shift + 4) | 分割表示のオン/オフ（`!split`） |
| **TRUE VIDEO** (Caps Shift + 3) | 分割表示で、もう一方のペインにフォーカスを移します。EDIT を開いているときは、ハイライトされたタブが選択されたままになります。ENTER でフォーカス中のペインに開きます。 |
| **DELETE** | カーソルの前の文字を削除 |
| **LEFT/RIGHT** | カーソルまたは選択の移動 |
| **UP/DOWN** | コマンド履歴または行の選択 |
| **Symbol Shift + LEFT/RIGHT** | 単語単位でカーソルを移動 |
| **Symbol Shift + DELETE** | 前の単語を削除 |
| **BREAK** | 通知を閉じる、ページ送りを中止する（キー入力がないまま 75～90 秒経過した場合も中止）、またはサブ画面から戻る |
| **プライベートメッセージの通知で ENTER** | 送信者とのプライベートチャットを開く |

<a id="irc"></a>

## IRC の動作

- 一般的な IRC の操作に対応しています：`JOIN`、`PART`、`QUIT`、`NICK`、`PRIVMSG`、`NOTICE`、`TOPIC`、`MODE`、`KICK`、`WHO`、`WHOIS`、`LIST`、`NAMES`。
- CTCP の `VERSION`、`PING`、`TIME`、`ACTION` に対応しています。応答した後の 2～3 秒間は、それ以降の CTCP
  リクエストには応答しません。
- 他のユーザーからのノーティスは `-nick- message` の形式で表示され、有効な場合はタイムスタンプが付きます。
- NickServ は `/id` で手動で使うか、MOTD の後に送信される `nickpass=` で自動的に使えます。
- ネットワークが標準の `NickServ` という名前を使っていない場合は、`nickserv=` でサービスのニックネームを上書きできます。
- フレンドは `!friend` で監視します。JOIN/NAMES の結果から簡潔な通知が生成されます。
- 無視リストは `/ignore` で管理し、`-nick` で削除もできます。
- 離席状態は、手動の `/away` とアイドル時の `!autoaway` に対応しています。
- 接続チェックは無言の切断を検出し、About の表示中も動作し続けます。
- 自分のニックネームは 17 文字までです。`/nick` は長い名前を切り詰めます。長いニックネームを許すサーバーで `/raw` により設定した場合、再接続するまで自分のもの（自分の JOIN、PART、KICK、MODE）として認識されません。
- 長時間のセッションでは、NAMES の処理とオプションの `!countsync` により、チャンネルのユーザー数がより安定します。

<a id="login"></a>

### サービスログイン

どのネットワークでもいつもどおりに認証すれば、SpecTalkZX がその方法を学習します：

```text
/msg NickServ IDENTIFY account secret
/msg NiCK IDENTIFY account secret
/msg Q@CServe.quakenet.org AUTH account secret
```

- **検出**。最初の単語が `IDENTIFY`、`AUTH` または
  `LOGIN`（大文字・小文字を問わない）のプライベートメッセージは、`/msg` で入力しても、
  サービスのクエリウィンドウで入力してもログインとして扱われます。パスワードは画面に表示されずに送信されます。
  それ以外のコマンド語については、
  `/login service command [arguments]` で同じことができます。
- **確認**。ログインを確認するのはサービスの文言ではなくサーバーです。あなたのニックネームにユーザーモード
  `+r` が付く（UnrealIRCd、InspIRCd、ircu、Hybrid、IRC-Hispano）か、ニューメリック
  `900`（Solanum、Libera）を受け取ることで確認されます。パスワードが拒否された場合はどちらも発生しないため、保存されることはありません。
  確認されるまでログインは保留状態で、`!save` とブックマークの
  `S:STORE` はそれを拒否します。
- **保存**。確認されたログインは自動的に保存されます。読み込み元のブックマークに保存されるか、手動の
  `/server` 接続の後であれば現在の設定に保存され、その場合は
  `S:STORE` でブックマークに関連付けられます。書き込みに失敗した場合はその旨が表示され、手動の
  `!save` に委ねられます。
- **次回の接続**。保存されたログイン、または `nickpass=` は、MOTD の後に 1 回送信されます。自動参加は
  `+r` または `900` を待ち、どちらも来なければ 5 秒待ちます。
- **再試行**。新しいログインは保留中のログインを置き換えるため、入力ミスしたパスワードはすぐに訂正できます。
  保留中のログインは切断時に破棄されます（保存するには長すぎる
  `/id` によっても破棄されます）。その前に使っていたログインがあれば、次回の接続で復活します。
  最後に確認されたログインもディスクに残ります。
- **制限**。サービスの宛先は 1 つで最大 31 文字、コマンドは最大 63 文字です。
  チャンネル、複数の宛先、`|` は拒否されます。
  コマンドはそのまま再送され、設定ファイルとブックマークファイルに平文で保存されるため、再利用できる認証情報しか機能しません。
  SASL、CertFP、および変化する OTP/TOTP
  コードには対応していません。`/pass` は IRC サーバーのパスワードを別に扱います。
  `/raw` ではサービスログインは学習されません。
- `/id` と `nickpass=` は、従来の IDENTIFY の方法として引き続き使えます。

<a id="commands"></a>

## コマンドリファレンス

### ローカルコマンド

| コマンド | 別名 | 説明 |
|---------|-------|-------------|
| `!help` | `!h` | コマンドのヘルプを表示 |
| `!status` | `!s` | 接続、レイテンシー、稼働時間、ウィンドウの状態を表示 |
| `!init` | `!i` | ネットワーク接続を再起動 |
| `!config` | `!cfg` | 現在のすべての設定を表示 |
| `!theme N` | | テーマ `1`、`2`、`3`、`4` を切り替え |
| `!font NAME` | | メインフォントを `spectalk`（デフォルト）または `bow` に切り替え。フォーカス中のチャット領域はクリアされ、`!save` で保存 |
| `!about` | | アニメーション付きの About 画面 |
| `!changelog` | | What's New 画面 |
| `!bookmarks` | `!bm` | IRC ブックマークマネージャーを開く |
| `!inbox` | | 最近のメンションを読む。封筒 = 未読。`0`–`9` でウィンドウを開く |
| `!split` | `!sp` | 分割表示：現在のウィンドウを左（フォーカス）、前のウィンドウを右に表示。チャンネルセレクター、`/0-9`、`/close` はフォーカス中のペインに作用。ウィンドウが 2 つ必要 |
| `!save` | `!sv` | 設定と現在のセッションを保存 |
| `!autoconnect` | `!ac` | 起動時のサーバー接続を切り替え |
| `!autojoin` | | 登録後に保存済みチャンネルへ再参加するかを切り替え |
| `!tz` | | タイムゾーン `-12`..`+12` を表示/設定。`rtc` は対応するローカル RTC を使用 |
| `!timestamps` | `!ts` | タイムスタンプのモードをオフ/オン/スマートで切り替え |
| `!notif` | `!nf` | 通知を切り替え |
| `!beep` | | メンション音を切り替え |
| `!click` | | キークリック音を切り替え |
| `!traffic` | | JOIN/PART/QUIT の入退室表示を切り替え |
| `!divider` | | チャンネル区切り線を切り替え |
| `!countsync` | `!cs` | アイドル時のユーザー数再同期を切り替え |
| `!autoaway` | `!aa` | N 分後に自動離席。`0` で無効 |
| `!friend` | | 追跡中のフレンドを一覧表示または切り替え |
| `!nickcolor` | `!nc` | ニックネームごとの色分けを切り替え |
| `!clear` | `!cls` | チャット領域をクリア |

引数なしの切り替えコマンドは状態を反転します。`on`/`off`/`1`/`0` も指定できます。
`!timestamps` では `smart` も指定できます。

### IRC コマンド

| コマンド | 別名 | 説明 |
|---------|-------|-------------|
| `/server [host [port]\|host:port]` | `/connect` | 引数なし：状態を表示するか、保存済みサーバーに再接続。それ以外：指定したホストに接続 |
| `/nick [name]` | | ニックネームを表示または設定 |
| `/pass [password\|clear\|none]` | | パスワードの状態を表示、次回接続のパスワードを設定、または `clear`/`none` で削除 |
| `/id [password]` | | NickServ または設定済みのサービスニックネームで認証 |
| `/login service command [arguments]` | | サービスのログインコマンドを送信。サーバーの `+r` または `900` で確認 |
| `/join channel\|#channel\|&channel` | `/j` | 接頭辞なし、`#` 付き、`&` 付きのチャンネルに参加 |
| `/part [#channel\|&channel] [message]` | `/p` | 現在のチャンネルまたは指定した `#`/`&` チャンネルから退出 |
| `/msg nick text` | `/m` | プライベートメッセージを送信 |
| `/reply text` | | 最後にプライベートメッセージを送ってきた相手に返信 |
| `/notice target text` | | IRC NOTICE を送信 |
| `/query nick` | `/q` | プライベートのクエリウィンドウを開く |
| `/close` | | 現在のクエリを閉じるか、現在のチャンネルから退出 |
| `/quit [message]` | | 確認付きで切断 |
| `/me action` | | CTCP ACTION を送信 |
| `/away [message]` | | 離席を設定または解除 |
| `/raw command` | | 生の IRC コマンドを送信 |
| `/whois nick` | `/wi` | WHOIS 情報を表示 |
| `/who [channel\|nick]` | | ユーザーを検索。デフォルトは現在のチャンネル |
| `/list pattern` | `/ls` | チャンネルを一覧表示 |
| `/names [#channel\|&channel]` | | 現在または指定したチャンネルのユーザーをページ送りのグリッドで表示 |
| `/topic [#channel] [text]` | | トピックを表示/設定。対象とテキストは省略可能 |
| `/mode [args]` | | チャンネルまたは対象のモードを表示/設定 |
| `/search #pattern\|nick` | | `#pattern` で LIST のチャンネルを、`nick` で WHO のユーザーを検索 |
| `/ignore [nick]` | | 無視するニックネームを一覧表示、追加、削除（`-nick`） |
| `/kick nick [reason]` | `/k` | 現在のチャンネルからキック |
| `/channels` | `/w` | 開いているウィンドウを一覧表示 |
| `/0`..`/9` | | 番号付きウィンドウに切り替え |

`/pass password` は次回接続用のパスワードを準備します。
`/server` で選んだ新しいホストやポートにも適用されます。クライアントは登録中に IRC
`PASS` を送信します。その後、パスワードはそのホストとポートに属します。どちらかを変更すると、先に `/pass`
で別のパスワードを準備しない限り、引き継いだパスワードは消去されます。
ブックマークを選ぶとそのブックマーク自身のパスワードが読み込まれ、準備済みのパスワードは置き換えられます。

手動で入力するサーバー名は最大 31 文字です。ポートは最大 5 桁の 10 進数で、デフォルトは
6667 です。

数字の `!0`..`!9` と `/0`..`/9` は、番号付きウィンドウを直接選択します。

[サービスログイン](#login)では、
`/login` がログインを学習して再送する仕組みを説明しています。

<a id="config"></a>

## 設定

SpecTalkZX は `!save` で現在の設定を書き込みます。Classic とネイティブ
Next は `/SYS/CONFIG/` から `SPECTALK.CFG` を読み込み、フォールバック先は `/SYS/` です。
Spectranext はカートリッジのローカル XFS から `/CFG/SPECTALK.CFG` を読み込みます。

[SPECTALK.CFG.example](SPECTALK.CFG.example) を
`SPECTALK.CFG` としてコピーすると、編集可能な設定から始められます。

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
<summary><strong>対応しているすべての設定</strong></summary>

| 設定 | 値 | 備考 |
|---------|--------|-------|
| `nick` | IRC ニックネーム | デフォルトのニックネーム |
| `server` | ホスト名/IP | IRC サーバー |
| `port` | 10 進数のポート番号 | IRC のデフォルトポートは `6667` |
| `pass` | テキストまたは空 | サーバーパスワード |
| `nickpass` | テキストまたは空 | `/id` / 自動認証用の NickServ パスワード |
| `authcmd` | テキスト | 確認済みの `/login` コマンド。SpecTalkZX が平文で書き込みます。空の値は無視されます |
| `nickserv` | ニックネームまたは空 | 非標準のネットワーク向けに、サービスのニックネームを上書き |
| `autoconnect` | `0`/`1` | 起動時に保存済みサーバーへ接続 |
| `autojoin` | `0`/`1` | IRC 登録後に保存済みの `channels` に参加 |
| `bookmark` | `0`、`1`–`5`、`128`–`133` | **A** で保存された起動時の選択。起動時に現在のプロファイルより優先されます |
| `channels` | カンマ区切りのチャンネル | セッション復元用のチャンネルリスト |
| `theme` | `1`、`2`、`3`、`4` | カラーテーマ |
| `font` | `spectalk`、`bow` | メインフォント。起動時に読み込まれ、その他の値は `spectalk` として扱われます |
| `timestamps` | `0`、`1`、`2` | オフ、オン、スマート |
| `beep` | `0`/`1` | メンション音 |
| `click` | `0`/`1` | キークリック音 |
| `traffic` | `0`/`1` | JOIN/PART/QUIT の入退室表示 |
| `divider` | `0`/`1` | チャンネル区切り線 |
| `countsync` | `0`/`1` | アイドル時のユーザー数再同期 |
| `notif` | `0`/`1` | 最下行の通知 |
| `nickcolor` | `0`/`1` | ニックネームごとの色分け。未指定の場合はテーマが決め、`!theme` は新しいテーマの選択を適用します |
| `autoaway` | `0`-`60` | アイドル時間（分）。`0` で無効 |
| `tz` | `-12`..`+12` または `rtc` | 数値の SNTP オフセット、または対応している場合はローカル RTC |
| `tzlast` | `-12`..`+12` | RTC モードを抜けるときに使う、最後の数値タイムゾーン |
| `friends` | カンマ区切りのニックネーム | 追跡するフレンドは最大 5 人 |
| `ignores` | カンマ区切りのニックネーム | 無視するニックネームは最大 5 個 |

</details>

主な設定：

- `bookmark=1`–`5` は起動時に使う保存済みサーバーを選択します。`129`–`133` は自動参加も有効にします。`128` は両方を無効にし、未指定または `0` の場合は通常の設定を使います。**A** の選択は **BREAK** で保存されます。選択したブックマークが存在しない場合、自動接続は行われません。`!autoconnect` または `!autojoin` コマンドを明示的に実行すると、現在のプロファイルに戻ります。
- `autoconnect=1` は起動時に保存済みサーバーへ接続します。
- `!save` は `channels=` に最大 9 個のチャンネル名を保存します。設定が 512 バイトを超える場合も同様です。
- `autojoin=1` は、IRC 登録の後、さらに必要な NickServ の猶予期間の後に、保存済みの `channels=` リストを再実行します。
- Classic とネイティブ Next では、`tz=rtc` は検出されたローカル RTC を使います。Spectranext
  には Z80 から見える RTC がありません。UDP/SNTP を使い、`rtc` から
  `tzlast` にフォールバックします。
- `divider=0` は以降のチャンネル区切り線を非表示にします。
- `countsync=0` は、長時間のセッション後に行うアイドル時のユーザー数更新を無効にします。
- `friends=` と `ignores=` は、それぞれ最大 5 つのニックネームを保持します。

Classic とネイティブ Next では、ブックマークファイルは `/SYS/CONFIG/SPTBM1.CFG` から `SPTBM5.CFG` を使い、
`/SYS/CONFIG` がない場合は `/SYS/SPTBM1.CFG` から `SPTBM5.CFG` にフォールバックします。
Spectranext は `/CFG/SPTBM1.CFG` から
`SPTBM5.CFG` を使います。

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

<a id="spectranext"></a>

## Spectranext の制限

- IRC は設定したサーバーポートで平文を使います。カートリッジは固定の 443 番ポートのサービスでしか
  TLS を提供しないため、6697 番ポートでの IRC TLS は使えません。
- カートリッジは Z80 ソフトウェアに RTC を公開していません。Spectranext は UDP/SNTP を使い、
  `tz=rtc` は `tzlast` に保存された最後の数値タイムゾーンにフォールバックします。
- SpecTalkZX が一度に使うカートリッジのネットワーク接続は 1 つです。
  時刻同期は IRC 接続を開く前に行われます。
- 設定とブックマークは XFS に保存されます。
  書き込み中に電源が切れると、ファイルが不完全になることがあります。

<a id="build"></a>

## ソースからのビルド

必要なもの：SDCC 対応の z88dk、GNU Make、Python 3.10 以降、および
POSIX 互換のシェルツール一式。Windows では、w64devkit が必要な
Make とシェルユーティリティを提供します。画像ツールと事前チェックには Pillow >=9.1 が必要です。`PYTHON`
で選択したインタープリターにインストールしてください：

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

ビルド成果物：

- `build/SpecTalkZX.tap`
- `build/SPECTALK.OVL`
- `build/SPECTALK.DAT`
- `build/SPECTALK.NEX`（`make next` で生成。自己完結型のネイティブ Next イメージ）
- `build/spectranext-direct/`（`make spectranext-direct` で生成。`boot.zx`、TAP、OVL、DAT
  とリスティング。HTTPS でそのままホストできます）

Classic の 2 つのビルドは TAP、OVL、DAT に同じファイル名を使います。もう一方を
ビルドする前に、ファイルを別の場所へコピーしてください。

Spectranext ターゲットには、`SPXN_DIR` で指定する
**SpectraNext v1.0.0 SDK** の `driver` ディレクトリも必要です。

<a id="help"></a>

## トラブルシューティング

| 問題 | 確認事項 |
|---|---|
| Classic のインジケーターが赤のまま | ESP-AT ブリッジの配線、電源、115200 ボー |
| Classic の起動時に一度 `FAIL` と表示される | キーを押してください。再試行でこのセッションの ESP の CTS フロー制御が有効になります |
| Spectranext カートリッジが検出されない | カートリッジが装着されていて、ローカル XFS の `/CFG` が使えること |
| Spectranext に `FIRMWARE OUTDATED: SEE README` と表示される | カートリッジのファームウェアを `1.0` 以降に更新してください |
| インジケーターは準備完了なのに IRC に接続できない | Wi-Fi の認証情報、ホスト名、平文の IRC ポート |
| esxDOS/DAT で起動が止まる | Classic の divMMC がマウントされていること。3 つのファイルが一緒にあり、同じビルドのものであること |
| ヘルプ/About/ブックマークが失敗する | `SPECTALK.OVL` または `SPECTALK.DAT` が見つからないか、古い |
| どのコマンドにも `Unknown command` と返る、またはメッセージが空白や文字化けになる | プログラムと `SPECTALK.DAT` が同じビルドのものではありません。1 つのリリースのファイルをすべてインストールし直してください |
| Spectranext：一部のメッセージが空白になるがコマンドは動作し、受信箱や分割表示が使えない | カートリッジがメモリページを割り当てていません。何度か再起動した後に起こることがあります。Spectrum の電源をいったん切ってから入れ直してみてください |
| Spectranext が起動またはインストールできない | ファームウェア `1.0` 以降、Wi-Fi 接続、**Load Resource URL** に `https://ignaciomonge.github.io/spectalkzx/`（または `/install/`） |
| 時計が `00:00` のまま | SNTP へのアクセスと数値のタイムゾーン。Classic とネイティブ Next では `!tz rtc` も使えます |
| NickServ の認証に失敗する | `/id`、`nickpass=`、または `nickserv=` による上書きを使う |
| JOIN/PART の表示が多すぎる | `!traffic` を切り替える |
| チャンネルの人数がずれる | `!countsync` を有効のままにするか、`/names` を実行する |
| アクセント付きの文字が正しく表示されない | チャットは UTF-8 または Latin-1 のスペイン語のアクセント文字と `ñ`/`Ñ` に対応しています。その他の文字と通知は簡略化した形で表示されます |
| `/reply` の宛先がない | 送信者を記憶できるよう、先にプライベートメッセージを受信してください |

<a id="credits"></a>

## ライセンスとクレジット

SpecTalkZX は **GNU General Public License
v2.0** でリリースされているフリーソフトウェアです。

次のものから派生したコードを含みます：

- **BitchZX** IRC クライアント。
- ネイティブ Next のアートワーク用の、Einar Saukas による ZX0 デコーダー。[BSD 3-Clause ライセンス](release/about_earth/ZX0-LICENSE.txt)。
- **Nihirash** による UART ドライバーの成果。
- Jack Oatley による **Ikkle-4** ミニフォント。
- `bow` メインフォント。Spectranext ファームウェア 1.3 のブラウザーに収録されている **Bow Commander**
  (Shrek / MB Maniax, 2026) の 4×8 フォントを改変したもの。
  パブリックドメインです。

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

<p align="center">
  <strong>M. Ignacio Monge Garcia</strong> · 2025–2026<br>
  <em>2025 年から ZX Spectrum を IRC につないでいます。</em><br>
  <sub><a href="#top">トップに戻る</a></sub>
</p>
