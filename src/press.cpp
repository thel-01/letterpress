// The scanner works in pixels of the final page, origin at the top left.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>
using namespace std;
namespace {
using Byte = unsigned char;
struct Random {
    uint32_t state;
    float unit() {
        state ^= state << 13; state ^= state >> 17; state ^= state << 5;
        return float(state >> 8) * (1.f/16777216);
    }
    float noise() { return unit() + unit() - 1; }
};
struct Vec { float x,y; };
struct Sheet {
    float w,h,side,phase,press,skew,corner;
    bool reverse;
    Sheet(float width,float height,int page) : w(width),h(height) {
        int spread=page/2;
        Random r{0x83da538bu + 0x9e3779b9u*uint32_t(spread)};
        side=page%2 ? 1 : -1;
        phase=6.283185f*r.unit(); press=.90f+.17f*r.unit();
        reverse=spread%5==3;
        skew=((side>0?.18f:.45f)-.13f+.24f*r.unit())*.01745329f;
        if(spread%4==2) skew=-skew;
        corner=(page%5==0 || page%5==3) ? .52f+.56f*r.unit() : 0;
    }
    struct Section {
        float lift,reach,seam,edge;
    };
    Section section(float t) const {
        float v=reverse?1-t:t;
        v+=.031f*sin(8*v+phase)+.012f*sin(21*v+phase);
        float e=.5f+.5f*sin(4.8f*t+phase);
        return {press*(.315f+.72f*v),.044f+.061f*v,
            side*(.0034f*(.57f-t)+.00055f*sin(13*t+phase)),corner*e*e*e*e*e};
    }
    Vec project(float x,float y) const {
        float u=clamp(side>0 ? x/w : 1-x/w,0.f,1.f), t=y/h;
        auto s=section(t);
        float z=.043f*s.lift*exp(-abs(u-s.seam)/s.reach);
        float e=.009f*s.edge*exp((u-1)/.042f);
        float a=clamp(min(x,w-x)/(.045f*w),0.f,1.f);
        float b=clamp(min(y,h-y)/(.045f*h),0.f,1.f);
        return {x+a*(side*w*(z*z/(4*s.reach)-e*e/.168f)-skew*(y-h*.5f)),
                y+b*(skew*(x-w*.5f)-(z+e)*w*(t-.5f)*.65f)};
    }
    Vec inverse(float x,float y) const {
        Vec p{x,y};
        for(int i=0;i<4;i++){
            auto q=project(p.x,p.y); p.x+=x-q.x; p.y+=y-q.y;
        }
        return p;
    }
};

struct Field {
    int nx, sx, sy;
    vector<float> grid;
    Field(int w,int h,int x,int y,Random &rng):nx(w/x+2),sx(x),sy(y),grid(nx*(h/y+2)){
        for(float &v:grid) v=rng.noise();
    }
    static float smooth(float t){ return t*t*(3-2*t); }
    float at(int x,int y) const {
        int i=(y/sy)*nx+x/sx;
        float u=smooth(float(x%sx)/sx),v=smooth(float(y%sy)/sy);
        return (1-v)*(grid[i]*(1-u)+grid[i+1]*u)
                 +v*(grid[i+nx]*(1-u)+grid[i+nx+1]*u);
    }
};

#ifndef PRESS_TRIAL
#define PRESS_TRIAL 3
#endif
constexpr bool movement = PRESS_TRIAL & 1;
constexpr bool dryInk = PRESS_TRIAL & 2;
constexpr bool lateLoss = PRESS_TRIAL & 4;

void lift(Byte *pixels,const Byte *original,int w,int h,int page,bool late){
    Random seed{0x2545ab19u+uint32_t(page)*0xb5297a4du};
    Field patch(w,h,22,16,seed), grain(w,h,5,3,seed),pit(w,h,2,2,seed);
    for(int y=0;y<h;y++) for(int x=0;x<w;x++){
        int i=y*w+x;
        if(original[i]<180) continue;
        float weakness=.52f*patch.at(x,y)+.72f*grain.at(x,y)+pit.at(x,y);
        float loss=clamp((weakness-.80f)*3.5f,0.f,1.f)*(original[i]-180)/75.f;
        if(late){
            if(loss>.5f) pixels[i]=255;
        } else pixels[i]=Byte(original[i]*(1-loss)+.5f);
    }
}

// Interpolate box averages to avoid jumps as type crosses sensor rows.
void expose(const Sheet &s,const Byte *src,int stride,int sw,int sh,Byte *dst,int w,int h,int page) {
    Random seed{0x92b31e55u+uint32_t(page)*0x91e10da5u};
    Field sideways(w,h,8,6,seed),vertical(w,h,7,5,seed);
    auto sum=[stride](const Byte *p){return p[0]+p[1]+p[stride]+p[stride+1];};
    for(int y=0;y<h;y++){
        Vec a=s.inverse(.5f,y+.5f);
        for(int x=0;x<w;){
            int n=min(32,w-x);
            auto b=s.inverse(x+n+.5f,y+.5f);
            float dx=(b.x-a.x)/n,dy=(b.y-a.y)/n;
            for(int k=0;k<n;k++,x++){
                float ox=movement?.78f*sideways.at(x,y):0.f;
                float oy=movement?.60f*vertical.at(x,y):0.f;
                float u=clamp((a.x+k*dx+ox)*sw/w-1,0.f,float(sw-3));
                float v=clamp((a.y+k*dy+oy)*sh/h-1,0.f,float(sh-3));
                int i=int(u),j=int(v);
                auto p=src+j*stride+i;
                float f=u-i,g=v-j;
                float ink=(sum(p)*(1-f)+sum(p+1)*f)*(1-g)
                         +(sum(p+stride)*(1-f)+sum(p+stride+1)*f)*g;
                dst[y*w+x]=Byte(255.5f-.25f*ink);
            }
            a=b;
        }
    }
}

// Randomize the threshold without changing the error passed to the next cell.
template<class Density>
void screen(Byte *out,int w,int h,int pitch,int left,int right,Random &r,Density density) {
    vector<float> curr(w+2),next(w+2);
    for(int y=0;y<h;y+=pitch){
        int dir=(y/pitch)%2 ? -1:1;
        int count=(right-left+pitch-1)/pitch;
        for(int n=0;n<count;n++){
            int j=dir>0?n+1:count-n, x=left+(j-1)*pitch;
            float value=density(x,y);
            if(value<=0) continue;
            float total=value+curr[j];
            bool mark=total>.5f+(.094f+min(value,.23f)*.54f)*(2*r.unit()-1);
            if(mark){
                int sx=x,sy=y;
                if(pitch>1 && value<.32f && r.unit()<.68f) {
                    sx+=int(r.unit()*3)-1; sy+=int(r.unit()*3)-1;
                }
                for(int v=max(0,sy);v<min(h,sy+pitch);++v)
                    for(int u=max(0,sx);u<min(w,sx+pitch);++u)
                        out[v*w+u]=0;
            }
            float e=(total-mark)/16;
            curr[j+dir]+=7*e; next[j-dir]+=3*e; next[j]+=5*e; next[j+dir]+=e;
        }
        curr.swap(next); fill(next.begin(),next.end(),0.f);
    }
}

void shadow(const Sheet &s,Byte *out,int w,int h,Random &r){
    int reach=int(.23f*w), pitch=clamp(int(w/1100.f+.5f),1,3);
    int left=s.side>0 ? 0:w-reach;
    vector<Sheet::Section> rows(h);
    for(int y=0;y<h;y++) rows[y]=s.section(float(y)/h);
    screen(out,w,h,pitch,left,left+reach,r,[&](int x,int y){
        auto row=rows[y]; float t=float(y)/h;
        float u=s.side>0 ? float(x)/w : 1.f-float(x)/w;
        float d=abs(u-row.seam+.0004f*r.noise());
        float z=row.lift*exp(-d/row.reach);
        float rate=.356f*max(0.f,z-(s.side<0?.30f:.105f));
        if(d<.006f){
            float v=sin(47*t+s.phase); v*=v; v*=v;
            rate+=exp(-d*d/.0000021f)*max(0.f,z-.14f)*(.42f+.21f*v*v);
        }
        float q=max(0.f,u-.096f);
        return min(.88f,rate*exp(-q*q/.0024f)*(1+.29f*r.noise()));
    });
    if(s.corner>0){
        int margin=max(1,w/45),start=s.side>0?w-margin:0;
        screen(out,w,h,pitch,start,start+margin,r,[&](int x,int y){
            float d=s.side>0?1.f-float(x)/w:float(x)/w;
            return .13f*max(0.f,rows[y].edge*exp(-d/.042f)-.72f);
        });
    }
}

struct Transfer {
    Random seed;
    Field contact, tooth, fibre;
    vector<Byte> mass;
    Transfer(const vector<Byte>& ink,int w,int h,int page):
        seed{0x21f5da61u+uint32_t(page)*0x765123b9u},
        contact(w,h,13,9,seed), tooth(w,h,5,4,seed), fibre(w,h,4,2,seed), mass(w*h){
        vector<int> col(w);
        for(int y=-4;y<4;y++) for(int x=0;x<w;x++)
            col[x]+=ink[clamp(y,0,h-1)*w+x];
        for(int y=0;y<h;y++){
            for(int x=0;x<w;x++){
                col[x]+=ink[min(h-1,y+4)*w+x];
                if(y) col[x]-=ink[max(0,y-5)*w+x];
            }
            int sum=0;
            for(int x=-4;x<4;x++) sum+=col[clamp(x,0,w-1)];
            for(int x=0;x<w;x++){
                sum+=col[min(w-1,x+4)];
                if(x) sum-=col[max(0,x-5)];
                mass[y*w+x]=Byte(sum/81);
            }
        }
    }
};

void print(const vector<Byte> &ink,Byte *out,int w,int h,Random &r,float gain,int page,const Sheet &sheet,float dpi){
    Transfer paper(ink,w,h,page);
    vector<Byte> tones(w*h), blur(w*h), peak(w*h), floor(w*h);
    // Separable lens and local limits. 7 taps, sigma about 1.5 sensor cells.
    for(int y=0;y<h;y++){
        auto row=ink.data()+y*w;
        for(int x=0;x<w;x++){
            auto p=row+clamp(x,3,w-4);
            int idx=y*w+x;
            blur[idx]=(p[-3]+3*p[-2]+6*p[-1]+8*p[0]+6*p[1]+3*p[2]+p[3]+14)/28;
            peak[idx]=max({p[-3],p[-2],p[-1],p[0],p[1],p[2],p[3]});
            floor[idx]=min({p[-3],p[-2],p[-1],p[0],p[1],p[2],p[3]});
        }
    }
    vector<int> col(w);
    constexpr int half=11, span=half*2+1;
    for(int y=-half;y<half;y++) for(int x=0;x<w;x++)
        col[x]+=ink[clamp(y,0,h-1)*w+x];
    vector<float> pressure(w/10+2);
    for(auto &v:pressure) v=r.noise();
    for(int y=0;y<h;y++){
        if(y%6==0) for(auto &v:pressure) v=.55f*v+.65f*r.noise();
        int sum=0;
        for(int x=0;x<w;x++) {
            col[x]+=ink[min(h-1,y+half)*w+x];
            if(y) col[x]-=ink[max(0,y-half-1)*w+x];
        }
        for(int x=-half;x<half;x++) sum+=col[clamp(x,0,w-1)];
        for(int x=0;x<w;x++){
            sum+=col[min(w-1,x+half)];
            if(x) sum-=col[max(0,x-half-1)];
            int idx=y*w+x, j=clamp(y,3,h-4)*w+x;
            out[idx]=255;
            auto p=peak.data()+j;
            int hi=max({p[-3*w],p[-2*w],p[-w],p[0],p[w],p[2*w],p[3*w]});
            if(!hi) continue;
            p=floor.data()+j;
            int lo=min({p[-3*w],p[-2*w],p[-w],p[0],p[w],p[2*w],p[3*w]});
            // Anchor noise to coordinates so an edit cannot reshuffle the rest of the page.
            uint32_t key=uint32_t(idx)+uint32_t(page)*0x9e3779b9u;
            key=(key^(key>>16))*0x7feb352du;
            key=(key^(key>>15))*0x846ca68bu;
            Random spot{key^(key>>16)};
            int v=ink[idx];
            if(hi-lo<42 || hi<95){
                if(v>248) {
                    float pore=paper.fibre.at(x,y)+.52f*paper.tooth.at(x,y);
                    if(spot.unit()>.0007f && pore<.988f) out[idx]=0;
                } else tones[idx]=v;
                continue;
            }
            p=blur.data()+j;
            float avg=(p[-3*w]+3*p[-2*w]+6*p[-w]+8*p[0]+6*p[w]+3*p[2*w]+p[3*w])/28.f;
            float f=(x%10)*.1f;
            float local=pressure[x/10]*(1-f)+pressure[x/10+1]*f;
            float response=(avg-lo)/(hi-lo);
            float surround=sum/float(span*span);
            float dark=clamp((surround-123)/43.f,0.f,1.f);
            float threshold=.5f-gain+dark*(gain+.09f)+.064f*spot.noise()+.063f*local;
            float drop=0;
            if(hi>=220 && lo<65 && dark<.5f){
                float mass=paper.mass[idx]/float(hi);
                float thin=clamp((.355f-mass)/.17f,0.f,1.f);
                float grain=paper.fibre.at(x,y);
                float dry=paper.contact.at(x,y)*.80f+paper.tooth.at(x,y)*.76f;
                float weak=max(0.f,dry+.13f*grain-.09f);
                float pool=clamp((mass-.38f)*4.f,0.f,1.f);
                drop=thin*(.045f+.43f*weak*weak+.24f*weak);
                threshold+=drop+.069f*dry+.064f*grain-.032f*pool-.041f*(1-thin);
                threshold=max(.039f,threshold);
            }
            // Protect narrow counters such as the opening above the bar of an e.
            if(v<100 && x>=5 && x+5<w && y>=5 && y+5<h && hi>=228){
                int opposite=max({min(ink[idx-5],ink[idx+5]),
                                  min(ink[idx-5*w],ink[idx+5*w]),
                                  min(ink[idx-4*w-4],ink[idx+4*w+4]),
                                  min(ink[idx-4*w+4],ink[idx+4*w-4])});
                threshold+=.083f*max(0,opposite-v)/255.f;
            }
            response+=.10f*((v-lo)/float(hi-lo)-response);
            if(dark>.5f && v<lo+.4f*(hi-lo)) {
                tones[idx]=lo; continue;
            }
            if(response>threshold || (drop<.36f && v>lo+.66f*(hi-lo))){
                if(hi>=249) out[idx]=0;
                else tones[idx]=Byte(hi);
            } else if(lo>4) tones[idx]=lo;
        }
    }
    // Require lighter paper on both sides to avoid outlining fills.
    for(int y=8;y<h-8;y++) for(int x=8;x<w-8;x++){
        int i=y*w+x, t=tones[i];
        if(t<90 || t>242) continue;
        int base=min({max(ink[i-8],ink[i+8]),max(ink[i-8*w],ink[i+8*w]),
                      max(ink[i-6*w-6],ink[i+6*w+6]),max(ink[i-6*w+6],ink[i+6*w-6])});
        if(t-base>65) tones[i]=Byte(min(255,t+int(.73f*(t-base))));
    }
    // A single ink screen in the coordinate system of the unwarped sheet.
    // Rank the periodic spot function to give uniform area increments.
    constexpr int n=128;
    auto spot=[](float x,float y){
        return cosf(6.2831853f*x)+cosf(6.2831853f*y);
    };
    static const auto ranks=[spot]{
        vector<float> values(n*n);
        for(int i=0;i<n*n;i++) values[i]=spot((i%n+.5f)/n,(i/n+.5f)/n);
        sort(values.begin(),values.end());
        return values;
    }();
    // Rotate 45 degrees and keep the pitch physical on downscaled pages.
    constexpr float linesPerInch=75.f;
    const float f=linesPerInch*.70710678f/dpi;
    for(int y=0;y<h;y++){
        Vec a=sheet.inverse(.5f,y+.5f);
        for(int x=0;x<w;){
            int len=min(32,w-x);
            auto b=sheet.inverse(x+len+.5f,y+.5f);
            for(int k=0;k<len;k++,x++){
                int i=y*w+x;
                if(!tones[i]) continue;
                float u=a.x+(b.x-a.x)*k/len+.72f*paper.tooth.at(x,y);
                float v=a.y+(b.y-a.y)*k/len+.62f*paper.fibre.at(x,y);
                float t=tones[i]/255.f;
                // Vary dot gain with local paper contact.
                t+=t*(1-t)*(.10f+.23f*paper.contact.at(x,y));
                int rank=clamp(int(t*n*n),0,n*n-1);
                if(spot((u+v)*f,(u-v)*f)<=ranks[rank]) out[i]=0;
            }
            a=b;
        }
    }
}
}
extern "C" void point(int page,float w,float h,float *xy){
    auto p=Sheet(w,h,page).project(xy[0],xy[1]);
    xy[0]=p.x; xy[1]=p.y;
}
extern "C" int scan(const Byte *source,int stride,int sw,int sh,Byte *dest,
                    int w,int h,int page,float gain,float dpi){
    if(!(dpi>0) || !source || !dest || sw<3 || sh<3 || stride<sw || w<7 || h<7) return 1;
    try {
        Sheet sheet(w,h,page);
        Random r{0xf3f61953u+uint32_t(page)*0x16fb2ad5u};
        vector<Byte> ink(w*h);
        expose(sheet,source,stride,sw,sh,ink.data(),w,h,page);
        if(dryInk) lift(ink.data(),ink.data(),w,h,page,false);
        print(ink,dest,w,h,r,gain,page,sheet,dpi);
        if(lateLoss) lift(dest,ink.data(),w,h,page,true);
        Random gutter{0x83451cbdu+uint32_t(page)*0x16fb2ad5u};
        shadow(sheet,dest,w,h,gutter);
        return 0;
    } catch(...) {return 2;}
}
