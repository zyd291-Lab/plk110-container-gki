// SPDX-License-Identifier: GPL-2.0
// Static PID 1 for a disposable ARM64 virt guest. No block devices or external NICs.
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <mqueue.h>
#include <poll.h>
#include <sys/mman.h>
#include <time.h>
#include <linux/bpf.h>
#include <sys/syscall.h>
#include <sched.h>
#include <signal.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/prctl.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <sys/utsname.h>
#include <sys/wait.h>
#include <sys/xattr.h>
#include <unistd.h>
#include "probe.h"
#include "../tools/frame_scene.h"

static bool container, bridge, physdev;
static int failures;

static int child_ok(pid_t pid)
{
    int status;
    if (pid < 1 || waitpid(pid, &status, 0) != pid)
        return 0;
    return WIFEXITED(status) && WEXITSTATUS(status) == 0;
}

static void test(const char *label, int (*fn)(void))
{
    pid_t child = fork();
    if (!child) {
        alarm(35);
        _exit(fn());
    }
    int ok = child_ok(child);
    printf("PLK_TEST %s %s\n", label, ok ? "PASS" : "FAIL");
    failures += !ok;
}

static int put(const char *path, const char *s)
{
    int fd = open(path, O_WRONLY | O_CLOEXEC);
    CHECK(fd >= 0);
    CHECK(write(fd, s, strlen(s)) == (ssize_t)strlen(s));
    CHECK(!close(fd));
    return 0;
}

static int user_mapping(void)
{
    CHECK(!unshare(CLONE_NEWUSER));
    if (put("/proc/self/setgroups", "deny\n") || put("/proc/self/uid_map", "0 0 1\n") ||
        put("/proc/self/gid_map", "0 0 1\n"))
        return 1;
    CHECK(getuid() == 0 && getgid() == 0);
    CHECK(!unshare(CLONE_NEWNS));
    return 0;
}

static int pid_namespace(void)
{
    CHECK(!unshare(CLONE_NEWPID | CLONE_NEWNS));
    pid_t pid = fork();
    if (!pid) {
        CHECK(getpid() == 1);
        CHECK(!mount("proc", "/proc", "proc", 0, NULL));
        char s[16];
        CHECK(readlink("/proc/self", s, sizeof(s)) == 1 && s[0] == '1');
        return 0;
    }
    CHECK(child_ok(pid));
    return 0;
}

static int ipc_queue(void)
{
    struct mq_attr attr = {.mq_maxmsg = 2, .mq_msgsize = 32};
    const char *name = "/plk-queue";
    mqd_t outer = mq_open(name, O_CREAT | O_EXCL | O_RDWR | O_NONBLOCK, 0600, &attr);
    CHECK(outer != (mqd_t)-1);
    CHECK(!mq_send(outer, "outer", 6, 0));
    pid_t pid = fork();
    if (!pid) {
        CHECK(!mq_close(outer));
        CHECK(!unshare(CLONE_NEWIPC));
        CHECK(mq_open(name, O_RDONLY) == (mqd_t)-1 && errno == ENOENT);
        mqd_t inner = mq_open(name, O_CREAT | O_EXCL | O_RDWR | O_NONBLOCK, 0600, &attr);
        CHECK(inner != (mqd_t)-1);
        CHECK(!mq_send(inner, "inner", 6, 0));
        char b[32];
        CHECK(mq_receive(inner, b, sizeof(b), NULL) == 6 && !memcmp(b, "inner", 6));
        CHECK(!mq_close(inner) && !mq_unlink(name));
        return 0;
    }
    CHECK(child_ok(pid));
    char b[32];
    CHECK(mq_receive(outer, b, sizeof(b), NULL) == 6 && !memcmp(b, "outer", 6));
    CHECK(!mq_close(outer) && !mq_unlink(name));
    return 0;
}

static int binderfs(void)
{
    CHECK(!unshare(CLONE_NEWIPC | CLONE_NEWNS));
    CHECK(!mkdir("/binder", 0700));
    for (int i = 0; i < 4; i++) {
        CHECK(!mount("binder", "/binder", "binder", 0, NULL));
        struct stat st;
        CHECK(!stat("/binder/binder-control", &st) && S_ISCHR(st.st_mode));
        CHECK(!umount("/binder"));
    }
    return 0;
}

static int storage(void)
{
    CHECK(!unshare(CLONE_NEWNS));
    CHECK(!mkdir("/lab", 0700));
    CHECK(!mount("tmpfs", "/lab", "tmpfs", MS_NODEV | MS_NOSUID, "size=16m"));
    CHECK(!mkdir("/lab/l", 0700) && !mkdir("/lab/u", 0700));
    CHECK(!mkdir("/lab/w", 0700) && !mkdir("/lab/m", 0700));
    int fd = open("/lab/l/demo", O_WRONLY | O_CREAT | O_EXCL, 0600);
    CHECK(fd >= 0 && write(fd, "old", 3) == 3 && !close(fd));
    CHECK(!setxattr("/lab/l/demo", "user.plk", "A", 1, 0));
    CHECK(!mount("overlay", "/lab/m", "overlay", 0,
                 "lowerdir=/lab/l,upperdir=/lab/u,workdir=/lab/w"));
    CHECK(!put("/lab/m/demo", "new"));
    const char *paths[] = {"/lab/l/demo", "/lab/u/demo", "/lab/m/demo"};
    for (int i = 0; i < 3; i++) {
        char data[3], x;
        fd = open(paths[i], O_RDONLY);
        CHECK(fd >= 0 && read(fd, data, 3) == 3 && !close(fd));
        CHECK(!memcmp(data, i ? "new" : "old", 3));
        CHECK(getxattr(paths[i], "user.plk", &x, 1) == 1 && x == 'A');
    }
    CHECK(!umount("/lab/m") && !umount("/lab"));
    return 0;
}

// Use a separate tmpfs mount as the old root. initramfs itself cannot be pivoted.
static int rootfs_init(void)
{
    alarm(20);
    CHECK(getpid() == 1 && getppid() == 0);
    CHECK(!unshare(CLONE_NEWNS | CLONE_NEWIPC | CLONE_NEWNET));
    CHECK(!chroot("/stage") && !chdir("/merged"));
    CHECK(!mkdir("oldroot", 0700));
    CHECK(!syscall(SYS_pivot_root, ".", "oldroot"));
    CHECK(!chdir("/") && !umount2("/oldroot", MNT_DETACH) && !rmdir("/oldroot"));
    CHECK(access("/lower", F_OK) < 0 && errno == ENOENT);
    CHECK(!mount("proc", "/proc", "proc", 0, NULL));
    char buf[16];
    CHECK(readlink("/proc/self", buf, sizeof(buf)) == 1 && buf[0] == '1');
    CHECK(!unlink("/obsolete"));
    CHECK(!unlink("/cache/base") && !rmdir("/cache") && !mkdir("/cache", 0700));
    CHECK(access("/cache/base", F_OK) < 0 && errno == ENOENT);
    int fd = open("/cache/fresh", O_WRONLY | O_CREAT | O_EXCL, 0600);
    CHECK(fd >= 0 && write(fd, "ok", 2) == 2 && !close(fd));
    CHECK(!umount("/proc"));
    return 0;
}

static int layered_root(void)
{
    CHECK(!unshare(CLONE_NEWNS | CLONE_NEWPID));
    CHECK(!mount(NULL, "/", NULL, MS_REC | MS_PRIVATE, NULL));
    CHECK(!mkdir("/stage", 0700));
    CHECK(!mount("tmpfs", "/stage", "tmpfs", MS_NODEV | MS_NOSUID, "size=16m"));
    CHECK(!chdir("/stage"));
    const char *dirs[] = {"lower", "lower/proc", "lower/cache", "upper", "work", "merged"};
    for (size_t i = 0; i < sizeof(dirs)/sizeof(dirs[0]); ++i)
        CHECK(!mkdir(dirs[i], 0700));
    const char *files[] = {"lower/obsolete", "lower/cache/base"};
    for (int i = 0; i < 2; ++i) {
        int fd = open(files[i], O_WRONLY | O_CREAT | O_EXCL, 0600);
        CHECK(fd >= 0 && write(fd, "base", 4) == 4 && !close(fd));
    }
    const char *opts = "lowerdir=/stage/lower,upperdir=/stage/upper,workdir=/stage/work";
    CHECK(!mount("overlay", "merged", "overlay", 0, opts));
    pid_t pid = fork();
    if (!pid)
        _exit(rootfs_init());
    CHECK(child_ok(pid));
    CHECK(!umount("merged"));
    CHECK(!mount("overlay", "merged", "overlay", MS_RDONLY, opts));
    CHECK(access("merged/obsolete", F_OK) < 0 && errno == ENOENT);
    CHECK(access("merged/cache/base", F_OK) < 0 && errno == ENOENT);
    char data[8];
    int fd = open("merged/cache/fresh", O_RDONLY);
    CHECK(fd >= 0 && read(fd, data, sizeof(data)) == 2 && !memcmp(data, "ok", 2) && !close(fd));
    CHECK(open("merged/cache/fresh", O_WRONLY) < 0 && errno == EROFS);
    for (int i = 0; i < 2; ++i) {
        fd = open(files[i], O_RDONLY);
        CHECK(fd >= 0 && read(fd, data, sizeof(data)) == 4 && !memcmp(data, "base", 4) && !close(fd));
    }
    CHECK(!umount("merged") && !chdir("/") && !umount("/stage") && !rmdir("/stage"));
    puts("PLK_ROOT pivot=1 pid1=1 hidden=2 lower_intact=2 persisted=1 readonly=1");
    return 0;
}

static int cgroups(void)
{
    CHECK(!unshare(CLONE_NEWNS));
    CHECK(!mkdir("/cg", 0700));
    CHECK(!mount("none", "/cg", "cgroup2", 0, NULL));
    FILE *f = fopen("/cg/cgroup.controllers", "r");
    char line[512];
    CHECK(f && fgets(line, sizeof(line), f));
    printf("PLK_CONTROLLERS %s", line);
    fclose(f);
    CHECK(!mkdir("/cg/scope", 0700));
    CHECK(access("/cg/scope/cgroup.procs", R_OK) == 0);
    CHECK(!rmdir("/cg/scope") && !umount("/cg"));
    return 0;
}

static int read_count(const char *path, long expected)
{
    FILE *f = fopen(path, "r");
    long n = -1;
    CHECK(f && fscanf(f, "%ld", &n) == 1);
    fclose(f);
    CHECK(n == expected);
    return 0;
}

static int counter(const char *file, const char *key, long *value)
{
    FILE *f = fopen(file, "r");
    CHECK(f);
    char name[64];
    long n;
    while (fscanf(f, "%63s %ld", name, &n) == 2) {
        if (!strcmp(name, key)) {
            *value = n;
            fclose(f);
            return 0;
        }
    }
    fclose(f);
    return 1;
}

static int freeze_group(int freeze)
{
    CHECK(!put("/cg/budget/cgroup.freeze", freeze ? "1\n" : "0\n"));
    for (int i = 0; i < 200; i++) {
        long state;
        CHECK(!counter("/cg/budget/cgroup.events", "frozen", &state));
        if (state == freeze)
            return 0;
        usleep(10000);
    }
    return 1;
}

static int budget_worker(int input, int output)
{
    CHECK(!put("/cg/budget/cgroup.procs", "0\n"));
    // Hold four MiB over the soft threshold but below the hard cap.
    const size_t bytes = 4 * 1024 * 1024;
    volatile char *buf = mmap(NULL, bytes, PROT_READ | PROT_WRITE,
                              MAP_ANONYMOUS | MAP_PRIVATE, -1, 0);
    CHECK(buf != MAP_FAILED);
    for (size_t i = 0; i < bytes; i += 4096)
        buf[i] = 1;
    struct timespec start, now;
    CHECK(!clock_gettime(CLOCK_PROCESS_CPUTIME_ID, &start));
    do {
        for (volatile int n = 0; n < 10000; n++) {}
        CHECK(!clock_gettime(CLOCK_PROCESS_CPUTIME_ID, &now));
    } while ((now.tv_sec-start.tv_sec)*1000000000L + now.tv_nsec-start.tv_nsec < 75000000L);
    CHECK(write(output, "R", 1) == 1);
    char probe;
    CHECK(read(input, &probe, 1) == 1 && probe == 'Q');
    CHECK(write(output, "A", 1) == 1);
    CHECK(!munmap((void *)buf, bytes));
    return 0;
}

/* Only the throwaway guest worker migrates; leave its parent at root. */
static int verify_clamp(int floor, int ceiling, bool emit)
{
    FILE *f = fopen("/proc/self/sched", "r");
    char line[256];
    int low = -1, high = -1;
    CHECK(f);
    while (fgets(line, sizeof(line), f)) {
        if (sscanf(line, " effective uclamp.min : %d", &low) == 1)
            continue;
        if (sscanf(line, " effective uclamp.max : %d", &high) == 1)
            break;
    }
    fclose(f);
    if (emit)
        printf("PLK_CLAMP min=%d max=%d\n", low, high);
    CHECK(low == floor && high == ceiling);
    return 0;
}

static int check_clamp(int floor, int ceiling)
{
    return verify_clamp(floor, ceiling, true);
}

static int scene_write(const char *value)
{
    return put("/cg/frame/cpu.uclamp.min", value);
}

static int scene_replay(void)
{
    struct frame_scene s = { .game = 42, .original = "25.00\n" };
    /* Capture the actual pre-scene request, not the effective ceiling. */
    char original[32];
    FILE *f = fopen("/cg/frame/cpu.uclamp.min", "r");
    CHECK(f && fgets(original, sizeof(original), f));
    fclose(f);
    CHECK(!strcmp(original, "25.00\n"));
    s.original = original;
    for (int i = 0; i < 5; i++) {
        CHECK(!frame_scene_step(&s, 42, true, false, 120, 2000, 1, scene_write));
        CHECK(s.applied && !check_clamp(508, 512));
        CHECK(!frame_scene_step(&s, i == 0 ? 43 : 42, i != 1, i == 2, 120,
                                i == 3 ? 9000 : 2000, i == 4 ? 3 : 1, scene_write));
        CHECK(!s.applied && !check_clamp(256, 512));
    }
    puts("PLK_SCENE entries=5 restored=5 pid=1 background=1 native=1 stale=1 buffered=1");
    return 0;
}

static int cpu_clamp(void)
{
    CHECK(!unshare(CLONE_NEWNS));
    CHECK(!mount("none", "/cg", "cgroup2", 0, NULL));
    CHECK(!put("/cg/cgroup.subtree_control", "+cpu\n"));
    CHECK(!mkdir("/cg/frame", 0700) && !mkdir("/cg/background", 0700));
    CHECK(!put("/cg/frame/cpu.uclamp.min", "25.00\n"));
    CHECK(!put("/cg/background/cpu.uclamp.max", "50.00\n"));
    CHECK(!put("/cg/frame/cgroup.procs", "0\n"));
    CHECK(!check_clamp(256, 1024));
    if (frame_stack()) {
        const char *min_file = "/cg/frame/cpu.uclamp.min";
        CHECK(!put(min_file, "frame 120 2000 2\n"));
        CHECK(!check_clamp(244, 1024));
        CHECK(!put(min_file, "frame 120 2000 1\n"));
        CHECK(!check_clamp(508, 1024));
        CHECK(!put("/cg/frame/cpu.uclamp.max", "50.00\n"));
        CHECK(!put(min_file, "frame 120 5000 1\n"));
        CHECK(!check_clamp(512, 512));
        CHECK(!put(min_file, "frame 120 5000 3\n"));
        CHECK(!check_clamp(0, 512));
        CHECK(!put(min_file, "25.00\n"));
        CHECK(!check_clamp(256, 512));
        CHECK(!scene_replay());
    }
    CHECK(!put("/cg/background/cgroup.procs", "0\n"));
    CHECK(!check_clamp(0, 512));
    CHECK(!put("/cg/cgroup.procs", "0\n"));
    CHECK(!check_clamp(0, 1024));
    CHECK(!rmdir("/cg/frame") && !rmdir("/cg/background"));
    CHECK(!put("/cg/cgroup.subtree_control", "-cpu\n"));
    CHECK(!umount("/cg"));
    return 0;
}

/* ColorOS mounts cpu on v1, independently of the memory hierarchy. */
static int replay_coloros(void)
{
    char original[32], line[80];
    FILE *f = fopen("/cg/frame/cpu.uclamp.min", "r");
    CHECK(f && fgets(original, sizeof(original), f));
    CHECK(!fclose(f) && !strcmp(original, "25.00\n"));
    f = fopen("/coloros.replay", "r");
    CHECK(f);
    for (int i = 0; i < 8; i++) {
        CHECK(fgets(line, sizeof(line), f) && !strcmp(line, "frame 165 2000 2 2000\n"));
        CHECK(!scene_write(line) && !check_clamp(337, 512));
        CHECK(fgets(line, sizeof(line), f) && !strcmp(line, "restore\n"));
        CHECK(!scene_write(original) && !check_clamp(256, 512));
    }
    CHECK(fgetc(f) == EOF && feof(f) && !fclose(f));
    /* Missing heartbeat: exercise a real wait with no producer signal. */
    int link[2];
    CHECK(!pipe(link));
    struct pollfd p = { .fd = link[0], .events = POLLIN };
    CHECK(!scene_write("frame 120 2000 1\n") && !check_clamp(508, 512));
    int timeout = poll(&p, 1, 9);
    CHECK(!scene_write(original) && !check_clamp(256, 512));
    CHECK(timeout == 0 && !close(link[0]) && !close(link[1]));
    puts("PLK_COLOROS simulated=8 restored=8 heartbeat_timeout=1");
    return 0;
}

static int oki_window(void)
{
    static const struct { const char *cmd; int expected; } cases[] = {
        { "frame 120 2000 1 500\n", 508 },
        { "frame-qcom 120 2000 1 500 1500 none 0\n", 184 },
        { "frame-qcom 120 2000 2 500 1500 none 0\n", 184 },
        { "frame-qcom 120 2000 2 1100 1500 none 0\n", 244 },
        { "frame-qcom 120 2000 1 1500 1000 none 0\n", 508 },
        { "frame-qcom 60 3000 2 500 2000 input 2999\n", 122 },
        { "frame-qcom 60 3000 2 500 2000 input 3000\n", 400 },
        { "frame-qcom 60 4000 2 500 2000 animation 4000\n", 400 },
        { "frame-qcom 60 8000 2 500 2000 animation 500\n", 500 },
        { "frame-qcom 60 8000 2 500 2000 traversal 3999\n", 122 },
        { "frame-qcom 60 8000 2 500 2000 traversal 4000\n", 400 },
        { "frame-qcom 120 4000 3 400 1000 input 4000\n", 122 },
        { "frame-qcom 120 5000 0 2000 1500 input 4000\n", 512 },
        { "frame-qcom 165 3000 2 200 1000 input 1000\n", 500 },
    };
    static const char *invalid[] = {
        "frame-qcom 120 2000 1 500\n", "frame-qcom 120 2000 1 2001 1000 none 0\n",
        "frame-qcom 120 2000 1 500 1000 bogus 0\n", "frame-qcom 120 2000 1 500 1000 input 2001\n",
        "frame-qcom 120 9000 1 500 1500 none 0\n", "frame-qcom 120 2000 1 500 1000 none 0 3\n",
    };
    char original[32];
    FILE *f = fopen("/cg/frame/cpu.uclamp.min", "r");
    CHECK(f && fgets(original, sizeof(original), f));
    CHECK(!fclose(f) && !strcmp(original, "25.00\n"));
    for (size_t i = 0; i < sizeof(cases)/sizeof(*cases); i++) {
        CHECK(!scene_write(cases[i].cmd));
        CHECK(!check_clamp(cases[i].expected, 512));
    }
    for (size_t i = 0; i < sizeof(invalid)/sizeof(*invalid); i++) {
        int fd = open("/cg/frame/cpu.uclamp.min", O_WRONLY | O_CLOEXEC);
        CHECK(fd >= 0 && write(fd, invalid[i], strlen(invalid[i])) == -1);
        CHECK(errno == EINVAL || errno == ERANGE);
        CHECK(!close(fd) && !verify_clamp(500, 512, false));
    }
    for (int i = 0; i < 256; i++) {
        CHECK(!scene_write(cases[1].cmd) && !verify_clamp(184, 512, false));
        CHECK(!scene_write(cases[8].cmd) && !verify_clamp(500, 512, false));
        CHECK(!scene_write(original) && !verify_clamp(256, 512, false));
    }
    CHECK(!check_clamp(256, 512));
    static const int wanted[] = {184, 400, 500, 400};
    char line[96];
    f = fopen("/oki.replay", "r");
    CHECK(f);
    for (size_t i = 0; i < sizeof(wanted)/sizeof(*wanted); i++) {
        CHECK(fgets(line, sizeof(line), f) && !strncmp(line, "frame-qcom ", 11));
        CHECK(!scene_write(line) && !check_clamp(wanted[i], 512));
        CHECK(fgets(line, sizeof(line), f) && !strcmp(line, "restore\n"));
        CHECK(!scene_write(original) && !check_clamp(256, 512));
    }
    CHECK(fgetc(f) == EOF && feof(f) && !fclose(f));
    puts("PLK_RENDER windows=4 end=1 native=1 expired=1 background=1");
    puts("PLK_OKI vectors=14 invalid=6 cycles=256 restored=256");
    return 0;
}

static int android_frame(void)
{
    const char *file = "/cg/frame/cpu.uclamp.min";
    const char bad[] = "frame 120 2000 2 2001\n";
    CHECK(!unshare(CLONE_NEWNS));
    for (int n = 0; mount("none", "/cg", "cgroup", 0, "cpu"); n++) {
        CHECK(errno == EBUSY && n < 200);
        usleep(10000);
    }
    CHECK(access("/cg/cpu.uclamp.min", F_OK) == -1 && errno == ENOENT);
    CHECK(!mkdir("/cg/frame", 0700));
    CHECK(!put("/cg/frame/cgroup.procs", "0\n"));
    CHECK(!put(file, "frame 60 2000 2\n") && !check_clamp(100, 1024));
    CHECK(!put(file, "frame 60 2000 2 2000\n") && !check_clamp(122, 1024));
    CHECK(!put(file, "frame 165 2000 2 2000\n") && !check_clamp(337, 1024));
    int fd = open(file, O_WRONLY | O_CLOEXEC);
    CHECK(fd >= 0 && write(fd, bad, sizeof(bad)-1) == -1 && errno == ERANGE);
    CHECK(!close(fd) && !check_clamp(337, 1024));
    CHECK(!put("/cg/frame/cpu.uclamp.max", "50.00\n"));
    CHECK(!put(file, "frame 120 6000 2 6000\n") && !check_clamp(512, 512));
    CHECK(!put(file, "frame 120 6000 3 6000\n") && !check_clamp(0, 512));
    CHECK(!put(file, "25.00\n") && !check_clamp(256, 512));
    struct frame_scene s = { .game = 42, .original = "25.00\n" };
    CHECK(!frame_scene_step(&s, 42, true, false, 120, 2000, 1, scene_write));
    CHECK(s.applied && !check_clamp(508, 512));
    CHECK(!frame_scene_step(&s, 42, true, true, 120, 2000, 1, scene_write));
    CHECK(!s.applied && !check_clamp(256, 512));
    CHECK(!replay_coloros());
    if (!strcmp(PROFILE, "ct11oki"))
        CHECK(!oki_window());
    CHECK(!put("/cg/cgroup.procs", "0\n") && !check_clamp(0, 1024));
    CHECK(!rmdir("/cg/frame") && !umount("/cg"));
    return 0;
}

static int resource_limits(void)
{
    CHECK(!unshare(CLONE_NEWNS));
    CHECK(!mount("none", "/cg", "cgroup2", 0, NULL));
    CHECK(!put("/cg/cgroup.subtree_control", "+cpu +memory +pids\n"));
    CHECK(!mkdir("/cg/budget", 0700));
    CHECK(!put("/cg/budget/cpu.max", "5000 20000\n"));
    CHECK(!put("/cg/budget/memory.max", "16777216\n"));
    CHECK(!put("/cg/budget/memory.high", "2097152\n"));
    CHECK(!put("/cg/budget/pids.max", "1\n"));
    int req[2], ack[2];
    CHECK(!pipe(req) && !pipe(ack));
    pid_t child = fork();
    if (!child) {
        close(req[1]); close(ack[0]);
        _exit(budget_worker(req[0], ack[1]));
    }
    CHECK(child > 0);
    close(req[0]); close(ack[1]);
    char reply;
    CHECK(read(ack[0], &reply, 1) == 1 && reply == 'R');
    long n;
    CHECK(!read_count("/cg/budget/pids.current", 1));
    CHECK(!counter("/cg/budget/cpu.stat", "nr_throttled", &n) && n > 0);
    CHECK(!counter("/cg/budget/memory.events", "high", &n) && n > 0);
    CHECK(!counter("/cg/budget/memory.events", "oom_kill", &n) && n == 0);
    CHECK(!freeze_group(1));
    CHECK(write(req[1], "Q", 1) == 1);
    struct pollfd ready = {ack[0], POLLIN, 0};
    CHECK(poll(&ready, 1, 100) == 0);
    CHECK(!freeze_group(0));
    CHECK(read(ack[0], &reply, 1) == 1 && reply == 'A');
    CHECK(child_ok(child));
    close(req[1]); close(ack[0]);
    CHECK(!read_count("/cg/budget/pids.current", 0));
    CHECK(!rmdir("/cg/budget"));
    CHECK(!put("/cg/cgroup.subtree_control", "-cpu -memory -pids\n"));
    CHECK(!umount("/cg"));
    puts("PLK_LIMIT cpu_throttled=1 memory_high=1 oom_kill=0 frozen=1 resumed=1 drained=1");
    return 0;
}

static int pids_limits(void)
{
    CHECK(!unshare(CLONE_NEWNS));
    CHECK(!mount("none", "/cg", "cgroup2", 0, NULL));
    CHECK(!put("/cg/cgroup.subtree_control", "+pids\n"));
    for (int i = 0; i < 8; i++) {
        CHECK(!mkdir("/cg/parent", 0700));
        CHECK(!put("/cg/parent/cgroup.subtree_control", "+pids\n"));
        CHECK(!mkdir("/cg/parent/leaf", 0700));
        CHECK(!put("/cg/parent/pids.max", "1\n"));
        CHECK(!put("/cg/parent/leaf/pids.max", "3\n"));
        CHECK(!put("/cg/parent/leaf/cgroup.procs", "0\n"));
        CHECK(!read_count("/cg/parent/pids.current", 1));
        CHECK(!read_count("/cg/parent/leaf/pids.current", 1));
        pid_t denied = fork();
        if (!denied)
            _exit(99);
        CHECK(denied < 0 && errno == EAGAIN);
        CHECK(!put("/cg/parent/pids.max", "2\n"));
        int pipefd[2];
        CHECK(!pipe(pipefd));
        pid_t allowed = fork();
        if (!allowed) {
            close(pipefd[1]);
            char c;
            _exit(read(pipefd[0], &c, 1) == 1 ? 0 : 1);
        }
        CHECK(allowed > 0);
        close(pipefd[0]);
        CHECK(!read_count("/cg/parent/leaf/pids.current", 2));
        CHECK(!read_count("/cg/parent/pids.current", 2));
        CHECK(write(pipefd[1], "x", 1) == 1);
        close(pipefd[1]);
        CHECK(child_ok(allowed));
        CHECK(!read_count("/cg/parent/pids.current", 1));
        CHECK(!put("/cg/cgroup.procs", "0\n"));
        CHECK(!read_count("/cg/parent/pids.current", 0));
        CHECK(!rmdir("/cg/parent/leaf") && !rmdir("/cg/parent"));
    }
    CHECK(!put("/cg/cgroup.subtree_control", "-pids\n"));
    CHECK(!umount("/cg"));
    puts("PLK_PIDS scopes=8 denied=8 permitted=8 migrations=16");
    return 0;
}

// Two workers share a parent with one spare slot. Keep the winner's child
// alive until both fork results and all three levels of accounting are read.
static int contender(int start, int result, int release, int index)
{
    char token;
    CHECK(read(start, &token, 1) == 1);
    pid_t child = fork();
    if (!child)
        _exit(read(release, &token, 1) == 1 ? 0 : 1);
    CHECK(child > 0 || errno == EAGAIN);
    char outcome = child > 0 ? 'A' + index : 'L';
    CHECK(write(result, &outcome, 1) == 1);
    if (child > 0)
        CHECK(child_ok(child));
    else
        CHECK(read(release, &token, 1) == 1);
    return 0;
}

static int move_task(const char *path, pid_t pid)
{
    char buf[32];
    snprintf(buf, sizeof(buf), "%d\n", pid);
    return put(path, buf);
}

static int pids_race(void)
{
    CHECK(!unshare(CLONE_NEWNS));
    CHECK(!mount("none", "/cg", "cgroup2", 0, NULL));
    CHECK(!put("/cg/cgroup.subtree_control", "+pids\n"));
    for (int i = 0; i < 32; i++) {
        CHECK(!mkdir("/cg/race", 0700));
        CHECK(!put("/cg/race/cgroup.subtree_control", "+pids\n"));
        CHECK(!mkdir("/cg/race/a", 0700) && !mkdir("/cg/race/b", 0700));
        CHECK(!put("/cg/race/pids.max", "3\n"));
        CHECK(!put("/cg/race/a/pids.max", "1\n"));
        int start[2], result[2], release[2];
        CHECK(!pipe(start) && !pipe(result) && !pipe(release));
        pid_t workers[2];
        for (int j = 0; j < 2; j++) {
            workers[j] = fork();
            if (!workers[j]) {
                close(start[1]); close(result[0]); close(release[1]);
                _exit(contender(start[0], result[1], release[0], j));
            }
            CHECK(workers[j] > 0);
            // Migration is allowed to exceed a limit, fork is not.
            CHECK(!move_task("/cg/race/a/cgroup.procs", workers[j]));
        }
        close(start[0]); close(result[1]); close(release[0]);
        CHECK(!read_count("/cg/race/a/pids.current", 2));
        CHECK(!move_task("/cg/race/b/cgroup.procs", workers[1]));
        CHECK(!read_count("/cg/race/a/pids.current", 1));
        CHECK(!read_count("/cg/race/b/pids.current", 1));
        CHECK(!read_count("/cg/race/pids.current", 2));
        CHECK(!put("/cg/race/a/pids.max", "max\n"));
        CHECK(write(start[1], "xx", 2) == 2);
        close(start[1]);
        char x, y;
        CHECK(read(result[0], &x, 1) == 1 && read(result[0], &y, 1) == 1);
        char winner = x == 'L' ? y : x;
        CHECK((x == 'L' || y == 'L') && (winner == 'A' || winner == 'B'));
        CHECK(!read_count("/cg/race/a/pids.current", winner == 'A' ? 2 : 1));
        CHECK(!read_count("/cg/race/b/pids.current", winner == 'B' ? 2 : 1));
        close(result[0]);
        CHECK(!read_count("/cg/race/pids.current", 3));
        // Swap the waiting parents while the successful child stays in its original leaf.
        CHECK(!move_task("/cg/race/b/cgroup.procs", workers[0]));
        CHECK(!read_count("/cg/race/a/pids.current", winner == 'A' ? 1 : 0));
        CHECK(!read_count("/cg/race/b/pids.current", winner == 'B' ? 3 : 2));
        CHECK(!move_task("/cg/race/a/cgroup.procs", workers[1]));
        CHECK(!read_count("/cg/race/a/pids.current", winner == 'A' ? 2 : 1));
        CHECK(!read_count("/cg/race/b/pids.current", winner == 'B' ? 2 : 1));
        CHECK(!read_count("/cg/race/pids.current", 3));
        CHECK(write(release[1], "xx", 2) == 2);
        close(release[1]);
        CHECK(child_ok(workers[0]) && child_ok(workers[1]));
        CHECK(!read_count("/cg/race/a/pids.current", 0));
        CHECK(!read_count("/cg/race/b/pids.current", 0));
        CHECK(!read_count("/cg/race/pids.current", 0));
        CHECK(!rmdir("/cg/race/a") && !rmdir("/cg/race/b") && !rmdir("/cg/race"));
    }
    CHECK(!put("/cg/cgroup.subtree_control", "-pids\n"));
    CHECK(!umount("/cg"));
    puts("PLK_RACE rounds=32 denied=32 permitted=32 migrations=160 drained=32");
    return 0;
}

// Rebinding is asynchronous. Wait for the controller to reappear on v2
// before re-enabling it, and only retry a busy legacy mount after teardown.
static int v2_pids_visible(void)
{
    FILE *f = fopen("/cg/cgroup.controllers", "r");
    if (!f)
        return -1;
    char key[64];
    int found = 0;
    while (fscanf(f, "%63s", key) == 1)
        found |= !strcmp(key, "pids");
    int err = ferror(f);
    fclose(f);
    return err ? -1 : found;
}

// cgroup_kill_sb only kills roots with an empty child list. A successful
// rmdir does not imply that css_free_rwork_fn has retired the child yet.
static int legacy_root_only(void)
{
    FILE *f = fopen("/proc/cgroups", "r");
    if (!f)
        return -1;
    char line[256];
    int id, groups, enabled, ready = -1;
    while (fgets(line, sizeof(line), f)) {
        if (sscanf(line, "pids %d %d %d", &id, &groups, &enabled) == 3 && id && enabled)
            ready = groups == 1;
    }
    fclose(f);
    return ready;
}

static int pids_rebind(void)
{
    CHECK(!unshare(CLONE_NEWNS));
    CHECK(!mkdir("/legacy", 0700));
    CHECK(!mount("none", "/cg", "cgroup2", 0, NULL));
    for (int i = 0; i < 4; i++) {
        CHECK(v2_pids_visible() == 1);
        CHECK(!put("/cg/cgroup.subtree_control", "+pids\n"));
        CHECK(!mkdir("/cg/live", 0700));
        CHECK(!put("/cg/live/cgroup.procs", "0\n"));
        CHECK(!read_count("/cg/live/pids.current", 1));
        CHECK(mount("none", "/legacy", "cgroup", 0, "pids") == -1 && errno == EBUSY);
        CHECK(!put("/cg/cgroup.procs", "0\n"));
        CHECK(!rmdir("/cg/live"));
        CHECK(!put("/cg/cgroup.subtree_control", "-pids\n"));
        for (int n = 0; mount("none", "/legacy", "cgroup", 0, "pids"); n++) {
            CHECK(errno == EBUSY && n < 200);
            usleep(10000);
        }
        CHECK(v2_pids_visible() == 0);
        CHECK(!mkdir("/legacy/one", 0700));
        CHECK(!put("/legacy/one/pids.max", "1\n"));
        CHECK(!put("/legacy/one/cgroup.procs", "0\n"));
        CHECK(!read_count("/legacy/one/pids.current", 1));
        pid_t child = fork();
        if (child == 0)
            _exit(99);
        CHECK(child == -1 && errno == EAGAIN);
        CHECK(!put("/legacy/cgroup.procs", "0\n"));
        CHECK(!read_count("/legacy/one/pids.current", 0));
        CHECK(legacy_root_only() == 0);
        CHECK(!rmdir("/legacy/one"));
        for (int n = 0; legacy_root_only() == 0; n++) {
            CHECK(n < 500);
            usleep(10000);
        }
        CHECK(legacy_root_only() == 1);
        CHECK(!umount("/legacy"));
        for (int n = 0; v2_pids_visible() == 0; n++) {
            CHECK(n < 200);
            usleep(10000);
        }
        CHECK(v2_pids_visible() == 1);
    }
    CHECK(!umount("/cg"));
    puts("PLK_REBIND busy=4 legacy_denied=4 restored=4");
    return 0;
}

// A private v2 subtree restricts new device opens in a child. Existing
// console descriptors remain usable for reporting errors to PID 1.
static int null_ok(void)
{
    int fd = open("/dev/plk-null", O_WRONLY);
    CHECK(fd >= 0 && write(fd, "x", 1) == 1 && !close(fd));
    return 0;
}

static int device_policy(void)
{
    CHECK(!unshare(CLONE_NEWNS));
    CHECK(!mount("none", "/cg", "cgroup2", 0, NULL));
    CHECK(!mknod("/dev/plk-null", S_IFCHR | 0600, makedev(1, 3)));
    CHECK(!mkdir("/cg/devices", 0700) && !mkdir("/cg/devices/leaf", 0700));
    int group = open("/cg/devices", O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    CHECK(group >= 0);
    // A return value of zero denies device access in this subtree.
    struct bpf_insn deny[] = {
        {.code = BPF_ALU64 | BPF_MOV | BPF_K, .dst_reg = BPF_REG_0, .imm = 0},
        {.code = BPF_JMP | BPF_EXIT}
    };
    union bpf_attr prog = {
        .prog_type = BPF_PROG_TYPE_CGROUP_DEVICE,
        .insn_cnt = sizeof(deny) / sizeof(deny[0]),
        .insns = (unsigned long)deny,
        .license = (unsigned long)"GPL"
    };
    int fd = syscall(SYS_bpf, BPF_PROG_LOAD, &prog, sizeof(prog));
    CHECK(fd >= 0);
    union bpf_attr link = {.target_fd = group, .attach_bpf_fd = fd,
                           .attach_type = BPF_CGROUP_DEVICE};
    CHECK(!put("/cg/devices/leaf/cgroup.procs", "0\n"));
    CHECK(!null_ok());
    CHECK(!syscall(SYS_bpf, BPF_PROG_ATTACH, &link, sizeof(link)));
    CHECK(open("/dev/plk-null", O_WRONLY) == -1 && errno == EPERM);
    CHECK(!put("/cg/cgroup.procs", "0\n"));
    CHECK(!null_ok());
    CHECK(!syscall(SYS_bpf, BPF_PROG_DETACH, &link, sizeof(link)));
    CHECK(!put("/cg/devices/leaf/cgroup.procs", "0\n"));
    CHECK(!null_ok());
    CHECK(!put("/cg/cgroup.procs", "0\n"));
    close(fd); close(group);
    CHECK(!rmdir("/cg/devices/leaf") && !rmdir("/cg/devices"));
    CHECK(!unlink("/dev/plk-null") && !umount("/cg"));
    return 0;
}

/* Initramfs contains only the upstream signed module, not a rebuilt copy. */
static int gki_libarc4(void)
{
    unsigned char notes[512];
    int note_fd = open("/sys/kernel/notes", O_RDONLY | O_CLOEXEC);
    CHECK(note_fd >= 0);
    ssize_t count = read(note_fd, notes, sizeof(notes));
    CHECK(count > 0 && count < (ssize_t)sizeof(notes) && !close(note_fd));
    char text[2*sizeof(notes)+1];
    for (ssize_t i = 0; i < count; i++)
        snprintf(text + 2*i, 3, "%02x", (unsigned)notes[i]);
    printf("PLKIMAGE_NOTES %s\n", text);
    char enabled;
    int fd = open("/sys/module/module/parameters/sig_enforce", O_RDONLY | O_CLOEXEC);
    CHECK(fd >= 0 && read(fd, &enabled, 1) == 1 && enabled == 'Y');
    CHECK(!close(fd));
    fd = open("/libarc4.ko", O_RDONLY | O_CLOEXEC);
    CHECK(fd >= 0);
    CHECK(!syscall(SYS_finit_module, fd, "", 0));
    CHECK(!close(fd));
    CHECK(!access("/sys/module/libarc4/initstate", F_OK));
    return 0;
}

static int network(void)
{
    return bridge_test(bridge, physdev);
}

int main(void)
{
    // Even accidental invocation on a regular host must do nothing.
    if (getpid() != 1 || getuid() != 0)
        return 125;
    struct utsname u;
    if (uname(&u) || strcmp(u.machine, "aarch64") || strcmp(u.release, EXPECT_RELEASE))
        return 125;
    mkdir("/dev", 0755);
    mknod("/dev/ttyAMA0", S_IFCHR | 0600, makedev(204, 64));
    int tty = open("/dev/ttyAMA0", O_WRONLY | O_NOCTTY);
    if (tty >= 0) {
        dup2(tty, 1);
        dup2(tty, 2);
    }
    setvbuf(stdout, NULL, _IONBF, 0);
    printf("PLK_BOOT %s\n", u.release);
    if (mount("proc", "/proc", "proc", 0, NULL) || mount("sysfs", "/sys", "sysfs", 0, NULL)) {
        perror("mount proc/sysfs");
        return 1;
    }
    if (!strcmp(PROFILE, "ct11gki") || !strcmp(PROFILE, "ct11oki"))
        test("gki-libarc4", gki_libarc4);
    container = strcmp(PROFILE, "ct10b") != 0;
    physdev = !strcmp(PROFILE, "ct10ip") || !strcmp(PROFILE, "ct11bpx") ||
              !strcmp(PROFILE, "ct11set") || !strcmp(PROFILE, "ct11recent") ||
              service_stack();
    bridge = physdev || !strncmp(PROFILE, "ct10", 4) || !strcmp(PROFILE, "ct11bp");
    if (container) {
        test("userns-map", user_mapping);
        test("pidns-proc", pid_namespace);
        test("posix-ipc", ipc_queue);
        test("binderfs-lifecycle", binderfs);
        test("tmpfs-overlay-xattr", storage);
    }
    test("cgroup2", cgroups);
    if (!strncmp(PROFILE, "ct11", 4)) {
        test("layered-root", layered_root);
        test("resource-limits", resource_limits);
        if (!strcmp(PROFILE, "ct11fit") || frame_stack())
            test("cpu-clamp", cpu_clamp);
        test("pids-limits", pids_limits);
        test("pids-race", pids_race);
        test("pids-rebind", pids_rebind);
        test("device-policy-v2", device_policy);
        test("ipv4-nat", nat_test);
        test("routed-nat", routed_nat);
        test("vxlan-isolation", vxlan_test);
        test("tenant-links", tenant_test);
    }
    if (!strcmp(PROFILE, "ct11set") || service_stack()) {
        test("ipset-lifecycle", ipset_test);
        test("ipset-traffic", set_traffic);
    }
    if (ipvs_enabled())
        test("ipvs-services", ipvs_test);
    if (vlan_enabled())
        test("bridge-vlan", vlan_test);
    if (!strcmp(PROFILE, "ct11svc") || !strcmp(PROFILE, "ct11tail") || !strcmp(PROFILE, "ct11priv") || !strcmp(PROFILE, "ct11fit") || frame_stack())
        test("bridge-queue", queue_test);
    test("isolated-bridge", network);
    if (!strcmp(PROFILE, "ct11gki") || !strcmp(PROFILE, "ct11oki"))
        test("android-frame-v1", android_frame);
    printf("PLK_DONE %s failures=%d\n", PROFILE, failures);
    sync();
    reboot(RB_POWER_OFF);
    return 1;
}
