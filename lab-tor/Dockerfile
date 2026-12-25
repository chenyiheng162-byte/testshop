FROM ubuntu:22.04
RUN apt-get update -q && DEBIAN_FRONTEND=noninteractive apt-get install -yq curl ca-certificates libzmq5 libunbound8 libsodium23 libunwind8 libhidapi-libusb0 libusb-1.0-0 libprotobuf-dev libpgm-5.3-0 libboost-all-dev libnorm-dev libcurl4 libreadline8 libexpat1 python3-minimal libpython3-stdlib >/dev/null
# the Tor Project's own package: 22.04 ships 0.4.6, which is end of life
RUN curl -fsSL https://deb.torproject.org/torproject.org/A3C4F0F979CAA22CDBA8F512EE8CBC9E886DDD89.asc -o /etc/apt/trusted.gpg.d/tor.asc && echo 'deb https://deb.torproject.org/torproject.org jammy main' > /etc/apt/sources.list.d/tor.list && apt-get update -q && DEBIAN_FRONTEND=noninteractive apt-get install -yq tor >/dev/null && tor --version
RUN useradd -m n
COPY probe.py /probe.py
