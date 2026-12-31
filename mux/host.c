#define _GNU_SOURCE
#include <ctype.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <pty.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

// Linux host boundary. One poll set per workspace; only the daemon owns PTYs.
enum { LIMIT=192, PACKET=131072, REQUEST=1, CLIENT, MASTER };
static struct pollfd watch[LIMIT];
static int role[LIMIT], pid[LIMIT], listener, current, count=1, directory;
static char workspace[65];
static int command;
static pid_t retiring[LIMIT];
static long deadline[LIMIT];
static long now_ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC,&t);
    return t.tv_sec*1000+t.tv_nsec/1000000;
}
static void reap(void) {
    int done;
    while ((done=waitpid(-1,NULL,WNOHANG))>0) {
        if (done==command) command=0;
        for (int j=1;j<count;j++) if (pid[j]==done) pid[j]=0;
        for (int j=0;j<LIMIT;j++) if (retiring[j]==done) retiring[j]=0;
    }
    long now=now_ms();
    for (int j=0;j<LIMIT;j++)
        if (retiring[j] && now>=deadline[j]) kill(retiring[j],SIGKILL);
}
// Bounded per-PTY pending writes. Drain in poll, including when a child stops reading.
static struct { char *data; size_t off,len; long handoff; } queue[LIMIT];
// An alternate screen can disappear just before Bash's prompt hook starts.
// Keep early input in the existing queue until tty echo stops, with a hard
// deadline in case the application stays in canonical mode.
void oy_typeahead(int32_t i) {
    queue[i].handoff=now_ms()+20;
}
static int echoing(int i) {
    struct termios t;
    if (queue[i].handoff>now_ms() && !tcgetattr(watch[i].fd,&t) &&
        (t.c_lflag & (ECHO|ICANON))==(ECHO|ICANON)) return 1;
    queue[i].handoff=0;
    return 0;
}
static volatile sig_atomic_t stop;
int32_t oy_pid(int32_t i) { return i?pid[i]:getpid(); }
static void interrupt(int sig) { stop=sig; }

static int valid(const char *s) {
    if (!*s || strlen(s)>64) return 0;
    for (;*s;s++) if (!isalnum((unsigned char)*s) && *s!='_' && *s!='-') return 0;
    return 1;
}
static int trusted(int fd) {
    struct ucred c;
    socklen_t n=sizeof c;
    return !getsockopt(fd,SOL_SOCKET,SO_PEERCRED,&c,&n) && c.uid==geteuid();
}
static int dial(const char *name, int serve) {
    struct sockaddr_un a={.sun_family=AF_UNIX};
    snprintf(a.sun_path,sizeof a.sun_path,"/proc/self/fd/%d/%.64s",directory,name);
    int fd=socket(AF_UNIX,SOCK_SEQPACKET|SOCK_CLOEXEC,0);
    if (fd<0) return -1;
    if (serve) {
        unlinkat(directory,name,0);
        if (!bind(fd,(void*)&a,sizeof a) && !listen(fd,32)) return fd;
    } else if (!connect(fd,(void*)&a,sizeof a) && trusted(fd)) return fd;
    close(fd);
    return -1;
}
// A leading NUL distinguishes a workspace handoff from rendered terminal bytes.
// Only the requesting client moves; other clients keep their original socket.
int32_t oy_visit(int32_t i,const char *name,uint64_t len,int32_t pane) {
    if (i<=0 || i>=count || role[i]!=CLIENT || len>64) return 0;
    char packet[96]={0};
    memcpy(packet+1,name,len);
    if (!valid(packet+1)) return 0;
    int n=snprintf(packet+len+2,sizeof packet-len-2,"visit%c%d",0,pane);
    return send(watch[i].fd,packet,len+2+n,MSG_DONTWAIT)==(ssize_t)(len+2+n);
}
static int writeall(int fd,const void *data,size_t n) {
    const char *p=data;
    while(n) {
        ssize_t r=write(fd,p,n);
        if (r<0 && errno==EINTR) continue;
        if (r<=0) return -1;
        p+=r; n-=r;
    }
    return 0;
}
// Length of an unfinished paste delimiter or SGR mouse report at the end.
static size_t partial(const char *s,size_t n) {
    for (size_t k=n<24?n:24;k;k--) {
        const char *tail=s+n-k;
        if (k<=5 && (!memcmp(tail,"\033[200~",k) || !memcmp(tail,"\033[201~",k))) return k;
        if (k<3 || memcmp(tail,"\033[<",3)) continue;
        size_t i=3;
        while (i<k && (isdigit((unsigned char)tail[i]) || tail[i]==';')) i++;
        if (i==k) return k;
    }
    return 0;
}
static int attach(int fd) {
    struct termios saved,raw;
    if (tcgetattr(0,&saved)) return 1;
    raw=saved;
    cfmakeraw(&raw);
    if (tcsetattr(0,TCSANOW,&raw)) return 1;
    char buf[PACKET];
    const char *enter="\033[?1049h\033[?2004h";
    const char *leave="\033[0m\033[?1l\033[?25h\033[?1000l\033[?1002l\033[?1003l\033[?1006l\033[?2004l\033[?1049l";
    writeall(1,enter,strlen(enter));
    struct pollfd p[]={{fd,POLLIN,0},{0,POLLIN,0}};
    struct winsize last={0}, size;
    size_t held=0;
    char keys[8192+32];
    while(!stop) {
        if (!ioctl(0,TIOCGWINSZ,&size) && memcmp(&size,&last,sizeof size)) {
            last=size;
            int n=snprintf(buf,sizeof buf,"R%u %u",size.ws_row,size.ws_col);
            if (send(fd,buf,n,0)<0) break;
        }
        int ready=poll(p,2,40);
        if (ready<0) { if(errno==EINTR) continue; break; }
        if (p[0].revents) {
            ssize_t n=read(fd,buf,sizeof buf);
            if (n<=0) break;
            if (buf[0]==0) {
                char *end=memchr(buf+1,0,n-1);
                if (!end || !valid(buf+1) || end+1>=buf+n) continue;
                int next=dial(buf+1,0);
                if (next<0) continue;
                if (send(next,end+1,buf+n-end-1,0)<0) { close(next); continue; }
                close(fd);
                p[0].fd=fd=next;
                last=(struct winsize){0};
            } else if (writeall(1,buf,n)) break;
        }
        if (p[1].revents || (held && !ready)) {
            keys[0]='I';
            size_t n=held;
            if (p[1].revents) {
                ssize_t r=read(0,keys+1+held,8192);
                if (r<=0) break;
                n+=r;
            }
            // A terminal read can split either sequence.
            held=ready?partial(keys+1,n):0;
            if (n>held && send(fd,keys,n-held+1,0)<0) break;
            if (held) memmove(keys+1,keys+1+n-held,held);
        }
    }
    tcsetattr(0,TCSANOW,&saved);
    writeall(1,leave,strlen(leave));
    return 0;
}
static int private_dir(int base,const char *name) {
    if (mkdirat(base,name,0700) && errno!=EEXIST) return -1;
    int fd=openat(base,name,O_RDONLY|O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC);
    struct stat st;
    if (fd<0 || fstat(fd,&st) || st.st_uid!=geteuid() || (st.st_mode&077)) return -1;
    return fd;
}
int32_t oy_start(const char *data,uint64_t len) {
    if (len>=PACKET) return 1;
    char buf[PACKET+1];
    memcpy(buf,data,len); buf[len]=0;
    char *socket=buf, *name=socket+strlen(socket)+1;
    if (name>=buf+len || !valid(socket) || !valid(name)) return 1;
    char *cmd=name+strlen(name)+1;
    if (cmd>=buf+len) return 1;
    strcpy(workspace,name);
    char base[64];
    snprintf(base,sizeof base,"/tmp/oyster-%u",geteuid());
    int root=private_dir(AT_FDCWD,base);
    if (root<0 || (directory=private_dir(root,socket))<0) return 1;
    close(root);
    signal(SIGPIPE,SIG_IGN);
    struct sigaction sa={.sa_handler=interrupt};
    sigaction(SIGTERM,&sa,NULL); sigaction(SIGHUP,&sa,NULL); sigaction(SIGINT,&sa,NULL);
    if (!strcmp(cmd,"list")) {
        DIR *dir=fdopendir(directory);
        if (!dir) return 1;
        struct dirent *e;
        while ((e=readdir(dir))) if (valid(e->d_name)) {
            int c=dial(e->d_name,0);
            if (c>=0) { puts(e->d_name); close(c); }
        }
        closedir(dir);
        return 0;
    }
    int boot=!strcmp(cmd,"spawn") && cmd+6<buf+len && !strcmp(cmd+6,"session");
    if (boot && flock(directory,LOCK_EX)) return 1;
    int fd=dial(name,0);
    if (fd<0 && boot) {
        listener=dial(name,1);
        if (listener<0) return 1;
        int child=fork();
        if (child<0) return 1;
        if (!child) {
            setsid();
            int null=open("/dev/null",O_RDWR);
            for (int i=0;i<3;i++) dup2(null,i);
            if (null>2) close(null);
            watch[0]=(struct pollfd){listener,POLLIN,0};
            return 2;
        }
        close(listener);
        fd=dial(name,0);
    }
    if (boot) flock(directory,LOCK_UN);
    if (fd<0 || send(fd,cmd,len-(cmd-buf),0)<0) return 1;
    if (!strcmp(cmd,"attach")) return attach(fd);
    ssize_t n=read(fd,buf,sizeof buf);
    if (n<1) return 1;
    writeall(buf[0]?2:1,buf+1,n-1);
    return !!buf[0];
}
static int add(int fd,int type,int child) {
    int i=1;
    while(i<count && role[i]) i++;
    if (i==LIMIT) { close(fd); return -1; }
    if (i==count) count++;
    watch[i]=(struct pollfd){fd,POLLIN,0};
    role[i]=type; pid[i]=child;
    return i;
}
static void drop(int i) {
    if (!role[i]) return;
    if (role[i]==MASTER) {
        int group=tcgetpgrp(watch[i].fd);
        if (group>0) kill(-group,SIGHUP);
        if (pid[i]>0) {
            kill(pid[i],SIGHUP);
            int j=0;
            while (j<LIMIT && retiring[j]) j++;
            if (j==LIMIT) kill(pid[i],SIGKILL);
            else { retiring[j]=pid[i]; deadline[j]=now_ms()+400; }
            pid[i]=0;
        }
    }
    close(watch[i].fd);
    free(queue[i].data);
    memset(&queue[i],0,sizeof queue[i]);
    watch[i].fd=-1; role[i]=0;
}
void oy_close(int32_t i) {
    if (i>0) drop(i);
    else for (int j=1;j<count;j++)
        if (i<0 || role[j]==CLIENT) drop(j);
    if (i<0) {
        unlinkat(directory,workspace,0);
        long end=now_ms()+600;
        while (now_ms()<end) {
            reap();
            int j=0;
            while(j<LIMIT && !retiring[j]) j++;
            if(j==LIMIT) break;
            usleep(10000);
        }
    }
}
static time_t minute;
int32_t oy_clock(void) {
    time_t now=time(NULL);
    struct tm local;
    minute=now/60;
    if (!localtime_r(&now,&local)) return 0;
    return local.tm_hour*60+local.tm_min;
}
int32_t oy_next(char *buf,uint64_t cap,int32_t *source) {
    static int pos=0;
    while(!stop) {
        reap();
        if (time(NULL)/60!=minute) return -2;
        int timeout=command?5:250;
        for(int j=1;j<count;j++) {
            if(role[j]==CLIENT) watch[j].events=command?0:POLLIN;
            if(queue[j].len && queue[j].handoff) {
                if (echoing(j)) { watch[j].events=POLLIN; timeout=1; }
                else watch[j].events=POLLIN|POLLOUT;
            }
        }
        if (poll(watch,count,timeout)<=0) continue;
        for (int k=0;k<count;k++) {
            int i=pos=(pos+1)%count;
            if (!watch[i].revents) continue;
            if (!i) {
                int fd=accept4(listener,NULL,NULL,SOCK_CLOEXEC);
                if (fd>=0) {
                    if (trusted(fd)) add(fd,REQUEST,0);
                    else close(fd);
                }
                break;
            }
            if ((watch[i].revents&POLLOUT) && queue[i].len) {
                ssize_t w=write(watch[i].fd,queue[i].data+queue[i].off,queue[i].len);
                if (w>0) {
                    queue[i].off+=w;
                    queue[i].len-=w;
                    if (!queue[i].len) watch[i].events=POLLIN;
                }
                if (!(watch[i].revents&~POLLOUT)) continue;
            }
            ssize_t n=read(watch[i].fd,buf,role[i]==MASTER?16384:cap);
            if (n<0 && (errno==EINTR || errno==EAGAIN)) continue;
            if (n<=0) {
                int master=role[i]==MASTER;
                drop(i);
                if (!master) continue;
                *source=i; return 0;
            }
            current=i;
            *source=role[i]==MASTER?i:role[i]==CLIENT?-i:0;
            return n;
        }
    }
    return -1;
}
void oy_reply(int32_t code,const char *s,uint64_t n) {
    if (code==2) { role[current]=CLIENT; return; }
    char status=code;
    struct iovec v[]={{&status,1},{(void*)s,n}};
    struct msghdr msg={.msg_iov=v,.msg_iovlen=2};
    sendmsg(watch[current].fd,&msg,MSG_NOSIGNAL);
    drop(current);
}
void oy_frame(const char *s,uint64_t n) {
    for(int i=1;i<count;i++) if(role[i]==CLIENT) {
        for(uint64_t at=0;at<n;at+=65536) {
            if(send(watch[i].fd,s+at,n-at>65536?65536:n-at,MSG_DONTWAIT)<0) {
                drop(i); break;
            }
        }
    }
}
// One packet to one client, so a dropped send cannot leave half an escape
// sequence behind.
int32_t oy_tell(int32_t i,const char *s,uint64_t n) {
    if (i<=0 || i>=count || role[i]!=CLIENT || n>PACKET) return 0;
    return send(watch[i].fd,s,n,MSG_DONTWAIT)==(ssize_t)n;
}
// Replace the automatic layout. A failure keeps the previous file.
void oy_save(const char *name,uint64_t len,const char *s,uint64_t n) {
    char path[4096], tmp[4096+8];
    if (!len || len>=sizeof path) return;
    memcpy(path,name,len); path[len]=0;
    snprintf(tmp,sizeof tmp,"%s.tmp",path);
    int fd=open(tmp,O_WRONLY|O_CREAT|O_TRUNC|O_NOFOLLOW|O_CLOEXEC,0600);
    if (fd<0) return;
    int bad=writeall(fd,s,n);
    if (close(fd) || bad || rename(tmp,path)) unlink(tmp);
}
// The user closed the workspace, so there is nothing to recover. At shutdown
// programs can die just before our own SIGTERM arrives: wait for it and keep
// the layout in that case.
void oy_forget(const char *name,uint64_t len,int32_t asked) {
    char path[4096];
    if (!len || len>=sizeof path) return;
    memcpy(path,name,len); path[len]=0;
    for (int i=0;!asked && !stop && i<15;i++) usleep(10000);
    if (!stop) unlink(path);
}
void oy_write(int32_t i,const char *s,uint64_t n) {
    if (role[i]!=MASTER || !n) return;
    if (!queue[i].len && (!queue[i].handoff || !echoing(i))) {
        ssize_t w=write(watch[i].fd,s,n);
        if (w>0) { n-=w; s+=w; }
        if (!n) return;
    }
    if (queue[i].len+n>4*1024*1024) return;
    if (queue[i].off && queue[i].len)
        memmove(queue[i].data,queue[i].data+queue[i].off,queue[i].len);
    queue[i].off=0;
    char *p=realloc(queue[i].data,queue[i].len+n);
    if (!p) return;
    queue[i].data=p;
    memcpy(p+queue[i].len,s,n);
    queue[i].len+=n;
    watch[i].events|=POLLOUT;
}
void oy_resize(int32_t i,int32_t rows,int32_t cols) {
    struct winsize size={rows,cols,0,0};
    ioctl(watch[i].fd,TIOCSWINSZ,&size);
}
int32_t oy_cwd(int32_t i,char *out,uint64_t cap) {
    char path[64];
    snprintf(path,sizeof path,"/proc/%d/cwd",pid[i]);
    int n=readlink(path,out,cap);
    return n<0?0:n;
}
int32_t oy_spawn(const char *data,uint64_t len,int32_t rows,int32_t cols) {
    if(!len || len>=PACKET) return -1;
    char buf[PACKET+1], *args[4096];
    memcpy(buf,data,len); buf[len]=0;
    int n=0;
    for(char *p=buf; p<=buf+len;p+=strlen(p)+1) {
        if(n==4095) return -1;
        args[n++]=p;
    }
    args[n]=NULL;
    if(n<2) return -1;
    int master=-1;
    struct winsize size={rows,cols,0,0};
    int child=rows?forkpty(&master,NULL,NULL,&size):fork();
    if (child<0) return -1;
    if (!child) {
        signal(SIGPIPE,SIG_DFL);
        if (chdir(args[0])) _exit(126);
        setenv("TERM","xterm-256color",1);
        setenv("OYSTER_WORKSPACE",workspace,1);
        execvp(args[1],args+1);
        _exit(127);
    }
    if (!rows) {
        if (n<3 || strcmp(args[2],"refreshbar")) command=child;
        return 0;
    }
    fcntl(master,F_SETFD,FD_CLOEXEC);
    fcntl(master,F_SETFL,O_NONBLOCK);
    return add(master,MASTER,child);
}
