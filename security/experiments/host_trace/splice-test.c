// A normal program, not an exploit: move file data into a pipe with splice(),
// then ask the kernel for its version with uname().
#define _GNU_SOURCE
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/utsname.h>
#include <unistd.h>

#define ROUNDS 100

int main(void) {
    const char *msg = "hello from splice test\n";
    size_t len = strlen(msg);
    int fd = open("/tmp/src.txt", O_CREAT | O_TRUNC | O_RDWR, 0644);
    if (fd < 0 || write(fd, msg, len) != (ssize_t)len) { perror("prepare"); return 1; }

    int ok = 0;
    for (int i = 0; i < ROUNDS; i++) {
        int p[2];
        char buf[64] = {0};
        if (pipe(p) < 0) { perror("pipe"); return 1; }
        lseek(fd, 0, SEEK_SET);
        if (splice(fd, NULL, p[1], NULL, len, 0) == (ssize_t)len &&
            read(p[0], buf, sizeof buf - 1) == (ssize_t)len && strcmp(buf, msg) == 0)
            ok++;
        close(p[0]);
        close(p[1]);
    }

    struct utsname u;
    uname(&u);
    printf("splice rounds succeeded: %d/%d\n", ok, ROUNDS);
    printf("uname release: %s\n", u.release);
    return ok == ROUNDS ? 0 : 1;
}
