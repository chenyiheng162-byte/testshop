ARG RELEASE=22.04
FROM ubuntu:${RELEASE}
ARG FLAVOR=first
ENV DEBIAN_FRONTEND=noninteractive LANG=C.UTF-8
# No Qt distribution or product build tree in the test image.
RUN apt-get update -qq && apt-get install -yq --no-install-recommends \
    python3 xvfb xauth openbox libgl1 libgl1-mesa-dri libegl1 libx11-xcb1 libxrender1 \
    libxext6 libxfixes3 libxrandr2 libxi6 libfontconfig1 libdbus-1-3 libxkbcommon-x11-0 \
    libxcb-xinerama0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-render-util0 \
    libxcb-xkb1 libxcb-shape0 libxcb-randr0 libxcb-sync1 libxcb-xfixes0 \
    fonts-dejavu-core ca-certificates util-linux iproute2 && \
    if [ "$FLAVOR" = wine ]; then apt-get install -yq --no-install-recommends wine64; fi && \
    if [ "$FLAVOR" = pair ] && apt-cache show monero >/dev/null 2>&1; then \
        apt-get install -yq --no-install-recommends monero; fi && \
    useradd -m -s /bin/bash beta && rm -rf /var/lib/apt/lists/*
COPY . /opt/check/
USER beta
ENV USER=beta HOME=/home/beta
WORKDIR /home/beta
ENTRYPOINT ["/bin/bash","/opt/check/guest.sh"]
