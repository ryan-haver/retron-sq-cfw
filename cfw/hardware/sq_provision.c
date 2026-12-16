/* Single-use first boot for the opt-in universal image.
 * The production binary accepts no path. Never called on ordinary releases.
 * A separate test build accepts regular, single-link fixture files only.
 */
#define _GNU_SOURCE
#define _FILE_OFFSET_BITS 64
#include <errno.h>
#include <fcntl.h>
#include <linux/blkpg.h>
#include <linux/fs.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <unistd.h>
#include "sq_layout.h"

enum { S = 512, ENTRY_BYTES = 16384, RESERVED = 32, BATCH = 128 * 1024 };
static uint8_t primary[34*S], backup[33*S], buffer[BATCH];
static int disk = -1;
static uint64_t size;
static unsigned spc, fat, clusters;

static void check(int success, const char *why)
{
    if (!success) {
        fprintf(stderr,"SQ card setup stopped: %s\n",why);
        exit(1);
    }
}
static void set16(uint8_t *p, uint16_t x)
{
    p[0]=(uint8_t)x; p[1]=(uint8_t)(x>>8);
}
static void set32(uint8_t *p, uint32_t x)
{
    set16(p,(uint16_t)x); set16(p+2,(uint16_t)(x>>16));
}
static uint32_t crc(const uint8_t *p, size_t bytes)
{
    uint32_t x=~0u;
    for (;bytes;--bytes) {
        x ^= *p++;
        for (int i=0; i<8; ++i) x = (x>>1) ^ ((x&1) ? 0xedb88320u : 0u);
    }
    return ~x;
}
static void read_bytes(uint64_t off, void *dest, size_t n)
{
    check(n<=size && off<=size-n, "read range");
    check(pread(disk,dest,n,(off_t)off)==(ssize_t)n,"short read");
}
static void compare(uint64_t off, const void *expected, size_t n)
{
    check(n<=sizeof buffer,"comparison length");
    read_bytes(off,buffer,n);
    check(!memcmp(buffer,expected,n),"unexpected GPT or readback mismatch");
}
static void blank(uint64_t start, uint64_t end, int erased_ok)
{
    while (start<end) {
        size_t n=end-start>BATCH ? BATCH : (size_t)(end-start);
        read_bytes(start,buffer,n);
        check((!buffer[0] || (erased_ok && buffer[0]==255)) &&
              !memcmp(buffer,buffer+1,n-1),"nonblank area, preserving the card");
        start+=n;
    }
}
static void write_bytes(uint64_t off, const void *data, size_t n)
{
    check(n<=size && off<=size-n && off%S==0 && n%S==0, "write range");
    check((off==0 && n==sizeof primary) || off>=(uint64_t)START*S,
          "write outside GPT and ROMS");
    check(pwrite(disk,data,n,(off_t)off)==(ssize_t)n,"short write");
}
static void commit(uint64_t off, const void *data, size_t n)
{
    write_bytes(off,data,n);
    check(!fsync(disk),"flush failed");
    compare(off,data,n);
}
static void set_gpt(uint32_t sectors, int expand)
{
    /* Supported layouts are below 2^31 sectors. High words start at zero. */
    memcpy(primary,compact,sizeof primary);
    memcpy(backup,compact_backup,sizeof backup);
    uint8_t *entries=primary+2*S;
    if (expand) {
        set32(primary+458,sectors-1);
        set32(entries+5*128+40,sectors-34);
    }
    memcpy(backup,entries,ENTRY_BYTES);
    uint8_t *a=primary+S,*b=backup+ENTRY_BYTES;
    set32(a+32,sectors-1);
    set32(b+24,sectors-1);
    set32(b+72,sectors-33);
    for (int i=0; i<2; ++i) {
        uint8_t *h=i ? b : a;
        set32(h+48,sectors-34);
        set32(h+88,crc(entries,ENTRY_BYTES));
        set32(h+16,0);
        set32(h+16,crc(h,92));
    }
}

static unsigned checksum(const char *s)
{
    unsigned sum=0;
    for (int i=0; i<11; ++i) sum=(((sum&1)*128)+(sum>>1)+(uint8_t)s[i])&255;
    return sum;
}
static size_t entry(uint8_t *where, const char *name, const char *alias, unsigned kind,
                    unsigned cluster, unsigned length)
{
    /* The optional long names below are fixed ASCII, encoded as VFAT UTF-16. */
    uint8_t *p=where;
    size_t n=name ? strlen(name) : 0;
    unsigned parts=(n+12)/13;
    const uint8_t pos[]={1,3,5,7,9,14,16,18,20,22,24,28,30};
    check(strlen(alias)==11 && n<=52,"invalid directory template");
    for (unsigned i=parts;i;--i) {
        p[0]=i|(i==parts ? 0x40 : 0);
        p[11]=15;
        p[13]=checksum(alias);
        for (unsigned j=0;j<13;++j) {
            unsigned ix=(i-1)*13+j;
            set16(p+pos[j],ix<n ? (uint8_t)name[ix] : ix==n ? 0 : 0xffff);
        }
        p+=32;
    }
    memcpy(p,alias,11);
    p[11]=kind;
    set16(p+16,0x5821); set16(p+18,0x5821); set16(p+24,0x5821);
    set16(p+26,cluster);
    set32(p+28,length);
    return (size_t)(p-where)+32;
}

static void layout_fat(unsigned count)
{
    /* Reserve enough entries for every cluster before counting FAT overhead. */
    spc=count<=16777216 ? 8 : count<=33554432 ? 16 : count<=67108864 ? 32 : 64;
    fat=(count-RESERVED+2*spc+128*spc+1)/(128*spc+2);
    while ((count-RESERVED-2*fat)/spc+2>fat*128) ++fat;
    clusters=(count-RESERVED-2*fat)/spc;
    check(clusters>=65525 && clusters<=0x0ffffff5,"FAT32 cluster count");
}

static void make_fat(unsigned sectors)
{
    uint64_t start=(uint64_t)START*S, data=start+(RESERVED+2*fat)*(uint64_t)S;
    uint64_t step=spc*S;
    uint8_t bpb[S]={0}, info[S]={0}, page[S]={0};
    const char test[]="SQ self-test v1\n";
    const char note[]="RetroN SQ\r\nCopy your games into Roms. Use SQ Hardware Check.sqtest for inputs and audio.\r\nTry SQ Path.gba in Game Boy Advance. Use the D-pad to collect gold diamonds. A moves faster and B returns home.\r\nSaves and reports are on Linux userdata. Never format that partition in Windows.\r\n";
    const char *folders[]={"Nintendo - Game Boy","Nintendo - Game Boy Color",
        "Nintendo - Game Boy Advance","Nintendo - Nintendo Entertainment System",
        "Nintendo - Super Nintendo Entertainment System"};
    const char *shortnames[]={"GB         ","GBC        ","GBA        ","NES        ","SNES       "};
    check(data+10*step<=size-33*S && sizeof sq_path<=step,"volume metadata too large");
    /* All old p6 sectors were verified zero. The old backup and any erased
     * flash beyond it must likewise be zero before FAT metadata is laid out. */
    static const uint8_t zeros[BATCH]={0};
    uint64_t left=(uint64_t)(COMPACT_SECTORS-33)*S;
    uint64_t end=data+10*step;
    if (end<left+33*S) end=left+33*S;
    while (left<end) {
        size_t n=end-left>BATCH ? BATCH : (size_t)(end-left);
        read_bytes(left,buffer,n);
        if (memcmp(buffer,zeros,n)) write_bytes(left,zeros,n);
        left+=n;
    }
    memcpy(bpb,"\xeb\x58\x90" "MSWIN4.1",11);
    set16(bpb+11,S); bpb[13]=spc; set16(bpb+14,RESERVED); bpb[16]=2;
    bpb[21]=0xf8; set16(bpb+24,63); set16(bpb+26,255); set32(bpb+28,START);
    set32(bpb+32,sectors); set32(bpb+36,fat); set32(bpb+44,2);
    set16(bpb+48,1); set16(bpb+50,6);
    bpb[64]=0x80; bpb[66]=0x29; set32(bpb+67,0x53510000u ^ sectors);
    memcpy(bpb+71,"ROMS       FAT32   ",19);
    bpb[510]=0x55; bpb[511]=0xaa;
    memcpy(info,"RRaA",4); memcpy(info+484,"rrAa",4);
    set32(info+488,clusters-10); set32(info+492,12);
    info[510]=0x55; info[511]=0xaa;
    set32(page,0x0ffffff8);
    for (unsigned i=1;i<=11;++i) set32(page+4*i,0x0fffffff);
    write_bytes(start+RESERVED*S,page,S);
    write_bytes(start+(RESERVED+fat)*(uint64_t)S,page,S);
    memset(page,0,S);
    size_t n=entry(page,NULL,"ROMS       ",8,0,0);
    n+=entry(page+n,"Roms","ROMS~1     ",16,3,0);
    entry(page+n,NULL,"README  TXT",32,10,sizeof note-1);
    write_bytes(data,page,S);
    uint8_t directory[2048]={0};
    n=entry(directory,NULL,".          ",16,3,0);
    n+=entry(directory+n,NULL,"..         ",16,0,0);
    for (unsigned i=0;i<5;++i) {
        n+=entry(directory+n,folders[i],shortnames[i],16,4+i,0);
        memset(page,0,S);
        entry(page,NULL,".          ",16,4+i,0);
        entry(page+32,NULL,"..         ",16,3,0);
        if (i==2) entry(page+64,"SQ Path.gba","SQPATH  GBA",32,11,sizeof sq_path);
        write_bytes(data+step*(2+i),page,S);
    }
    n+=entry(directory+n,"SQ Hardware Check.sqtest","SQCHECK SQT",32,9,sizeof test-1);
    check(n<sizeof directory,"directory overflow");
    write_bytes(data+step,directory,sizeof directory);
    memset(page,0,S);
    memcpy(page,test,sizeof test-1);
    write_bytes(data+7*step,page,S);
    memset(page,0,S);
    memcpy(page,note,sizeof note-1);
    write_bytes(data+8*step,page,S);
    write_bytes(data+9*step,sq_path,sizeof sq_path);
    write_bytes(start+S,info,S);
    write_bytes(start+7*S,info,S);
    commit(start+6*S,bpb,S);
    compare(data+step,directory,sizeof directory);
    compare(data+9*step,sq_path,sizeof sq_path);
    commit(start,bpb,S);
}

#ifndef SQ_FILE_TEST
static unsigned long attr(const char *path)
{
    FILE *file=fopen(path,"r");
    unsigned long value=0;
    check(file && fscanf(file,"%lu",&value)==1,"missing kernel attribute");
    fclose(file);
    return value;
}
static void live_identity(int fd, unsigned part)
{
    struct stat st;
    check(!fstat(fd,&st) && S_ISBLK(st.st_mode) && major(st.st_rdev)==179 &&
          minor(st.st_rdev)==part,"incorrect SD node");
    char type[16];
    FILE *file=fopen("/sys/class/block/mmcblk0/device/type","r");
    check(file && fgets(type,sizeof type,file) && !strcmp(type,"SD\n"),"not an SD card");
    fclose(file);
    check(attr("/sys/class/block/mmcblk0p6/start")==START &&
          attr("/sys/class/block/mmcblk0p6/size")==COMPACT_SECTORS-START-33 &&
          attr("/sys/class/block/mmcblk0/size")==size/S,"unexpected SD geometry");
}
#endif

int main(int argc, char **argv)
{
#ifdef SQ_FILE_TEST
    struct stat info;
    check(argc==2 && !lstat(argv[1],&info) && S_ISREG(info.st_mode) && info.st_nlink==1,
          "test requires one single-link regular file");
    disk=open(argv[1],O_RDWR|O_NOFOLLOW|O_CLOEXEC);
    check(disk>=0 && !fstat(disk,&info) && S_ISREG(info.st_mode) && info.st_nlink==1,
          "test fixture changed");
    size=info.st_size;
#else
    (void)argv;
    check(argc==1 && geteuid()==0,"only the init hook may request first boot");
    int sector_bytes=0;
    disk=open("/dev/mmcblk0",O_RDWR|O_NOFOLLOW|O_CLOEXEC);
    check(disk>=0 && !ioctl(disk,BLKGETSIZE64,&size) &&
          !ioctl(disk,BLKSSZGET,&sector_bytes) && sector_bytes==S,"card not available");
    live_identity(disk,0);
    int part=open("/dev/mmcblk0p6",O_RDONLY|O_EXCL|O_NOFOLLOW|O_CLOEXEC);
    check(part>=0,"ROMS partition is mounted or in use");
    live_identity(part,6);
#endif
    check(size>=1024ULL*1024*1024 && size<(1ULL<<40) && size%S==0,
          "expected 1 GiB to under 1 TiB with 512-byte sectors");
    uint32_t sectors=size/S;
    uint32_t available=sectors-START-33;
    layout_fat(available);
    uint64_t original_end=(uint64_t)COMPACT_SECTORS*S;
    uint64_t first=(uint64_t)START*S;
    uint64_t metadata=first+(RESERVED+2*fat+spc*10)*(uint64_t)S;
    uint64_t last=size-sizeof backup;
    check(metadata<last,"no room for ROMS");
    /* Some SQ boots relocate the GPT headers to the physical geometry before
     * Linux starts. Accept only the exact matching pair, with all entries,
     * protective MBR and the old, compact backup unchanged. */
    read_bytes(0,buffer,sizeof compact);
    int relocated=memcmp(buffer,compact,sizeof compact)!=0;
    if (relocated) {
        set_gpt(sectors,0);
        compare(0,primary,sizeof primary);
        compare(last,backup,sizeof backup);
    }
    compare(original_end-sizeof backup,compact_backup,sizeof compact_backup);
    blank(first,original_end-sizeof backup,0);
    if (metadata>original_end) blank(original_end,metadata,1);
    if (relocated) compare(last,backup,sizeof backup);
    else blank(last,size,1);
    compare(0,relocated ? primary : compact,sizeof compact);
    compare(original_end-sizeof backup,compact_backup,sizeof compact_backup);
    set_gpt(sectors,1);
#ifndef SQ_FILE_TEST
    live_identity(disk,0);
    live_identity(part,6);
#endif
    /* New backup first. Do not disturb the old backup before readback of
     * both new tables. No loader, kernel or userdata sector is rewritten. */
    commit(last,backup,sizeof backup);
    commit(0,primary,sizeof primary);
    compare(last,backup,sizeof backup);
    make_fat(available);
    compare(0,primary,sizeof primary);
    compare(last,backup,sizeof backup);
    printf("Expanded ROMS to %u sectors with %u sectors/cluster.\n",available,spc);
#ifndef SQ_FILE_TEST
    check(!ioctl(part,BLKFLSBUF),"partition cache refresh failed, cold boot required");
    close(part);
    struct blkpg_partition change={.start=(long long)first,
        .length=(long long)available*S,.pno=6};
    struct blkpg_ioctl_arg change_arg={.op=BLKPG_RESIZE_PARTITION,
        .datalen=sizeof change,.data=&change};
    check(!ioctl(disk,BLKPG,&change_arg) &&
          attr("/sys/class/block/mmcblk0p6/size")==available,
          "new layout verified, cold boot required to refresh partition size");
#endif
    check(!close(disk),"close error");
    return 0;
}
