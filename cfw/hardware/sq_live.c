/* One optional SQ bench status datagram. No receive path, DNS or file transfer. */
#define _DEFAULT_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <net/if.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#define PORT 39307
#ifndef NET
#define NET "/run/sq-ethernet/"
#define RUN "/run/retron/"
#define MOUNTS "/proc/self/mountinfo"
#endif

/* All input after the initial SD mount check comes from RAM. */
static bool line(const char *path, char *buf, size_t size)
{
    struct stat sb;
    int fd = open(path, O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0) return false;
    bool ok = fstat(fd, &sb) == 0 && S_ISREG(sb.st_mode) &&
              sb.st_size > 0 && sb.st_size < (off_t)size &&
              read(fd, buf, size) == sb.st_size;
    close(fd);
    if (!ok || buf[sb.st_size - 1] != '\n') return false;
    buf[sb.st_size - 1] = 0;
    return strcspn(buf, "\r\n") == (size_t)sb.st_size - 1;
}

static bool private_ip(uint32_t ip)
{
    return (ip >> 24) == 10 || (ip >> 20) == 0xac1 || (ip >> 16) == 0xc0a8;
}

static bool local_peer(uint32_t src, uint32_t mask, uint32_t dst)
{
    uint32_t host = ~mask;
    return private_ip(src) && private_ip(dst) && src != dst &&
           mask && host >= 3 && !(host & (host + 1)) &&
           (src & mask) == (dst & mask) &&
           (dst & host) != 0 && (dst & host) != host &&
           (src & host) != 0 && (src & host) != host;
}

static bool target(const char *config, struct in_addr *addr, char id[17])
{
    char ip[16], extra;
    if (sscanf(config, "SQ1 %15[0-9.] %16[0-9a-f]%c", ip, id, &extra) != 2 ||
        strlen(id) != 16 || inet_pton(AF_INET, ip, addr) != 1) return false;
    char canonical[48];
    snprintf(canonical, sizeof canonical, "SQ1 %s %s", ip, id);
    return !strcmp(canonical, config) && private_ip(ntohl(addr->s_addr));
}

static int number(const char *path, int max)
{
    char buf[16];
    if (!line(path, buf, sizeof buf) || !*buf || strspn(buf, "0123456789") != strlen(buf))
        return -1;
    errno = 0;
    long n = strtol(buf, NULL, 10);
    return !errno && n >= 0 && n <= max ? (int)n : -1;
}

/* Check the final exit acknowledgement as well as the unmount marker.
 * The launcher sets the latter before attempting umount. */
static bool released(void)
{
    if (access(RUN "userdata.unmounted", F_OK)) return false;
    FILE *fp = fopen(MOUNTS, "r");
    if (!fp) return false;
    char buf[1024];
    bool seen = false, ok = true;
    while (fgets(buf, sizeof buf, fp)) {
        char dest[256];
        if (!strchr(buf, '\n') ||
            sscanf(buf, "%*s %*s %*s %*s %255s", dest) != 1 ||
            !strcmp(dest, "/userdata")) {
            ok = false;
            break;
        }
        if (!strcmp(dest, "/")) seen = true;
    }
    ok = seen && ok && !ferror(fp);
    fclose(fp);
    return ok;
}

static const char *session(int code)
{
    if (!access(RUN "sync.failed", F_OK)) return "SYNC_ERROR";
    if (!access(RUN "stop.request", F_OK)) return "STOP";
    if (code >= 0) return code == 0 && released() ? "RELEASED" : "EXIT";
    if (!access(RUN "exit.code", F_OK)) return "SAVING";
    if (!access(RUN "recovery.log", F_OK)) return "RECOVERY";
    if (!access(RUN "game.pid", F_OK)) return "STARTED";
    return "WAIT";
}

/* Only fixed words can leave the device. No free text from a log or game. */
static bool allowed(const char *word, const char *set)
{
    if (!*word || strchr(word, '|')) return false;
    size_t len = strlen(word);
    while (*set) {
        size_t n = strcspn(set, "|");
        if (n == len && !memcmp(word, set, n)) return true;
        set += n;
        if (*set) ++set;
    }
    return false;
}

static int packet(char *out, size_t size, const char *id, long uptime)
{
    char driver[24], link[24], status[96], extra;
    char rom[12], log[12], kernel[12], cart[12];
    if (!line(NET "driver", driver, sizeof driver) ||
        !allowed(driver, "asix|ax88179_178a|r8152|cdc_ether|cdc_ncm|smsc95xx|dm9601|sr9700|lan78xx") ||
        !line(NET "status", link, sizeof link) ||
        !allowed(link, "NO ROUTE|NO DNS|LAN READY|TESTING|TCP OK|DNS FAIL|TCP FAIL|TIMEOUT"))
        return -1;
    if (!line(RUN "status", status, sizeof status) ||
        sscanf(status, "ROMS %11s LOG %11s KERNEL %11s CART %11s%c",
               rom, log, kernel, cart, &extra) != 4 ||
        !allowed(rom, "OK|LOCAL") || !allowed(log, "OK|WAIT") ||
        !allowed(kernel, "OK|CHECK|WAIT") ||
        !allowed(cart, "NONE|LOADER|COPIED|MULTI|READER|EMPTY|CHECK")) {
        strcpy(rom, "?");
        strcpy(log, "?");
        strcpy(kernel, "?");
        strcpy(cart, "?");
    }
    int code = number(RUN "exited", 255);
    return snprintf(out, size, "SQ1|%s|%ld|%d|%s|%s|%s|%s|%s|%s|%s|%d",
                    id, uptime, number(RUN "report.number", 999999999), driver, link,
                    rom, log, kernel, cart, session(code), code);
}

static bool transmit(int fd, const char *iface, const struct sockaddr_in *peer,
                     const char *id, bool show_address)
{
    struct ifreq req = {0};
    if (!*iface || strlen(iface) >= sizeof req.ifr_name) return false;
    strcpy(req.ifr_name, iface);
    /* User-mode virtual networking consumes one hop. The interface, actual
     * IPv4 mask and MSG_DONTROUTE below enforce direct delivery. */
    int ttl = 2;
    if (setsockopt(fd, SOL_SOCKET, SO_BINDTODEVICE, iface, strlen(iface) + 1) ||
        setsockopt(fd, IPPROTO_IP, IP_TTL, &ttl, sizeof ttl) ||
        ioctl(fd, SIOCGIFINDEX, &req) ||
        req.ifr_ifindex != number(NET "index", 2147483647) ||
        ioctl(fd, SIOCGIFADDR, &req)) return false;
    struct sockaddr_in src, mask;
    memcpy(&src, &req.ifr_addr, sizeof src);
    if (ioctl(fd, SIOCGIFNETMASK, &req)) return false;
    memcpy(&mask, &req.ifr_netmask, sizeof mask);
    if (!local_peer(ntohl(src.sin_addr.s_addr), ntohl(mask.sin_addr.s_addr),
                    ntohl(peer->sin_addr.s_addr))) return false;
    if (show_address) {
        char local[INET_ADDRSTRLEN], other[INET_ADDRSTRLEN];
        if (!inet_ntop(AF_INET, &src.sin_addr, local, sizeof local) ||
            !inet_ntop(AF_INET, &peer->sin_addr, other, sizeof other)) return false;
        printf("%s %s\n", local, other);
        return true;
    }
    struct timespec ts;
    if (clock_gettime(CLOCK_BOOTTIME, &ts)) return false;
    char buf[192];
    int n = packet(buf, sizeof buf, id, ts.tv_sec);
    return n > 0 && n < (int)sizeof buf &&
           sendto(fd, buf, n, MSG_DONTROUTE | MSG_DONTWAIT,
                  (const struct sockaddr *)peer, sizeof *peer) == n;
}

int main(int argc, char **argv)
{
    bool show_address = argc == 2 && !strcmp(argv[1], "address");
    if (!show_address && argc != 1) return 1;
    struct sockaddr_in peer = { .sin_family = AF_INET, .sin_port = htons(PORT) };
    char config[65], id[17], iface[IFNAMSIZ + 1];
    if (!line(NET "live", config, sizeof config) ||
        !target(config, &peer.sin_addr, id) || !line(NET "interface", iface, sizeof iface))
        return 1;
    int fd = socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC, 0);
    if (fd < 0) return 1;
    bool ok = transmit(fd, iface, &peer, id, show_address);
    close(fd);
    return ok ? 0 : 1;
}
