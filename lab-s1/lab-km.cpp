// CI only: rows are written by the daemon's real KeyMapper, then searched with the new command
#include "../src/gui/search_query.hpp"
#include "../src/core/protocol/p2p/key_mapper.hpp"
#include "../src/core/database/database.hpp"
#include <nlohmann/json.hpp>
#include <sqlite3.h>
#include <iostream>
int main(){
    auto db=neroshop::get_database();
    db->execute(TABLE_SQL);
    neroshop::KeyMapper km; const std::string key(64,'a');
    nlohmann::json j={{"metadata","listing"},{"id","l-1"},{"seller_id","5abc"},{"location","Germany"},{"product",{{"id","p-1"},{"name","Red Running Shoes"},{"category","Clothing"},{"tags",{"footwear","rock'n'roll"}},{"code","urn:isbn:12345"}}}};
    km.add(key,j.dump());
    int bad=0;
    for(auto [q,want]:std::vector<std::pair<const char*,bool>>{{"red shoes",true},{"shoes germany",true},{"urn:isbn",true},{"urn:isbn:12345 red",true},{"rock'n'roll clothing",true},{"p-1 footwear",true},{"red boots",false}}){
        auto w=neroshop::get_search_words(q); sqlite3_stmt* s=nullptr;
        if(sqlite3_prepare_v2(db->get_handle(),neroshop::get_search_command(w.size()).c_str(),-1,&s,0)!=SQLITE_OK) return 2;
        sqlite3_bind_int(s,1,10); for(size_t i=0;i<w.size();i++) sqlite3_bind_text(s,i+2,w[i].c_str(),-1,SQLITE_STATIC);
        bool got=sqlite3_step(s)==SQLITE_ROW; sqlite3_finalize(s); bad+=got!=want; std::cout<<(got==want?"ok   ":"FAIL ")<<q<<" -> "<<got<<"\n"; }
    std::cout<<"keymapper bad "<<bad<<"\n"; return bad;
}
