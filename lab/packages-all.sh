set -e
bash /tmp/labp3/packages.sh
apt-get install -yq tor xvfb xdotool openbox imagemagick qtbase5-dev libqt5svg5-dev curl sudo >/dev/null
