#ifndef CONFIG_KEYS_H
#define CONFIG_KEYS_H

#define CFG_KEY(name, value) static const char name[] = value
/* SP4's assembly writer references the channel key across object files. */
#define CFG_ASM_KEY(name, value) const char name[] = value

CFG_KEY(K_AUTOCONN, "autoconnect=");
CFG_KEY(K_AUTOJOIN, "autojoin=");
CFG_KEY(K_NCOLOR, "nickcolor=");
CFG_KEY(K_TRAFFIC, "traffic=");
CFG_KEY(K_DIVIDER, "divider=");
CFG_KEY(K_NOTIF, "notif=");
CFG_KEY(K_BEEP, "beep=");
CFG_KEY(K_CLICK, "click=");
CFG_KEY(K_COUNTSYNC, "countsync=");
CFG_KEY(K_TS, "timestamps=");

#if defined(CFG_KEYS_LOAD) || defined(CFG_KEYS_SAVE)
#if !defined(SPECTALK_NEXT) && !defined(SPECTALK_SPECTRANEXT)
CFG_KEY(K_CFG_PRI, "/SYS/CONFIG/SPECTALK.CFG");
CFG_KEY(K_CFG_ALT, "/SYS/SPECTALK.CFG");
#endif
CFG_KEY(K_PORT, "port=");
CFG_KEY(K_THEME, "theme=");
CFG_KEY(K_FONT, "font=");
CFG_KEY(K_TZLAST, "tzlast=");
CFG_ASM_KEY(K_CHANNELS, "channels=");
#endif

#ifndef CFG_KEYS_SAVE
/* SP4 already has private assembly strings for these CSV writers. */
CFG_KEY(K_FRIENDS, "friends=");
CFG_KEY(K_IGNORES, "ignores=");
#endif

#undef CFG_ASM_KEY
#undef CFG_KEY

#endif
