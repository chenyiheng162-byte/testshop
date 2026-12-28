# Packaged cross-platform stagenet acceptance

Push the trusted `ci/beta-cross` branch or dispatch **Beta package acceptance** on that ref. The native job can spend test coins on each run, including reruns. Only the Windows/WSL2 pair receives the secret. The workflow serializes native runs, does not cancel a running transfer and selects the latest successful same-repository `ci/beta` artifacts for both platforms.

## One funding wallet

Set the Actions secret `STAGENET_SEED_1` to a **dedicated stagenet-only**, standard English 25-word Monero mnemonic without an offset. Never reuse a real wallet seed. Fund account 0 beforehand, at or after block 2,280,000, and allow ten confirmations. One ordinary unlocked 0.1 sXMR output suffices. The harness requires 0.065 unlocked. It signs one distribution to four distinct fresh GUI buyer wallets and checks the fee before relay.

| Purpose | sXMR |
| --- | ---: |
| Each order | 0.010 |
| Each buyer output including fee headroom | 0.015 |
| Four outputs in one distribution | 0.060 |
| Maximum distribution fee | 0.005 |

There is no manual split. One input can pay the entire batch. The buyers spend independently, each with its own unlocked output. Do not rely on change from any earlier run. A run consumes 0.060 plus the actual distribution fee from the fixture. The four buyer wallets, four seller wallets and one arbiter wallet are disposable. Remaining coins in these wallets will be lost on VM teardown. Missing seed or insufficient unlocked funds leaves funding and dependent payment checks `not_run`. Invalid data, failed sync, an ambiguous broadcast without matching history, or missing confirmation evidence cannot pass.

The secret travels through the Windows step environment and an anonymous stdin pipe into the WSL controller. It is removed before spawning processes. Only a local, PID-checked, authenticated `monero-wallet-rpc` in the isolated namespace receives the restore request. The controller discards its output, disables redirects and proxies and deletes its private temporary wallet. The seed never goes through the GUI, market relay, daemon RPC, job outputs or artifact directories. Keep the existing upload allowlist. Do not upload profiles, the bus, wallet files, settings, databases or raw logs.

## Isolation and evidence

Both packaged wallets connect to 127.0.0.1:38081. WSL has only loopback. Windows blocks the packaged GUI, daemon and Tor in both directions and blocks the DNS client service during the exercise. Before that block, resolve only these wallet daemon candidates to public IPv4 addresses.

* `node.monerodevs.org:38089`
* `node2.monerodevs.org:38089`
* `stagenet.xmr-tw.org:38081`

Only the Windows wallet relay opens upstream connections. It pins one synchronized stagenet peer after validating network flags, checks the connected socket, forwards approved wallet methods and raw transaction submissions, and refuses redirects. It never replays an uncertain submission. Public HTTP RPC is not independent consensus verification. Inspect `native/windows/result.json` under `steps.stagenet` for actual peers, selected host, height and per-platform raw broadcast fingerprints. The latter are SHA-256 fingerprints, distinct from Monero transaction IDs. The private SOCKS seed and two-daemon forwarding in `peer.py` stay local. Wine remains offline and cannot satisfy native payment checks.

## Schedule and interpretation

One native runner keeps both profiles and rotates account logins within each phase to bound concurrent GUI and daemon connections. A single idle IPC socket keeps the market daemon alive during account changes. The products handle every order, payment, multisig action and payout. Only the initial fixture distribution uses wallet RPC. The driver observes the escrow backup dialog without exporting its contents, verifies the displayed terms, and uses the wallet send form once.

1. Register fresh accounts, distribute, and prepare the four listings, messages, orders and escrow sessions while the batch matures.
2. Submit all four GUI payments before waiting for any payment to mature. Linux buys arbitration and release. Windows buys refund and direct. Only the paid release gets a market and wallet outage, normal restart of both clients, and forced buyer termination. Require dropped and recovered requests, the original signed order and messages, unchanged session terms, matching phases and one buyer broadcast and outgoing transfer.
3. Check ten confirmations per payment and exact unlocked escrow deposits. Open a dispute and rule for the seller, request a refund as seller, and approve release as buyer. Direct requires the seller's matching unlocked credit. Let the three payouts confirm concurrently.
4. Require all escrow participants to finish with the expected outcome. Match the winner's transaction, fee-adjusted amount and balance, plus the arbiter's 0.00005 sXMR in the same transaction. Match both endpoint summaries, four distinct order IDs and eight distinct transactions including distribution. The original signed order stays `New` even after payment.

At two minutes per block the three ten-block rounds average 60 minutes in total. Allow 45 minutes per round, plus 80 minutes for imports, sync, UI actions, faults and wallet rotation within the 215-minute step. The native job limit is 240 minutes including downloads and upload. These are ceilings, not guaranteed block times. Never re-submit an uncertain payment just to make a timeout pass. Check the incomplete evidence before rerunning.
