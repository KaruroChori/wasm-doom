#include "dg_audio.h"
#include "dg_music.h"
#include "i_sound.h"
#include "w_wad.h"
#include "m_misc.h"
#include "deh_str.h"
#include "z_zone.h"
#include <stdlib.h>
#include <string.h>

int use_libsamplerate = 0;
float libsamplerate_scale = 0.65f;

#define DG_AUDIO_RATE 22050
#define DG_AUDIO_MAX_FRAMES 2048
#define DG_SFX_CHANNELS 16

typedef struct {
    unsigned char *samples;
    int length;
    int rate;
} CachedSfx;

typedef struct {
    unsigned char *samples;
    int length;
    int rate;
    double pos;
    int vol;
    int sep;
    int active;
} MixChannel;

static MixChannel mix_channels[DG_SFX_CHANNELS];
static int sfx_prefix = 1;
static float mix_left[DG_AUDIO_MAX_FRAMES];
static float mix_right[DG_AUDIO_MAX_FRAMES];
static int16_t mix_buffer[DG_AUDIO_MAX_FRAMES * 2];

static snddevice_t dg_sound_devices[] = {
    SNDDEVICE_SB, SNDDEVICE_PAS, SNDDEVICE_GUS, SNDDEVICE_WAVEBLASTER,
    SNDDEVICE_SOUNDCANVAS, SNDDEVICE_AWE32,
};
static snddevice_t dg_music_devices[] = { SNDDEVICE_SB, SNDDEVICE_GENMIDI };

static boolean dg_sound_init(boolean use_sfx_prefix) {
    sfx_prefix = use_sfx_prefix ? 1 : 0;
    for (int i = 0; i < DG_SFX_CHANNELS; ++i) mix_channels[i].active = 0;
    DG_MusicInit();
    return true;
}
static void dg_sound_shutdown(void) {
    for (int i = 0; i < DG_SFX_CHANNELS; ++i) mix_channels[i].active = 0;
    DG_MusicShutdown();
}
static int dg_sound_lump(sfxinfo_t *sfx) {
    if (sfx->link) sfx = sfx->link;
    char name[9];
    if (sfx_prefix) M_snprintf(name, sizeof(name), "ds%s", DEH_String(sfx->name));
    else M_StringCopy(name, DEH_String(sfx->name), sizeof(name));
    return W_CheckNumForName(name);
}
static CachedSfx *load_sfx(sfxinfo_t *sfx) {
    if (sfx->driver_data) return (CachedSfx *)sfx->driver_data;
    int lump = sfx->lumpnum >= 0 ? sfx->lumpnum : dg_sound_lump(sfx);
    if (lump < 0) return NULL;
    unsigned int len = W_LumpLength(lump);
    unsigned char *data = (unsigned char *)W_CacheLumpNum(lump, PU_STATIC);
    if (!data || len < 8 || data[0] != 3 || data[1] != 0) return NULL;
    int rate = data[2] | (data[3] << 8);
    unsigned int slen = data[4] | (data[5] << 8) | (data[6] << 16) | ((unsigned)data[7] << 24);
    if (slen > len - 8 || slen < 16 || rate <= 0) return NULL;
    CachedSfx *c = (CachedSfx *)malloc(sizeof(CachedSfx));
    if (!c) return NULL;
    c->samples = data + 8;
    c->length = (int)slen;
    c->rate = rate;
    sfx->driver_data = c;
    return c;
}
static void dg_sound_update(void) {}
static void dg_sound_params(int channel, int vol, int sep) {
    if (channel < 0 || channel >= DG_SFX_CHANNELS) return;
    mix_channels[channel].vol = vol;
    mix_channels[channel].sep = sep;
}
static int dg_sound_start(sfxinfo_t *sfxinfo, int channel, int vol, int sep) {
    if (channel < 0 || channel >= DG_SFX_CHANNELS) return -1;
    CachedSfx *c = load_sfx(sfxinfo);
    if (!c) return -1;
    MixChannel *ch = &mix_channels[channel];
    ch->samples = c->samples;
    ch->length = c->length;
    ch->rate = c->rate;
    ch->pos = 0.0;
    ch->vol = vol;
    ch->sep = sep;
    ch->active = 1;
    return channel;
}
static void dg_sound_stop(int channel) {
    if (channel >= 0 && channel < DG_SFX_CHANNELS) mix_channels[channel].active = 0;
}
static boolean dg_sound_playing(int channel) {
    if (channel < 0 || channel >= DG_SFX_CHANNELS) return false;
    MixChannel *ch = &mix_channels[channel];
    return ch->active && ch->pos < ch->length;
}
static void dg_sound_cache(sfxinfo_t *sounds, int num_sounds) {
    for (int i = 0; i < num_sounds; ++i) {
        if (sounds[i].lumpnum < 0) sounds[i].lumpnum = dg_sound_lump(&sounds[i]);
    }
}

sound_module_t DG_sound_module = {
    dg_sound_devices,
    (int)(sizeof(dg_sound_devices) / sizeof(dg_sound_devices[0])),
    dg_sound_init,
    dg_sound_shutdown,
    dg_sound_lump,
    dg_sound_update,
    dg_sound_params,
    dg_sound_start,
    dg_sound_stop,
    dg_sound_playing,
    dg_sound_cache,
};

static boolean dg_music_init(void) {
    DG_MusicInit();
    return true;
}
static void dg_music_shutdown(void) { DG_MusicShutdown(); }
static void dg_music_volume(int volume) { (void)volume; }
static void dg_music_pause(void) {}
static void dg_music_resume(void) {}
static void *dg_music_register(void *data, int len) { (void)data; (void)len; return NULL; }
static void dg_music_unregister(void *handle) { (void)handle; }
static void dg_music_play(void *handle, boolean looping) { (void)handle; (void)looping; }
static void dg_music_stop(void) {}
static boolean dg_music_playing(void) { return false; }
static void dg_music_poll(void) {}

music_module_t DG_music_module = {
    dg_music_devices,
    (int)(sizeof(dg_music_devices) / sizeof(dg_music_devices[0])),
    dg_music_init,
    dg_music_shutdown,
    dg_music_volume,
    dg_music_pause,
    dg_music_resume,
    dg_music_register,
    dg_music_unregister,
    dg_music_play,
    dg_music_stop,
    dg_music_playing,
    dg_music_poll,
};

int DG_AudioRate(void) { return DG_AUDIO_RATE; }

int16_t *DG_AudioRender(int frames) {
    if (frames > DG_AUDIO_MAX_FRAMES) frames = DG_AUDIO_MAX_FRAMES;
    if (frames < 0) frames = 0;
    for (int i = 0; i < frames; ++i) {
        mix_left[i] = 0.0f;
        mix_right[i] = 0.0f;
    }

    DG_MusicMix(mix_left, mix_right, frames, DG_AUDIO_RATE);

    const float sfx_gain = 0.31f;
    for (int c = 0; c < DG_SFX_CHANNELS; ++c) {
        MixChannel *ch = &mix_channels[c];
        if (!ch->active) continue;
        if (ch->pos >= ch->length) {
            ch->active = 0;
            continue;
        }
        double step = (double)ch->rate / (double)DG_AUDIO_RATE;
        float left_pan = (254.0f - (float)ch->sep) / 254.0f;
        float right_pan = (float)ch->sep / 254.0f;
        float vol = (ch->vol < 0 ? 0.0f : (ch->vol > 127 ? 127.0f : (float)ch->vol)) / 127.0f;
        float gain_left = sfx_gain * vol * left_pan;
        float gain_right = sfx_gain * vol * right_pan;
        for (int i = 0; i < frames; ++i) {
            int idx = (int)ch->pos;
            if (idx >= ch->length) {
                ch->active = 0;
                break;
            }
            int next = idx + 1 < ch->length ? idx + 1 : idx;
            float frac = (float)(ch->pos - idx);
            float sample_a = ((float)ch->samples[idx] - 128.5f) / 128.0f;
            float sample_b = ((float)ch->samples[next] - 128.5f) / 128.0f;
            float sample = sample_a + (sample_b - sample_a) * frac;
            mix_left[i] += sample * gain_left;
            mix_right[i] += sample * gain_right;
            ch->pos += step;
        }
    }

    for (int i = 0; i < frames; ++i) {
        float l = mix_left[i];
        float r = mix_right[i];
        if (l > 1.0f) l = 1.0f; else if (l < -1.0f) l = -1.0f;
        if (r > 1.0f) r = 1.0f; else if (r < -1.0f) r = -1.0f;
        mix_buffer[i * 2] = (int16_t)(l * 32767.0f);
        mix_buffer[i * 2 + 1] = (int16_t)(r * 32767.0f);
    }
    return mix_buffer;
}
