/* rx3-inode.c - the files of NTFS disks as the player sees them, linked into fbshim.so.
 *
 * The player is 32-bit and asks about files with the old functions (__xstat, __fxstat, readdir), where the file's number (inode) has 32
 * bits. That is enough on FAT32/exFAT drives; on the NTFS disks that Windows hands to Linux the number has 64, glibc answers "Value too
 * large" and the player shows "E-8306: NO FILE" though the track is there (menus and cover art are read with the 64-bit functions, so they
 * appear). Here the number is folded into 32 bits: all the player needs is that it is not zero. Sizes that do not fit in 32 bits remain an
 * error, as on the console.
 *
 * Built -nostdlib like the rest of the shim: the structures are those of glibc 2.13 armel, written by hand. */
typedef unsigned long long u64;
typedef unsigned u32;

struct st32 {
   u64 dev; unsigned short pad1; u32 ino, mode, nlink, uid, gid; u64 rdev; unsigned short pad2;
   int size, blksize, blocks, times[6]; u32 unused[2];
};
struct st64 {
   u64 dev; u32 pad1, ino32, mode, nlink, uid, gid; u64 rdev; unsigned short pad2;
   long long size; int blksize; long long blocks; int times[6]; u64 ino;
};
struct de32 { u32 ino; int off; unsigned short len; unsigned char type; char name[1]; };
struct de64 { u64 ino; long long off; unsigned short len; unsigned char type; char name[1]; };
#define AT(s, m, n) _Static_assert(__builtin_offsetof(struct s, m) == n, #s "." #m)
AT(st32, ino, 12); AT(st32, rdev, 32); AT(st32, size, 44); AT(st32, times, 56); _Static_assert(sizeof(struct st32) == 88, "stat");
AT(st64, mode, 16); AT(st64, size, 48); AT(st64, blocks, 64); AT(st64, ino, 96); _Static_assert(sizeof(struct st64) == 104, "stat64");
AT(de64, len, 16); AT(de64, name, 19); AT(de32, len, 8); AT(de32, name, 11);

extern void *dlsym(void *, const char *);
extern int *__errno_location(void);
extern int __xstat64(int, const char *, struct st64 *);
extern int __lxstat64(int, const char *, struct st64 *);
extern int __fxstat64(int, int, struct st64 *);
extern struct de64 *readdir64(void *);

#define EOVERFLOW 75
#define NEXT(name) ({ static __typeof__(&name) f; if (!f) f = (__typeof__(&name))dlsym((void *)-1, #name); f; })

static u32 fold(u64 ino) { u32 n = (u32)ino ^ (u32)(ino >> 32); return n || !ino ? n : 1; }

static int narrow(const struct st64 *a, struct st32 *b)
{
   if (a->size != (int)a->size || a->blocks != (int)a->blocks) { *__errno_location() = EOVERFLOW; return -1; }
   b->dev = a->dev; b->pad1 = 0; b->ino = fold(a->ino); b->mode = a->mode; b->nlink = a->nlink; b->uid = a->uid; b->gid = a->gid;
   b->rdev = a->rdev; b->pad2 = 0; b->size = (int)a->size; b->blksize = a->blksize; b->blocks = (int)a->blocks;
   for (int i = 0; i < 6; i++) b->times[i] = a->times[i];
   b->unused[0] = b->unused[1] = 0;
   return 0;
}

/* The real function first; only if the number does not fit is the question asked again in 64 bits. */
#define WRAP(name, wide, type) \
   int name(int ver, type what, struct st32 *out) \
   { \
      int r = NEXT(name)(ver, what, out); struct st64 s; \
      if (r == 0 || *__errno_location() != EOVERFLOW || wide(ver, what, &s) != 0) return r; \
      return narrow(&s, out); \
   }
WRAP(__xstat, __xstat64, const char *)
WRAP(__lxstat, __lxstat64, const char *)
WRAP(__fxstat, __fxstat64, int)

/* The 32-bit entry is written inside the 64-bit one, eight bytes further on: from "len" onwards the two are the same. */
struct de32 *readdir(void *dir)
{
   struct de64 *a = readdir64(dir);
   if (!a) return 0;
   struct de32 *b = (struct de32 *)((char *)a + 8);
   u32 ino = fold(a->ino); int off = (int)a->off;
   b->ino = ino; b->off = off; b->len = (unsigned short)(a->len - 8);
   return b;
}
