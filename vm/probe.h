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
