# A whole order, clicked through the real windows

`lab.py KIND APP_DIR OUT_DIR` runs `neroshopd` + `neroshop` pairs (buyer, seller and, for 2-of-3, an arbiter) and one seed
node on one throw-away Linux machine and clicks one order through: register, log in, list an item, find it, order it, open
and accept the escrow, pay, release. Every step is a mouse click or key press on a visible control (`driver.cpp`, loaded with
`LD_PRELOAD` into the unchanged program), and leaves a picture. At the end `monero-wallet-rpc` restores all wallets and
has to find the same balances on the chain as the windows show. KIND is one of

* `multisig`: 2-of-2, the buyer releases the money
* `refund`: 2-of-2, the seller gives the money back
* `dispute`: 2-of-3, the buyer opens a dispute and the arbiter rules for the buyer
* `finalize`: paid directly to the seller

The branch is the escrow (#10, 40d42f0) merged with exactly the public #370 (039b215), #371 (d0911a3), #375 (b680147) and #377 (e48397f),
nothing else. The escrow alone is not enough. Without #371 the order reaches the node of the seller but is not indexed there, so
the seller never sees it. Without #377 a request to neroshopd that takes too long gives its answer to the next request, and
"Open escrow" can then say "no public key for a participant".

`localnode` and `localnode-fixed` have nothing to do with the escrow: in the "local node" mode the wallet hangs when money
arrives while the window is open. The first one has to hang, the second one has `local-node-sync-deadlock.patch`.

Not like in real life:

* The programs are built for a private chain (twelve lines changed: stagenet to mainnet, and the regtest
  switch of monero-cpp turned on, see `escrow-click.yml`; the diff is in the artifact as `network.diff`).
* Tor is replaced by `tor`, a small program that connects the nodes over sockets of the machine. No delays, no lost circuits.
* A block comes every 6 seconds.
* Both log in again with their seed and restore height 1. A new wallet starts to look at today's height of the public chain,
  which the private chain does not reach.
* The file name of the picture is typed into the file window by the driver, not by a key press on the screen.
* `experimental_escrow` and the arbiter are written into `settings.json`, as the README of neroshop says. There is no switch for them in the window.
* The price service is the real one. It is the only host outside that the windows can reach.
