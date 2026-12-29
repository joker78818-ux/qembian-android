/*
 * Portable positioned file I/O for the EKA1 boards' flash images.
 *
 * pread()/pwrite() are POSIX: some Windows CRTs (MinGW included, depending on
 * vintage) do not declare them, and a raw open() there defaults to text mode,
 * which would corrupt the binary NAND/flash images with CRLF translation.
 * Opens therefore go through qemu_open_old(..., O_BINARY) at the call sites
 * (O_BINARY is 0 on POSIX, so behaviour there is unchanged), and positioned
 * transfers use these lseek+read/write loops. That is safe here: every flash
 * fd is used from one thread at a time (machine init, then the vCPU thread's
 * MMIO handlers), so no other user of the fd can move its file position
 * between the seek and the transfer.
 *
 * SPDX-License-Identifier: GPL-2.0-or-later
 */
#ifndef NGAGE_IO_H
#define NGAGE_IO_H

#include "qemu/osdep.h"
#ifdef _WIN32
#include <io.h>
#else
#include <unistd.h>
#endif

static inline ssize_t ngage_pread(int fd, void *buf, size_t len, off_t off)
{
    size_t done = 0;

    if (lseek(fd, off, SEEK_SET) < 0) {
        return -1;
    }
    while (done < len) {
        ssize_t n = read(fd, (char *)buf + done, len - done);

        if (n < 0) {
            return done ? (ssize_t)done : -1;
        }
        if (n == 0) {
            break;
        }
        done += n;
    }
    return (ssize_t)done;
}

static inline ssize_t ngage_pwrite(int fd, const void *buf, size_t len, off_t off)
{
    size_t done = 0;

    if (lseek(fd, off, SEEK_SET) < 0) {
        return -1;
    }
    while (done < len) {
        ssize_t n = write(fd, (const char *)buf + done, len - done);

        if (n < 0) {
            return done ? (ssize_t)done : -1;
        }
        done += n;
    }
    return (ssize_t)done;
}

#endif
