#!/bin/bash
# The stand-alone tests each branch ships, built with real Qt 5.
set -u
G=$GITHUB_WORKSPACE; O=/tmp/k8out/units; T=/tmp/k8; mkdir -p $O
export QT_QPA_PLATFORM=offscreen
fail=0
run() { # name command...
    local n=$1; shift
    if timeout 900 "$@" > $O/$n.log 2>&1; then echo "PASS $n"; else echo "FAIL $n (exit $?)"; grep -nE 'error|Error|FAIL|QWARN|Missing|obsolete' $O/$n.log | head -40; tail -15 $O/$n.log; fail=1; fi
}
co() { git -C $G checkout -qf "$(awk -v n=$1 '$1==n{print $2}' $T/branches)" && git -C $G clean -qfdx -e .github; cd $G; }
run drivers-qmllint /usr/lib/qt5/bin/qmllint /tmp/k8/*.qml
co i18n
run i18n-catalogs python3 tests/check_translations.py --lupdate /usr/lib/qt5/bin/lupdate
run i18n-build bash -c 'cmake -S tests/translations -B /tmp/b-tr && cmake --build /tmp/b-tr -j4'
run i18n-test bash -c 'cd /tmp/b-tr && ctest --output-on-failure'
co openalias
run openalias-build bash -c 'cmake -S tests/openalias -B /tmp/b-oa -DNEROSHOP_BUILD_GUI=ON && cmake --build /tmp/b-oa -j4'
run openalias-test bash -c 'cd /tmp/b-oa && ctest --output-on-failure'
co images
run images-build bash -c 'cmake -S tests/images -B /tmp/b-im -DIMAGE_TEST_QT=ON && cmake --build /tmp/b-im -j4'
run images-test bash -c 'cd /tmp/b-im && ctest --output-on-failure'
# the placeholder test must go red without its fix
git -C $G show "$(git -C $G log -1 --format=%H --grep='placeholder visible on white')~1:qml/components/ListingImage.qml" > qml/components/ListingImage.qml
if timeout 60 /tmp/b-im/placeholder_test > $O/placeholder-red.log 2>&1; then echo "FAIL placeholder-red (passed without the fix)"; fail=1; else echo "PASS placeholder-red: $(grep -o 'placeholder is invisible.*' $O/placeholder-red.log)"; fi
git -C $G checkout -q qml/components/ListingImage.qml
run images-stream python3 -B tests/image_stream_test.py
run images-service python3 -B tests/image_service_test.py
run images-stream-tcp env SAM_TEST_TCP=1 python3 -B tests/image_stream_test.py
run images-service-tcp env SAM_TEST_TCP=1 python3 -B tests/image_service_test.py
exit $fail
