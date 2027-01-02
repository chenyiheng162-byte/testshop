"""Usage inside a fresh Linux network namespace with lo up: python3 ipc_probe.py SOURCE old|fixed."""
from pathlib import Path
import subprocess as sp
import sys, socket, tempfile
root=Path(sys.argv[1]).resolve()
assert sys.argv[2] in ['old','fixed']
assert socket.if_nameindex()==[(1,'lo')]
def method(source, name):
    text=(root/source).read_text()
    pos=text.index(name)
    return text[pos:text.index('\n}',pos)+2]+'\n'
src='src/core/protocol/transport/server.cpp'
cpp=r"""
#include "src/core/network/socket_compat.hpp"
#include <cassert>
#include <iostream>
#include <stdexcept>
#include <string>
#define NEROSHOP_USE_SYSTEM_SOCKETS
constexpr uint16_t NEROSHOP_IPC_DEFAULT_PORT = 50880;
namespace neroshop {
class DaemonManager {public: bool isDaemonServerBound();};
enum class SocketType {Socket_UDP, Socket_TCP};
struct Server {
    int sockfd=-1;
    SocketType socket_type=SocketType::Socket_TCP;
    sockaddr_in addr{};
    sockaddr_in6 addr6{};
    bool bind(const std::string&,uint16_t);
    void init_socket(const std::string&,uint16_t);
    void close(){if(sockfd>=0)::close(sockfd);sockfd=-1;}
    ~Server(){close();}
};
"""+method(src,'bool Server::bind(const std::string&')+method(src,'void Server::init_socket(')+'}\n'
cpp+=method('src/gui/daemon_manager.cpp','bool neroshop::DaemonManager::isDaemonServerBound()')
cpp+=r"""
using namespace neroshop;
bool start(Server& s) {
    try { s.init_socket("127.0.0.1",NEROSHOP_IPC_DEFAULT_PORT); }
    catch (const std::runtime_error& e) {
        if (std::string(e.what())!="Failed to bound to port") throw;
        return false;
    }
    assert(::listen(s.sockfd,2)==0);
    return true;
}
int main(int argc,char** argv) {
    const bool fixed=std::string(argv[1])=="fixed";
    DaemonManager gui;
    assert(!gui.isDaemonServerBound());
    Server first;
    assert(start(first));
    assert(gui.isDaemonServerBound());
    Server other;
    assert(!start(other));
    int client=::socket(AF_INET,SOCK_STREAM,0);
    assert(connect(client,(sockaddr*)&first.addr,sizeof(first.addr))==0);
    int session=accept(first.sockfd,nullptr,nullptr);
    assert(session>=0);
    close(session);
    char c;
    assert(recv(client,&c,1,0)==0);
    close(client);
    first.close();
    assert(system("ss -Htan state time-wait | grep ':50880 '")==0);
    bool busy=gui.isDaemonServerBound();
    Server again;
    bool ok=start(again);
    std::cout<<argv[1]<<" live listener detected, duplicate refused, after TIME_WAIT busy="<<busy<<" restart="<<ok<<std::endl;
    assert(busy!=fixed && ok==fixed);
    if(ok)assert(gui.isDaemonServerBound());
}
"""
with tempfile.TemporaryDirectory() as tmp:
    exe=Path(tmp)/'test'
    sp.run(['g++','-I',str(root),'-std=c++17','-x','c++','-','-o',exe],text=True,input=cpp,check=True)
    sp.run([exe,sys.argv[2]],check=True,timeout=10)
