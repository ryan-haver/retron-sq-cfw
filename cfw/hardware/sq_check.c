/* Standalone RetroN SQ bench instrument. All pixels, letters and tones are
 * generated locally. The only persistent bytes go through libretro save RAM. */
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

enum { W = 320, H = 240, JOYPAD = 1, PIXEL_FORMAT = 10, SUPPORT_NO_GAME = 18 };
enum { TAP_SAMPLES = 5760, CHANNEL_SAMPLES = 36000 };
enum { BG = 0x0864, PANEL = 0x1107, TYPE = 0xe77f, DIM = 0x8d36,
       MINT = 0x5735, AMBER = 0xfe68, TEAL = 0x13cc };
struct system_info {
    const char *name, *version, *extensions;
    bool fullpath, block_extract;
};
struct av_info {
    struct { unsigned w, h, max_w, max_h; float aspect; } geometry;
    struct { double fps, sample_rate; } timing;
};
static bool (*environment)(unsigned, void *);
static void (*poll_pad)(void);
static int16_t (*input)(unsigned, unsigned, unsigned, unsigned);
static void (*video)(const void *, unsigned, unsigned, size_t);
static void (*sample)(int16_t, int16_t);
static size_t (*batch)(const int16_t *, size_t);
static uint16_t screen[H][W];
static int16_t audio[1600];
static unsigned frame, previous, heard, tone, channel, pitch;
static uint8_t sram[32];
static char status[50];

static const uint8_t letters[][5] = {
    {62,65,65,65,62}, {0,66,127,64,0}, {98,81,73,73,70}, {34,65,73,73,54},
    {24,20,18,127,16}, {39,69,69,69,57}, {62,73,73,73,50}, {1,1,113,9,7},
    {54,73,73,73,54}, {38,73,73,73,62},
    {126,9,9,9,126}, {127,73,73,73,54}, {62,65,65,65,34}, {127,65,65,65,62},
    {127,73,73,73,65}, {127,9,9,9,1}, {62,65,73,73,122}, {127,8,8,8,127},
    {0,65,127,65,0}, {32,64,65,63,1}, {127,8,20,34,65}, {127,64,64,64,64},
    {127,2,12,2,127}, {127,2,4,8,127}, {62,65,65,65,62}, {127,9,9,9,6},
    {62,65,81,33,94}, {127,9,25,41,70}, {38,73,73,73,50}, {1,1,127,1,1},
    {63,64,64,64,63}, {31,32,64,32,31}, {127,32,24,32,127}, {99,20,8,20,99},
    {7,8,112,8,7}, {97,81,73,69,67}, {64,32,8,2,1}, {8,8,62,8,8}, {8,8,8,8,8}
};

static void rect(unsigned x, unsigned y, unsigned w, unsigned h, uint16_t c)
{
    if (x >= W || y >= H || w > W - x || h > H - y) return;
    for (unsigned j = y; j < y+h; ++j)
        for (unsigned i = x; i < x+w; ++i) screen[j][i] = c;
}

static void print_at(unsigned x, unsigned y, const char *s, unsigned scale, uint16_t c)
{
    for (; *s; ++s, x += scale * 6) {
        char ch = *s;
        if (ch == ' ') continue;
        if (ch == '.') {
            rect(x+scale*2,y+scale*6,scale,scale,c);
            continue;
        }
        int n = ch >= '0' && ch <= '9' ? ch - '0' :
                ch >= 'A' && ch <= 'Z' ? ch - 'A' + 10 :
                ch == '/' ? 36 : ch == '+' ? 37 : 38;
        for (unsigned i = 0; i < 5; ++i)
            for (unsigned j = 0; j < 7; ++j)
                if (letters[n][i] & (1u << j))
                    rect(x + scale*i, y + scale*j, scale, scale, c);
    }
}

static void update_status(void)
{
    FILE *file=fopen("/run/retron/status","r");
    if (!file) return;
    char line[sizeof status];
    if (fgets(line,sizeof line,file)) {
        size_t n=strspn(line,"ABCDEFGHIJKLMNOPQRSTUVWXYZ ");
        if (n && n<sizeof status && (line[n]=='\n' || line[n]=='\0')) {
            line[n]='\0';
            if (strcmp(status,line)) {
                memcpy(status,line,n+1);
                fprintf(stderr,"SQ check status %s\n",status);
            }
        }
    }
    fclose(file);
}

#ifdef SQ_USB_ETHERNET
/* All networking stays in the service. The core only reads fixed status
 * words and raises a one-shot request after a deliberate two-second hold. */
static char link_status[16];
static unsigned holding;
static char ssh_ip[16], ssh_tag[17];
static bool ssh_pending;
static unsigned show_until, select_hold;
static void render_link(unsigned mask)
{
    static const struct { const char *name; bool testable, ok; } states[] = {
        {"LAN READY",true,true}, {"TCP OK",true,true},
        {"DNS FAIL",true,false}, {"TCP FAIL",true,false}, {"TIMEOUT",true,false},
        {"STARTING",false,false}, {"DRIVER ERROR",false,false}, {"NO ADAPTER",false,false},
        {"NO LINK",false,false}, {"DHCP WAIT",false,false}, {"NO ROUTE",false,false},
        {"NO DNS",false,false}, {"TESTING",false,false}, {"STOPPED",false,false}
    };
    static bool ready, ok;
    if (!(frame%60)) {
        FILE *info=fopen("/run/sq-ethernet/display","r");
        FILE *pending=fopen("/run/sq-ethernet/pending","r");
        ssh_pending=pending!=NULL;
        if (pending) fclose(pending);
        ssh_ip[0]='\0';
        if (info) {
            char line[40];
            if (!fgets(line,sizeof line,info) ||
                sscanf(line,"%15[0-9.] %16[0-9A-F]",ssh_ip,ssh_tag)!=2 ||
                strlen(ssh_tag)!=16) ssh_ip[0]='\0';
            fclose(info);
        }
        FILE *file=fopen("/run/sq-ethernet/status","r");
        char line[sizeof link_status];
        ready=false;
        link_status[0]='\0';
        if (file) {
            if (fgets(line,sizeof line,file)) {
                line[strcspn(line,"\n")]='\0';
                for (unsigned i=0; i<sizeof states/sizeof *states; ++i) {
                    if (strcmp(line,states[i].name)) continue;
                    strcpy(link_status,line);
                    ready=states[i].testable;
                    ok=states[i].ok;
                    break;
                }
            }
            fclose(file);
        }
    }
    if (mask!=(1u<<9)) holding=0;
    else if (ready && holding<120 && ++holding==120) {
        FILE *file=fopen("/run/sq-ethernet/request","w");
        if (file) fclose(file);
    }
    print_at(157,210,link_status,1,ok ? MINT : AMBER);
    if (mask!=(1u<<2) || !*ssh_ip) select_hold=0;
    else if (select_hold<60) ++select_hold;
    if (*ssh_ip) {
        if (select_hold==60) show_until=frame+600;
        if (frame<show_until) {
            rect(9,36,302,110,PANEL);
            print_at(16,44,"SQ BENCH   SSH",2,TYPE);
            print_at(16,66,ssh_ip,3,MINT);
            print_at(16,96,"MATCH THIS HOST CODE ON THE PC",1,DIM);
            for (unsigned j=0; j<4; ++j) {
                char group[5]={0};
                memcpy(group,&ssh_tag[j*4],4);
                print_at(14+j*74,112,group,3,AMBER);
            }
        }
        rect(12,209,139,10,BG);
        print_at(13,210,"HOLD SELECT   SSH",1,TYPE);
    } else if (ssh_pending) {
        rect(12,209,139,10,BG);
        print_at(13,210,"SSH WAIT   USE PAD",1,AMBER);
    }
    if (ready) {
        print_at(241,210,"HOLD X TEST",1,TYPE);
        rect(241,219,holding*66/120,1,AMBER);
    }
}
#endif

static void render(unsigned mask)
{
    static const unsigned ids[] = {4,5,6,7,8,0,9,1,10,11,2,3};
    static const char *const labels[] = {
        "UP","DOWN","LEFT","RIGHT","A","B","X","Y","L","R","SELECT","START"
    };
    unsigned count = 0;
    char label[32];
    rect(0,0,W,H,BG);
    rect(12,12,4,16,MINT);
    print_at(23,13,"SQ CHECK",2,TYPE);
    print_at(185,17,"LIVE",1,AMBER);
    print_at(224,17,"SEEN",1,MINT);
    print_at(263,17,"IDLE",1,DIM);
    for (unsigned i = 0; i < 12; ++i) {
        unsigned x = 12 + 75*(i%4), y = 41 + 35*(i/4), bit = 1u << ids[i];
        bool now = mask & bit, done = heard & bit;
        if (done) ++count;
        rect(x,y,71,30,now ? AMBER : PANEL);
        rect(x,y+27,71,3,now ? AMBER : done ? MINT : TEAL);
        unsigned size = strlen(labels[i]) > 5 ? 1 : 2;
        print_at(x+36-strlen(labels[i])*3*size,y+(size == 1 ? 10 : 7),
                 labels[i],size,now ? BG : done ? MINT : TYPE);
    }
    snprintf(label,sizeof label,"INPUTS  %02u/12",count);
    print_at(13,153,label,1,count == 12 ? MINT : TYPE);
    rect(102,154,204,5,PANEL);
    rect(102,154,17*count,5,MINT);
    if (tone && (channel == 1 || channel == 2)) {
        print_at(13,172,channel == 1 ? "LEFT TONE   440 HZ" : "RIGHT TONE   660 HZ",1,AMBER);
    } else {
        print_at(13,172,"L / R   LEFT / RIGHT TONE",1,DIM);
    }
    print_at(13,185,"Y   CHANGE SAVE MARKER",1,DIM);
    snprintf(label,sizeof label,"SAVE %03u",(unsigned)sram[4]);
    print_at(211,175,label,2,MINT);
    if (!(frame%120)) update_status();
    print_at(13,198,status,1,MINT);
    print_at(13,210,"START + SELECT   MENU",1,TYPE);
#ifdef SQ_USB_ETHERNET
    render_link(mask);
#endif
    rect(13,222,294,2,TEAL);
    rect(13+(frame/2)%285,221,10,4,MINT);
    video(screen,W,H,W*sizeof(uint16_t));
}

static void sound(void)
{
    for (unsigned i = 0; i < 800; ++i) {
        int value = 0;
        if (tone) {
            unsigned t = ((channel == 1 || channel == 2) ? CHANNEL_SAMPLES : TAP_SAMPLES) - tone;
            int volume = t < 240 ? (int)t : tone < 480 ? (int)tone/2 : 240;
            int ramp = (int)(t * pitch / 375 % 128);
            value = ((ramp > 63 ? 127-ramp : ramp)-32) * volume / 3;
            --tone;
        }
        audio[2*i] = channel == 2 ? 0 : value;
        audio[2*i+1] = channel == 1 ? 0 : value;
    }
    if (batch) batch(audio,800);
    else if (sample)
        for (unsigned i = 0; i < 800; ++i) sample(audio[2*i],audio[2*i+1]);
}

void retro_run(void)
{
    unsigned mask = 0;
    poll_pad();
    for (unsigned id = 0; id < 12; ++id)
        if (input(0,JOYPAD,0,id)) mask |= 1u << id;
    unsigned pressed = mask & ~previous;
    if (memcmp(sram,"SQC1",4)) {
        memset(sram,0,sizeof sram);
        memcpy(sram,"SQC1",4);
    }
    if (pressed & 2) ++sram[4];
    if (pressed) {
        channel = (pressed >> 10) & 3;
        /* Longer listening window on L/R with unchanged amplitude. */
        tone = (channel == 1 || channel == 2) ? CHANNEL_SAMPLES : TAP_SAMPLES;
        pitch = channel == 1 ? 440 : channel == 2 ? 660 : 550;
        fprintf(stderr,"SQ check input %03x seen %03x save %u\n",
                mask, heard|mask, (unsigned)sram[4]);
    }
    heard |= mask;
    previous = mask;
    render(mask);
    sound();
    ++frame;
}

void retro_set_environment(bool (*cb)(unsigned, void *))
{
    /* 1.7.4 disables SRAM for cores claiming no-content support, even
     * when an actual file was selected. Require the bundled .sqtest. */
    bool contentless = false;
    environment = cb;
    cb(SUPPORT_NO_GAME,&contentless);
}
void retro_set_video_refresh(void (*cb)(const void *,unsigned,unsigned,size_t)) { video=cb; }
void retro_set_audio_sample(void (*cb)(int16_t,int16_t)) { sample=cb; }
void retro_set_audio_sample_batch(size_t (*cb)(const int16_t *,size_t)) { batch=cb; }
void retro_set_input_poll(void (*cb)(void)) { poll_pad=cb; }
void retro_set_input_state(int16_t (*cb)(unsigned,unsigned,unsigned,unsigned)) { input=cb; }
unsigned retro_api_version(void) { return 1; }
void retro_get_system_info(struct system_info *out)
{
    *out = (struct system_info){"SQ Check","1.1","sqtest",false,false};
}
void retro_get_system_av_info(struct av_info *out)
{
    *out = (struct av_info){{W,H,W,H,4.0f/3.0f},{60.0,48000.0}};
}
void retro_reset(void) {
    frame=previous=heard=tone=0;
#ifdef SQ_USB_ETHERNET
    holding=0;
    show_until=select_hold=0;
    ssh_pending=false;
    ssh_ip[0]='\0';
#endif
}
void retro_init(void) { status[0]='\0'; retro_reset(); }
void retro_deinit(void) {}
void retro_set_controller_port_device(unsigned port, unsigned device)
{
    (void)port; (void)device;
}
bool retro_load_game(const void *data)
{
    int format = 2; /* RGB565 */
    if (!data) return false;
    retro_reset();
    memset(sram,0,sizeof sram);
    return environment(PIXEL_FORMAT,&format);
}
bool retro_load_game_special(unsigned type, const void *data, size_t count)
{
    (void)type; (void)data; (void)count;
    return false;
}
void retro_unload_game(void) {}
unsigned retro_get_region(void) { return 0; }
void *retro_get_memory_data(unsigned id) { return id == 0 ? sram : NULL; }
size_t retro_get_memory_size(unsigned id) { return id == 0 ? sizeof sram : 0; }
void retro_cheat_reset(void) {}
void retro_cheat_set(unsigned index, bool enabled, const char *code)
{
    (void)index; (void)enabled; (void)code;
}
size_t retro_serialize_size(void) { return 40; }
bool retro_serialize(void *data, size_t size)
{
    if (size < 40) return false;
    uint8_t *bytes = data;
    memcpy(bytes,sram,32);
    memcpy(bytes+32,&heard,4);
    memcpy(bytes+36,&frame,4);
    return true;
}
bool retro_unserialize(const void *data, size_t size)
{
    if (size != 40 || memcmp(data,"SQC1",4)) return false;
    const uint8_t *bytes = data;
    unsigned keys;
    memcpy(&keys,bytes+32,4);
    if (keys > 0xfff) return false;
    heard=keys;
    previous=tone=0;
    memcpy(sram,bytes,32);
    memcpy(&frame,bytes+36,4);
    return true;
}
