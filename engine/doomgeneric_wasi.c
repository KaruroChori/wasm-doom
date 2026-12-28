#include "doomgeneric.h"
#include "doomkeys.h"
#include <stdint.h>
#include <stddef.h>

#define KEYQUEUE_SIZE 256
static unsigned short key_queue[KEYQUEUE_SIZE];
static unsigned int key_read = 0, key_write = 0;
static uint32_t now_ms = 0;

void DG_Init(void) {}
void DG_DrawFrame(void) {}
void DG_SleepMs(uint32_t ms) { now_ms += ms; }
uint32_t DG_GetTicksMs(void) { return now_ms; }
int DG_GetKey(int* pressed, unsigned char* doomKey) {
    if (key_read == key_write) return 0;
    unsigned short data = key_queue[key_read];
    key_read = (key_read + 1) % KEYQUEUE_SIZE;
    *pressed = data >> 8;
    *doomKey = data & 0xff;
    return 1;
}
void DG_SetWindowTitle(const char * title) { (void)title; }

__attribute__((export_name("doom_key"))) void doom_key(int pressed, int key) {
    unsigned int next = (key_write + 1) % KEYQUEUE_SIZE;
    if (next == key_read) return;
    key_queue[key_write] = (unsigned short)(((pressed ? 1 : 0) << 8) | (key & 0xff));
    key_write = next;
}

__attribute__((export_name("doom_init"))) int doom_init(void) {
    static char a0[] = "doom";
    static char a1[] = "-iwad";
    static char a2[] = "/work/lzcc_doom.wad";
    static char a3[] = "-warp";
    static char a4[] = "1";
    static char a5[] = "1";
    static char a6[] = "-skill";
    static char a7[] = "3";
    static char a8[] = "-mb";
    static char a9[] = "32";
    static char* argv[] = {a0,a1,a2,a3,a4,a5,a6,a7,a8,a9,NULL};
    doomgeneric_Create(10, argv);
    return 1;
}

__attribute__((export_name("doom_tick"))) void doom_tick(int delta_ms) {
    now_ms += (uint32_t)delta_ms;
    doomgeneric_Tick();
}

__attribute__((export_name("doom_framebuffer"))) uint32_t* doom_framebuffer(void) {
    return (uint32_t*)DG_ScreenBuffer;
}

#include "dg_audio.h"
__attribute__((export_name("doom_audio_rate"))) int doom_audio_rate(void) {
    return DG_AudioRate();
}

__attribute__((export_name("doom_audio_render"))) int16_t *doom_audio_render(int frames) {
    return DG_AudioRender(frames);
}

int system(const char *command) {
    (void)command;
    return -1;
}
