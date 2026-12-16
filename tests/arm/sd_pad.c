/* Guest-only, fixed input exercise for SQ Path. No host devices or commands. */
#include <fcntl.h>
#include <linux/uhid.h>
#include <stdio.h>
#include <unistd.h>
#include "../../controller/tests/arm/sq_input_v1.h"

/* A dot leaves half a second for the guest. */
static int play_plan(int fd, struct uhid_event *event, const char *plan)
{
    for (const char *p=plan; *p; ++p) {
        unsigned mask;
        switch (*p) {
            case 'U': mask=SQ_UP; break;
            case 'D': mask=SQ_DOWN; break;
            case 'L': mask=SQ_LEFT; break;
            case 'A': mask=0x80; break;
            case 'Y': mask=4; break;
            case 'M': mask=0x30; break; /* Start+Select */
            case 'W': mask=SQ_RIGHT|0x80; break;
            case '.': usleep(500000); continue;
            default: return 1;
        }
        sq_report(mask,event->u.input2.data);
        if (write(fd,event,sizeof *event)!=sizeof *event) return 1;
        usleep(*p=='W' ? 480000 : 135000);
        sq_report(0,event->u.input2.data);
        if (write(fd,event,sizeof *event)!=sizeof *event) return 1;
        usleep(290000);
    }
    return 0;
}

/* Exercise one frontend process with the same content order as the console.
 * The isolated --installed fixture has five system folders. It puts GBA second
 * and SQ Hardware Check last. */
static int switch_cores(int fd, struct uhid_event *event)
{
    static const char plan[] =
        "........L.DAA.UA........Y...M..DDA........"  /* SQ Check and Close Content */
        "DAA.DDA.DAA........WW...M..DDA........"    /* SQ Path via mGBA */
        "DAA.DDA.DADDA........WW...M..DDA.......";  /* same file via gpSP */
    for (int i=0; i<300 && access("/tmp/menu-start",F_OK); ++i) usleep(50000);
    if (access("/tmp/menu-start",F_OK) || play_plan(fd,event,plan)) return 1;
    /* History > most recent > Run. Start+Select, Down, Down, A must
     * close without an extra A to make the first selection respond. */
    if (!access("/tmp/menu-history",F_OK) &&
        play_plan(fd,event,"DDA.AA..........M....DDA........")) return 1;
    int done=open("/tmp/menu-done",O_CREAT|O_EXCL|O_WRONLY,0600);
    if (done<0) return 1;
    close(done);
    sleep(5);
    return 0;
}

static int seen_y(void)
{
    char line[1024];
    FILE *file=fopen("/tmp/check.log","r");
    if (!file) return 0;
    while (fgets(line,sizeof line,file)) {
        if (strstr(line,"SQ check input 002 ")) { fclose(file); return 1; }
    }
    fclose(file);
    return 0;
}

int main(void)
{
    if (getppid()!=1 || access("/sq-test/fixture", F_OK)) return 1;
    int fd=open("/dev/uhid",O_RDWR|O_CLOEXEC);
    if (fd<0) return 1;
    struct uhid_event event={.type=UHID_CREATE2};
    struct uhid_create2_req *pad=&event.u.create2;
    pad->bus=BUS_USB;
    pad->vendor=0x1209; pad->product=0x000c; pad->version=0x0100;
    memcpy(pad->name,SQ_PRODUCT,sizeof SQ_PRODUCT);
    memcpy(pad->rd_data,sq_descriptor,sizeof sq_descriptor);
    pad->rd_size=sizeof sq_descriptor;
    if (write(fd,&event,sizeof event)!=sizeof event) return 1;
    usleep(300000);
    memset(&event,0,sizeof event);
    event.type=UHID_INPUT2;
    event.u.input2.size=SQ_REPORT_SIZE;
    if (!access("/tmp/menu-test",F_OK)) return switch_cores(fd,&event);
    int tick=0;
    for (int i=0;i<3000;++i) {
        /* Cycle to neutral regularly so a newly opened evdev handle sees it. */
        unsigned mask=0;
        if (i%5 && !access("/tmp/move",F_OK)) mask=SQ_RIGHT|0x80;
        if (!access("/tmp/marker",F_OK)) {
            if (!tick && seen_y()) { puts("SQ Y observed"); fflush(stdout); tick=1; }
            if (!tick) mask=i%5 ? 4 : 0;
            else {
                /* Open menu, press Up while paused, close, then X in-game. */
                if ((tick>=6 && tick<10) || (tick>=29 && tick<33)) mask=0x30;
                if (tick>=17 && tick<21) mask=SQ_UP;
                if (tick>=40 && tick<44) mask=0x40;
                if (tick==44) { puts("SQ menu exercise delivered"); fflush(stdout); }
                ++tick;
            }
        }
        sq_report(mask,event.u.input2.data);
        if (write(fd,&event,sizeof event)!=sizeof event) return 1;
        usleep(50000);
    }
    return 0;
}
