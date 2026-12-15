// ramtool rom script nframes dumpfile [poke:frame:addr:val32 ...]   (keys script as wideworker; dumps MainRAM at end)
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <vector>
#include <memory>
#include <map>
#include <sstream>
#include "NDS.h"
#include "NDSCart.h"
#include "Args.h"
using namespace melonDS;
int main(int argc,char**argv){
  std::ifstream f(argv[1],std::ios::binary); std::vector<char> rom((std::istreambuf_iterator<char>(f)),{});
  auto buf=std::make_unique<u8[]>(rom.size()); memcpy(buf.get(),rom.data(),rom.size());
  NDSArgs args; args.JIT=std::nullopt; auto ndsp=std::make_unique<NDS>(std::move(args)); NDS& nds=*ndsp;
  auto cart=NDSCart::ParseROM(std::move(buf),(u32)rom.size()); nds.SetNDSCart(std::move(cart));
  nds.Reset(); nds.SetupDirectBoot(argv[1]); nds.Start();
  std::map<int,std::string> script; {std::ifstream s(argv[2]); int fr; std::string k; while(s>>fr){std::getline(s,k);script[fr]=k;}}
  int N=atoi(argv[3]); std::string cur;
  struct Poke{int fr;u32 a,v;}; std::vector<Poke> pokes;
  for(int i=5;i<argc;i++){int fr;unsigned a,v; if(sscanf(argv[i],"poke:%d:%x:%x",&fr,&a,&v)==3)pokes.push_back({fr,a,v});}
  auto bit=[](char c)->int{switch(c){case 'A':return 0;case 'B':return 1;case 's':return 2;case 'S':return 3;case 'r':return 4;case 'l':return 5;case 'U':return 6;case 'D':return 7;case 'R':return 8;case 'L':return 9;case 'x':return 10;case 'y':return 11;}return -1;};
  for(int i=0;i<N;i++){
    if(script.count(i))cur=script[i]; u32 m=0xFFF; for(char c:cur){int b=bit(c); if(b>=0)m&=~(1u<<b);}
    for(auto&p:pokes) if(p.fr==i) *(u32*)(nds.MainRAM+(p.a-0x02000000))=p.v;
    if(const char* hp=getenv("SR_HOLD16")){unsigned a,v;const char* q=hp;while(sscanf(q,"%x:%x",&a,&v)==2){*(u16*)(nds.MainRAM+(a-0x02000000))=(u16)v;const char* c=strchr(q,',');if(!c)break;q=c+1;}}
    nds.SetKeyMask(m); nds.RunFrame(); if(i==990&&getenv("SR_DUMP_DTCM"))fprintf(stderr,"DTCM base %08x\n",nds.ARM9.DTCMBase); if(getenv("SR_TAGLOG")&&i%100==0){char t[9]={0};memcpy(t,nds.MainRAM+(0x20DAA0D-0x02000000),8);fprintf(stderr,"%d %s\n",i,t);}
    if(const char* de=getenv("SR_DUMP_EVERY")){int a=0,b=0,st=1; sscanf(de,"%d:%d:%d",&a,&b,&st); if(i>=a&&i<=b&&(i-a)%st==0){char fn[512]; snprintf(fn,sizeof fn,"%s_%06d.bin",argv[4],i); std::ofstream o(fn,std::ios::binary); o.write((char*)nds.MainRAM,4*1024*1024); if(getenv("SR_DUMP_DTCM")) o.write((char*)nds.ARM9.DTCM,0x4000);}}   // optional: ARM9 DTCM (16 KB) appended
    if(getenv("SR_DUMP_AT")&&atoi(getenv("SR_DUMP_AT"))==i){std::ofstream o(argv[4],std::ios::binary);o.write((char*)nds.MainRAM,4*1024*1024);}
  }
  std::ofstream o(argv[4],std::ios::binary); o.write((char*)nds.MainRAM,4*1024*1024);
  fprintf(stderr,"ran %d\n",N); return 0;}
