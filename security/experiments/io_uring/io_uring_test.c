// Calls io_uring_setup() and io_uring_register() directly and prints the results.
#include <errno.h>
#include <linux/io_uring.h>
#include <stdio.h>
#include <string.h>
#include <sys/syscall.h>
#include <sys/uio.h>
#include <unistd.h>

static void report(const char *name, long ret) {
    if (ret < 0)
        printf("%s: failed, errno %d (%s)\n", name, errno, strerror(errno));
    else
        printf("%s: ok, returned %ld\n", name, ret);
}

int main(void) {
    struct io_uring_params params;
    memset(&params, 0, sizeof(params));
    long ring = syscall(SYS_io_uring_setup, 8, &params);
    report("io_uring_setup", ring);

    // Registering needs a ring. Without one, pass -1: a kernel that implements the call says EBADF.
    static char buf[4096];
    struct iovec iov = {buf, sizeof(buf)};
    report("io_uring_register(BUFFERS)",
           syscall(SYS_io_uring_register, (int)ring, IORING_REGISTER_BUFFERS, &iov, 1));
    int fd = 1;
    report("io_uring_register(FILES)",
           syscall(SYS_io_uring_register, (int)ring, IORING_REGISTER_FILES, &fd, 1));
    return 0;
}
