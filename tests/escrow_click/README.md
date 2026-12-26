# A whole order, clicked through the real windows

`lab.py multisig|finalize|escrow|restart APP_DIR OUT_DIR` runs two `neroshopd` + `neroshop` pairs (buyer and seller) and one seed node on
one throw-away Linux machine and clicks one order through: register, log in, list an item, find it, order it, open and
accept the escrow, pay, release. Every step is a mouse click or key press on a visible control (`driver.cpp`, loaded with
`LD_PRELOAD` into the unchanged program), and leaves a picture. At the end `monero-wallet-rpc` restores both wallets and
has to find the same balances on the chain as the windows show.

`escrow` is 2-of-3 with an arbiter at a third window, `restart` is `multisig` with the buyer's `neroshopd` killed after the
deposit and started again while the window stays open.

The escrow alone is not enough: without the daemon fixes of #370 and #371 the order of the buyer reaches the node of the
seller, but is not indexed there, so the seller never sees it. This branch has the escrow and those fixes together.

Not like in real life:

* The programs are built for a private chain (twelve lines changed: stagenet to mainnet, and the regtest
  switch of monero-cpp turned on, see `escrow-click.yml`; the diff is in the artifact as `network.diff`).
* Tor is replaced by `tor`, a small program that connects the nodes over sockets of the machine. No delays, no lost circuits.
* A block comes every 6 seconds.
* Both log in again with their seed and restore height 1. A new wallet starts to look at today's height of the public chain,
  which the private chain does not reach.
* The price service is the real one. It is the only host outside that the windows can reach.
