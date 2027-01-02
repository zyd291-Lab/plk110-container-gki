/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef PLK_FRAME_SCENE_H
#define PLK_FRAME_SCENE_H
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>

/* One session per dedicated render cgroup. The owner supplies monotonically
 * timed render events; tl_pred timestamps alone do not identify a frame start.
 * Restore on a lost scene, missed heartbeat or an active vendor scheduler.
 * The caller must also end the session before closing the group. */
struct frame_scene {
    int game;
    const char *original;
    bool applied;
};

static inline int frame_scene_step(struct frame_scene *s, int tracked_game,
                                   bool foreground, bool native_active,
                                   unsigned int fps, unsigned int elapsed_us,
                                   int buffers, int (*write_min)(const char *))
{
    char command[64];
    bool active = s->game > 0 && tracked_game == s->game && foreground &&
                  !native_active && fps >= 30 && fps <= 165 &&
                  elapsed_us < 1000000U / fps && buffers >= 0 && buffers < 3;

    if (!active && !s->applied)
        return 0;
    if (active)
        snprintf(command, sizeof(command), "frame %u %u %d\n", fps, elapsed_us, buffers);
    if (write_min(active ? command : s->original))
        return -1;
    s->applied = active;
    return 0;
}
#endif
