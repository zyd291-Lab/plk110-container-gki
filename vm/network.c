// SPDX-License-Identifier: GPL-2.0
// Guest-only: two private netns endpoints, two veth pairs, one software bridge.
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <net/if.h>
#include <netinet/in.h>
#include <linux/netfilter_ipv4/ip_tables.h>
#include <linux/rtnetlink.h>
#include <linux/veth.h>
#include <sched.h>
#include <stdlib.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>
#include "probe.h"

struct request {
    struct nlmsghdr hdr;
    struct ifinfomsg link;
    char body[1024];
};

static void *append(struct request *r, const void *data, size_t len)
{
    size_t at = NLMSG_ALIGN(r->hdr.nlmsg_len);
    if (at + len > sizeof(*r))
        abort();
    r->hdr.nlmsg_len = at + len;
    return memcpy((char *)r + at, data, len);
}

static struct rtattr *attr(struct request *r, int type, const void *data, size_t len)
{
    struct rtattr header = {.rta_type = type, .rta_len = RTA_LENGTH(len)};
    struct rtattr *p = append(r, &header, sizeof(header));
    if (len)
        append(r, data, len);
    return p;
}

static void finish(struct request *r, struct rtattr *p)
{
    p->rta_len = (char *)r + r->hdr.nlmsg_len - (char *)p;
}

static int submit(struct request *r)
{
    int fd = socket(AF_NETLINK, SOCK_RAW, NETLINK_ROUTE);
    CHECK(fd >= 0);
    struct sockaddr_nl addr = {.nl_family = AF_NETLINK};
    r->hdr.nlmsg_flags |= NLM_F_ACK | NLM_F_REQUEST;
    r->hdr.nlmsg_type = RTM_NEWLINK;
    r->hdr.nlmsg_seq = 1;
    CHECK(sendto(fd, r, r->hdr.nlmsg_len, 0, (void *)&addr, sizeof(addr)) == r->hdr.nlmsg_len);
    struct { struct nlmsghdr hdr; struct nlmsgerr ack; } reply;
    CHECK(recv(fd, &reply, sizeof(reply), 0) == (ssize_t)sizeof(reply));
    CHECK(reply.hdr.nlmsg_type == NLMSG_ERROR && reply.hdr.nlmsg_seq == 1);
    close(fd);
    if (reply.ack.error) {
        errno = -reply.ack.error;
        perror("RTM_NEWLINK");
        return 1;
    }
    return 0;
}

static int create_link(const char *name, const char *peer)
{
    struct request r = {.hdr.nlmsg_len = NLMSG_LENGTH(sizeof(r.link)),
                        .hdr.nlmsg_flags = NLM_F_CREATE | NLM_F_EXCL};
    const char *kind = peer ? "veth" : "bridge";
    attr(&r, IFLA_IFNAME, name, strlen(name)+1);
    struct rtattr *info = attr(&r, IFLA_LINKINFO, NULL, 0);
    attr(&r, IFLA_INFO_KIND, kind, strlen(kind)+1);
    if (peer) {
        struct rtattr *data = attr(&r, IFLA_INFO_DATA, NULL, 0);
        struct ifinfomsg msg = {0};
        struct rtattr *endpoint = attr(&r, VETH_INFO_PEER, &msg, sizeof(msg));
        attr(&r, IFLA_IFNAME, peer, strlen(peer)+1);
        finish(&r, endpoint);
        finish(&r, data);
    }
    finish(&r, info);
    return submit(&r);
}

static int configure_link(const char *name, int type, int value)
{
    struct request r = {.hdr.nlmsg_len = NLMSG_LENGTH(sizeof(r.link))};
    r.link.ifi_index = if_nametoindex(name);
    CHECK(r.link.ifi_index > 0);
    if (type)
        attr(&r, type, &value, sizeof(value));
    else
        r.link.ifi_flags = r.link.ifi_change = IFF_UP;
    return submit(&r);
}

static struct sockaddr_in address(int host)
{
    return (struct sockaddr_in){ .sin_family = AF_INET, .sin_port = htons(17661),
        .sin_addr.s_addr = htonl(0xc0000200u + host) };
}

static int endpoint(const char *port, const char *peer, int host, int hub, int *udp)
{
    CHECK(!create_link(port, peer));
    CHECK(!configure_link(port, IFLA_MASTER, if_nametoindex("lab0")));
    CHECK(!configure_link(port, 0, 0));
    CHECK(!unshare(CLONE_NEWNET));
    int ns = open("/proc/self/ns/net", O_RDONLY | O_CLOEXEC);
    CHECK(ns >= 0 && !setns(hub, CLONE_NEWNET));
    CHECK(!configure_link(peer, IFLA_NET_NS_FD, ns));
    CHECK(!setns(ns, CLONE_NEWNET));
    *udp = socket(AF_INET, SOCK_DGRAM, 0);
    CHECK(*udp >= 0);
    struct ifreq req = {0};
    snprintf(req.ifr_name, sizeof(req.ifr_name), "%s", peer);
    struct sockaddr_in ip = address(host), mask = {.sin_family=AF_INET, .sin_addr.s_addr=htonl(0xffffff00u)};
    memcpy(&req.ifr_addr, &ip, sizeof(ip));
    CHECK(!ioctl(*udp, SIOCSIFADDR, &req));
    memcpy(&req.ifr_netmask, &mask, sizeof(mask));
    CHECK(!ioctl(*udp, SIOCSIFNETMASK, &req));
    CHECK(!configure_link(peer, 0, 0));
    CHECK(!bind(*udp, (void *)&ip, sizeof(ip)));
    struct timeval timeout = {.tv_sec = 2};
    CHECK(!setsockopt(*udp, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout)));
    CHECK(!setns(hub, CLONE_NEWNET));
    close(ns);
    return 0;
}

static int forward_count(int fd, unsigned long long *count)
{
    struct ipt_getinfo info = {.name = "filter"};
    socklen_t len = sizeof(info);
    CHECK(!getsockopt(fd, IPPROTO_IP, IPT_SO_GET_INFO, &info, &len));
    unsigned off = info.underflow[NF_INET_FORWARD];
    CHECK((info.valid_hooks & (1u << NF_INET_FORWARD)) && info.size <= 65536);
    CHECK(off <= info.size && sizeof(struct ipt_entry) <= info.size - off);
    len = sizeof(struct ipt_get_entries) + info.size;
    struct ipt_get_entries *entries = calloc(1, len);
    CHECK(entries);
    strcpy(entries->name, "filter");
    entries->size = info.size;
    CHECK(!getsockopt(fd, IPPROTO_IP, IPT_SO_GET_ENTRIES, entries, &len));
    const struct ipt_entry *entry = (const void *)((char *)entries->entrytable + off);
    *count = entry->counters.pcnt;
    free(entries);
    return 0;
}

static int cycle(bool filtering, bool physdev, int round)
{
    CHECK(!unshare(CLONE_NEWNET));
    int hub = open("/proc/self/ns/net", O_RDONLY | O_CLOEXEC);
    CHECK(hub >= 0 && !create_link("lab0", NULL));
    CHECK(!configure_link("lab0", 0, 0));
    int left, right;
    CHECK(!endpoint("port1", "left", 1, hub, &left));
    CHECK(!endpoint("port2", "right", 2, hub, &right));
    const char *path = "/proc/sys/net/bridge/bridge-nf-call-iptables";
    if (filtering) {
        int f = open(path, O_WRONLY);
        CHECK(f >= 0 && write(f, "1\n", 2) == 2 && !close(f));
    } else {
        CHECK(access(path, F_OK) < 0 && errno == ENOENT);
    }
    FILE *matches = fopen("/proc/net/ip_tables_matches", "r");
    CHECK(matches);
    char line[128];
    bool found = false;
    while (fgets(line, sizeof(line), matches))
        found |= !strcmp(line, "physdev\n");
    fclose(matches);
    CHECK(found == physdev);
    int fd = socket(AF_INET, SOCK_RAW, IPPROTO_RAW);
    CHECK(fd >= 0);
    unsigned long long before, after;
    CHECK(!forward_count(fd, &before));
    usleep(250000);
    for (int i = 0; i < 32; i++) {
        struct sockaddr_in dst = address(i%2 ? 1 : 2);
        int sender = i%2 ? right : left, receiver = i%2 ? left : right;
        int msg = round * 1000 + i, reply = -1;
        CHECK(sendto(sender, &msg, sizeof(msg), 0, (void *)&dst, sizeof(dst)) == sizeof(msg));
        CHECK(recv(receiver, &reply, sizeof(reply), 0) == sizeof(reply) && reply == msg);
    }
    CHECK(!forward_count(fd, &after));
    printf("PLK_NET cycle=%d udp=32 forwarded=%llu physdev_registered=%d\n",
           round, after-before, found);
    CHECK(filtering ? after >= before + 32 : after == before);
    close(left); close(right); close(fd); close(hub);
    return 0;
}

int bridge_test(bool filtering, bool physdev)
{
    for (int i = 0; i < 4; i++)
        CHECK(!cycle(filtering, physdev, i));
    return 0;
}
