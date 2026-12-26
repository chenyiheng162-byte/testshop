# OpenAlias in the Monero wallet

Open **Wallet → Send** and enter a domain or an email-style alias. For example,
`donate@getmonero.org` and `donate.getmonero.org` name the same DNS record.
Typing does only a local syntax check. **Resolve** opens a dialog. Enter the HTTPS
URL of a DNS-over-HTTPS resolver you trust, then click **Look up**. The field
starts empty and the URL stays in memory for that wallet page only.

Review the original name and the full address. **Use address** fills that
recipient field. It does not create a transfer. Cancel, Escape, editing the
recipient or changing wallet or proxy discards the result. The transfer action
requires valid Monero addresses for every recipient.

## Privacy and trust

The dialog requires the application's Tor setting and a local SOCKS5 proxy
with remote name lookup. It sends one DNS TXT query as a binary HTTPS POST
through that proxy. The resolver URL must have a DNS hostname and a path,
with no credentials, query or fragment. There is no default provider, system
DNS fallback, HTTP redirect, disk cache or cookie storage. A proxy failure
stops the lookup. The timeout is 15 seconds and the response limit is 65,535
bytes.

The chosen resolver sees the DNS name and can log or misreport it. NeroShop
requires the resolver's Authenticated Data (AD) flag over HTTPS. It does not
check the DNSSEC chain itself. A matching record and valid wallet checksum
cannot establish the recipient's identity. Verify the address independently.

The parser accepts ASCII labels containing letters, digits and interior
hyphens. It requires a direct TXT answer for the requested name, a single
`oa1:xmr` record and one `recipient_address`. It joins the character strings
within each TXT record. Unrelated TXT records may coexist. The wallet checks
95- or 106-character candidates against its active Monero network. A separate
nonempty payment ID, a CNAME, an unsigned answer, or ambiguous records stop
the lookup.

## Options for maintainers

* Keep the resolver choice per session, offer a saved preference, or propose a
  reviewed provider list. No provider is selected in this change.
* Keep the trusted-resolver AD requirement, or add local DNSSEC validation
  with a separate design for trust anchors and proxy-only transport.
* Decide separately whether to follow aliases through CNAME chains or support
  records with additional payment instructions.

## Offline tests

Run just the C++17 wire-format tests without Qt or Monero from the repository root.

```sh
c++ -std=c++17 -Wall -Wextra -Werror -pedantic -Isrc tests/openalias_test.cpp \
    src/core/network/openalias.cpp -o openalias_test
./openalias_test
```

With Qt 5.15, Qt Network, Qt Test, Qt Quick Test, the QtTest QML module and
Qt Quick Controls 2 installed, build the standalone suite. It uses a fake
network manager and a fake wallet. No daemon or resolver is needed.

```sh
cmake -S tests/openalias -B build/openalias -DNEROSHOP_BUILD_GUI=ON
cmake --build build/openalias
(cd build/openalias && ctest --output-on-failure)
```

For integration testing, check the packaged QML imports and dialog layout
at the minimum window size. Verify both password settings block unresolved
aliases, including in later rows. Use a test wallet to check network and
checksum rejection. Confirm a 106-character address fits without truncation.
Check the selected SOCKS port with a controlled proxy, including a port
change, certificate failure and timeout. Check that no direct DNS or HTTPS
traffic leaves the app during a lookup. No payment is required.
