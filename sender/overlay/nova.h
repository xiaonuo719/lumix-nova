#ifndef NOVA_OVERLAY_H
#define NOVA_OVERLAY_H
#include "lumix.h"
extern const LxPlugin nova;
// One session per host. Call on the render thread, between frames.
void nova_reset(void);
bool nova_update(const char *event);
#endif
