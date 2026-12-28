#ifndef DG_MUSIC_H
#define DG_MUSIC_H

void DG_MusicInit(void);
void DG_MusicShutdown(void);
void DG_MusicMix(float *left, float *right, int frames, int out_rate);

#endif
