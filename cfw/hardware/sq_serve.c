/* Small inetd for a single paired PC. The network client never supplies
 * arguments to the privileged snapshot process. SSH runs as uid/gid 727. */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <grp.h>
#include <net/if.h>
#include <signal.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>

#define LIB "/usr/lib/sq-ethernet/"
#define HOME_DIR "/run/sq-ssh"
#define BENCH_ID 727

static volatile sig_atomic_t done;

static void stop(int signo)
{
    (void)signo;
    done = 1;
}

static int run_child(int fd, bool snapshot)
{
    pid_t parent = getpid();
    pid_t child = fork();
    if (child < 0) return -1;
    if (!child) {
        signal(SIGTERM, SIG_DFL);
        signal(SIGINT, SIG_DFL);
        if (snapshot) {
            alarm(6);
            execl(LIB "bench-snapshot", "bench-snapshot", (char *)NULL);
            _exit(1);
        }
        if (setgroups(0, NULL) || setgid(BENCH_ID) || setuid(BENCH_ID) ||
            prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) ||
            prctl(PR_SET_PDEATHSIG, SIGTERM) || getppid() != parent ||
            dup2(fd, STDIN_FILENO) < 0 || dup2(fd, STDOUT_FILENO) < 0) _exit(1);
        execl(LIB "dropbear", "dropbear", "-i", "-s", "-w", "-j", "-k", "-m",
              "-I", "15", "-M", "35", "-T", "3", "-r", HOME_DIR "/host",
              "-D", HOME_DIR, "-c", LIB "bench-query", (char *)NULL);
        _exit(1);
    }
    int status;
    for (;;) {
        if (done) kill(child, SIGTERM);
        if (waitpid(child, &status, 0) >= 0) break;
        if (errno != EINTR) return -1;
    }
    return WIFEXITED(status) && WEXITSTATUS(status) == 0 ? 0 : -1;
}

int main(int argc, char **argv)
{
    struct sockaddr_in local = {.sin_family = AF_INET, .sin_port = htons(2222)};
    struct in_addr pc;
    if (argc != 4 || !*argv[3] || strlen(argv[3]) >= IFNAMSIZ ||
        inet_pton(AF_INET, argv[1], &local.sin_addr) != 1 ||
        inet_pton(AF_INET, argv[2], &pc) != 1 ||
        !local.sin_addr.s_addr || !pc.s_addr || getuid() != 0) return 1;
    struct sigaction sa = {.sa_handler = stop};
    sigemptyset(&sa.sa_mask);
    if (sigaction(SIGTERM, &sa, NULL) || sigaction(SIGINT, &sa, NULL)) return 1;
    int server = socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0), yes = 1;
    if (server < 0 ||
        setsockopt(server, SOL_SOCKET, SO_REUSEADDR, &yes, sizeof yes) ||
        setsockopt(server, SOL_SOCKET, SO_BINDTODEVICE, argv[3], strlen(argv[3]) + 1) ||
        bind(server, (struct sockaddr *)&local, sizeof local) || listen(server, 2))
        return 1;
    while (!done) {
        struct sockaddr_in peer;
        socklen_t len = sizeof peer;
        int client = accept4(server, (struct sockaddr *)&peer, &len, SOCK_CLOEXEC);
        if (client < 0) {
            if (errno == EINTR || errno == ECONNABORTED) continue;
            return 1;
        }
        if (!done && peer.sin_family == AF_INET && peer.sin_addr.s_addr == pc.s_addr &&
            !run_child(client, true) && !done) run_child(client, false);
        close(client);
    }
    close(server);
    return 0;
}
