"""Compare the actual old/new main-loop keyboard blocks with host C.

Only portable key-state logic is extracted; linked target tests own rendering/ABI.
Pass a frozen baseline checkout and the candidate checkout.
"""
import argparse
from pathlib import Path
import subprocess
import tempfile


def blocks(root):
    source = (root / "src/spectalk.c").read_text()
    at = source.index("uint8_t cursor_shift_now = cursor_shift_held;")
    shift = source[source.rfind("{", 0, at):
                   source.index("// Overlay system", at)].strip()
    at = source.index("// Word navigation: SS+arrow")
    word = source[source.index("{", at):
                  source.index("            if (c != 0 && input_enabled)", at)].strip()
    return shift, word


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    old_shift, old_word = blocks(args.baseline)
    new_shift, new_word = blocks(args.candidate)
    header = r"""
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
typedef struct { uint8_t caps, shift, held, repeat; } State;
typedef struct { unsigned show, seen, action, click, consumed; } Trace;
static Trace *trace;
static State *active;
static uint8_t key, sw_active;
static uint8_t key_ss_arrow(void) { return key; }
static void cursor_show(void) { trace->show++; trace->seen=active->shift; }
static void input_word_left(void) { trace->action=1; }
static void input_word_right(void) { trace->action=2; }
static void input_delete_word(void) { trace->action=3; }
static void input_line_start(void) { trace->action=4; }
static void input_line_end(void) { trace->action=5; }
static void key_click(void) { trace->click++; }
#define prev_caps_mode state->caps
#define prev_shift_held state->held
#define cursor_shift_held state->shift
#define ss_held state->held
#define ss_repeat state->repeat
#define caps_lock_mode caps
#define shift_held shift
#define input_enabled enabled
"""
    functions = ""
    for label, shift, word in (("old", old_shift, old_word), ("new", new_shift, new_word)):
        functions += f"""
static Trace {label}_shift(State *state, uint8_t caps, uint8_t shift, uint8_t c) {{
    Trace output={{0}};
    trace=&output; active=state;
    {shift}
    trace=NULL;
    return output;
}}
static Trace {label}_word(State *state, uint8_t k, uint8_t enabled, uint8_t c) {{
    Trace output={{0}};
    trace=&output; active=state; key=k;
    {word}
    output.consumed=c;
    trace=NULL;
    return output;
}}
"""
    body = r"""
int main(void) {
    State os={0}, ns={0}, ow={0}, nw={0};
    uint32_t random=0x12345678u;
    unsigned i;
    for (i=0;i<20000;i++) {
        uint8_t c, caps, shift, enabled, k;
        Trace a,b;
        random=random*1664525u+1013904223u;
        c=(uint8_t)(random>>16); caps=(random>>2)&1; shift=(random>>3)&1;
        a=old_shift(&os,caps,shift,c); b=new_shift(&ns,caps,shift,c);
        assert(a.show==b.show && a.seen==b.seen && os.shift==ns.shift && os.caps==ns.caps);
        k=(random>>8)%6; enabled=(random>>4)&1;
        a=old_word(&ow,k,enabled,c); b=new_word(&nw,k,enabled,c);
        assert(a.action==b.action && a.click==b.click && a.consumed==b.consumed);
    }
    ow=(State){0}; nw=(State){0};
    for(i=0;i<80;i++) {
        Trace a=old_word(&ow,1,1,99), b=new_word(&nw,1,1,99);
        unsigned due=i==0 || (i>=13 && (i-13)%5==0);
        assert(a.action==due && b.action==due && a.click==due && b.click==due);
        assert(a.consumed==0 && b.consumed==0);
    }
    sw_active=1;
    for(unsigned k=1;k<=5;k++) {
        Trace b=new_word(&nw,k,1,0);
        assert(!b.action && !b.click && !nw.repeat);
    }
    sw_active=0;
    assert(new_word(&nw,3,1,0).action==3);
    puts("Actual main keyboard blocks: 20000 differential SHIFT/chord/enable cases and 80 explicit repeat frames PASS");
    return 0;
}
"""
    with tempfile.TemporaryDirectory(prefix="spectalk-key-state-") as temporary:
        binary = Path(temporary) / "keys"
        subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                        "-x", "c", "-", "-o", str(binary)],
                       input=header + functions + body, text=True,
                       check=True)
        subprocess.run([str(binary)], check=True)


if __name__ == "__main__":
    main()
