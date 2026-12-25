#!/bin/bash
set -ex
O=/tmp/out; mkdir -p $O; cd build; A=neroshop.app; C=$A/Contents
mkdir -p $C/Resources $C/MacOS/tor icon.iconset
for s in 16 32 128 256; do sips -z $s $s ../assets/neroshop.png --out icon.iconset/icon_${s}x$s.png >/dev/null; done
iconutil -c icns icon.iconset -o $C/Resources/neroshop.icns
cp neroshopd $C/MacOS/; cp $(brew --prefix tor)/bin/tor $C/MacOS/tor/tor; chmod u+w $C/MacOS/tor/tor
/usr/libexec/PlistBuddy -c "Add :LSMinimumSystemVersion string $(sw_vers -productVersion | cut -d. -f1).0" $C/Info.plist
$(brew --prefix qt@5)/bin/macdeployqt $A -qmldir=../qml -executable=$C/MacOS/neroshopd -executable=$C/MacOS/tor/tor -verbose=1 2>&1 | tee macdeployqt.log | tail -30
# macdeployqt misses libraries that other libraries load by @loader_path or @rpath (libboost_container, libutf8_validity)
F=$C/Frameworks
while :; do
  added=0
  for f in $F/*.dylib; do
    for d in $(otool -L $f | tail -n +2 | awk '{print $1}' | grep -E '^@(loader_path|rpath)/[^/]+\.dylib$' || true); do
      n=${d##*/}; [ -e $F/$n ] && continue
      cp $(brew --prefix)/lib/$n $F/$n; chmod u+w $F/$n; install_name_tool -id @rpath/$n $F/$n; echo "added $n"; added=1
    done
  done
  [ $added = 0 ] && break
done
echo "== absolute homebrew dependencies left in Frameworks:"
for f in $F/*.dylib; do otool -L $f | tail -n +3 | grep /opt/homebrew | sed "s|^|$f |" || true; done
codesign --force --deep --sign - $A; codesign --verify --deep --strict --verbose=2 $A || true
set +x
echo "== still pointing at homebrew:"; find $A -type f \( -perm -100 -o -name '*.dylib' \) | while read f; do otool -L "$f" 2>/dev/null | tail -n +2 | grep -E '/opt/homebrew|/usr/local|/Users/' | sed "s|^|$f |"; done | head -40
set -x
mkdir dmg; cp -R $A dmg/; ln -s /Applications dmg/Applications
hdiutil create -volname neroshop -srcfolder dmg -format UDZO -ov $O/neroshop-macos-$(uname -m).dmg
du -sh $A; ls -l $O; cat $C/Info.plist
