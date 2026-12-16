/* Exercise the SQ Check link display and trigger without opening the network. */
#include <assert.h>
#include <stdio.h>
#include <string.h>

static const char *response, *display, *pending;
static unsigned requests;

static FILE *fixture(const char *path, const char *mode)
{
    const char *data;
    if (!strcmp(path,"/run/sq-ethernet/request")) {
        assert(!strcmp(mode,"w"));
        ++requests;
        FILE *out=tmpfile();
        assert(out);
        return out;
    }
    assert(!strcmp(mode,"r"));
    if (!strcmp(path,"/run/sq-ethernet/status")) data=response;
    else if (!strcmp(path,"/run/sq-ethernet/display")) data=display;
    else {
        assert(!strcmp(path,"/run/sq-ethernet/pending"));
        data=pending;
    }
    if (!data) return NULL;
    FILE *f=tmpfile();
    assert(f);
    fputs(data,f);
    rewind(f);
    return f;
}

#define fopen fixture
#define SQ_USB_ETHERNET
#include "../cfw/hardware/sq_check.c"
#undef fopen

int main(void)
{
    unsigned x=1u<<9;
    retro_init();
    response="NO LINK\n";
    for (int i=0; i<130; ++i) render_link(x);
    assert(!requests && !strcmp(link_status,"NO LINK"));
    response="LAN READY\n";
    for (int i=0; i<119; ++i) render_link(x);
    assert(!requests && !strcmp(link_status,"LAN READY"));
    render_link(x);
    assert(requests==1 && screen[219][241]==AMBER);
    for (int i=0; i<200; ++i) render_link(x);
    assert(requests==1);
    render_link(0);
    for (int i=0; i<125; ++i) render_link(x|1);
    assert(requests==1);
    response="TCP OK\n";
    for (int i=0; i<120; ++i) render_link(x);
    assert(requests==2);
    response="unknown\n";
    render_link(0);
    assert(!*link_status);

    unsigned select=1u<<2;
    response="LAN READY\n";
    pending="";
    for (int i=0; i<65; ++i) render_link(select);
    assert(ssh_pending && !*ssh_ip && !show_until);
    pending=NULL;
    display="192.168.1.15 01234567\n";
    render_link(select);
    assert(!ssh_pending && !*ssh_ip && !show_until);
    display="192.168.1.15 0123456789ABCDEF\n";
    for (int i=0; i<65; ++i) render_link(select|x);
    assert(!show_until && !select_hold && !holding);
    for (int i=0; i<59; ++i) render_link(select);
    assert(!show_until);
    render_link(select);
    assert(show_until==600 && !strcmp(ssh_ip,"192.168.1.15"));
    assert(!strcmp(ssh_tag,"0123456789ABCDEF") && screen[36][9]==PANEL);
    render_link(0);
    frame=600;
    screen[36][9]=BG;
    render_link(0);
    assert(!select_hold && screen[36][9]==BG && requests==2);
    display=NULL;
    render_link(select);
    assert(!*ssh_ip && !select_hold);
    retro_reset();
    assert(!show_until && !ssh_pending && !*ssh_ip);
    return 0;
}
