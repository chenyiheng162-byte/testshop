#include "settings.hpp"

#include "../neroshop_config.hpp"
#include "tools/logger.hpp"

#include "settings_file.hpp"

namespace neroshop {

const static std::string lua_string = R"(monero = {
    nodes = {
        mainnet = {
            "node.community.rino.io:18081",
            "node.sethforprivacy.com:18089",
            "node2.sethforprivacy.com:18089",
            "selsta1.featherwallet.net:18081",
            "selsta2.featherwallet.net:18081",
            "node.monerooutreach.org:18081",
            "node.majesticbank.is:18089",
            "node.majesticbank.su:18089",
            "xmr-node-eu.cakewallet.com:18081",
            "xmr-node-usa-east.cakewallet.com:18081",
            "canada.node.xmr.pm:18089",
            "singapore.node.xmr.pm:18089",
            "nodes.hashvault.pro:18081",
            "node.supportxmr.com:18081",
            "node.xmr.ru:18081"
        },
        stagenet = {
            "http://node.monerodevs.org:38089",
            "http://node2.monerodevs.org:38089",
            "http://node3.monerodevs.org:38089",
            "http://singapore.node.xmr.pm:38081",
            "http://stagenet.community.rino.io:38081",
            "http://stagenet.xmr-tw.org:38081",
            "http://xmr-lux.boldsuck.org:38081",
        },
        testnet = {
            "http://node.monerodevs.org:28089",
            "http://node2.monerodevs.org:28089",
            "http://node3.monerodevs.org:28089",
            "http://testnet.community.rino.io:28081",
            "http://testnet.xmr-tw.org:28081",
        }
    }
}
wownero = {
    nodes = {
        mainnet = {
            "http://88.198.199.23:34568",
            "http://amsterdam.muchwow.lol:34568",
            "http://eu-west-2.wow.xmr.pm:34568",
            "http://idontwanttogototoronto.wow.fail:34568",
            "http://node.monerodevs.org:34568",
            "http://node2.monerodevs.org:34568",
            "http://node.suchwow.xyz:34568",
            "http://nyc.muchwow.lol:34568",
            "http://singapore.muchwow.lol:34568",
            "https://muchwow.lol:34568",
        },
    }
})";
//----------------------------------------------------------------
lua_State * lua_state(luaL_newstate());
//----------------------------------------------------------------
bool load_lua() {
        ////std::string user = neroshop::device::get_user();
        // "/home/<user>/.config/neroshop"
        std::string configuration_path = neroshop::get_default_config_path();
        std::string configuration_file = NEROSHOP_NODES_FILENAME;
        // "/home/<user>/.config/neroshop/settings.lua"
        std::string neroshop_config_name = configuration_path + "/" + configuration_file;
        Script script;
        if(!script.load(lua_state, neroshop_config_name)) {
            return false;
        }
        #ifdef NEROSHOP_DEBUG0
        neroshop::log_debug("\033[1;94mloaded script \"" + script.get_file() + "\"");
        #endif
        return true;
	}
//----------------------------------------------------------------
bool export_lua() {
    ////std::string user = neroshop::device::get_user();
    std::string text(lua_string);
        // "/home/<user>/.config/neroshop"
        std::string configuration_path = neroshop::get_default_config_path();//"/home/" + user + "/.config/neroshop";
        std::string configuration_file = NEROSHOP_NODES_FILENAME;
        // "/home/<user>/.config/neroshop/config.lua"
        std::string neroshop_config_name = configuration_path + "/" + configuration_file;
        // if file already exists, no need to create it again
        if(std::filesystem::is_regular_file(neroshop_config_name)) return false; // false because it will not be created // if true then it will cause "PANIC: unprotected error in call to Lua API (attempt to index a nil value)" error
        // check if script works before saving
        if(luaL_dostring(lua_state, text.c_str()) != 0) {
		    neroshop::log_error("{}: {}invalid Lua code{}", LUA_TAG, "\033[0;91m", color_reset);
		    lua_error(lua_state);
		    return false; // exit function so it does not save text
	    }
        // if path does not exist
        if(!std::filesystem::is_directory(configuration_path)) 
        {   // create the path
            neroshop::log_debug("directory \"" + configuration_path + "\" does not exist, but I will create it for you (^_^)");
            if(!std::filesystem::create_directories(configuration_path)) { neroshop::log_error("export_lua error: failed to make the path. Sorry (ᵕ人ᵕ)! ..."); return false; }
            neroshop::log_info("\033[1;97;49mcreated path \"" + configuration_path + "\"");
        }
        // if path exists, but the file is missing or deleted
        if(!std::filesystem::is_regular_file(neroshop_config_name)) {
            // create config file (one time)
            std::ofstream cfg;
            cfg.open (neroshop_config_name, std::ios::out | std::ios::trunc);
            cfg << text << "\n"; // write to file
            cfg.close();
            #ifdef NEROSHOP_DEBUG0
            neroshop::log_info("\033[1;97;49mcreated file \"" + neroshop_config_name + "\"\033[0m");  
            #endif
        }
        return true;		
	}
//----------------------------------------------------------------
extern bool open_lua() {
    if(!neroshop::export_lua()) { 
        if(!neroshop::load_lua()) {
            neroshop::log_error("Failed to load configuration file");
            return false;
        }
    }
    return true;
}
//----------------------------------------------------------------
bool load_nodes_from_memory() {
    // Load and compile the Lua code into a Lua function
    int result = luaL_loadstring(lua_state, lua_string.c_str()); // pushes the compiled Lua chunk (function) onto the stack
    if (result != LUA_OK) {
        const char* error_message = lua_tostring(lua_state, -1);
        std::cerr << "Lua compilation error: " << error_message << std::endl;
        lua_pop(lua_state, 1); // Remove the error message from the stack
        lua_close(lua_state);
        return false;
    }
    
    // Execute the Lua function
    result = lua_pcall(lua_state, 0, 0, 0);
    if (result != LUA_OK) {
        const char* error_message = lua_tostring(lua_state, -1);
        std::cerr << "Lua runtime error: " << error_message << std::endl;
        lua_pop(lua_state, 1); // Remove the error message from the stack
        lua_close(lua_state);
        return false;
    }

    return true;    
}
//----------------------------------------------------------------
lua_State * get_lua_state() {
	return lua_state;
}
//----------------------------------------------------------------
static std::filesystem::path settings_path() {
    return std::filesystem::u8path(get_default_config_path()) / NEROSHOP_SETTINGS_FILENAME;
}

bool create_json() {
    return settings_file::create(settings_path());
}

std::string load_json(std::string& warning) {
    return settings_file::load(settings_path(), warning);
}

std::string load_json() {
    std::string warning;
    auto contents = load_json(warning);
    if (!warning.empty()) std::cerr << warning << "\n";
    return contents;
}

bool open_json(std::string& out) {
    create_json();
    out = load_json();
    return !out.empty();
}

void modify_json(const std::string& settings) {
    if (!settings_file::save(settings_path(), settings)) {
        neroshop::log_error("Could not save settings.json");
    }
}

}
