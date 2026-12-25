// CI only: everything the old query (from origin/main) finds must still be found by the new one
#include "../src/gui/search_query.hpp"
#include <sqlite3.h>
#include <chrono>
#include <algorithm>
#include <iostream>
#include <random>
#include <set>
#include <map>
static sqlite3* db;
static int lim=1000000;
static void ex(const char* q){ char* e=nullptr; if(sqlite3_exec(db,q,0,0,&e)!=SQLITE_OK){std::cerr<<e<<"\n";exit(2);} }
static bool run(const std::string& cmd,const std::vector<std::string>& a,std::set<std::string>& out){
    sqlite3_stmt* s=nullptr; if(sqlite3_prepare_v2(db,cmd.c_str(),-1,&s,0)!=SQLITE_OK) return false;
    sqlite3_bind_int(s,1,lim); for(size_t i=0;i<a.size();i++) sqlite3_bind_text(s,i+2,a[i].c_str(),a[i].size(),SQLITE_TRANSIENT);
    int r; while((r=sqlite3_step(s))==SQLITE_ROW) out.insert((const char*)sqlite3_column_text(s,0));
    sqlite3_finalize(s); return r==SQLITE_DONE;
}
// same as origin/main: the text is wrapped in quotes without escaping
static const char* OLD="SELECT DISTINCT key FROM mappings WHERE (search_term MATCH ?2 OR search_term MATCH ?2 || '*') AND (content = 'listing') LIMIT ?1;";
static bool newer(const QString& t,std::set<std::string>& out){ auto w=neroshop::get_search_words(t); return w.empty()||run(neroshop::get_search_command(w.size()),w,out); }
int main(int argc,char** argv){
    unsigned seed=argc>1?std::stoul(argv[1]):1; std::mt19937 rng(seed);
    const std::vector<QString> V={"T-Shirt","Joyner's","urn:isbn:12345","sku_99","rock'n'roll","AB-12-CD","4:3","O'Neil-Smith","3.5mm","C++","-10%","x:y:z","e-book","kid's","red","shoes","running","Shoes","mouse","the","and","OR","NOT","NEAR","a","-","&","_",":","'","15\"","(new)","*","Café","über",QString::fromUtf8("women’s"),QString::fromUtf8("初音未来")};
    sqlite3_open(":memory:",&db);
    ex("CREATE VIRTUAL TABLE mappings USING fts5(search_term, key, content, tokenize = \"porter unicode61 remove_diacritics 1 tokenchars '-_:'\");");
    std::vector<QString> rows; sqlite3_stmt* ins; sqlite3_prepare_v2(db,"INSERT INTO mappings VALUES(?,?,'listing')",-1,&ins,0);
    ex("BEGIN");
    for(int k=0;k<300;k++) for(int r=0;r<3;r++){ QStringList w; for(int n=1+rng()%4;n>0;n--) w<<V[rng()%V.size()];
        QString t=w.join(' '); rows.push_back(t); auto u=t.toUtf8(); auto key="k"+std::to_string(k);
        sqlite3_bind_text(ins,1,u.constData(),u.size(),SQLITE_TRANSIENT); sqlite3_bind_text(ins,2,key.c_str(),-1,SQLITE_TRANSIENT); sqlite3_step(ins); sqlite3_reset(ins); }
    ex("COMMIT"); sqlite3_finalize(ins);
    std::set<QString> Q; for(const auto& v:V) for(int i=1;i<=v.size();i++){Q.insert(v.left(i));Q.insert(v.left(i).toUpper());}
    for(const auto& t:rows){ auto w=t.split(' '); for(int i=0;i<w.size();i++){ QString p=w.mid(i).join(' '); Q.insert(p.left(1+rng()%p.size())); Q.insert(p); } }
    long n=0,olderr=0,newerr=0,lostSym=0,lost=0,gained=0,hit=0;
    for(const auto& q:Q){ n++; std::set<std::string> a,b; auto u=q.toUtf8();
        if(!newer(q,b)){newerr++; continue;}
        if(!run(OLD,{std::string("\"")+u.constData()+"\""},a)){olderr++; continue;}
        if(!a.empty()) hit++;
        if(!std::includes(b.begin(),b.end(),a.begin(),a.end())){
            if(neroshop::get_search_words(q).empty()) lostSym++; else { if(lost++<10) std::cout<<"LOST ["<<u.constData()<<"] old "<<a.size()<<" new "<<b.size()<<"\n"; } }
        if(b.size()>a.size()) gained++; }
    std::cout<<"seed "<<seed<<": "<<n<<" searches, "<<hit<<" with old results, old SQL error "<<olderr<<", new SQL error "<<newerr<<", symbol-only now empty "<<lostSym<<", other lost "<<lost<<", found more "<<gained<<"\n";
    // #153 / #350: every word with : - ' finds a row holding it, typed in full or as a prefix
    int bad=0,c=0; for(const auto& v:V){ if(!v.contains(':')&&!v.contains('-')&&!v.contains('\'')) continue; if(v.size()<2) continue;
        bool present=false; for(const auto& t:rows) if(t.split(' ').contains(v)) present=true; if(!present) continue;
        for(int i=std::max(2,(int)v.size()-2);i<=v.size();i++){ std::set<std::string> a,b; auto u=v.left(i).toUtf8(); run(OLD,{std::string("\"")+u.constData()+"\""},a); newer(v.left(i),b); c++; if(a.empty()||!std::includes(b.begin(),b.end(),a.begin(),a.end())){bad++; std::cout<<"BAD153 "<<u.constData()<<" old "<<a.size()<<" new "<<b.size()<<"\n";} } }
    std::cout<<"#153 words: "<<c<<" checks, "<<bad<<" bad\n";
    // time per search on 10,000 listings, 8 rows each, with the limit the app uses (NEROSHOP_MAX_SEARCH_RESULTS)
    lim=1000;
    ex("DELETE FROM mappings"); sqlite3_prepare_v2(db,"INSERT INTO mappings VALUES(?,?,'listing')",-1,&ins,0); ex("BEGIN");
    for(int k=0;k<10000;k++) for(int r=0;r<8;r++){ std::string t=r==0?std::string("red running shoes ")+std::to_string(k):std::vector<std::string>{"Clothing","red","shoes","SKU-"+std::to_string(k),"id-"+std::to_string(k),"seller"+std::to_string(k%300),"Germany"}[r-1]; auto key="k"+std::to_string(k);
        sqlite3_bind_text(ins,1,t.c_str(),-1,SQLITE_TRANSIENT); sqlite3_bind_text(ins,2,key.c_str(),-1,SQLITE_TRANSIENT); sqlite3_step(ins); sqlite3_reset(ins); }
    ex("COMMIT"); sqlite3_finalize(ins);
    for(const char* q:{"s","shoes","red shoes","red running shoes germany","sku-12","red doesnotexist"}){ std::vector<double> to,tn; size_t co=0,cn=0;
        for(int i=0;i<20;i++){ for(int w=0;w<2;w++){ std::set<std::string> o; auto s=std::chrono::steady_clock::now();
            if(w){ auto words=neroshop::get_search_words(q); run(neroshop::get_search_command(words.size()),words,o); cn=o.size(); } else { run(OLD,{std::string("\"")+q+"\""},o); co=o.size(); }
            (w?tn:to).push_back(std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-s).count()); } }
        std::sort(to.begin(),to.end()); std::sort(tn.begin(),tn.end());
        std::cout<<"TIME ["<<q<<"] old "<<co<<" results "<<to[10]<<" ms, new "<<cn<<" results "<<tn[10]<<" ms\n"; }
    return newerr||lost||bad;
}
