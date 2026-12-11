
"""Measure the SPCTLK7 placement proposal against a matched Classic map/payload.

Only builds trial overlays. The oversize result is never executed or packed.
Several command strings remain resident, making this an optimistic size trial.
"""
import argparse, hashlib, json, re, subprocess
from pathlib import Path

def run(argv, **kw):
    return subprocess.run(argv, check=True, **kw)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('baseline',type=Path)
    ap.add_argument('--output',type=Path,required=True)
    args=ap.parse_args()
    out=args.output.resolve();out.mkdir(parents=True,exist_ok=True)
    root=Path(__file__).resolve().parents[1]
    symbols={m[1]:int(m[2],16) for line in (args.baseline/'SpecTalkZX.map').read_text().splitlines()
             if (m:=re.match(r'^(\w+)\s+=\s+\$([0-9A-Fa-f]+)',line))}
    def source(path):
        return subprocess.check_output(['git','show','437518f:'+path],cwd=root).decode('utf-8')
    local=source('overlay/local_cmds_ovl.c')
    entry=source('overlay/overlay_entry7.asm')
    commands=source('src/user_cmds.c')
    defs=out/'overlay_defs.asm'
    import sys
    with defs.open('w') as stream:
        run([sys.executable,str(root/'tools/gen_overlay_defs.py'),str(args.baseline/'SpecTalkZX.map')],stdout=stream)
    text=defs.read_text()
    for name in ('_cur_chan_ptr','_ensure_args','_irc_send_cmd1','_main_puts2','_net_send_line',
                 '_net_send_byte','_net_send_crlf','_K_TOPIC','_K_MODE_SP','_S_MUST_CHAN','_S_DOTS3'):
        mapped={'_net_send_line':'_uart_send_line','_S_MUST_CHAN':'_SB_MUST_CHAN','_S_DOTS3':'_SB_DOTS3'}.get(name,name)
        if f'PUBLIC {name}\n' not in text:
            text+=f'PUBLIC {name}\ndefc {name} = 0x{symbols[mapped]:04X}\n'
    defs.write_text(text)
    run(['z80asm','-m',str(defs)])
    api=r"""
extern char *cur_chan_ptr;
extern uint8_t check_status(uint8_t level) __z88dk_fastcall;
extern uint8_t ensure_args(const char *args, const char *usage) __z88dk_callee;
extern void irc_send_cmd1(const char *cmd, const char *arg) __z88dk_callee;
extern void main_puts2(const char *a, const char *b) __z88dk_callee;
extern void net_send_string(const char *s) __z88dk_fastcall;
extern void net_send_line(const char *s) __z88dk_fastcall;
extern void net_send_byte(uint8_t b) __z88dk_fastcall;
extern void net_send_crlf(void);
extern const char S_MUST_CHAN[], S_DOTS3[], S_SP_COLON[];
extern const char K_TOPIC[], K_MODE_SP[];
#define irc_channel cur_chan_ptr
#define chan_flags ((uint8_t)cur_chan_ptr[30])
#define IS_CHAN_PREFIX(c) ((c) == '#' || (c) == '&')
#define LVL_IRC 2
#define LVL_CHAN 3
#define REQUIRE_CHAN() do { if (!IS_CHAN_PREFIX(irc_channel[0])) { ui_err(S_MUST_CHAN); return; } } while (0)
"""
    flags=['zcc','+z80','-clib=sdcc_iy','--no-crt','-SO3','--opt-code-size','--fomit-frame-pointer',
           '-custom-copt-rules='+str(root/'src/spectalk_copt.rul'),'--max-allocs-per-node200000',
           '-s','--list','--lstcwd','-I'+str(root/'overlay')]
    results={}
    for label,names in (('control',()),('four',('topic','kick','mode','whois')),('three',('topic','mode','whois'))):
        bodies=[]
        for name in names:
            marker=f'static void cmd_{name}(const char *args) __z88dk_fastcall\n{{'
            start=commands.index(marker);end=commands.index('\n}\n',start)+2
            bodies.append(commands[start:end].replace(marker,f'void {name}_cmd_trial(void)\n{{\n    const char *args = (const char *)overlay_slot;'))
        c=out/(label+'.c');c.write_text(local+('\n'+api+'\n'+'\n\n'.join(bodies) if names else ''))
        e=out/(label+'_entry.asm')
        e.write_text(entry.replace('    dw 8',f'    dw {8+len(names)}')+'\n'+'\n'.join(
            f'EXTERN _{name}_cmd_trial\n    dw _{name}_cmd_trial' for name in names)+'\n')
        run(flags+['-c',str(c),'-o',str(c.with_suffix('.o'))])
        run(['z80asm','-m',str(e)])
        binary=out/(label+'.OVL')
        run(['z80asm','-m','-b','-r0xF500','-o='+str(binary),str(e.with_suffix('.o')),str(c.with_suffix('.o')),str(defs.with_suffix('.o'))])
        data=binary.read_bytes()
        if not names:
            assert data==(args.baseline/'SPCTLK7.OVL').read_bytes(), 'control differs from baseline'
        results[label]=dict(bytes=len(data),free_to_2048=2048-len(data),sha256=hashlib.sha256(data).hexdigest())
    (out/'results.json').write_text(json.dumps(results,indent=2)+'\n')
    print(json.dumps(results,indent=2))

if __name__=='__main__':
    main()
