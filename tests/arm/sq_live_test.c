/* Unit checks for the firmware sender. No sockets or mounts are opened. */
#define NET "./net-"
#define RUN "./"
#define MOUNTS "./test-mounts"
#define main sq_live_main
#include "../../cfw/hardware/sq_live.c"
#undef main
#include <assert.h>

static uint32_t ip(const char *s)
{
    struct in_addr addr;
    assert(inet_pton(AF_INET, s, &addr) == 1);
    return ntohl(addr.s_addr);
}

static void put(const char *file, const char *value)
{
    FILE *fp = fopen(file, "w");
    assert(fp && fputs(value, fp) >= 0 && !fclose(fp));
}

int main(void)
{
    struct in_addr addr;
    char id[17], buf[192];
    assert(!target("SQ1 10.0.2.2 ff", &addr, id));
    assert(!target("SQ1 10.0.2.2 0123456789abcdef!", &addr, id));
    assert(!target("SQ1 10.0.2.2 0123456789abcdef\n", &addr, id));
    assert(!target("SQ1 203.0.113.7 0123456789abcdef", &addr, id));
    assert(!target("SQ1 127.0.0.1 0123456789abcdef", &addr, id));
    assert(!target("SQ1 239.0.0.1 0123456789abcdef", &addr, id));
    assert(target("SQ1 10.0.2.2 0123456789abcdef", &addr, id));
    uint32_t src = ip("10.0.2.15"), mask = ip("255.255.255.0");
    assert(local_peer(src, mask, ntohl(addr.s_addr)));
    assert(!local_peer(src, mask, src));
    assert(!local_peer(src, mask, ip("10.0.3.2")));
    assert(!local_peer(src, mask, ip("10.0.2.255")));
    assert(!local_peer(src, mask, ip("10.0.2.0")));
    assert(!local_peer(src, 0, ip("10.0.2.2")));
    assert(!local_peer(src, ip("255.0.255.0"), ip("10.0.2.2")));
    assert(private_ip(ip("172.31.0.1")) && !private_ip(ip("172.32.0.1")));
    assert(private_ip(ip("192.168.1.2")) && !private_ip(ip("192.169.1.2")));
    assert(sq_live_main(1, NULL) == 1); /* no config */
    put("net-driver", "cdc_ether\n");
    put("report.number", "71\n");
    put("exited", "0\n");
    put("userdata.unmounted", "");
    put(MOUNTS, "1 2 3:4 / / ro\n2 3 4:5 / /userdata rw\n");
    assert(!released());
    put(MOUNTS, "1 2 3:4 / / ro\n");
    assert(released());
    assert(!strcmp(session(1), "EXIT"));
    assert(!strcmp(session(-1), "WAIT"));
    put("net-status", "LAN READY\n");
    put("status", "ROMS OK  LOG OK  KERNEL OK  CART LOADER\n");
    assert(packet(buf, sizeof buf, id, 44) > 0);
    puts(buf);
    put("status", "ROMS OK  LOG OK  KERNEL OK  CART private\n");
    assert(packet(buf, sizeof buf, id, 46) > 0);
    puts(buf);
    put("net-driver", "private\n");
    assert(packet(buf, sizeof buf, id, 48) < 0);
    put("sync.failed", "");
    assert(!strcmp(session(0), "SYNC_ERROR"));
    return 0;
}
