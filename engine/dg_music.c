#include "dg_music.h"
#include "doomstat.h"
#include "doomdef.h"
#include "w_wad.h"
#include "z_zone.h"
#include <stdlib.h>
#include <string.h>

typedef struct stb_vorbis stb_vorbis;
extern int stb_vorbis_decode_memory(const unsigned char *mem, int len, int *channels, int *sample_rate, short **output);

typedef struct {
    const char *lump;
    short *pcm;
    int frames;
    int rate;
    int channels;
    int failed;
} MusicTrack;

enum {
    TRACK_MENU = 0,
    TRACK_GAMEPLAY = 1,
    TRACK_COUNT = 2,
};

static MusicTrack tracks[TRACK_COUNT] = {
    { "LZREQ", NULL, 0, 0, 0, 0 },
    { "LZLLB", NULL, 0, 0, 0, 0 },
};
static int current_track = -1;
static double track_pos = 0.0;
static float fade = 0.0f;
static int initialized = 0;

static int load_track(MusicTrack *track) {
    if (track->pcm) return 1;
    if (track->failed) return 0;
    int lump = W_CheckNumForName((char *)track->lump);
    if (lump < 0) {
        track->failed = 1;
        return 0;
    }
    int len = W_LumpLength(lump);
    unsigned char *data = (unsigned char *)W_CacheLumpNum(lump, PU_STATIC);
    if (!data || len <= 0) {
        track->failed = 1;
        return 0;
    }
    int channels = 0, rate = 0;
    short *pcm = NULL;
    int frames = stb_vorbis_decode_memory(data, len, &channels, &rate, &pcm);
    if (frames <= 0 || channels <= 0 || rate <= 0 || !pcm) {
        if (pcm) free(pcm);
        track->failed = 1;
        return 0;
    }
    track->pcm = pcm;
    track->frames = frames;
    track->rate = rate;
    track->channels = channels;
    return 1;
}

static int desired_track(void) {
    if (menuactive) return TRACK_MENU;
    if (gamestate == GS_LEVEL) return TRACK_GAMEPLAY;
    return TRACK_MENU;
}

void DG_MusicInit(void) {
    initialized = 1;
}

void DG_MusicShutdown(void) {
    for (int i = 0; i < TRACK_COUNT; ++i) {
        if (tracks[i].pcm) free(tracks[i].pcm);
        tracks[i].pcm = NULL;
        tracks[i].frames = 0;
        tracks[i].failed = 0;
    }
    current_track = -1;
    track_pos = 0.0;
    fade = 0.0f;
}

static void mix_track(MusicTrack *track, float *left, float *right, int frames, int out_rate, float gain) {
    double step = (double)track->rate / (double)out_rate;
    double pos = track_pos;
    int channels = track->channels;
    int length = track->frames;
    const float volume = 0.27f;
    for (int i = 0; i < frames; ++i) {
        int idx = (int)pos;
        if (idx >= length) {
            pos -= length;
            idx = (int)pos;
            if (idx < 0) idx = 0;
        }
        int next = idx + 1;
        if (next >= length) next = 0;
        float frac = (float)(pos - idx);
        float l, r;
        if (channels == 1) {
            float a = track->pcm[idx * channels] / 32768.0f;
            float b = track->pcm[next * channels] / 32768.0f;
            l = r = a + (b - a) * frac;
        } else {
            float al = track->pcm[idx * channels] / 32768.0f;
            float bl = track->pcm[next * channels] / 32768.0f;
            float ar = track->pcm[idx * channels + 1] / 32768.0f;
            float br = track->pcm[next * channels + 1] / 32768.0f;
            l = al + (bl - al) * frac;
            r = ar + (br - ar) * frac;
        }
        left[i] += l * volume * gain;
        right[i] += r * volume * gain;
        pos += step;
    }
    track_pos = pos;
}

void DG_MusicMix(float *left, float *right, int frames, int out_rate) {
    if (!initialized) initialized = 1;
    int want = desired_track();
    if (want >= 0 && !load_track(&tracks[want])) want = -1;

    float fade_step = frames / (float)(out_rate * 0.12f);
    if (fade_step <= 0.0f) fade_step = 1.0f;

    if (want != current_track) {
        fade -= fade_step;
        if (fade <= 0.0f) {
            fade = 0.0f;
            current_track = want;
            track_pos = 0.0;
        }
    } else if (current_track >= 0) {
        fade += fade_step;
        if (fade > 1.0f) fade = 1.0f;
    } else {
        fade = 0.0f;
    }

    if (current_track >= 0 && fade > 0.0f && tracks[current_track].pcm) {
        mix_track(&tracks[current_track], left, right, frames, out_rate, fade);
    }
}
