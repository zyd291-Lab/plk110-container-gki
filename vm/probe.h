// SPDX-License-Identifier: GPL-2.0
#pragma once
#include <stdbool.h>
#include <stdio.h>
#include <errno.h>
#include <string.h>
#define CHECK(expr) do { if (!(expr)) { \
    fprintf(stderr, "PLK_ERROR %s:%d %s [%s]\n", __func__, __LINE__, #expr, strerror(errno)); \
    return 1; } } while (0)
int bridge_test(bool bridge, bool physdev);
int ipset_test(void);
int nat_test(void);
int queue_test(void);
int vlan_test(void);
int ipvs_test(void);

static inline bool ipvs_enabled(void)
{
    return !strcmp(PROFILE, "ct11ipvs") || !strcmp(PROFILE, "ct11edge");
}

static inline bool vlan_enabled(void)
{
    return !strcmp(PROFILE, "ct11vlan") || !strcmp(PROFILE, "ct11edge");
}

static inline bool frame_stack(void)
{
    return !strcmp(PROFILE, "ct11frame") || !strcmp(PROFILE, "ct11gki") || !strcmp(PROFILE, "ct11oki");
}

static inline bool service_stack(void)
{
    return !strcmp(PROFILE, "ct11svc") || !strcmp(PROFILE, "ct11tail") || !strcmp(PROFILE, "ct11priv") || !strcmp(PROFILE, "ct11fit") || frame_stack() || ipvs_enabled() || vlan_enabled();
}
int set_traffic(void);
int routed_nat(void);
int vxlan_test(void);
int tenant_test(void);
