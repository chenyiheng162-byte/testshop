# CI only: call the real Backend::getListingsBySearchTerm at the start of the GUI, with a stand-in for the daemon
import re
p='src/gui/main.cpp'; s=open(p).read()
s=s.replace('    app.setApplicationName("neroshop");','''    app.setApplicationName("neroshop");
    if(argc > 1 && std::string(argv[1]) == "--search") {
        neroshop::Client::get_main_client()->connect(50880, "127.0.0.1");
        neroshop::Backend backend;
        for(int i = 2; i < argc; i++) {
            QStringList names;
            for(const auto& item : backend.getListingsBySearchTerm(QString::fromUtf8(argv[i]), false, true)) names << item.toMap()["product_name"].toString();
            names.sort(); std::cout << "SEARCH [" << argv[i] << "] -> " << names.join(" | ").toStdString() << std::endl;
        }
        return 0;
    }''',1)
s='#include "../core/protocol/transport/client.hpp"\n#include "backend.hpp"\n'+s
open(p,'w').write(s)
