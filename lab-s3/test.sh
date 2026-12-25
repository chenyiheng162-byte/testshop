#!/bin/bash
# The app from the dmg, Homebrew moved out of the way, and only loopback allowed so nothing reaches the public nodes.
O=/tmp/out; cd /; hdiutil attach -nobrowse -readonly $O/*.dmg | tail -1; mkdir -p /tmp/apps; cp -R /Volumes/neroshop/neroshop.app /tmp/apps/; A=/tmp/apps/neroshop.app/Contents/MacOS
spctl --assess --type execute -vv /tmp/apps/neroshop.app
H="/opt/homebrew"; [ -d $H ] || H="/usr/local/opt /usr/local/Cellar"; for h in $H; do sudo mv $h $h.off; done
cat > /tmp/lo.sb <<'S'
(version 1)
(allow default)
(deny network-outbound (remote ip "*:*"))
(allow network-outbound (remote ip "localhost:*"))
S
box() { sandbox-exec -f /tmp/lo.sb env -i HOME=$HOME USER=$USER TMPDIR=$TMPDIR PATH=/usr/bin:/bin:/usr/sbin:/sbin "$@"; }
echo "== sandbox check (must fail)"; box curl -sm 5 https://example.com -o /dev/null; echo "curl exit $?"
box $A/neroshopd --version
echo "== daemon alone"; cd /tmp/apps/neroshop.app/Contents/MacOS; box ./neroshopd > $O/daemon.log 2>&1 & W=$!; sleep 40
lsof -nP -iTCP -sTCP:LISTEN | grep -E 'nerosh|tor'; /usr/bin/python3 $GITHUB_WORKSPACE/lab-s3/ping.py; ping=$?; echo "ping exit $ping"; sleep 5; pgrep -lf 'neroshopd|tor -f'; for p in $(pgrep -x neroshopd) $(pgrep -x tor); do kill $p; done; sleep 3
head -c 3000 $O/daemon.log
echo "== opened like Finder does: cwd /, short PATH"; rm -rf ~/Library/Preferences/neroshop; cd /
for q in cocoa offscreen; do
box env QT_QPA_PLATFORM=$q $A/neroshop > $O/gui-$q.log 2>&1 & sleep 45
echo "-- $q"; pgrep -lf 'neroshop|tor -f'; lsof -nP -iTCP | grep -E 'nerosh|tor' | cut -c1-120
screencapture -x $O/$q.png; ls -l $O/$q.png
for p in $(pgrep -x neroshop); do kill $p; done; sleep 8; echo "after quit:"; pgrep -lf 'neroshopd|tor -f'; for p in $(pgrep -x neroshopd) $(pgrep -x tor); do kill -9 $p; done; sleep 2
head -c 4000 $O/gui-$q.log; done
ls -la ~/Library/Preferences/neroshop ~/Library/Preferences/neroshop/tor; ls -d '/~' "$A/~" 2>&1
ls -t ~/Library/Logs/DiagnosticReports 2>/dev/null | head; cp ~/Library/Logs/DiagnosticReports/*nero* $O/ 2>/dev/null
for h in $H; do sudo mv $h.off $h; done
# the job only counts as passed if the daemon answered a ping and nothing crashed
bad=0
grep -l 'Library not loaded' $O/*.log && bad=1
[ $ping = 0 ] || bad=1
ls $O/*.ips >/dev/null 2>&1 && bad=1
exit $bad
