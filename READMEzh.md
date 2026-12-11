<a id="top"></a>

<p align="center">
  <img src="images/spectalkzx-banner.png" alt="SpecTalkZX" width="90%">
</p>

<h3 align="center">64 列 IRC，适用于 ZX Spectrum、Spectrum Next 和 Spectranext 卡带</h3>

<p align="center">
  <a href="https://github.com/IgnacioMonge/SpecTalkZX/releases/latest"><strong>下载</strong></a>
  &nbsp;·&nbsp; <a href="#install"><strong>安装</strong></a>
  &nbsp;·&nbsp; <a href="#start"><strong>快速入门</strong></a>
  &nbsp;·&nbsp; <a href="#commands"><strong>命令</strong></a>
  &nbsp;·&nbsp; <a href="CHANGELOG.md"><strong>更新日志</strong></a>
</p>

<p align="center">
  <sub><a href="README.md">English</a> · <a href="READMEsp.md">Español</a> · <a href="READMEfr.md">Français</a> · <a href="READMEde.md">Deutsch</a> · <strong>简体中文</strong> · <a href="READMEja.md">日本語</a> · <a href="READMEpl.md">Polski</a></sub>
</p>

<p align="center">
  <img src="images/readme/iris-platforms.gif" width="100%" alt="Classic ZX、Spectrum Next 与 Spectranext 组成的轮播：最前方的平台（名称显示在下方）依次展示聊天、分屏视图、提及收件箱、About、What’s New 和各主题，然后下一个平台转到前方">
</p>

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

本指南介绍 **1.5.0 Iris**。[下载最新稳定版](https://github.com/IgnacioMonge/SpecTalkZX/releases/latest)。

**入门** · [新功能](#whats-new) · [导览](#tour) · [系统要求](#requirements) · [安装](#install) · [快速入门](#start)<br>
**使用 SpecTalkZX** · [界面](#interface) · [键盘](#keyboard) · [IRC](#irc) · [服务登录](#login) · [命令](#commands) · [配置](#config)<br>
**参考** · [Spectranext 限制](#spectranext) · [构建](#build) · [故障排除](#help) · [许可证](#credits)

<a id="whats-new"></a>

## Iris 新功能

<table>
  <tr>
    <td width="50%" align="center">
      <img src="images/readme/iris-split.gif" width="100%" alt="两个频道窗格并排接收消息；焦点标记在两者之间移动"><br>
      <strong>分屏视图</strong> · Spectranext · <code>!split</code>
    </td>
    <td width="50%" align="center">
      <img src="images/readme/iris-inbox.gif" width="100%" alt="一条提及让状态栏中的信封闪烁；收件箱列出最近的提及"><br>
      <strong>提及收件箱</strong> · Spectranext · <code>!inbox</code>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="images/readme/iris-next-themes.gif" width="100%" alt="同一段聊天依次以四种主题显示，从平台横幅到 Alto"><br>
      <strong>四种主题</strong> · Spectrum Next · <code>!theme 1</code>–<code>4</code>
    </td>
    <td width="50%" align="center">
      <img src="images/readme/iris-fonts.gif" width="100%" alt="Alto 主题下的同一段聊天，在 Spectalk 和 Bow Commander 字体之间切换"><br>
      <strong>两种聊天字体</strong> · Spectranext · <code>!font bow</code>
    </td>
  </tr>
</table>

1. **分屏视图**。打开两个窗口时，按 **Caps Shift + 4** 或输入 `!split`，即可并排跟进两段对话。每个窗格独立滚动。按 **Caps Shift + 3** 可切换你输入所在的窗格，并保留草稿。

2. **提及收件箱**。闪烁的信封表示有人在频道中提及了你。打开 `!inbox` 阅读最近的提及，然后按该频道的窗口编号即可跳回对话。

3. **窗口 `0` 中的服务器历史**。服务器和网络服务的通告汇集于此。`+` 表示有未读活动。回到窗口 `0` 可阅读最多 13 行最近的输出。对 `/whois` 等命令的回复会留在你发出请求的窗口中。

4. **更快的 64 列聊天**。Iris 绘制文字更快，屏幕滚动时也能更好地跟上收到的消息，在繁忙的频道中尤为明显。

5. **48K、128K 和 Spectrum Next 上的分页内存**。Classic 现在分为两个构建版本。**48K** 版本在启动时将模块、字体、帮助和两个地球仪预载到 divMMC RAM 中，因此正常会话之后不再从 SD 读取任何内容。若有 256 KiB 或更多，整个 `SPECTALK.DAT` 资源文件也保留在 divMMC RAM 中。**128K** 版本将模块和整个 `SPECTALK.DAT` 预载到 Spectrum 自身的 RAM 存储体中。**Next** 现在直接从 MMU 页面执行十个模块，而 Triton 中为八个。三者都将提及收件箱和服务器历史保存在分页 RAM 中。

6. **Alto 与新的平台横幅**。Alto 是第四个主题，将条纹标题栏与单色聊天显示搭配在一起。三个平台都有了新横幅。原生 Next 拥有自己的 Layer 2 设计、彩虹分隔线和球体连接指示器。

7. **第二种聊天字体**。用 `!font bow` 选择 Bow Commander 字形，或用 `!font spectalk` 恢复原始字体。两种字体都能在收到的消息中显示 `á é í ó ú ñ Ñ ¿`。`!save` 会记住你的选择。

> [!TIP]
> 从 Triton 升级？你的配置和书签可以保留。Classic 分为 48K 和 128K 两个 ZIP：请安装其中一个 ZIP 中的程序、OVL 和 DAT。在 Spectranext 上，请安装同一版本的这三个文件。原生 Next 以单个 NEX 文件提供。[完整更新日志](CHANGELOG.md)。

<a id="tour"></a>

## Iris 导览

主题 1 使用各平台自己的横幅。主题 2、3、4 分别是 The Terminal、The Commander 和 Alto。任何主题都可以搭配任一聊天字体。更换字体会清空当前活动的聊天窗格。

<table>
  <tr>
    <td width="33%" align="center">
      <a href="images/iris-classic-theme.png"><img src="images/iris-classic-theme.png" width="100%" alt="Classic 横幅下的聊天，横幅带有四条斜纹"></a><br>
      <strong>Classic ZX</strong>
    </td>
    <td width="33%" align="center">
      <a href="images/iris-next-theme.png"><img src="images/iris-next-theme.png" width="100%" alt="黑色聊天区，带有彩虹分隔线和深蓝色输入行"></a><br>
      <strong>Spectrum Next</strong>
    </td>
    <td width="33%" align="center">
      <a href="images/iris-spectranext-theme.png"><img src="images/iris-spectranext-theme.png" width="100%" alt="Spectranext 横幅下的聊天"></a><br>
      <strong>Spectranext</strong>
    </td>
  </tr>
</table>

打开 `!about` 查看旋转的地球仪，或打开 `!changelog` 查看 Iris 版本亮点。

<table>
  <tr>
    <td width="50%" align="center">
      <img src="images/readme/iris-about.gif" width="100%" alt="The Terminal 主题的线框地球仪旋转，随后是主题 1 的彩色地球仪"><br>
      <strong>About</strong> · Spectranext · <code>!about</code>
    </td>
    <td width="50%" align="center">
      <img src="images/readme/iris-next-about.gif" width="100%" alt="在 Spectrum Next 上，照片级地球在 Layer 2 星空前转动"><br>
      <strong>About</strong> · Spectrum Next · <code>!about</code>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <a href="images/iris-next-changelog.png"><img src="images/iris-next-changelog.png" width="100%" alt="Spectrum Next 上 Iris 肖像与版本亮点并排"></a><br>
      <strong>What’s New</strong> · Spectrum Next · <code>!changelog</code>
    </td>
    <td width="50%" align="center">
      <img src="images/readme/iris-next-split.gif" width="100%" alt="Spectrum Next 上的两个频道窗格随着消息到达而逐渐填满"><br>
      <strong>分屏视图</strong> · Spectrum Next · <code>!split</code>
    </td>
  </tr>
</table>

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

<a id="requirements"></a>

## 所需条件

| 目标 | 计算机 | 存储 | 网络 |
|---|---|---|---|
| Classic 48K | ZX Spectrum 48K 或兼容机 | 从 divMMC/esxDOS SD 存储启动。divMMC 自身需要至少 128 KiB RAM | 兼容 ZX-Uno 的 UART（如 divTIESUS），搭配运行 ESP-AT、波特率为 115200 的 ESP8266 |
| Classic 128K | ZX Spectrum 128K、+2、+2A、+3 或兼容机 | 从 divMMC/esxDOS SD 存储启动 | 与 Classic 48K 相同 |
| 原生 Next | 装有 NextZXOS/esxDOS 的 ZX Spectrum Next | 用于存放 NEX 的 SD 卡，以及可写的 `/SYS/CONFIG` 或 `/SYS` | 已配置的内置 ESP |
| Spectranext | Spectranext 卡带支持的 ZX Spectrum 机型 | 卡带本地 XFS，用于存放配置和书签 | 卡带 Wi-Fi；固件 `1.0` 或更高版本 |

每个 Classic 版本都使用 <code>SpecTalkZX.tap</code>、<code>SPECTALK.OVL</code> 和
<code>SPECTALK.DAT</code>。这三个文件必须来自同一发布版本和同一构建：48K 与 128K 的文件不能混用。原生 Next
使用单个自包含的 <code>SPECTALK.NEX</code>。Spectranext
从 Web 将对应的文件安装到卡带存储中；其
<code>SPECTALK.TAP</code>、<code>SPECTALK.OVL</code> 和
<code>SPECTALK.DAT</code> 同样必须来自同一版本。

<a id="install"></a>

## 安装

### Classic ZX / divMMC

1. 从[最新发布版本](https://github.com/IgnacioMonge/SpecTalkZX/releases/latest)下载 ZIP 包：48K 使用 **Classic 48K**，
   128K、+2、+2A 或 +3 使用 **Classic 128K**。
2. 将 <code>SpecTalkZX.tap</code>、<code>SPECTALK.OVL</code> 和
   <code>SPECTALK.DAT</code> 复制到 SD 卡的同一目录中。
3. 将 ESP-AT 桥接器配置为 **115200 波特**。Wi-Fi 凭据可以用
   [NetManZX](https://github.com/IgnacioMonge/NetManZX) 或同类 ESP-AT
   设置工具预先配置。若 ESP 禁用了 CTS 流控，首次启动尝试会报告
   `FAIL`；按任意键后，重试会为本次会话启用 CTS
   流控。
4. 加载 <code>SpecTalkZX.tap</code>，等待网络指示器就绪，然后连接到
   IRC。

### 原生 Spectrum Next

1. 从[最新发布版本](https://github.com/IgnacioMonge/SpecTalkZX/releases/latest)下载 **Spectrum Next**
   ZIP 包。
2. 为 Spectrum Next 内置 ESP 配置所需的 Wi-Fi 网络。
3. 将 <code>SPECTALK.NEX</code> 复制到 Next 的 SD 卡。
4. 从 NextZXOS 浏览器启动它。配置和书签写入
   <code>/SYS/CONFIG</code>，以 <code>/SYS</code> 作为后备。

### Spectranext 卡带

两种方式都需要卡带固件 `1.0` 或更高版本以及 Wi-Fi 连接。固件较旧时，SpecTalkZX
会在启动时停在
`FIRMWARE OUTDATED: SEE README`；请先更新卡带固件。配置和书签始终保存在本地 XFS
的 <code>/CFG</code> 目录下。

**从 Web 运行**。无需安装任何内容，
始终获得已发布的版本。

1. 在 Spectranext 菜单中选择 **Load Resource URL** 并输入：
   <code>https://ignaciomonge.github.io/spectalkzx/</code>。
2. SpecTalkZX 会在短暂的加载画面后启动；按任意键可跳过加载画面。

**安装后无需 Web 即可使用**。

1. 选择 **Load Resource URL** 并输入：
   <code>https://ignaciomonge.github.io/spectalkzx/install/</code>。
2. 引导式安装程序会校验软件包，将
   <code>SPECTALK.TAP</code>、<code>SPECTALK.OVL</code>、
   <code>SPECTALK.DAT</code> 和 <code>SPCTX.ZX</code> 写入本地
   XFS，然后启动客户端。
3. 之后从本地 XFS 启动 <code>SPCTX.ZX</code>。如需更新，请再次运行安装程序；
   <code>/CFG/SPECTALK.CFG</code>
   和五个书签文件会被保留。

<a id="start"></a>

## 快速入门

```text
/nick YourNick
/server irc.libera.chat 6667
/join #spectrum
```

实用的初始设置：

```text
!theme 1
!timestamps smart
!notif on
!nickcolor on
!save
```

要保存完整的会话，请打开 `!bm`。在书签界面中：**UP/DOWN** 选择槽位，**S** 存储当前服务器/频道快照，**A** 将其标记为启动项，**ENTER** 连接，**D** 删除，**BREAK** 保存并退出。**A** 会为下次启动在“自动连接”“自动连接并自动加入”和“关闭”之间循环切换；在已连接状态下也可使用，且不会改变当前会话。

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

<a id="interface"></a>

## 使用 SpecTalkZX

状态栏显示你的昵称、活动窗口、网络、模式、用户数、时钟、离开状态指示和连接状态。窗口 `0` 属于服务器。窗口 `1`–`9` 用于频道或私聊。可用 `/0`–`/9` 或 `!0`–`!9` 直接切换。频道名称最长 21 个字符，包括开头的 `#` 或 `&`。更长的名称会报错。如果服务器强制你加入这样的频道，客户端会离开该频道。

**聊天时**。底行通知使用小号 Ikkle-4 字体。在私信通知上按 **ENTER** 可打开对话。频道中的提及会在本次会话期间汇集到 `!inbox` 中。**BREAK** 关闭收件箱，断开连接会将其清空。

**阅读聊天**。用 `!nickcolor` 按昵称着色，用 `!timestamps` 设置关闭、开启或智能时间戳，用 `!divider` 显示频道分隔线。在分屏视图中，时间戳在每个窗格旁上下堆叠显示。高亮的标题栏表示你下一条消息将发往何处。

<a id="keyboard"></a>

### 键盘控制

| 按键 | 操作 |
|-----|--------|
| **ENTER** | 发送消息、执行命令或确认操作 |
| **EDIT** | 打开或关闭频道选择器。`!` 表示提及，`+` 表示其他未读活动。 |
| **INV VIDEO** (Caps Shift + 4) | 开启或关闭分屏视图（`!split`） |
| **TRUE VIDEO** (Caps Shift + 3) | 在分屏视图中，将焦点切换到另一个窗格。EDIT 打开时，高亮的标签保持选中。ENTER 会在获得焦点的窗格中打开它。 |
| **DELETE** | 删除光标前的字符 |
| **LEFT/RIGHT** | 移动光标或选中项 |
| **UP/DOWN** | 命令历史或行选择 |
| **Symbol Shift + LEFT/RIGHT** | 按单词移动光标 |
| **Symbol Shift + DELETE** | 删除前一个单词 |
| **BREAK** | 关闭通知、取消分页显示（75 到 90 秒无按键后也会取消），或离开二级界面 |
| **在私信通知上按 ENTER** | 与发送者开启私聊 |

<a id="irc"></a>

## IRC 行为

- 支持常用的 IRC 操作：`JOIN`、`PART`、`QUIT`、`NICK`、`PRIVMSG`、`NOTICE`、`TOPIC`、`MODE`、`KICK`、`WHO`、`WHOIS`、`LIST` 和 `NAMES`。
- 支持 CTCP `VERSION`、`PING`、`TIME` 和 `ACTION`。回复一次后的 2 到 3 秒内，后续的 CTCP
  请求不会得到回复。
- 其他用户的通告显示为 `-nick- message`，启用时附带时间戳。
- NickServ 可以通过 `/id` 手动使用，也可以通过 `nickpass=` 自动使用，后者在 MOTD 之后发送。
- 当网络不使用标准的 `NickServ` 命名时，可用 `nickserv=` 覆盖服务昵称。
- 通过 `!friend` 监视好友；JOIN/NAMES 结果会生成简洁的通知。
- 用 `/ignore` 管理忽略列表，包括用 `-nick` 移除。
- 离开状态支持手动 `/away` 和空闲时的 `!autoaway`。
- 连接检查可发现静默断线，并在 About 期间保持运行。
- 自己的昵称最多 17 个字符。`/nick` 会截短更长的名字；在允许长昵称的服务器上用 `/raw` 设置的更长昵称，在重新连接之前不会被识别为自己（你的 JOIN、PART、KICK 和 MODE）。
- 长时间会话中，借助 NAMES 处理和可选的 `!countsync`，频道用户数更加稳定。

<a id="login"></a>

### 服务登录

在任何网络上照常进行身份验证，SpecTalkZX 会学会你的做法：

```text
/msg NickServ IDENTIFY account secret
/msg NiCK IDENTIFY account secret
/msg Q@CServe.quakenet.org AUTH account secret
```

- **检测**。首个单词为 `IDENTIFY`、`AUTH` 或
  `LOGIN`（不区分大小写）的私信即视为登录，无论你是用 `/msg` 输入，
  还是在服务的私聊窗口中输入。发送时不会在屏幕上显示密码。
  对于其他任何命令词，
  `/login service command [arguments]` 的作用相同。
- **确认**。确认登录的是服务器，而不是服务的措辞：你的昵称获得用户模式
  `+r`（UnrealIRCd、InspIRCd、ircu、Hybrid、IRC-Hispano），或收到数字回复
  `900`（Solanum、Libera）。密码被拒绝时两者都不会出现，因此它永远不会被保存。
  在此之前登录处于待定状态，`!save` 和书签的
  `S:STORE` 都会拒绝它。
- **保存**。已确认的登录会自动保存：保存到当初加载它的书签中；若是手动
  `/server` 连接，则保存到当前配置中，此时可用
  `S:STORE` 将其关联到书签。写入失败会给出提示，留待手动执行
  `!save`。
- **下次连接**。已保存的登录（或 `nickpass=`）会在 MOTD 之后发送一次。自动加入会等待
  `+r` 或 `900`，若两者都未出现则等待 5 秒。
- **重试**。新的登录会替换待定的登录，因此输错的密码可以立即更正。
  待定的登录会在断开连接时被丢弃（或因一条过长而无法存储的
  `/id` 被丢弃），此前使用的登录（如有）会在下次连接时恢复。
  最后一次确认的登录也会保留在磁盘上。
- **限制**。只支持一个最长 31 个字符的服务目标和一条最长 63 个字符的命令；
  频道、多个目标和 `|` 都会被拒绝。
  命令会原样重放，并以明文存储在配置文件和书签文件中，因此只有可重复使用的凭据才有效。
  不支持 SASL、CertFP 以及会变化的 OTP/TOTP
  验证码。`/pass` 单独处理 IRC 服务器密码；
  `/raw` 不会让客户端学到服务登录。
- `/id` 和 `nickpass=` 仍可作为传统的 IDENTIFY 途径使用。

<a id="commands"></a>

## 命令参考

### 本地命令

| 命令 | 别名 | 说明 |
|---------|-------|-------------|
| `!help` | `!h` | 显示命令帮助 |
| `!status` | `!s` | 显示连接、延迟、运行时间和窗口状态 |
| `!init` | `!i` | 重新启动网络连接 |
| `!config` | `!cfg` | 显示所有当前设置 |
| `!theme N` | | 切换主题 `1`、`2`、`3` 或 `4` |
| `!font NAME` | | 切换主字体 `spectalk`（默认）或 `bow`；会清空获得焦点的聊天区，`!save` 会保存该选择 |
| `!about` | | 动画 About 界面 |
| `!changelog` | | What's New 界面 |
| `!bookmarks` | `!bm` | 打开 IRC 书签管理器 |
| `!inbox` | | 阅读最近的提及；信封 = 未读；`0`–`9` 打开对应窗口 |
| `!split` | `!sp` | 分屏视图：当前窗口在左（获得焦点），上一个窗口在右；频道选择器、`/0-9` 和 `/close` 作用于获得焦点的窗格；需要两个窗口 |
| `!save` | `!sv` | 保存配置和当前会话 |
| `!autoconnect` | `!ac` | 切换启动时是否连接服务器 |
| `!autojoin` | | 切换注册后是否重新加入已保存的频道 |
| `!tz` | | 显示/设置时区 `-12`..`+12`；`rtc` 使用受支持的本地 RTC |
| `!timestamps` | `!ts` | 在关闭/开启/智能时间戳模式之间循环切换 |
| `!notif` | `!nf` | 切换通知 |
| `!beep` | | 切换提及提示音 |
| `!click` | | 切换按键音 |
| `!traffic` | | 切换 JOIN/PART/QUIT 进出消息的显示 |
| `!divider` | | 切换频道上下文分隔线 |
| `!countsync` | `!cs` | 切换空闲时的用户数重新同步 |
| `!autoaway` | `!aa` | N 分钟后自动离开，`0` 为禁用 |
| `!friend` | | 列出或切换跟踪的好友 |
| `!nickcolor` | `!nc` | 切换按昵称着色 |
| `!clear` | `!cls` | 清空聊天区 |

不带参数的开关命令会切换其状态；它们接受 `on`/`off`/`1`/`0`。
`!timestamps` 还接受 `smart`。

### IRC 命令

| 命令 | 别名 | 说明 |
|---------|-------|-------------|
| `/server [host [port]\|host:port]` | `/connect` | 无参数：显示状态或重新连接已保存的服务器；否则连接到指定主机 |
| `/nick [name]` | | 查看或设置昵称 |
| `/pass [password\|clear\|none]` | | 显示密码状态、设置下次连接的密码，或用 `clear`/`none` 将其移除 |
| `/id [password]` | | 向 NickServ 或已配置的服务昵称进行身份验证 |
| `/login service command [arguments]` | | 发送服务登录命令；由服务器的 `+r` 或 `900` 确认 |
| `/join channel\|#channel\|&channel` | `/j` | 加入不带前缀、带 `#` 或 `&` 前缀的频道 |
| `/part [#channel\|&channel] [message]` | `/p` | 离开当前频道或指定的 `#`/`&` 频道 |
| `/msg nick text` | `/m` | 发送私信 |
| `/reply text` | | 回复最后一位私信发送者 |
| `/notice target text` | | 发送 IRC NOTICE |
| `/query nick` | `/q` | 打开私聊窗口 |
| `/close` | | 关闭当前私聊，或离开当前频道 |
| `/quit [message]` | | 断开连接，带确认保护 |
| `/me action` | | 发送 CTCP ACTION |
| `/away [message]` | | 设置或清除离开状态 |
| `/raw command` | | 发送原始 IRC 命令 |
| `/whois nick` | `/wi` | 显示 WHOIS 信息 |
| `/who [channel\|nick]` | | 搜索用户；默认为当前频道 |
| `/list pattern` | `/ls` | 列出频道 |
| `/names [#channel\|&channel]` | | 以分页网格显示当前或指定频道中的用户 |
| `/topic [#channel] [text]` | | 查看/设置话题；目标和文本均为可选 |
| `/mode [args]` | | 查看/设置频道或目标的模式 |
| `/search #pattern\|nick` | | 用 `#pattern` 搜索 LIST 频道，或用 `nick` 搜索 WHO 用户 |
| `/ignore [nick]` | | 列出、添加或移除（`-nick`）被忽略的昵称 |
| `/kick nick [reason]` | `/k` | 从当前频道踢出 |
| `/channels` | `/w` | 列出已打开的窗口 |
| `/0`..`/9` | | 切换到编号窗口 |

`/pass password` 为下次连接准备密码，包括用
`/server` 选择的新主机或端口。客户端在注册期间发送 IRC
`PASS`。此后该密码归属于该主机和端口。除非事先用 `/pass`
准备另一个密码，否则更改主机或端口中的任一项都会清除继承的密码。
选择书签会载入该书签自己的密码，并替换任何已准备的密码。

手动输入的服务器名称最多可包含 31 个字符。端口最多接受五位十进制数字，默认值为
6667。

数字形式的 `!0`..`!9` 和 `/0`..`/9` 可直接选择编号窗口。

请参阅[服务登录](#login)，了解
`/login` 如何学习并重放登录。

<a id="config"></a>

## 配置

SpecTalkZX 通过 `!save` 写入当前配置。Classic 和原生
Next 从 `/SYS/CONFIG/` 加载 `SPECTALK.CFG`，以 `/SYS/` 作为后备。
Spectranext 从卡带本地 XFS 加载 `/CFG/SPECTALK.CFG`。

将 [SPECTALK.CFG.example](SPECTALK.CFG.example) 复制为
`SPECTALK.CFG`，即可从一份可编辑的配置开始。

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
<summary><strong>所有支持的设置</strong></summary>

| 设置 | 取值 | 说明 |
|---------|--------|-------|
| `nick` | IRC 昵称 | 默认昵称 |
| `server` | 主机名/IP | IRC 服务器 |
| `port` | 十进制端口号 | 默认 IRC 端口为 `6667` |
| `pass` | 文本或留空 | 服务器密码 |
| `nickpass` | 文本或留空 | 用于 `/id` / 自动身份验证的 NickServ 密码 |
| `authcmd` | 文本 | 已确认的 `/login` 命令，由 SpecTalkZX 以明文写入；空值会被忽略 |
| `nickserv` | 昵称或留空 | 服务昵称覆盖，用于非标准网络 |
| `autoconnect` | `0`/`1` | 启动时连接已保存的服务器 |
| `autojoin` | `0`/`1` | IRC 注册后加入已保存的 `channels` |
| `bookmark` | `0`、`1`–`5`、`128`–`133` | 由 **A** 保存的启动选项；启动时覆盖当前配置方案 |
| `channels` | 逗号分隔的频道 | 恢复会话时使用的频道列表 |
| `theme` | `1`、`2`、`3`、`4` | 配色主题 |
| `font` | `spectalk`、`bow` | 主字体，启动时读取；其他值按 `spectalk` 处理 |
| `timestamps` | `0`、`1`、`2` | 关闭、开启、智能 |
| `beep` | `0`/`1` | 提及提示音 |
| `click` | `0`/`1` | 按键音 |
| `traffic` | `0`/`1` | JOIN/PART/QUIT 进出消息显示 |
| `divider` | `0`/`1` | 频道上下文分隔线 |
| `countsync` | `0`/`1` | 空闲时的用户数重新同步 |
| `notif` | `0`/`1` | 底行通知 |
| `nickcolor` | `0`/`1` | 按昵称着色。未设置时由主题决定；`!theme` 会应用新主题的选择 |
| `autoaway` | `0`-`60` | 空闲分钟数，`0` 为禁用 |
| `tz` | `-12`..`+12` 或 `rtc` | 数字 SNTP 偏移，或在支持时使用本地 RTC |
| `tzlast` | `-12`..`+12` | 离开 RTC 模式时使用的最后一个数字时区 |
| `friends` | 逗号分隔的昵称 | 最多跟踪五位好友 |
| `ignores` | 逗号分隔的昵称 | 最多忽略五个昵称 |

</details>

值得注意的设置：

- `bookmark=1`–`5` 选择一个已存储的服务器用于启动；`129`–`133` 还会启用自动加入。`128` 两者都禁用；缺省或为 `0` 时使用普通配置。**A** 的选择在按 **BREAK** 时保存。若所选书签不存在，则不会自动连接。显式执行 `!autoconnect` 或 `!autojoin` 命令会回到当前配置方案。
- `autoconnect=1` 在启动时连接已保存的服务器。
- `!save` 在 `channels=` 中最多保留九个频道名称，配置超过 512 字节时也是如此。
- `autojoin=1` 在 IRC 注册后以及任何必要的 NickServ 宽限期之后，重放已保存的 `channels=` 列表。
- 在 Classic 和原生 Next 上，`tz=rtc` 使用检测到的本地 RTC。Spectranext
  没有 Z80 可见的 RTC：它使用 UDP/SNTP，并从 `rtc` 回退到
  `tzlast`。
- `divider=0` 隐藏之后的频道上下文分隔线。
- `countsync=0` 禁用长时间会话后的空闲用户数刷新。
- `friends=` 和 `ignores=` 各最多容纳五个昵称。

在 Classic 和原生 Next 上，书签文件使用 `/SYS/CONFIG/SPTBM1.CFG` 至 `SPTBM5.CFG`；
若不存在 `/SYS/CONFIG`，则回退到 `/SYS/SPTBM1.CFG` 至 `SPTBM5.CFG`。
Spectranext 使用 `/CFG/SPTBM1.CFG` 至
`SPTBM5.CFG`。

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

<a id="spectranext"></a>

## Spectranext 限制

- IRC 在配置的服务器端口上以明文传输。卡带仅在其固定的 443 端口服务上提供
  TLS，因此无法在 6697 端口上使用 IRC TLS。
- 卡带不向 Z80 软件提供 RTC。Spectranext 使用 UDP/SNTP；
  `tz=rtc` 会回退到 `tzlast` 中存储的最后一个数字时区。
- SpecTalkZX 同一时间只使用一个卡带网络连接。
  时钟同步在 IRC 连接建立之前进行。
- 配置和书签保存在 XFS 中。
  写入期间断电可能导致文件不完整。

<a id="build"></a>

## 从源代码构建

依赖：支持 SDCC 的 z88dk、GNU Make、Python 3.10 或更新版本，以及兼容
POSIX 的 shell 工具集。在 Windows 上，w64devkit 提供所需的
Make 和 shell 工具。图像工具和预检需要 Pillow >=9.1。请为 `PYTHON`
选定的解释器安装它：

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

构建产物：

- `build/SpecTalkZX.tap`
- `build/SPECTALK.OVL`
- `build/SPECTALK.DAT`
- `build/SPECTALK.NEX`，由 `make next` 生成（自包含的原生 Next 镜像）
- `build/spectranext-direct/`，由 `make spectranext-direct` 生成（`boot.zx`、TAP、OVL、DAT
  和列表文件，可直接通过 HTTPS 托管）

两个 Classic 版本使用相同的 TAP、OVL 和 DAT 文件名：构建另一个版本之前，
请先把当前版本的文件复制到别处。

Spectranext 目标还需要来自
**SpectraNext v1.0.0 SDK** 的 `driver` 目录，通过 `SPXN_DIR` 指定。

<a id="help"></a>

## 故障排除

| 问题 | 检查 |
|---|---|
| Classic 指示器一直是红色 | ESP-AT 桥接器的接线、电源和 115200 波特率 |
| Classic 启动时显示一次 `FAIL` | 按任意键：重试会为本次会话启用 ESP 的 CTS 流控 |
| 未检测到 Spectranext 卡带 | 卡带已插入，且本地 XFS `/CFG` 可用 |
| Spectranext 显示 `FIRMWARE OUTDATED: SEE README` | 将卡带固件更新到 `1.0` 或更高版本 |
| 指示器已就绪，但 IRC 无法连接 | Wi-Fi 凭据、主机名和明文 IRC 端口 |
| 启动停在 esxDOS/DAT | Classic divMMC 已挂载；三个文件放在一起，且来自同一次构建 |
| 帮助/About/书签失败 | `SPECTALK.OVL` 或 `SPECTALK.DAT` 缺失或已过时 |
| 每条命令都回答 `Unknown command`，或消息为空白或乱码 | 程序与 `SPECTALK.DAT` 不是来自同一次构建：请重新安装同一版本的所有文件 |
| Spectranext：部分消息为空白但命令正常，且收件箱或分屏视图不可用 | 卡带没有分配其内存页，这可能在多次重启后发生：请尝试关闭 Spectrum 电源后再重新打开 |
| Spectranext 无法启动或安装 | 固件 `1.0` 或更高版本、Wi-Fi 已连接，以及 **Load Resource URL** `https://ignaciomonge.github.io/spectalkzx/`（或 `/install/`） |
| 时钟一直显示 `00:00` | SNTP 访问和数字时区；Classic 和原生 Next 也可以使用 `!tz rtc` |
| NickServ 身份验证失败 | 使用 `/id`、`nickpass=` 或 `nickserv=` 覆盖 |
| JOIN/PART 消息过多 | 切换 `!traffic` |
| 频道人数出现偏差 | 保持 `!countsync` 启用，或运行 `/names` |
| 带重音的文字显示异常 | 聊天支持来自 UTF-8 或 Latin-1 的西班牙语重音字母以及 `ñ`/`Ñ`；其他字符和通知使用简化形式 |
| `/reply` 没有目标 | 先接收一条私信，以便记住其发送者 |

<a id="credits"></a>

## 许可证与致谢

SpecTalkZX 是依据 **GNU General Public License
v2.0** 发布的自由软件。

包含源自以下项目的代码：

- **BitchZX** IRC 客户端。
- Einar Saukas 的 ZX0 解码器，用于原生 Next 的图像。[BSD 3-Clause 许可证](release/about_earth/ZX0-LICENSE.txt)。
- 由 **Nihirash** 完成的 UART 驱动工作。
- Jack Oatley 的 **Ikkle-4** 迷你字体。
- `bow` 主字体，改编自 **Bow Commander**
  (Shrek / MB Maniax, 2026) 的 4×8 字体，即 Spectranext 固件 1.3
  浏览器中附带的版本；属于公共领域。

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

<p align="center">
  <strong>M. Ignacio Monge Garcia</strong> · 2025–2026<br>
  <em>自 2025 年起将 ZX Spectrum 连接到 IRC。</em><br>
  <sub><a href="#top">返回顶部</a></sub>
</p>
