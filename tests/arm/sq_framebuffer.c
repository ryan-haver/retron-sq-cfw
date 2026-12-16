/* For the stock ARM viewer under QEMU only. Map pixels into an ordinary file.
 * Emulate the SQ's screen information queries, never an actual display. */
#define _FILE_OFFSET_BITS 64
#include <errno.h>
#include <linux/fb.h>
#include <stdarg.h>
#include <sys/ioctl.h>
#include <sys/stat.h>

int ioctl(int fd, unsigned long request, ...)
{
    struct stat st;
    if (fstat(fd, &st) < 0 || !S_ISREG(st.st_mode))
        goto unsupported;
    unsigned w = st.st_size == 720 * 576 * 4 ? 720 : 1280;
    unsigned h = w == 720 ? 576 : 720;
    if (st.st_size != w * h * 4)
        goto unsupported;

    va_list args;
    va_start(args, request);
    void *out = va_arg(args, void *);
    va_end(args);
    if (request == FBIOGET_VSCREENINFO) {
        *(struct fb_var_screeninfo *)out = (struct fb_var_screeninfo){
            .xres = w, .xres_virtual = w, .yres = h, .yres_virtual = h,
            .bits_per_pixel = 32, .red = {16,8,0}, .green = {8,8,0}, .blue = {0,8,0}
        };
        return 0;
    }
    if (request == FBIOGET_FSCREENINFO) {
        *(struct fb_fix_screeninfo *)out = (struct fb_fix_screeninfo){
            .line_length = w * 4, .smem_len = w * h * 4, .visual = FB_VISUAL_TRUECOLOR
        };
        return 0;
    }
unsupported:
    errno = ENOTTY;
    return -1;
}
