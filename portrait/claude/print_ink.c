// 명암 → 가는 획. E = 목표 진하기 − 지금까지 그은 먹(흐린 값). E가 가장 큰 곳에서 시작해 결을 따라 긋는다.
#include <stdlib.h>
#include <math.h>
#include <string.h>
typedef unsigned long long u64; static u64 s=88172645463325252ULL;
static double rnd(){s^=s<<13;s^=s>>7;s^=s<<17;return (s>>11)/9007199254740992.0;}
static int W,H; static float *E,*S,*VX,*VY,*WM; static unsigned char*M;
static inline float at(const float*a,float x,float y){int i=(int)x,j=(int)y;if(i<0)i=0;if(j<0)j=0;if(i>W-2)i=W-2;if(j>H-2)j=H-2;float f=x-i,g=y-j;const float*p=a+(long)j*W+i;return (p[0]*(1-f)+p[1]*f)*(1-g)+(p[W]*(1-f)+p[W+1]*f)*g;}
static int in(float x,float y){return x>=1&&y>=1&&x<W-2&&y<H-2&&M[(long)((int)(y+.5f))*W+(int)(x+.5f)];}
// 결에 수직으로 남은 먹의 합 = 필요한 선 굵기
static float need(float x,float y,float nx,float ny,float sg,float*shift){float a=0,m=0,R=2.2f*sg,d=R/5;if(d<.6f)d=.6f;for(float t=-R;t<=R+1e-3f;t+=d){float g=expf(-t*t/(2*sg*sg)),e=at(E,x+nx*t,y+ny*t);a+=e*g*d;if(e>0)m+=e*g*t*d;}
 *shift=a>1e-3f?m/a:0;return a*1.35f;}
static void dir(float x,float y,float px,float py,float*dx,float*dy){int i=(int)(x+.5f),j=(int)(y+.5f);float a=VX[(long)j*W+i],b=VY[(long)j*W+i];if(a*px+b*py<0){a=-a;b=-b;}*dx=a;*dy=b;}
static float smooth01(float t){return t<0?0:t>1?1:t*t*(3-2*t);}
static void seg(float x0,float y0,float x1,float y1,float w,float sg){ // 굵기 w인 선분을 sg로 흐린 모양만큼 E에서 뺌 (선분 길이만큼 나눠 뺌)
 float dx=x1-x0,dy=y1-y0,L=hypotf(dx,dy);if(L<1e-4f)return;dx/=L;dy/=L;float R=w/2+2.5f*sg;
 int a=(int)fmaxf(0,fminf(x0,x1)-R),b=(int)fminf(W-1,fmaxf(x0,x1)+R+1),c=(int)fmaxf(0,fminf(y0,y1)-R),d=(int)fminf(H-1,fmaxf(y0,y1)+R+1);
 float k=1/(1.41421f*sg);
 for(int j=c;j<=d;j++)for(int i=a;i<=b;i++){float u=(i-x0)*dx+(j-y0)*dy,v=-(i-x0)*dy+(j-y0)*dx;if(fabsf(v)>R||u<-R||u>L+R)continue;
  float pv=.5f*(erff((v+w/2)*k)-erff((v-w/2)*k)),pu=.5f*(erff(u*k)-erff((u-L)*k));E[(long)j*W+i]-=pv*pu;}}
// out: x,y,w 이어 붙임, len: 획마다 점 수. 돌려주는 값 = 획 수
int run(int w_,int h_,float*E_,float*S_,float*vx,float*vy,float*wmax,unsigned char*mask,float wmin,float thr,float step,float lmin_,int maxs,int maxp,float*out,int*len,int ntry,float maxlen){
 W=w_;H=h_;E=E_;S=S_;VX=vx;VY=vy;WM=wmax;M=mask;int ns=0,np=0,fail=0;float bx[2][6000],by[2][6000],bw[2][6000];
 long nid=0;int*id=malloc(sizeof(int)*(long)W*H);for(long i=0;i<(long)W*H;i++)if(M[i])id[nid++]=i;
 while(ns<maxs&&fail<400&&np<maxp-13000){
  float best=0;int bi=-1;for(int k=0;k<ntry;k++){int q=id[(long)(rnd()*nid)];int x=q%W,y=q/W;if(x<3||y<3||x>W-4||y>H-4)continue;float sg=S[q];float nx=-VY[q],ny=VX[q],sh;float r=need(x,y,nx,ny,sg,&sh);float sc=r/wmin;if(sc>best){best=sc;bi=q;}}
  if(bi<0||best<thr){fail++;continue;}
  float x=bi%W,y=bi/W,sh;need(x,y,-VY[bi],VX[bi],S[bi],&sh);x+=-VY[bi]*sh;y+=VX[bi]*sh;if(!in(x,y)){fail++;continue;}
  int n[2];float tot=0;
  for(int sd=0;sd<2;sd++){int m=0;float cx=x,cy=y,px=(sd?-1:1)*VX[bi],py=(sd?-1:1)*VY[bi];int low=0,keep=0;
   while(m<5900&&tot<maxlen){float dx,dy;if(!in(cx,cy))break;dir(cx,cy,px,py,&dx,&dy);dx=.45f*px+.55f*dx;dy=.45f*py+.55f*dy;float l=hypotf(dx,dy);if(l<.3f)break;dx/=l;dy/=l;if(dx*px+dy*py<.86f)break;
    float sg=at(S,cx,cy),r=need(cx,cy,-dy,dx,sg,&sh),wm=at(WM,cx,cy);
    bx[sd][m]=cx;by[sd][m]=cy;bw[sd][m]=fminf(wm,fmaxf(wmin,r));m++;
    if(r<.55f*wmin){if(++low>2)break;}else{low=0;keep=m;}
    float c=sh*.18f;if(c>.35f*step)c=.35f*step;if(c<-.35f*step)c=-.35f*step;
    cx+=dx*step-dy*c;cy+=dy*step+dx*c;px=dx;py=dy;tot+=step;}
   n[sd]=keep;}
  int N=n[0]+(n[1]>0?n[1]-1:0);float sg0=S[bi],lmin=lmin_*(sg0>4?2.2f:1.f);
  if(N<3||(N-1)*step<lmin){E[bi]-=.12f;for(int a=-1;a<2;a++)for(int b=-1;b<2;b++)E[bi+a*W+b]-=.08f;continue;}
  float*o=out+3L*np;int c=0;for(int i=n[1]-1;i>0;i--,c++){o[3*c]=bx[1][i];o[3*c+1]=by[1][i];o[3*c+2]=bw[1][i];}
  for(int i=0;i<n[0];i++,c++){o[3*c]=bx[0][i];o[3*c+1]=by[0][i];o[3*c+2]=bw[0][i];}
  for(int r=0;r<3;r++){float pw=o[2];for(int i=1;i<c-1;i++){float t=o[3*i+2];o[3*i+2]=.25f*pw+.5f*t+.25f*o[3*i+5];pw=t;}}
  for(int i=0;i<c;i++){float e=fminf(i,c-1-i)*step,t=smooth01((e+.8f)/(4*wmin));o[3*i+2]=fmaxf(.6f*wmin,o[3*i+2]*(.45f+.55f*t));} // 양 끝은 붓처럼 가늘게
  for(int i=0;i+1<c;i++)seg(o[3*i],o[3*i+1],o[3*i+3],o[3*i+4],.5f*(o[3*i+2]+o[3*i+5]),at(S,o[3*i],o[3*i+1]));
  len[ns++]=c;np+=c;fail=0;}
 free(id);return ns;}
