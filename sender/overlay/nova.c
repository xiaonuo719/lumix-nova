#include "nova.h"
#ifdef NOVA_LAB
#include <stdio.h>
#include <string.h>
#endif

enum phase { OFF, SEARCH, SELECT, REQUEST, ACCEPTED, COMPLETE, CANCEL, ERROR };
static enum phase phase;
static unsigned percent;

void nova_reset(void)
{
    phase = OFF;
    percent = 0;
}

// The device menu is freestanding. Keep libc confined to the test harness.
static const char *after(const char *s, const char *prefix)
{
    while (*prefix) {
        if (*s++ != *prefix++) return NULL;
    }
    return s;
}

static bool matches(const char *s, const char *word)
{
    const char *tail = after(s, word);
    return tail && !*tail;
}

bool nova_update(const char *s)
{
    if (!s) return false;
    if (phase >= COMPLETE) return false;
    if (matches(s, "cancel")) phase = CANCEL;
    else if (matches(s, "error")) phase = ERROR;
    else if (phase == OFF && matches(s, "search")) phase = SEARCH;
    else if (phase == SEARCH && matches(s, "select")) phase = SELECT;
    else if (phase == SELECT && matches(s, "request")) phase = REQUEST;
    else if (phase == REQUEST && matches(s, "accepted")) phase = ACCEPTED;
    else if (phase == ACCEPTED && matches(s, "complete")) {
        phase = COMPLETE;
        percent = 100;
    } else if (phase == ACCEPTED) {
        const char *p = after(s, "progress ");
        if (!p || !*p) return false;
        unsigned v = 0;
        for (unsigned i = 0; p[i]; i++) {
            if (i >= 3 || p[i] < '0' || p[i] > '9') return false;
            v = v * 10 + (unsigned)(p[i] - '0');
        }
        if (v <= percent || v > 100) return false;
        percent = v;
    } else return false;
    return true;
}

// No I/O during rendering. Keep the viewfinder clear during recording.
static bool draw(const LxFrame *f, LxLayer *layer)
{
    static const uint32_t colors[] = {0, 0x54adffff, 0x6ddaffff, 0xffbe46ff,
        0x46c7ffff, 0x40d38aff, 0xa3adbaff, 0xff5959ff};
    if (phase == OFF || f->rec != LX_IDLE || f->width < 360 || f->height < 64)
        return true;
    uint16_t x = (f->width - 320) / 2, y = f->height - 44;
    uint32_t color = colors[phase];
    layer->rects[layer->count++] = (LxRect){x-12,y-12,344,36,0x131a24ef};
    layer->rects[layer->count++] = (LxRect){x,y,320,12,0x485363ff};
    if (phase == ACCEPTED || phase == COMPLETE) {
        if (percent) layer->rects[layer->count++] = (LxRect){x,y,320*percent/100,12,color};
    } else {
        unsigned bars = phase < ACCEPTED ? (unsigned)phase : 1;
        for (unsigned i=0; i<bars; i++)
            layer->rects[layer->count++] = (LxRect){x+16*i,y,12,12,color};
    }
    return true;
}

const LxPlugin nova = {"nova", "Nova", LX_API, LX_OVERLAY | LX_REC_STATE, draw};

#ifdef NOVA_LAB
// Standalone guest harness. Feed exactly one transfer per process.
int main(void)
{
    LxCore core = {.capabilities = LX_OVERLAY | LX_REC_STATE};
    if (lx_register(&core, &nova) != LX_OK || !lx_enable(&core,"nova",true)) return 1;
    LxLayer *layer = &core.slots[0].layer;
    char line[48];
    while (fgets(line, sizeof line, stdin)) {
        char *nl = strchr(line, '\n');
        if (!nl) return 2;
        *nl = 0;
        if (!nova_update(line)) return 2;
        if (lx_render(&core,(LxFrame){960,640,LX_RECORDING}) || layer->count) return 3;
        if (lx_render(&core,(LxFrame){960,640,LX_UNKNOWN}) || layer->count) return 3;
        if (lx_render(&core,(LxFrame){128,64,LX_IDLE}) || layer->count) return 3;
        if (lx_render(&core,(LxFrame){960,640,LX_IDLE}) || !layer->count) return 3;
        unsigned fill = (phase == ACCEPTED || phase == COMPLETE) && layer->count == 3
            ? layer->rects[2].w : 0;
        printf("%s fill=%u\n",line,fill);
        fflush(stdout);
    }
    if (ferror(stdin) || phase < COMPLETE) return 4;
    if (!lx_enable(&core,"nova",false) || layer->count) return 5;
    nova_reset();
    if (!lx_enable(&core,"nova",true) || !nova_update("search")) return 6;
    if (lx_render(&core,(LxFrame){960,640,LX_IDLE}) || layer->count != 3) return 6;
    nova_reset();
    if (lx_render(&core,(LxFrame){960,640,LX_IDLE}) || layer->count) return 6;
    return 0;
}
#endif
