# Break the module on purpose and check that the test notices (fork only)
import subprocess, os, sys
src = open('src/core/market/reservation.cpp').read()
M = {
 'no-transaction': [('book.execute("BEGIN IMMEDIATE;");', ''), ('if(!committed) book.database.execute("ROLLBACK;");', ''), ('book.execute("COMMIT;");', '')],
 'sale-not-atomic': [('set_status(reservation.id, ReservationStatus::Paid);', 'set_status(reservation.id, ReservationStatus::Paid); execute("COMMIT;"); execute("BEGIN IMMEDIATE;");')],
 'overtake': [('blocked = true;', '')],
 'expire-early': [('expires_at < CAST', 'expires_at <= CAST')],
 'mempool-does-not-stop': [('set_status(row.id, ReservationStatus::PaymentSeen);\n        } else if(seen <', ';\n        } else if(seen <')],
 'double-stock': [('stock = stock - ?1', 'stock = stock - 0 * ?1')],
 'no-idempotent-status': [('if(!same) return', 'if(false) return')],
 'stock-below-held': [('if(stock < get_reserved(listing_key)) return ReservationError::WrongStatus;', '')],
 'late-without-stock-check': [('if(row->quantity > stock - get_reserved(row->listing_key)) return ReservationError::OutOfStock;', '')],
 'no-promote-on-expire': [('for(const auto& row : rows) promote(row.listing_key);', '')],
 'requote': [(' || !row->pay_address.empty()', '')],
}
missed = 0
for name, replacements in M.items():
    text = src
    for a, b in replacements:
        assert text.count(a) == 1, (name, a)
        text = text.replace(a, b)
    open('src/core/market/reservation.cpp', 'w').write(text)
    subprocess.run('g++ -std=c++17 -w -O1 -Isrc -Iexternal/sqlite -Iexternal/json/single_include -Iexternal/fmt/include src/core/market/reservation.cpp tests/reservation_test.cpp o/*.o -ldl -lpthread -o m', shell=True, check=True)
    try:
        p = subprocess.run(['./m', '2'], capture_output=True, text=True, timeout=300)
        lines = [l for l in p.stderr.splitlines() if 'FAILED' in l] or p.stderr.splitlines()[-1:]
        caught = p.returncode != 0
        print(name, 'caught' if caught else 'MISSED', 'exit', p.returncode, (lines or [''])[0][:160], flush=True)
    except subprocess.TimeoutExpired:
        caught = True
        print(name, 'caught (timeout)', flush=True)
    missed += not caught
open('src/core/market/reservation.cpp', 'w').write(src)
print(len(M) - missed, 'of', len(M), 'caught')
sys.exit(1 if missed else 0)
