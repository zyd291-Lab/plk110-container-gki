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
#include <linux/ipv6.h>
#include <linux/netfilter/xt_physdev.h>
#include <linux/netfilter/xt_recent.h>
#include <linux/netfilter/nf_nat.h>
#include <linux/netfilter/nfnetlink.h>
#include <linux/netfilter/ipset/ip_set.h>
#include <sys/mount.h>
#include <linux/netfilter/xt_set.h>
#include <linux/netfilter/xt_NFQUEUE.h>
#include <linux/netfilter/nfnetlink_queue.h>
#include <linux/route.h>
#include <linux/sockios.h>
#include <poll.h>
#include <linux/ip_vs.h>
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

static struct sockaddr_in6 address6(int host)
{
    struct sockaddr_in6 ip = {.sin6_family = AF_INET6, .sin6_port = htons(17662)};
    if (inet_pton(AF_INET6, "2001:db8:1::", &ip.sin6_addr) != 1)
        abort();
    ip.sin6_addr.s6_addr[15] = host;
    return ip;
}

static int setup6(const char *peer, int host, int *fd)
{
    *fd = socket(AF_INET6, SOCK_DGRAM, 0);
    CHECK(*fd >= 0);
    struct sockaddr_in6 ip = address6(host);
    struct in6_ifreq req = {.ifr6_addr = ip.sin6_addr, .ifr6_prefixlen = 64,
                            .ifr6_ifindex = if_nametoindex(peer)};
    CHECK(req.ifr6_ifindex > 0 && !ioctl(*fd, SIOCSIFADDR, &req));
    // Address assignment can return before duplicate address detection.
    for (int n = 0; bind(*fd, (void *)&ip, sizeof(ip)); n++) {
        CHECK(errno == EADDRNOTAVAIL && n < 150);
        usleep(20000);
    }
    struct timeval timeout = {.tv_sec = 2};
    CHECK(!setsockopt(*fd, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout)));
    return 0;
}

static int datagrams(int left, int right, int left6, int right6, int round)
{
    unsigned char tx[4096], rx[4096];
    for (int i = 0; i < 2; i++) {
        int a = i ? right : left, b = i ? left : right;
        int a6 = i ? right6 : left6, b6 = i ? left6 : right6;
        struct sockaddr_in dst = address(i ? 1 : 2);
        struct sockaddr_in6 dst6 = address6(i ? 1 : 2);
        for (size_t j = 0; j < sizeof(tx); j++)
            tx[j] = j * 13 + i + 2 * round;
        CHECK(sendto(a6, tx, 1232, 0, (void *)&dst6, sizeof(dst6)) == 1232);
        CHECK(recv(b6, rx, sizeof(rx), 0) == 1232 && !memcmp(tx, rx, 1232));
        int mode = IP_PMTUDISC_DO;
        CHECK(!setsockopt(a, IPPROTO_IP, IP_MTU_DISCOVER, &mode, sizeof(mode)));
        CHECK(sendto(a, tx, sizeof(tx), 0, (void *)&dst, sizeof(dst)) < 0 && errno == EMSGSIZE);
        mode = IP_PMTUDISC_DONT;
        CHECK(!setsockopt(a, IPPROTO_IP, IP_MTU_DISCOVER, &mode, sizeof(mode)));
        CHECK(sendto(a, tx, sizeof(tx), 0, (void *)&dst, sizeof(dst)) == sizeof(tx));
        CHECK(recv(b, rx, sizeof(rx), 0) == sizeof(rx) && !memcmp(tx, rx, sizeof(tx)));
    }
    printf("PLK_MTU cycle=%d ipv6=2 df_rejected=2 ipv4_reassembled=2\n", round);
    return 0;
}

static int endpoint(const char *port, const char *peer, int host, int hub, int *udp, int *udp6)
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
    if (udp6)
        CHECK(!setup6(peer, host, udp6));
    CHECK(!bind(*udp, (void *)&ip, sizeof(ip)));
    struct timeval timeout = {.tv_sec = 2};
    CHECK(!setsockopt(*udp, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout)));
    CHECK(!setns(hub, CLONE_NEWNET));
    close(ns);
    return 0;
}

static int forward_count(int fd, unsigned long long *count, bool first)
{
    struct ipt_getinfo info = {.name = "filter"};
    socklen_t len = sizeof(info);
    CHECK(!getsockopt(fd, IPPROTO_IP, IPT_SO_GET_INFO, &info, &len));
    unsigned off = first ? info.hook_entry[NF_INET_FORWARD] : info.underflow[NF_INET_FORWARD];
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

static bool has_recent(void)
{
    return !strcmp(PROFILE, "ct11recent") || service_stack();
}

// Use the ipset netlink API in a private namespace. A negative test must
// return the exact not-in-set code, never a generic protocol error.
static int set_command(int fd, int cmd, const char *type, int host, int expected)
{
    struct request r = {.hdr = {.nlmsg_len = NLMSG_LENGTH(sizeof(struct nfgenmsg)),
                              .nlmsg_flags = NLM_F_REQUEST | NLM_F_ACK | NLM_F_EXCL,
                              .nlmsg_type = (NFNL_SUBSYS_IPSET << 8) | cmd, .nlmsg_seq = cmd}};
    struct nfgenmsg gen = {.nfgen_family = AF_INET, .version = NFNETLINK_V0};
    memcpy(NLMSG_DATA(&r.hdr), &gen, sizeof(gen));
    unsigned char protocol = IPSET_PROTOCOL, family = AF_INET, rev = 0;
    attr(&r, IPSET_ATTR_PROTOCOL, &protocol, 1);
    attr(&r, IPSET_ATTR_SETNAME, "lab", 4);
    if (cmd == IPSET_CMD_CREATE) {
        attr(&r, IPSET_ATTR_TYPENAME, type, strlen(type) + 1);
        attr(&r, IPSET_ATTR_REVISION, &rev, 1);
        attr(&r, IPSET_ATTR_FAMILY, &family, 1);
    }
    if (host) {
        struct rtattr *data = attr(&r, IPSET_ATTR_DATA | NLA_F_NESTED, NULL, 0);
        struct rtattr *ip = attr(&r, IPSET_ATTR_IP | NLA_F_NESTED, NULL, 0);
        struct in_addr addr = address(host).sin_addr;
        attr(&r, IPSET_ATTR_IPADDR_IPV4 | NLA_F_NET_BYTEORDER, &addr, sizeof(addr));
        finish(&r, ip);
        finish(&r, data);
    }
    struct sockaddr_nl kernel = {.nl_family = AF_NETLINK};
    CHECK(sendto(fd, &r, r.hdr.nlmsg_len, 0, (void *)&kernel, sizeof(kernel)) == r.hdr.nlmsg_len);
    struct { struct nlmsghdr hdr; struct nlmsgerr ack; } reply;
    CHECK(recv(fd, &reply, sizeof(reply), 0) == sizeof(reply));
    CHECK(reply.hdr.nlmsg_type == NLMSG_ERROR && reply.hdr.nlmsg_seq == r.hdr.nlmsg_seq);
    if (reply.ack.error != expected)
        fprintf(stderr, "PLK_ERROR ipset type=%s cmd=%d error=%d expected=%d\n",
                type, cmd, reply.ack.error, expected);
    CHECK(reply.ack.error == expected);
    return 0;
}

int ipset_test(void)
{
    CHECK(!unshare(CLONE_NEWNET));
    int fd = socket(AF_NETLINK, SOCK_RAW, NETLINK_NETFILTER);
    CHECK(fd >= 0);
    const char *types[] = {"hash:ip", "hash:net", "hash:ip,port", "hash:net,port"};
    for (int i = 0; i < 4; i++) {
        CHECK(!set_command(fd, IPSET_CMD_CREATE, types[i], 0, 0));
        if (!i) {
            CHECK(!set_command(fd, IPSET_CMD_ADD, types[i], 1, 0));
            CHECK(!set_command(fd, IPSET_CMD_TEST, types[i], 1, 0));
            CHECK(!set_command(fd, IPSET_CMD_TEST, types[i], 2, -IPSET_ERR_EXIST));
            CHECK(!set_command(fd, IPSET_CMD_DEL, types[i], 1, 0));
            CHECK(!set_command(fd, IPSET_CMD_TEST, types[i], 1, -IPSET_ERR_EXIST));
        }
        CHECK(!set_command(fd, IPSET_CMD_DESTROY, types[i], 0, 0));
    }
    close(fd);
    return 0;
}

// Insert a rule before the default policy in a pristine guest table.
static int insert_rule(int fd, const char *name, unsigned hook, unsigned extra,
                       struct ipt_replace **out)
{
    struct ipt_getinfo info = {0};
    snprintf(info.name, sizeof(info.name), "%s", name);
    socklen_t len = sizeof(info);
    CHECK(!getsockopt(fd, IPPROTO_IP, IPT_SO_GET_INFO, &info, &len));
    CHECK(hook < NF_INET_NUMHOOKS && (info.valid_hooks & (1u << hook)));
    CHECK(info.num_entries == 1u + (unsigned)__builtin_popcount(info.valid_hooks));
    unsigned off = info.hook_entry[hook];
    CHECK(info.size <= 65536 && off < info.size);
    CHECK(off == info.underflow[hook]);
    len = sizeof(struct ipt_get_entries) + info.size;
    struct ipt_get_entries *old = calloc(1, len);
    CHECK(old);
    strcpy(old->name, info.name);
    old->size = info.size;
    CHECK(!getsockopt(fd, IPPROTO_IP, IPT_SO_GET_ENTRIES, old, &len));

    struct ipt_replace *table = calloc(1, sizeof(*table) + info.size + extra);

    CHECK(table);
    strcpy(table->name, info.name);
    table->valid_hooks = info.valid_hooks;
    table->num_entries = info.num_entries + 1;
    table->size = info.size + extra;
    table->num_counters = info.num_entries;

    for (int i = 0; i < NF_INET_NUMHOOKS; i++) {
        table->hook_entry[i] = info.hook_entry[i] + (info.hook_entry[i] > off ? extra : 0);
        table->underflow[i] = info.underflow[i] + (info.underflow[i] >= off ? extra : 0);
    }
    char *base = (char *)table->entries;
    memcpy(base, old->entrytable, off);
    memcpy(base + off + extra, (char *)old->entrytable + off, info.size - off);
    free(old);
    *out = table;
    return 0;
}

static int commit_rule(int fd, struct ipt_replace *table)
{
    struct xt_counters counters[NF_INET_NUMHOOKS + 1] = {0};
    CHECK(table->num_counters <= NF_INET_NUMHOOKS + 1);
    table->counters = counters;
    CHECK(!setsockopt(fd, IPPROTO_IP, IPT_SO_SET_REPLACE, table, sizeof(*table) + table->size));
    free(table);
    return 0;
}

// Insert one UDP DROP rule into the fresh guest namespace. For PHYSDEV
// match just the bridge ports, so IP address matching cannot mask a miss.
static int install_drop(int fd, bool physdev, int src)
{
    unsigned match = physdev ? XT_ALIGN(sizeof(struct xt_entry_match) +
                                       sizeof(struct xt_physdev_info)) : 0;
    unsigned recent = has_recent() ? XT_ALIGN(sizeof(struct xt_entry_match) +
                                              sizeof(struct xt_recent_mtinfo)) : 0;
    unsigned extra = recent + sizeof(struct ipt_entry) + match + XT_ALIGN(sizeof(struct xt_standard_target));
    struct ipt_replace *table;
    CHECK(!insert_rule(fd, "filter", NF_INET_FORWARD, extra, &table));
    char *base = (char *)table->entries;
    unsigned off = table->hook_entry[NF_INET_FORWARD];
    struct ipt_entry *rule = (void *)(base + off);
    rule->ip.proto = IPPROTO_UDP;
    rule->target_offset = sizeof(*rule) + match + recent;
    rule->next_offset = extra;
    if (physdev) {
        struct xt_entry_match *m = (void *)rule->elems;
        m->u.user.match_size = match;
        strcpy(m->u.user.name, "physdev");
        struct xt_physdev_info *p = (void *)m->data;
        p->bitmask = XT_PHYSDEV_OP_IN | XT_PHYSDEV_OP_OUT | XT_PHYSDEV_OP_BRIDGED;
        strcpy(p->physindev, src == 1 ? "port1" : "port2");
        strcpy(p->physoutdev, src == 1 ? "port2" : "port1");
        memset(p->in_mask, 0xff, strlen(p->physindev) + 1);
        memset(p->out_mask, 0xff, strlen(p->physoutdev) + 1);
    } else {
        rule->ip.src = address(src).sin_addr;
        rule->ip.dst = address(3 - src).sin_addr;
        rule->ip.smsk.s_addr = rule->ip.dmsk.s_addr = htonl(0xffffffffu);
    }
    if (recent) {
        struct xt_entry_match *m = (void *)(rule->elems + match);
        m->u.user.match_size = recent;
        strcpy(m->u.user.name, "recent");
        struct xt_recent_mtinfo *p = (void *)m->data;
        strcpy(p->name, "plk");
        p->check_set = XT_RECENT_SET;
        p->side = XT_RECENT_SOURCE;
    }
    struct xt_standard_target *t = (void *)((char *)rule + rule->target_offset);
    t->target.u.user.target_size = XT_ALIGN(sizeof(*t));
    t->verdict = -NF_DROP - 1;
    return commit_rule(fd, table);
}

// Exercise local IPv4 NAT inside a new, loopback-only namespace. Check the
// original tuple on the return path and a non-matching destination too.
int nat_test(void)
{
    CHECK(!unshare(CLONE_NEWNET));
    CHECK(!configure_link("lo", 0, 0));
    int fd = socket(AF_INET, SOCK_RAW, IPPROTO_RAW);
    CHECK(fd >= 0);
    unsigned target = XT_ALIGN(sizeof(struct xt_entry_target) +
                               sizeof(struct nf_nat_ipv4_multi_range_compat));
    struct ipt_replace *table;
    CHECK(!insert_rule(fd, "nat", NF_INET_LOCAL_OUT, sizeof(struct ipt_entry) + target, &table));
    struct ipt_entry *rule = (void *)((char *)table->entries + table->hook_entry[NF_INET_LOCAL_OUT]);
    rule->ip.proto = IPPROTO_UDP;
    rule->ip.dst.s_addr = htonl(0x7f000002u);
    rule->ip.dmsk.s_addr = htonl(0xffffffffu);
    rule->target_offset = sizeof(*rule);
    rule->next_offset = sizeof(*rule) + target;
    struct xt_entry_target *t = (void *)rule->elems;
    t->u.user.target_size = target;
    strcpy(t->u.user.name, "REDIRECT");
    struct nf_nat_ipv4_multi_range_compat *mr = (void *)t->data;
    mr->rangesize = 1;
    mr->range[0].flags = NF_NAT_RANGE_PROTO_SPECIFIED;
    mr->range[0].min.udp.port = mr->range[0].max.udp.port = htons(17662);
    CHECK(!commit_rule(fd, table));
    close(fd);
    for (int i = 0; i < 2; i++) {
        int client = socket(AF_INET, SOCK_DGRAM, 0), server = socket(AF_INET, SOCK_DGRAM, 0);
        CHECK(client >= 0 && server >= 0);
        struct timeval timeout = {.tv_sec = 2};
        CHECK(!setsockopt(client, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout)));
        CHECK(!setsockopt(server, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout)));
        struct sockaddr_in dest = {.sin_family = AF_INET, .sin_port = htons(17661),
                                   .sin_addr.s_addr = htonl(i ? INADDR_LOOPBACK : 0x7f000002u)};
        struct sockaddr_in local = {.sin_family = AF_INET, .sin_port = htons(i ? 17661 : 17662),
                                    .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
        CHECK(!bind(server, (void *)&local, sizeof(local)));
        CHECK(!connect(client, (void *)&dest, sizeof(dest)));
        for (int n = 0; n < 3; n++) {
            int msg = n + 10 * i, reply = -1;
            struct sockaddr_in peer;
            socklen_t len = sizeof(peer);
            CHECK(send(client, &msg, sizeof(msg), 0) == sizeof(msg));
            CHECK(recvfrom(server, &reply, sizeof(reply), 0, (void *)&peer, &len) == sizeof(reply));
            CHECK(reply == msg);
            reply++;
            CHECK(sendto(server, &reply, sizeof(reply), 0, (void *)&peer, len) == sizeof(reply));
            CHECK(recvfrom(client, &reply, sizeof(reply), 0, (void *)&peer, &len) == sizeof(reply));
            CHECK(reply == msg + 1 && peer.sin_addr.s_addr == dest.sin_addr.s_addr &&
                  peer.sin_port == dest.sin_port);
        }
        close(server); close(client);
    }
    return 0;
}

static int direction_test(int fd, int left, int right, bool filtering, bool physdev, int round)
{
    int src = 1 + round % 2;
    CHECK(!install_drop(fd, physdev, src));
    for (int i = 0; i < 2; i++) {
        int from = i ? 3 - src : src;
        int sender = from == 1 ? left : right, receiver = from == 1 ? right : left;
        struct sockaddr_in dst = address(3 - from);
        int msg = 5000 + 2 * round + i, reply = -1;
        CHECK(sendto(sender, &msg, sizeof(msg), 0, (void *)&dst, sizeof(dst)) == sizeof(msg));
        if (!i && filtering) {
            struct pollfd pfd = {.fd = receiver, .events = POLLIN};
            CHECK(poll(&pfd, 1, 200) == 0);
        } else {
            CHECK(recv(receiver, &reply, sizeof(reply), 0) == sizeof(reply) && reply == msg);
        }
    }
    unsigned long long hits, accepted;
    CHECK(!forward_count(fd, &hits, true) && !forward_count(fd, &accepted, false));
    CHECK(hits == filtering && accepted == filtering);
    if (has_recent()) {
        FILE *list = fopen("/proc/net/xt_recent/plk", "r");
        char line[1024], needle[48];
        snprintf(needle, sizeof(needle), "src=192.0.2.%d ", src);
        CHECK(list && fgets(line, sizeof(line), list) && strstr(line, needle));
        CHECK(!fgets(line, sizeof(line), list) && feof(list));
        fclose(list);
        printf("PLK_RECENT cycle=%d src=%d entries=1\n", round, src);
    }
    printf("PLK_RULE cycle=%d src=%d match=%s drops=%llu accepted=%llu delivered=%d\n",
           round, src, physdev ? "physdev" : "ipv4", hits, accepted, filtering ? 1 : 2);
    return 0;
}

// Private bridge only. Check the physical ports retained in nf_queue_entry
// while each packet waits for an explicit userspace decision.
static int queue_message(int fd, unsigned seq, uint32_t id, bool accept)
{
    int cmd = seq == 1 ? NFQNL_MSG_CONFIG : NFQNL_MSG_VERDICT;
    struct request r = {.hdr = {.nlmsg_len = NLMSG_LENGTH(sizeof(struct nfgenmsg)),
                              .nlmsg_flags = NLM_F_REQUEST | NLM_F_ACK,
                              .nlmsg_type = (NFNL_SUBSYS_QUEUE << 8) | cmd, .nlmsg_seq = seq}};
    struct nfgenmsg gen = {.nfgen_family = AF_UNSPEC, .res_id = htons(17)};
    memcpy(NLMSG_DATA(&r.hdr), &gen, sizeof(gen));
    if (seq == 1) {
        struct nfqnl_msg_config_cmd bind = {.command = NFQNL_CFG_CMD_BIND, .pf = htons(AF_INET)};
        struct nfqnl_msg_config_params mode = {.copy_mode = NFQNL_COPY_META};
        attr(&r, NFQA_CFG_CMD, &bind, sizeof(bind));
        attr(&r, NFQA_CFG_PARAMS, &mode, sizeof(mode));
    } else {
        struct nfqnl_msg_verdict_hdr v = {.id = id, .verdict = htonl(accept ? NF_ACCEPT : NF_DROP)};
        attr(&r, NFQA_VERDICT_HDR, &v, sizeof(v));
    }
    struct sockaddr_nl kernel = {.nl_family = AF_NETLINK};
    CHECK(sendto(fd, &r, r.hdr.nlmsg_len, 0, (void *)&kernel, sizeof(kernel)) == r.hdr.nlmsg_len);
    struct { struct nlmsghdr hdr; struct nlmsgerr ack; } reply;
    CHECK(recv(fd, &reply, sizeof(reply), 0) == sizeof(reply));
    CHECK(reply.hdr.nlmsg_type == NLMSG_ERROR && reply.hdr.nlmsg_seq == seq && !reply.ack.error);
    return 0;
}

static int queue_packet(int fd, int src, uint32_t *id)
{
    struct request r;
    int n = recv(fd, &r, sizeof(r), MSG_TRUNC);
    CHECK(n > 0 && (size_t)n <= sizeof(r) && NLMSG_OK(&r.hdr, n));
    CHECK(r.hdr.nlmsg_type == ((NFNL_SUBSYS_QUEUE << 8) | NFQNL_MSG_PACKET));
    struct nfgenmsg *gen = NLMSG_DATA(&r.hdr);
    CHECK(r.hdr.nlmsg_len >= NLMSG_LENGTH(sizeof(*gen)));
    CHECK(gen->nfgen_family == AF_INET && gen->res_id == htons(17));
    int left = r.hdr.nlmsg_len - NLMSG_LENGTH(sizeof(*gen));
    uint32_t in = 0, out = 0;
    bool seen = false;
    for (struct rtattr *a = (void *)(gen + 1); RTA_OK(a, left); a = RTA_NEXT(a, left)) {
        if (a->rta_type == NFQA_PACKET_HDR) {
            struct nfqnl_msg_packet_hdr pkt;
            CHECK(!seen && RTA_PAYLOAD(a) == sizeof(pkt));
            memcpy(&pkt, RTA_DATA(a), sizeof(pkt));
            CHECK(pkt.hook == NF_INET_FORWARD);
            *id = pkt.packet_id;
            seen = true;
        } else if (a->rta_type == NFQA_IFINDEX_PHYSINDEV || a->rta_type == NFQA_IFINDEX_PHYSOUTDEV) {
            uint32_t *port = a->rta_type == NFQA_IFINDEX_PHYSINDEV ? &in : &out;
            CHECK(!*port && RTA_PAYLOAD(a) == sizeof(*port));
            memcpy(port, RTA_DATA(a), sizeof(*port));
        }
    }
    CHECK(!left && seen && in && out && in != out);
    CHECK(ntohl(in) == if_nametoindex(src == 1 ? "port1" : "port2"));
    CHECK(ntohl(out) == if_nametoindex(src == 1 ? "port2" : "port1"));
    return 0;
}

int queue_test(void)
{
    CHECK(!unshare(CLONE_NEWNET));
    int hub = open("/proc/self/ns/net", O_RDONLY | O_CLOEXEC);
    CHECK(hub >= 0 && !create_link("lab0", NULL) && !configure_link("lab0", 0, 0));
    int left, right, left6, right6;
    CHECK(!endpoint("port1", "left", 1, hub, &left, &left6));
    CHECK(!endpoint("port2", "right", 2, hub, &right, &right6));
    int f = open("/proc/sys/net/bridge/bridge-nf-call-iptables", O_WRONLY);
    CHECK(f >= 0 && write(f, "1\n", 2) == 2 && !close(f));
    int fd = socket(AF_NETLINK, SOCK_RAW, NETLINK_NETFILTER);
    struct timeval timeout = {.tv_sec = 3};
    CHECK(fd >= 0 && !setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout)));
    CHECK(!queue_message(fd, 1, 0, false));
    int ctl = socket(AF_INET, SOCK_RAW, IPPROTO_RAW);
    unsigned len = XT_ALIGN(sizeof(struct xt_entry_target) + sizeof(struct xt_NFQ_info));
    struct ipt_replace *table;
    CHECK(ctl >= 0 && !insert_rule(ctl, "filter", NF_INET_FORWARD, sizeof(struct ipt_entry)+len, &table));
    struct ipt_entry *rule = (void *)((char *)table->entries + table->hook_entry[NF_INET_FORWARD]);
    rule->ip.proto = IPPROTO_UDP;
    rule->target_offset = sizeof(*rule);
    rule->next_offset = sizeof(*rule)+len;
    struct xt_entry_target *t = (void *)rule->elems;
    t->u.user.target_size = len;
    strcpy(t->u.user.name, "NFQUEUE");
    ((struct xt_NFQ_info *)t->data)->queuenum = 17;
    CHECK(!commit_rule(ctl, table));
    usleep(250000);
    for (int i = 0; i < 4; i++) {
        int src = 1 + (i / 2);
        int tx = src == 1 ? left : right, rx = src == 1 ? right : left;
        struct sockaddr_in dst = address(3 - src);
        int msg = 901 + i, echo = 0;
        uint32_t id = 0;
        CHECK(sendto(tx, &msg, sizeof(msg), 0, (void *)&dst, sizeof(dst)) == sizeof(msg));
        CHECK(!queue_packet(fd, src, &id));
        struct pollfd p = {.fd = rx, .events = POLLIN};
        CHECK(poll(&p, 1, 0) == 0);
        CHECK(!queue_message(fd, i+2, id, i % 2));
        if (i % 2)
            CHECK(recv(rx, &echo, sizeof(echo), 0) == sizeof(echo) && echo == msg);
        else
            CHECK(poll(&p, 1, 150) == 0);
    }
    unsigned long long hits;
    CHECK(!forward_count(ctl, &hits, true) && hits == 4);
    close(fd); close(ctl); close(left); close(right); close(left6); close(right6); close(hub);
    puts("PLK_QUEUE held=4 physical_pairs=4 dropped=2 reinjected=2");
    return 0;
}

static int cycle(bool filtering, bool physdev, int round)
{
    CHECK(!unshare(CLONE_NEWNET));
    int hub = open("/proc/self/ns/net", O_RDONLY | O_CLOEXEC);
    CHECK(hub >= 0 && !create_link("lab0", NULL));
    CHECK(!configure_link("lab0", 0, 0));
    int left, right, left6, right6;
    CHECK(!endpoint("port1", "left", 1, hub, &left, &left6));
    CHECK(!endpoint("port2", "right", 2, hub, &right, &right6));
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
    bool found = false, set_match = false;
    while (fgets(line, sizeof(line), matches)) {
        found |= !strcmp(line, "physdev\n");
        set_match |= !strcmp(line, "set\n");
    }
    CHECK(set_match == (!strcmp(PROFILE, "ct11set") || service_stack()));
    fclose(matches);
    CHECK(found == physdev);
    int fd = socket(AF_INET, SOCK_RAW, IPPROTO_RAW);
    CHECK(fd >= 0);
    unsigned long long before, after;
    CHECK(!forward_count(fd, &before, false));
    usleep(250000);
    for (int i = 0; i < 32; i++) {
        struct sockaddr_in dst = address(i%2 ? 1 : 2);
        int sender = i%2 ? right : left, receiver = i%2 ? left : right;
        int msg = round * 1000 + i, reply = -1;
        CHECK(sendto(sender, &msg, sizeof(msg), 0, (void *)&dst, sizeof(dst)) == sizeof(msg));
        CHECK(recv(receiver, &reply, sizeof(reply), 0) == sizeof(reply) && reply == msg);
    }
    CHECK(!forward_count(fd, &after, false));
    printf("PLK_NET cycle=%d udp=32 forwarded=%llu physdev_registered=%d\n",
           round, after-before, found);
    CHECK(filtering ? after >= before + 32 : after == before);
    CHECK(!datagrams(left, right, left6, right6, round));
    close(left6); close(right6);
    CHECK(!direction_test(fd, left, right, filtering, physdev, round));
    close(left); close(right); close(fd); close(hub);
    return 0;
}

int bridge_test(bool filtering, bool physdev)
{
    for (int i = 0; i < 4; i++)
        CHECK(!cycle(filtering, physdev, i));
    return 0;
}

// Verify both protocol handlers and the RR scheduler in a fresh namespace.
int ipvs_test(void)
{
    CHECK(!unshare(CLONE_NEWNET));
    // A fresh netns can lack RT_TABLE_LOCAL. Bring up loopback before
    // ip_vs_new_dest checks the backend with inet_addr_type().
    CHECK(!configure_link("lo", 0, 0));
    int fd = socket(AF_INET, SOCK_RAW, IPPROTO_RAW);
    CHECK(fd >= 0);
    struct ip_vs_getinfo info;
    socklen_t len = sizeof(info);
    CHECK(!getsockopt(fd, IPPROTO_IP, IP_VS_SO_GET_INFO, &info, &len));
    CHECK(len == sizeof(info) && info.num_services == 0);
    for (int i = 0; i < 2; i++) {
        struct {
            struct ip_vs_service_user svc;
            struct ip_vs_dest_user dest;
        } pair = {.svc = {.protocol = i ? IPPROTO_UDP : IPPROTO_TCP,
                          .addr = address(90).sin_addr.s_addr, .port = htons(8080),
                          .sched_name = "rr", .netmask = 0xffffffffu},
                  .dest = {.addr = address(91).sin_addr.s_addr, .port = htons(8081),
                           .conn_flags = IP_VS_CONN_F_MASQ, .weight = 1}};
        CHECK(!setsockopt(fd, IPPROTO_IP, IP_VS_SO_SET_ADD, &pair.svc, sizeof(pair.svc)));
        CHECK(!setsockopt(fd, IPPROTO_IP, IP_VS_SO_SET_ADDDEST, &pair, sizeof(pair)));
        struct ip_vs_service_entry entry = {.protocol = pair.svc.protocol, .addr = pair.svc.addr,
                                            .port = pair.svc.port};
        len = sizeof(entry);
        CHECK(!getsockopt(fd, IPPROTO_IP, IP_VS_SO_GET_SERVICE, &entry, &len));
        CHECK(len == sizeof(entry) && entry.num_dests == 1 && !strcmp(entry.sched_name, "rr"));
        size_t size = sizeof(struct ip_vs_get_dests) + sizeof(struct ip_vs_dest_entry);
        struct ip_vs_get_dests *list = calloc(1, size);
        CHECK(list);
        list->protocol = pair.svc.protocol;
        list->addr = pair.svc.addr;
        list->port = pair.svc.port;
        list->num_dests = 1;
        len = size;
        CHECK(!getsockopt(fd, IPPROTO_IP, IP_VS_SO_GET_DESTS, list, &len));
        const struct ip_vs_dest_entry *dest = list->entrytable;
        CHECK(len == size && dest->addr == pair.dest.addr && dest->port == pair.dest.port);
        CHECK(dest->weight == 1 && (dest->conn_flags & IP_VS_CONN_F_FWD_MASK) == IP_VS_CONN_F_MASQ);
        free(list);
        CHECK(!setsockopt(fd, IPPROTO_IP, IP_VS_SO_SET_DELDEST, &pair, sizeof(pair)));
        len = sizeof(entry);
        CHECK(!getsockopt(fd, IPPROTO_IP, IP_VS_SO_GET_SERVICE, &entry, &len));
        CHECK(len == sizeof(entry) && !entry.num_dests);
        CHECK(!setsockopt(fd, IPPROTO_IP, IP_VS_SO_SET_DEL, &pair.svc, sizeof(pair.svc)));
        len = sizeof(info);
        CHECK(!getsockopt(fd, IPPROTO_IP, IP_VS_SO_GET_INFO, &info, &len));
        CHECK(len == sizeof(info) && !info.num_services);
        printf("PLK_IPVS proto=%s scheduler=rr backend=1 removed=1 services=0\n", i ? "udp" : "tcp");
    }
    close(fd);
    return 0;
}

int vlan_test(void)
{
    CHECK(!unshare(CLONE_NEWNET));
    CHECK(!create_link("lab0", NULL));
    const char *path = "/sys/class/net/lab0/bridge/vlan_filtering";
    // Mount sysfs in the network namespace that owns the bridge.
    CHECK(!unshare(CLONE_NEWNS));
    CHECK(!mount("sysfs", "/sys", "sysfs", 0, NULL));
    for (int i = 0; i < 3; i++) {
        char val = '0' + i % 2, got;
        if (i) {
            int fd = open(path, O_WRONLY);
            CHECK(fd >= 0 && write(fd, &val, 1) == 1 && !close(fd));
        }
        int fd = open(path, O_RDONLY);
        CHECK(fd >= 0 && read(fd, &got, 1) == 1 && got == val && !close(fd));
    }
    CHECK(!umount("/sys"));
    return 0;
}

// Keep the same rule installed while membership changes in the bridge namespace.
int set_traffic(void)
{
    CHECK(!unshare(CLONE_NEWNET));
    int hub = open("/proc/self/ns/net", O_RDONLY | O_CLOEXEC);
    CHECK(hub >= 0 && !create_link("lab0", NULL) && !configure_link("lab0", 0, 0));
    int left, right;
    CHECK(!endpoint("port1", "left", 1, hub, &left, NULL));
    CHECK(!endpoint("port2", "right", 2, hub, &right, NULL));
    int sys = open("/proc/sys/net/bridge/bridge-nf-call-iptables", O_WRONLY);
    CHECK(sys >= 0 && write(sys, "1\n", 2) == 2 && !close(sys));
    int nl = socket(AF_NETLINK, SOCK_RAW, NETLINK_NETFILTER);
    int fd = socket(AF_INET, SOCK_RAW, IPPROTO_RAW);
    CHECK(nl >= 0 && fd >= 0);
    CHECK(!set_command(nl, IPSET_CMD_CREATE, "hash:ip", 0, 0));
    struct ip_set_req_get_set get = {.op = IP_SET_OP_GET_BYNAME, .version = IPSET_PROTOCOL,
                                     .set.name = "lab"};
    socklen_t len = sizeof(get);
    CHECK(!getsockopt(fd, IPPROTO_IP, SO_IP_SET, &get, &len));
    CHECK(len == sizeof(get) && get.set.index != IPSET_INVALID_ID);
    unsigned match = XT_ALIGN(sizeof(struct xt_entry_match) + sizeof(struct xt_set_info_match_v1));
    unsigned extra = sizeof(struct ipt_entry) + match + XT_ALIGN(sizeof(struct xt_standard_target));
    struct ipt_replace *table;
    CHECK(!insert_rule(fd, "filter", NF_INET_FORWARD, extra, &table));
    struct ipt_entry *rule = (void *)((char *)table->entries + table->hook_entry[NF_INET_FORWARD]);
    rule->ip.proto = IPPROTO_UDP;
    rule->target_offset = sizeof(*rule) + match;
    rule->next_offset = extra;
    struct xt_entry_match *m = (void *)rule->elems;
    m->u.user.match_size = match;
    m->u.user.revision = 1;
    strcpy(m->u.user.name, "set");
    struct xt_set_info_match_v1 *p = (void *)m->data;
    p->match_set.index = get.set.index;
    p->match_set.dim = IPSET_DIM_ONE;
    p->match_set.flags = IPSET_DIM_ONE_SRC;
    struct xt_standard_target *t = (void *)((char *)rule + rule->target_offset);
    t->target.u.user.target_size = XT_ALIGN(sizeof(*t));
    t->verdict = -NF_DROP - 1;
    CHECK(!commit_rule(fd, table));
    // Empty, member, reverse non-member, removed, opposite member, removed.
    const int sources[] = {1, 1, 2, 1, 2, 2};
    unsigned long long denied = 0;
    for (int i = 0; i < 6; i++) {
        int src = sources[i], a = src == 1 ? left : right, b = src == 1 ? right : left;
        bool drop = i == 1 || i == 4;
        if (drop || i == 3 || i == 5)
            CHECK(!set_command(nl, drop ? IPSET_CMD_ADD : IPSET_CMD_DEL, "hash:ip", src, 0));
        int msg = 6000 + i, got = -1;
        struct sockaddr_in dst = address(3 - src);
        CHECK(sendto(a, &msg, sizeof(msg), 0, (void *)&dst, sizeof(dst)) == sizeof(msg));
        if (drop) {
            struct pollfd watch = {.fd = b, .events = POLLIN};
            CHECK(poll(&watch, 1, 200) == 0);
            denied++;
        } else {
            CHECK(recv(b, &got, sizeof(got), 0) == sizeof(got) && got == msg);
        }
        unsigned long long hits, accepted;
        CHECK(!forward_count(fd, &hits, true) && !forward_count(fd, &accepted, false));
        CHECK(hits == denied && accepted == i + 1 - denied);
    }
    close(left); close(right); close(nl); close(fd); close(hub);
    puts("PLK_SET probes=6 drops=2 delivered=4 removed=2");
    return 0;
}

// Two distinct /24s, each with its own endpoint. Only the router namespace
// has forwarding enabled. The world outside QEMU has no connection to either.
static int assign4(int fd, const char *name, struct sockaddr_in ip)
{
    struct ifreq req = {0};
    snprintf(req.ifr_name, sizeof(req.ifr_name), "%s", name);
    memcpy(&req.ifr_addr, &ip, sizeof(ip));
    CHECK(!ioctl(fd, SIOCSIFADDR, &req));
    struct sockaddr_in mask = {.sin_family = AF_INET, .sin_addr.s_addr = htonl(0xffffff00u)};
    memcpy(&req.ifr_netmask, &mask, sizeof(mask));
    CHECK(!ioctl(fd, SIOCSIFNETMASK, &req));
    return configure_link(name, 0, 0);
}

static int routed_leg(int hub, int raw, const char *name, const char *peer,
                      struct sockaddr_in gateway, struct sockaddr_in host, int *udp)
{
    CHECK(!create_link(name, peer) && !assign4(raw, name, gateway));
    CHECK(!unshare(CLONE_NEWNET));
    int ns = open("/proc/self/ns/net", O_RDONLY | O_CLOEXEC);
    CHECK(ns >= 0 && !setns(hub, CLONE_NEWNET));
    CHECK(!configure_link(peer, IFLA_NET_NS_FD, ns) && !setns(ns, CLONE_NEWNET));
    *udp = socket(AF_INET, SOCK_DGRAM, 0);
    CHECK(*udp >= 0 && !assign4(*udp, peer, host));
    struct rtentry route = {.rt_flags = RTF_UP | RTF_GATEWAY};
    route.rt_dst.sa_family = route.rt_genmask.sa_family = AF_INET;
    gateway.sin_port = 0;
    memcpy(&route.rt_gateway, &gateway, sizeof(gateway));
    CHECK(!ioctl(*udp, SIOCADDRT, &route));
    CHECK(!bind(*udp, (void *)&host, sizeof(host)));
    struct timeval timeout = {.tv_sec = 2};
    CHECK(!setsockopt(*udp, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout)));
    CHECK(!setns(hub, CLONE_NEWNET));
    close(ns);
    return 0;
}

static int masquerade(int fd, struct in_addr source)
{
    unsigned target = XT_ALIGN(sizeof(struct xt_entry_target) +
                               sizeof(struct nf_nat_ipv4_multi_range_compat));
    struct ipt_replace *table;
    CHECK(!insert_rule(fd, "nat", NF_INET_POST_ROUTING, sizeof(struct ipt_entry) + target, &table));
    struct ipt_entry *rule = (void *)((char *)table->entries + table->hook_entry[NF_INET_POST_ROUTING]);
    rule->ip.proto = IPPROTO_UDP;
    rule->ip.src = source;
    rule->ip.smsk.s_addr = htonl(0xffffffffu);
    strcpy(rule->ip.outiface, "uplink");
    memset(rule->ip.outiface_mask, 0xff, sizeof("uplink"));
    rule->target_offset = sizeof(*rule);
    rule->next_offset = sizeof(*rule) + target;
    struct xt_entry_target *t = (void *)rule->elems;
    t->u.user.target_size = target;
    strcpy(t->u.user.name, "MASQUERADE");
    struct nf_nat_ipv4_multi_range_compat *mr = (void *)t->data;
    mr->rangesize = 1;
    return commit_rule(fd, table);
}

int routed_nat(void)
{
    CHECK(!unshare(CLONE_NEWNET));
    int hub = open("/proc/self/ns/net", O_RDONLY | O_CLOEXEC);
    int raw = socket(AF_INET, SOCK_RAW, IPPROTO_RAW), client, server;
    CHECK(hub >= 0 && raw >= 0);
    struct sockaddr_in inside = address(1), src = address(2), outside = address(1), dst = address(2);
    outside.sin_addr.s_addr = htonl(0xc6336401u);
    dst.sin_addr.s_addr = htonl(0xc6336402u);
    CHECK(!routed_leg(hub, raw, "inside", "client", inside, src, &client));
    CHECK(!routed_leg(hub, raw, "uplink", "server", outside, dst, &server));
    int sys = open("/proc/sys/net/ipv4/ip_forward", O_WRONLY);
    CHECK(sys >= 0 && write(sys, "1\n", 2) == 2 && !close(sys));
    CHECK(!masquerade(raw, src.sin_addr));
    // Start an independent reverse flow first. The matching flow below has
    // a different source port, so it cannot reuse this conntrack entry.
    for (int i = 0; i < 2; i++) {
        int a = i ? client : server, b = i ? server : client;
        struct sockaddr_in remote = i ? dst : src;
        if (!i) {
            // A distinct socket bound inside the server's namespace.
            int ns = ioctl(server, SIOCGSKNS);
            CHECK(ns >= 0 && !setns(ns, CLONE_NEWNET));
            close(ns);
            a = socket(AF_INET, SOCK_DGRAM, 0);
            struct sockaddr_in alt = dst;
            alt.sin_port = htons(17663);
            CHECK(a >= 0 && !bind(a, (void *)&alt, sizeof(alt)));
            struct timeval timeout = {.tv_sec = 2};
            CHECK(!setsockopt(a, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout)));
            CHECK(!setns(hub, CLONE_NEWNET));
        }
        for (int n = 0; n < 3; n++) {
            int msg = 7100 + 10 * i + n, got = -1;
            struct sockaddr_in seen;
            socklen_t len = sizeof(seen);
            CHECK(sendto(a, &msg, sizeof(msg), 0, (void *)&remote, sizeof(remote)) == sizeof(msg));
            CHECK(recvfrom(b, &got, sizeof(got), 0, (void *)&seen, &len) == sizeof(got) && got == msg);
            CHECK(seen.sin_addr.s_addr == (i ? outside : dst).sin_addr.s_addr);
            CHECK(i ? seen.sin_port != 0 : seen.sin_port == htons(17663));
            got++;
            CHECK(sendto(b, &got, sizeof(got), 0, (void *)&seen, len) == sizeof(got));
            CHECK(recvfrom(a, &got, sizeof(got), 0, (void *)&seen, &len) == sizeof(got));
            CHECK(got == msg + 1 && seen.sin_addr.s_addr == remote.sin_addr.s_addr &&
                  seen.sin_port == remote.sin_port);
        }
        if (!i)
            close(a);
    }
    close(client); close(server); close(raw); close(hub);
    puts("PLK_MASQ translated=3 restored=3 bypass=3");
    return 0;
}

// Two namespaces share one veth underlay. Both VXLANs use the same outer
// addresses and UDP port. Only the VNI selects the receiving overlay.
static struct sockaddr_in inner_ip(int host, int segment)
{
    struct sockaddr_in addr = address(host);
    // Different ports per endpoint prevent local broadcast loopback from
    // entering the reverse probe. Both VNIs still share each receive port.
    addr.sin_port = htons(17660 + host);
    addr.sin_addr.s_addr = htonl(0x0a6e0000u + 256 * segment + host);
    return addr;
}

static int overlay_socket(const char *underlay, int host, int segment, int *out)
{
    struct request r = {.hdr.nlmsg_len = NLMSG_LENGTH(sizeof(r.link)),
                        .hdr.nlmsg_flags = NLM_F_CREATE | NLM_F_EXCL};
    const char *name = segment ? "vx111" : "vx110";
    unsigned dev = if_nametoindex(underlay), id = 110 + segment;
    unsigned short port = htons(4789);
    struct in_addr local = address(host).sin_addr, remote = address(3-host).sin_addr;
    CHECK(dev);
    attr(&r, IFLA_IFNAME, name, strlen(name)+1);
    struct rtattr *info = attr(&r, IFLA_LINKINFO, NULL, 0);
    attr(&r, IFLA_INFO_KIND, "vxlan", sizeof("vxlan"));
    struct rtattr *data = attr(&r, IFLA_INFO_DATA, NULL, 0);
    attr(&r, IFLA_VXLAN_ID, &id, sizeof(id));
    attr(&r, IFLA_VXLAN_LINK, &dev, sizeof(dev));
    attr(&r, IFLA_VXLAN_LOCAL, &local, sizeof(local));
    attr(&r, IFLA_VXLAN_GROUP, &remote, sizeof(remote));
    attr(&r, IFLA_VXLAN_PORT, &port, sizeof(port));
    finish(&r, data);
    finish(&r, info);
    CHECK(!submit(&r));

    int fd = socket(AF_INET, SOCK_DGRAM, 0), yes = 1;
    struct sockaddr_in bind_addr = inner_ip(host, segment);
    CHECK(fd >= 0 && !assign4(fd, name, bind_addr));
    CHECK(!setsockopt(fd, SOL_SOCKET, SO_BINDTODEVICE, name, strlen(name)+1));
    CHECK(!setsockopt(fd, SOL_SOCKET, SO_BROADCAST, &yes, sizeof(yes)));
    bind_addr.sin_addr.s_addr = htonl(INADDR_ANY);
    CHECK(!bind(fd, (void *)&bind_addr, sizeof(bind_addr)));
    *out = fd;
    return 0;
}

int vxlan_test(void)
{
    CHECK(!unshare(CLONE_NEWNET));
    int left = open("/proc/self/ns/net", O_RDONLY | O_CLOEXEC);
    CHECK(left >= 0 && !create_link("west", "east"));
    CHECK(!unshare(CLONE_NEWNET));
    int right = open("/proc/self/ns/net", O_RDONLY | O_CLOEXEC);
    CHECK(right >= 0 && !setns(left, CLONE_NEWNET));
    CHECK(!configure_link("east", IFLA_NET_NS_FD, right));
    int sockets[2][2];
    for (int side = 0; side < 2; side++) {
        if (side)
            CHECK(!setns(right, CLONE_NEWNET));
        CHECK(!configure_link("lo", 0, 0));
        const char *link = side ? "east" : "west";
        int fd = socket(AF_INET, SOCK_DGRAM, 0);
        CHECK(fd >= 0 && !assign4(fd, link, address(1+side)));
        close(fd);
        for (int seg = 0; seg < 2; seg++)
            CHECK(!overlay_socket(link, 1+side, seg, &sockets[side][seg]));
    }
    for (int i = 0; i < 8; i++) {
        int side = i % 2, seg = (i / 2) % 2, msg = 11000 + i, got = 0;
        int tx = sockets[side][seg], *rx = sockets[1-side];
        struct sockaddr_in dst = inner_ip(2-side, seg), seen;
        if (i >= 4)
            dst.sin_addr.s_addr = htonl(INADDR_BROADCAST);
        struct sockaddr_in expected = inner_ip(1+side, seg);
        CHECK(sendto(tx, &msg, sizeof(msg), 0, (void *)&dst, sizeof(dst)) == sizeof(msg));
        struct pollfd ready[] = {{rx[seg], POLLIN, 0}, {rx[1-seg], POLLIN, 0}};
        int count = poll(ready, 2, 2500);
        if (count != 1 || ready[0].revents != POLLIN) {
            fprintf(stderr, "PLK_ERROR VXLAN probe=%d poll=%d receiver=%d other=%d\n",
                    i, count, ready[0].revents, ready[1].revents);
            return 1;
        }
        socklen_t len = sizeof(seen);
        CHECK(recvfrom(rx[seg], &got, sizeof(got), MSG_TRUNC, (void *)&seen, &len) == sizeof(got));
        if (got != msg || seen.sin_addr.s_addr != expected.sin_addr.s_addr) {
            fprintf(stderr, "PLK_ERROR VXLAN probe=%d expected=%d got=%d src=%08x expect=%08x\n",
                    i, msg, got, ntohl(seen.sin_addr.s_addr), ntohl(expected.sin_addr.s_addr));
            return 1;
        }
        CHECK(seen.sin_port == expected.sin_port && poll(ready, 2, 80) == 0);
    }
    for (int side = 0; side < 2; side++)
        for (int seg = 0; seg < 2; seg++)
            close(sockets[side][seg]);
    close(left); close(right);
    puts("PLK_VXLAN vnis=2 unicast=4 broadcast=4 cross_delivery=0");
    return 0;
}

// Exercise the two built-in container link types over a shared lower device.
// The other end of the veth is up but has no bridge or IP address.
static int tenant_link(int hub, bool ipvlan, int host, int *out)
{
    struct request r = {.hdr.nlmsg_len = NLMSG_LENGTH(sizeof(r.link)),
                        .hdr.nlmsg_flags = NLM_F_CREATE | NLM_F_EXCL};
    const char *name = host == 1 ? "tenant1" : "tenant2";
    const char *kind = ipvlan ? "ipvlan" : "macvlan";
    unsigned dev = if_nametoindex("parent");
    CHECK(dev);
    attr(&r, IFLA_IFNAME, name, strlen(name)+1);
    attr(&r, IFLA_LINK, &dev, sizeof(dev));
    struct rtattr *info = attr(&r, IFLA_LINKINFO, NULL, 0);
    attr(&r, IFLA_INFO_KIND, kind, strlen(kind)+1);
    struct rtattr *data = attr(&r, IFLA_INFO_DATA, NULL, 0);
    if (ipvlan) {
        unsigned short mode = IPVLAN_MODE_L2;
        attr(&r, IFLA_IPVLAN_MODE, &mode, sizeof(mode));
    } else {
        unsigned mode = MACVLAN_MODE_BRIDGE;
        attr(&r, IFLA_MACVLAN_MODE, &mode, sizeof(mode));
    }
    finish(&r, data);
    finish(&r, info);
    CHECK(!submit(&r));

    CHECK(!unshare(CLONE_NEWNET));
    int ns = open("/proc/self/ns/net", O_RDONLY | O_CLOEXEC);
    CHECK(ns >= 0 && !setns(hub, CLONE_NEWNET));
    CHECK(!configure_link(name, IFLA_NET_NS_FD, ns) && !setns(ns, CLONE_NEWNET));
    int fd = socket(AF_INET, SOCK_DGRAM, 0);
    struct sockaddr_in ip = address(host);
    CHECK(fd >= 0 && !assign4(fd, name, ip));
    CHECK(!bind(fd, (void *)&ip, sizeof(ip)));
    CHECK(!setns(hub, CLONE_NEWNET));
    close(ns);
    *out = fd;
    return 0;
}

int tenant_test(void)
{
    for (int mode = 0; mode < 2; mode++) {
        CHECK(!unshare(CLONE_NEWNET));
        int hub = open("/proc/self/ns/net", O_RDONLY | O_CLOEXEC);
        CHECK(hub >= 0 && !create_link("parent", "unused"));
        CHECK(!configure_link("unused", 0, 0) && !configure_link("parent", 0, 0));
        int sockets[2];
        for (int i = 0; i < 2; i++)
            CHECK(!tenant_link(hub, mode, i+1, &sockets[i]));
        for (int i = 0; i < 8; i++) {
            int side = i%2, msg = 12000 + mode*10 + i, got = 0;
            struct sockaddr_in dst = address(2-side), seen;
            socklen_t len = sizeof(seen);
            int tx = sockets[side], rx = sockets[1-side];
            CHECK(sendto(tx, &msg, sizeof(msg), 0, (void *)&dst, sizeof(dst)) == sizeof(msg));
            struct pollfd ready = {rx, POLLIN, 0};
            CHECK(poll(&ready, 1, 2500) == 1 && ready.revents == POLLIN);
            CHECK(recvfrom(rx, &got, sizeof(got), MSG_TRUNC, (void *)&seen, &len) == sizeof(got));
            CHECK(got == msg && seen.sin_addr.s_addr == address(1+side).sin_addr.s_addr);
            CHECK(seen.sin_port == dst.sin_port);
        }
        close(sockets[0]); close(sockets[1]); close(hub);
        printf("PLK_LINK type=%s forward=4 reverse=4\n", mode ? "ipvlan-l2" : "macvlan-bridge");
    }
    return 0;
}
