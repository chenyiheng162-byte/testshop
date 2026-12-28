#!/usr/bin/env bash
# Run on a fresh GitHub runner. Only the dependency installation has network access.
set -euo pipefail
distro=$1
name=neroshop-check
image=/release/neroshop-$(uname -m).AppImage
export DISPLAY=:99
mkdir -p out
(cd dist && sha256sum -c neroshop-*.sha256)
chmod +x dist/*.AppImage
sudo apt-get update
sudo apt-get install -y --no-install-recommends xvfb openbox wmctrl xdotool imagemagick
Xvfb "$DISPLAY" -ac -screen 0 1440x1000x24 -nolisten tcp >out/xvfb.log 2>&1 &
sleep 2
openbox >out/openbox.log 2>&1 &

# No Qt, QML, Tor, FUSE or test tools in the target image.
trap 'docker rm -f "$name" desktop unpack' EXIT
docker run -i --name desktop -e DEBIAN_FRONTEND=noninteractive "$distro" bash -es <<'DESKTOP'
. /etc/os-release
case "$ID" in
    debian|ubuntu)
        apt-get update
        glib=libglib2.0-0t64
        case "$ID:$VERSION_ID" in debian:12|ubuntu:22.04) glib=libglib2.0-0 ;; esac
        apt-get install -y --no-install-recommends ca-certificates libstdc++6 "$glib" \
            libgl1 libegl1 libgl1-mesa-dri libfontconfig1 libfreetype6 libharfbuzz0b libx11-xcb1 \
            libxkbcommon-x11-0 libxrender1 libsm6 libxi6 libxrandr2 libxcursor1 \
            libwayland-client0 libwayland-cursor0 libwayland-egl1
        ;;
    arch)
        pacman -Syu --noconfirm --needed ca-certificates mesa libglvnd fontconfig \
            glib2 harfbuzz libxkbcommon-x11 libxrender libsm libxi libxrandr libxcursor wayland
        ;;
    fedora)
        dnf -y --setopt=install_weak_deps=False install ca-certificates libstdc++ glib2 \
            libglvnd-glx libglvnd-egl mesa-dri-drivers fontconfig harfbuzz libX11-xcb \
            libxkbcommon-x11 libXrender libSM libXi libXrandr libXcursor \
            libwayland-client libwayland-cursor libwayland-egl
        ;;
    opensuse*)
        zypper --non-interactive install --no-recommends ca-certificates-mozilla libstdc++6 \
            libglib-2_0-0 'libGL.so.1()(64bit)' 'libEGL.so.1()(64bit)' Mesa-dri libfontconfig1 libharfbuzz0 libX11-xcb1 \
            libxkbcommon-x11-0 libXrender1 libSM6 libXi6 libXrandr2 libXcursor1 \
            libwayland-client0 libwayland-cursor0 libwayland-egl1
        ;;
    *) exit 1 ;;
esac
echo 'tester:x:10001:10001::/home/tester:/bin/bash' >> /etc/passwd
mkdir -p /home/tester /bundle
chown 10001:10001 /home/tester /bundle
DESKTOP
docker commit desktop desktop-base
offline=(--network none --user 10001:10001 -e HOME=/home/tester -e USER=tester -v "$PWD/dist:/release:ro")
docker run -i --name unpack "${offline[@]}" -w /bundle desktop-base bash -es -- "$image" >out/ldd.log 2>&1 <<'CHECK' || { grep -E '^==|not found|rror' out/ldd.log | grep -B1 'not found\|rror'; exit 1; }
set -uo pipefail
cat /etc/os-release
test "$EUID" -ne 0
"$1" --appimage-extract
cd squashfs-root/usr
shopt -s globstar
for file in bin/{neroshop,neroshopd,pgrep,tor/tor} **/*.so*; do
    [[ -L $file && -e $file ]] && continue
    echo "== $file"
    deps=$(LD_LIBRARY_PATH="$PWD/lib" ldd "$file" 2>&1) || { echo "$deps"; exit 1; }
    echo "$deps"
    [[ $deps != *"not found"* ]] || missing=1
done
[[ -z ${missing:-} ]]
env -i bin/tor/tor --version
CHECK
docker commit unpack desktop-unpacked

# Make sure the selected trust store and helpers belong to the running application.
inspect_client() {
    docker exec -i "$name" bash -es <<'INSPECT'
set -u
for proc in /proc/[0-9]*; do
    read -r command <"$proc/comm" || continue
    case "$command" in
        neroshop)
            while IFS= read -r -d '' entry; do
                case "$entry" in
                    SSL_CERT_FILE=*) ca=${entry#*=} ;;
                    CURL_CA_BUNDLE=*) curl_ca=${entry#*=} ;;
                esac
            done <"$proc/environ"
            ;;
        neroshopd) daemon=$(readlink "$proc/exe") ;;
        tor)
            # Tor can disable access to /proc/PID/exe even for its own user.
            IFS= read -r -d '' tor <"$proc/cmdline"
            ;;
    esac
done
echo "CA: $ca, curl: $curl_ca, daemon: $daemon, Tor: $tor"
[[ $daemon == */usr/bin/neroshopd && $tor == tor/./tor ]] || exit 1
[[ -s $ca && $ca == "$curl_ca" ]] || exit 1
grep -q 'BEGIN CERTIFICATE' "$ca"
INSPECT
}

check_window() {
    local dir=out/$1 client window
    shift
    mkdir -p "$dir"
    # A separate PID 1 keeps the container alive after close, exposing leaked helpers.
    docker run -d --init --name "$name" "${offline[@]}" --read-only \
        --tmpfs /home/tester:uid=10001,gid=10001,mode=700 --tmpfs /tmp:exec,mode=1777 \
        -w /home/tester -e DISPLAY -e QT_XCB_NO_MITSHM=1 -v /tmp/.X11-unix:/tmp/.X11-unix:ro \
        desktop-unpacked sleep 600
    # A terminal keeps the connection messages line buffered.
    timeout 260 docker exec -t "$name" "$@" >"$dir/gui.log" 2>&1 &
    client=$!
    for _ in {1..120}; do
        kill -0 "$client"
        if xdotool search --onlyvisible --name '^neroshop v' >"$dir/windows.txt" &&
            grep -Fq 'connected to neroshopd' "$dir/gui.log"; then break; fi
        sleep 1
    done
    read -r window <"$dir/windows.txt"
    sleep 3
    import -window "$window" "$dir/window.png"
    test -s "$dir/window.png"
    grep -F 'neroshopd started (pid:' "$dir/gui.log"
    grep -F 'connected to neroshopd' "$dir/gui.log"
    inspect_client | tee "$dir/client.txt"

    wmctrl -ic "$(printf '0x%x' "$window")"
    for _ in {1..90}; do
        docker top "$name" -eo pid,comm >"$dir/after-close.txt"
        grep -Eq '[[:space:]](neroshop|neroshopd|tor)$' "$dir/after-close.txt" || break
        sleep 1
    done
    if grep -E '[[:space:]](neroshop|neroshopd|tor)$' "$dir/after-close.txt"; then exit 1; fi
    wait "$client"
    if grep -Ei -e 'is not installed|is not a type|QQmlApplicationEngine failed|unsupported image format' \
        -e 'plugin .*(not found|cannot be loaded|failed)|could not (find|load).*plugin|cannot load library|error while loading shared' \
        -e 'certificate.*(error|fail|invalid|unable|expired|untrusted)|SSL.*(error|fail|cannot resolve)' \
        -e 'unknown CA|self.signed certificate|unable to get .*certificate|error setting certificate' "$dir/gui.log"; then
        exit 1
    fi
}

check_window no-fuse "$image" --appimage-extract-and-run
docker rm -f "$name"
check_window read-only /bundle/squashfs-root/AppRun
