# netlab

Runs a seed node and a few `neroshopd` nodes on one computer and prints who found whom, how long it took and whether the I2P session stayed open. No second computer and no public seed node needed.

You need Linux, Python 3, Docker (your user must be allowed to use it) and a `neroshopd` that runs on this computer.

```sh
python3 tools/netlab/netlab.py build/neroshopd --network java   # Java I2P, about 15 minutes
python3 tools/netlab/netlab.py build/neroshopd                  # i2pd, about 12 minutes
python3 tools/netlab/netlab.py build/neroshopd --network tor    # needs tor installed, up to an hour
```

To check a pull request, build it and run the same command:

```sh
git fetch origin pull/369/head && git checkout FETCH_HEAD
(cd build && cmake .. && make -j$(nproc) neroshopd)
```

If that branch does not have this folder, copy `netlab.py` somewhere else first. It is a single file and does not need the rest of the repository.

## What it does

With `java` and `i2pd` it starts 10 routers in Docker. They have their own network ID and no internet access, so they never touch the public I2P network. Every node gets its own router, network, home folder and `i2p.key`. Your own `~/.config/neroshop` is not used.

| Step | What happens |
| --- | --- |
| two nodes | `a` and `b` start 10 s apart |
| late node | `c` joins when `a` and `b` are already connected (`--nodes` for more) |
| seed node gone | the seed node is stopped. 7 minutes later, are the others still in touch, and are their sessions still open? |
| second group, y restarted | another seed node with `x` and `y`. `y` is stopped for 10 s and has to find `x` again |
| a restarted, no seed | can a node come back without a seed node? |

`after` counts from the moment both nodes were started. A node "found" a peer when the peer is in its routing table. `session` is the connection to the SAM port, looked up from outside `neroshopd`.

The exit status is 0 if nothing says `FAIL`. The table and all logs are in `netlab-out/`.

`known` means it does not work today and is not counted:

- **a restarted, no seed**: nodes do not remember their peers.
- **y restarted, only with i2pd**: the other routers keep the old lease set of a restarted node for about ten minutes. Datagrams get lost until it expires.

## Options

- `--image purplei2p/i2pd:release-2.56.0` uses another router version.
- `--hold 660` waits long enough for a second round of pings, which `neroshopd` sends every 5 minutes.
- `--help` shows the rest.

With `tor` the nodes use the real Tor network, but only with their own seed node.

If `neroshopd` has the `--seed-node` option, netlab uses it. If not, it replaces the built-in seed addresses in a copy of the program. That way older releases can be tested too.

If AddressSanitizer prints `DEADLYSIGNAL` over and over, run `sudo sysctl -w vm.mmap_rnd_bits=28` once. This happens with older compilers on newer kernels.

After an interrupted run, the next one removes what is left. By hand: `docker rm -f $(docker ps -aq --filter label=neroshop-netlab)`
