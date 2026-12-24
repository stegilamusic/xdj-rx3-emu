/* rx3-ns.c - runs a command inside the engine's folder, as an ordinary user: no root, no container program.
 *
 *   rx3-ns <engine folder> <data folder> <user's folder> <command> [arguments]
 *
 * A user namespace makes this process "root" in a small world of its own: it can mount what the engine needs and start the
 * firmware's chroot, and has no more power over the computer than the user has. Mounts and processes go away with it.
 * Inside: /data, /user, /host/media, /host/run/media, /host/mnt (where desktops mount the USB drives; a drive connected later shows
 * up too), /dev and /proc. Linked statically, so that it runs on any distribution. AppArmor (Ubuntu 23.10 and later) only lets
 * programs it knows do this: hence apparmor.profile, which names this file.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <sched.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/prctl.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

static void die(const char *what) { fprintf(stderr, "rx3-ns: %s: %s\n", what, strerror(errno)); exit(1); }

static void put(const char *file, const char *fmt, ...) {
   char text[128]; va_list a; va_start(a, fmt); int n = vsnprintf(text, sizeof text, fmt, a); va_end(a);
   int fd = open(file, O_WRONLY); if (fd < 0 || write(fd, text, n) != n) die(file);
   close(fd);
}

static const char *root;
static char *at(const char *path) { static char p[4][4096]; static int i; i = (i + 1) & 3; snprintf(p[i], sizeof p[i], "%s%s", root, path); return p[i]; }
static void bind(const char *from, const char *to, int must) {
   if (mount(from, at(to), NULL, MS_BIND | MS_REC, NULL) && must) die(from);
}

static pid_t child;
static void pass(int sig) { if (child > 0) kill(child, sig); }
static void relay(void) {
   struct sigaction s; memset(&s, 0, sizeof s); s.sa_handler = pass; s.sa_flags = SA_RESTART;
   sigaction(SIGTERM, &s, NULL); sigaction(SIGINT, &s, NULL); sigaction(SIGHUP, &s, NULL);
}
static int code(int status) { return WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status); }

int main(int argc, char **argv) {
   if (argc < 5) { fprintf(stderr, "usage: %s <engine folder> <data folder> <user's folder> <command> [arguments]\n", argv[0]); return 2; }
   int uid = geteuid(), gid = getegid(), status; root = argv[1];

   if (unshare(CLONE_NEWUSER | CLONE_NEWNS | CLONE_NEWPID)) {
      fprintf(stderr, "rx3-ns: this system does not let programs create user namespaces (%s).\n", strerror(errno));
      return 3;
   }
   put("/proc/self/setgroups", "deny"); put("/proc/self/uid_map", "0 %d 1\n", uid); put("/proc/self/gid_map", "0 %d 1\n", gid);

   relay();
   if ((child = fork()) < 0) die("fork");
   if (child) {                                   /* outside: waits, and passes on the signals */
      while (waitpid(child, &status, 0) < 0) if (errno != EINTR) die("waitpid");
      return code(status);
   }

   /* inside, process 1 of the new world */
   prctl(PR_SET_PDEATHSIG, SIGTERM);
   if (mount("none", "/", NULL, MS_REC | MS_SLAVE, NULL)) {      /* what the system mounts later arrives here, not the other way round */
      fprintf(stderr, "rx3-ns: this system creates user namespaces without powers (%s): its AppArmor profile is missing.\n", strerror(errno));
      return 3;
   }
   if (mount(root, root, NULL, MS_BIND, NULL)) die(root);
   bind("/dev", "/dev", 1); bind(argv[2], "/data", 1); bind(argv[3], "/user", 1);
   if (mount("tmpfs", at("/run"), "tmpfs", MS_NOSUID | MS_NODEV, "mode=755") || mount("tmpfs", at("/tmp"), "tmpfs", MS_NOSUID | MS_NODEV, "mode=1777")) die("tmpfs");
   if (mount("tmpfs", at("/host"), "tmpfs", MS_NOSUID | MS_NODEV, "mode=755")) die("/host");
   mkdir(at("/host/media"), 0755); mkdir(at("/host/mnt"), 0755); mkdir(at("/host/run"), 0755); mkdir(at("/host/run/media"), 0755);
   bind("/media", "/host/media", 0); bind("/mnt", "/host/mnt", 0);
   bind("/run", "/host/run", 0);                  /* whole: /run/media does not exist until the first drive is connected */
   if (mount("proc", at("/proc"), "proc", MS_NOSUID | MS_NODEV | MS_NOEXEC, NULL)) die("/proc");
   if (chroot(root) || chdir("/")) die("chroot");

   if ((child = fork()) < 0) die("fork");
   if (!child) { execv(argv[4], argv + 4); die(argv[4]); }
   int mine = child;                              /* process 1 must collect the orphans of everybody */
   for (;;) {
      pid_t p = wait(&status);
      if (p == mine) return code(status);
      if (p < 0 && errno != EINTR) return 1;
   }
}
