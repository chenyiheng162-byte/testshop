#pragma once

#include <sqlite3.h>

namespace neroshop::db {

// One synchronous operation can make several writes (e.g. cache and map).
// Keep its first failure, even if a later statement succeeds. The connection's
// last error may instead belong to another request on a different thread.
class WriteStatus {
public:
    WriteStatus() { current = this; }
    WriteStatus(const WriteStatus&) = delete;
    WriteStatus& operator=(const WriteStatus&) = delete;
    ~WriteStatus() { current = previous; }

    static void failed(int result) {
        for (auto* status = current; status; status = status->previous) {
            if (status->code == SQLITE_OK) status->code = result;
        }
        if (notify) notify(result);
    }

    int code = SQLITE_OK;
    inline static thread_local void (*notify)(int) = nullptr;

private:
    inline static thread_local WriteStatus* current = nullptr;
    WriteStatus* previous = current;
};

} // namespace neroshop::db
