#ifndef DG_AUDIO_H
#define DG_AUDIO_H

#include <stdint.h>

int DG_AudioRate(void);
int16_t *DG_AudioRender(int frames);

#endif
