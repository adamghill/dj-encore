// in-process sampler: a thread suspends the target thread, reads pc/lr and walks fp.
#include <mach/mach.h>
#include <mach-o/dyld.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <stdint.h>
#define D 48
#define MAXS 200000
typedef struct {uint64_t f[D]; int n;} S;
static S *buf; static volatile int run; static int cnt; static pthread_t th; static thread_act_t tgt;
static uint64_t lo,hi; static int us;
#define STRIP(x) ((x)&0x0000007fffffffffULL)
static void* loop(void*a){
  unsigned r=1;
  while(run && cnt<MAXS){
    r=r*1103515245+12345; usleep(us/2+(r>>8)%us);
    if(thread_suspend(tgt)) continue;
    arm_thread_state64_t st; mach_msg_type_number_t c=ARM_THREAD_STATE64_COUNT;
    S*s=&buf[cnt]; int n=0;
    if(!thread_get_state(tgt,ARM_THREAD_STATE64,(thread_state_t)&st,&c)){
      s->f[n++]=STRIP(arm_thread_state64_get_pc(st)); s->f[n++]=STRIP(arm_thread_state64_get_lr(st));
      uint64_t fp=arm_thread_state64_get_fp(st);
      while(n<D && fp>=lo && fp<hi-16 && !(fp&7)){ uint64_t*p=(uint64_t*)fp; uint64_t nx=p[0]; s->f[n++]=STRIP(p[1]); if(nx<=fp)break; fp=nx;}
      s->n=n; cnt++;
    }
    thread_resume(tgt);
  } return 0;}
int samp_start(int u){ us=u; if(!buf)buf=calloc(MAXS,sizeof(S)); cnt=0;run=1; tgt=mach_thread_self();
  pthread_t me=pthread_self(); hi=(uint64_t)pthread_get_stackaddr_np(me); lo=hi-pthread_get_stacksize_np(me);
  return pthread_create(&th,0,loop,0);}
int samp_stop(const char*path){ run=0; pthread_join(th,0); FILE*f=fopen(path,"w");
  for(uint32_t i=0;i<_dyld_image_count();i++) fprintf(f,"I %llx %s\n",(unsigned long long)_dyld_get_image_header(i),_dyld_get_image_name(i));
  for(int i=0;i<cnt;i++){fprintf(f,"S"); for(int j=0;j<buf[i].n;j++)fprintf(f," %llx",(unsigned long long)buf[i].f[j]); fputc('\n',f);} fclose(f); return cnt;}
