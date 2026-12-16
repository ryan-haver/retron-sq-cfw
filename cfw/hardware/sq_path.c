/* SQ Path: a small original GBA test program for HLE emulators.
 * Built without a vendor logo, BIOS, copyrighted game data or support library.
 * SRAM holds only the number of collected diamonds, saturated at 99. */
typedef unsigned char u8;
typedef unsigned short u16;
#define REG(x) (*(volatile u16 *)(0x04000000u + (x)))
#define SCREEN ((volatile u16 *)0x06000000u)
#define SAVE ((volatile u8 *)0x0e000000u)
#define RGB(r,g,b) ((r) | ((g)<<5) | ((b)<<10))
#define DARK RGB(2,5,9)
#define LIGHT RGB(28,31,31)
#define MINT RGB(9,28,22)
#define GOLD RGB(31,22,7)
#define EDGE RGB(5,11,15)

__asm__(".section .entry,\"ax\",%progbits\n"
        ".arm\n.global _start\n_start:\n"
        "b run\n"
        ".byte 0x24\n"
        ".org 0xa0\n"
        ".ascii \"SQ PATH     \"\n"
        ".ascii \"SQ01\"\n.ascii \"00\"\n.byte 0x96\n"
        ".org 0xc0\n"
        "run:\n"
        "ldr sp, =0x03007f00\n"
        "b play\n.ltorg\n"
        ".ascii \"SRAM_V113\"\n.balign 4\n"
        ".previous\n");

/* Columns, least-significant bit at the top. */
static const u8 glyphs[36][3] = {
    {31,17,31},{18,31,16},{29,21,23},{21,21,31},{7,4,31},
    {23,21,29},{31,21,29},{1,1,31},{31,21,31},{23,21,31},
    {30,5,30},{31,21,10},{31,17,17},{31,17,14},{31,21,17},
    {31,5,1},{31,17,29},{31,4,31},{17,31,17},{24,16,31},
    {31,4,27},{31,16,16},{31,2,31},{31,14,31},{31,17,31},
    {31,5,7},{15,9,31},{31,5,26},{23,21,29},{1,31,1},
    {31,16,31},{15,16,15},{31,8,31},{27,4,27},{3,28,3},{25,21,19}
};

static void rect(int x, int y, int w, int h, u16 color)
{
    for (int j=y; j<y+h; ++j)
        for (int i=x; i<x+w; ++i) SCREEN[240*j+i]=color;
}
static void label(int x, int y, const char *text, int s, u16 color)
{
    for (; *text; ++text, x+=4*s) {
        if (*text==' ') continue;
        int g=*text<='9' ? *text-'0' : *text-'A'+10;
        for (int i=0;i<3;++i)
            for (int j=0;j<5;++j)
                if (glyphs[g][i]&(1<<j)) rect(x+i*s,y+j*s,s,s,color);
    }
}
static void score(unsigned total)
{
    char digits[3];
    digits[0]='0';
    digits[1]='0';
    digits[2]=0;
    while (total>=10) { ++digits[0]; total-=10; }
    digits[1]+=total;
    rect(208,8,22,11,DARK);
    label(208,8,digits,2,GOLD);
}
static void chime(unsigned rate)
{
    /* Route square wave 1 to both speakers. Short hardware envelope. */
    REG(0x80)=0x1177;
    REG(0x82)=2;
    REG(0x60)=0;
    REG(0x62)=0x5180;
    REG(0x64)=(u16)(0x8000|rate);
}
__attribute__((noreturn)) void play(void)
{
    static const u8 targets[][2]={{66,82},{122,44},{205,86},{171,122},
        {89,109},{39,53},{189,40},{137,77}};
    int x=26,y=82;
    unsigned last=0,total=0,frame=0;
    if (SAVE[0]=='S' && SAVE[1]=='Q' && SAVE[2]=='P' && SAVE[3]==1 &&
        SAVE[4]<=99 && (unsigned)SAVE[4]+SAVE[5]==255) total=SAVE[4];
    SAVE[0]='S'; SAVE[1]='Q'; SAVE[2]='P'; SAVE[3]=1;
    SAVE[4]=(u8)total; SAVE[5]=(u8)(255-total);
    REG(0x84)=0x80;
    REG(0)=0x0080;
    rect(0,0,240,160,DARK);
    rect(6,24,228,113,EDGE);
    rect(8,26,224,109,DARK);
    label(10,8,"SQ PATH",2,MINT);
    label(154,8,"SAVED",2,LIGHT);
    label(13,144,"DPAD MOVE   A FAST   B HOME",2,LIGHT);
    score(total);
    REG(0)=0x0403;
    for (;;) {
        while (REG(6)>=160) {}
        while (REG(6)<160) {}
        unsigned keys=(~REG(0x130))&1023;
        int speed=(keys&1)?3:1;
        rect(x-5,y-5,11,11,DARK);
        x+=speed*((!!(keys&16))-(!!(keys&32)));
        y+=speed*((!!(keys&128))-(!!(keys&64)));
        if (x<14) x=14;
        if (x>225) x=225;
        if (y<32) y=32;
        if (y>128) y=128;
        if ((keys&~last)&2) { x=26; y=82; chime(1750); }
        last=keys;
        int tx=targets[total&7][0],ty=targets[total&7][1];
        if (x>tx-9 && x<tx+9 && y>ty-9 && y<ty+9 && total<99) {
            rect(tx-6,ty-6,13,13,DARK);
            ++total;
            SAVE[4]=(u8)total; SAVE[5]=(u8)(255-total);
            score(total);
            chime(1880);
            tx=targets[total&7][0]; ty=targets[total&7][1];
        }
        for (int i=-5;i<=5;++i) {
            int r=5-(i<0?-i:i);
            rect(tx-r,ty+i,2*r+1,1,GOLD);
        }
        rect(tx-1,ty-1,3,3,(frame&16)?LIGHT:GOLD);
        rect(x-4,y-4,9,9,MINT);
        rect(x-2,y-2,5,5,DARK);
        rect(x-1,y-1,3,3,LIGHT);
        ++frame;
    }
}
