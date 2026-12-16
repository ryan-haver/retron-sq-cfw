/* Explicit SQ Check action. Resolve a fixed public name and open a TCP
 * connection, without sending application data or accepting a destination
 * from removable storage, the environment or a DHCP option. */
#define _POSIX_C_SOURCE 200112L
#include <netdb.h>
#include <sys/socket.h>
#include <unistd.h>

int main(void)
{
    struct addrinfo hints = { .ai_family = AF_INET, .ai_socktype = SOCK_STREAM };
    struct addrinfo *addresses, *p;
    int result = 2;

    alarm(8);
    if (getaddrinfo("example.com", "443", &hints, &addresses))
        return 1;
    for (p = addresses; p; p = p->ai_next) {
        int fd = socket(p->ai_family, p->ai_socktype, p->ai_protocol);
        if (fd < 0)
            continue;
        if (connect(fd, p->ai_addr, p->ai_addrlen) == 0)
            result = 0;
        close(fd);
        if (!result)
            break;
    }
    freeaddrinfo(addresses);
    return result;
}
