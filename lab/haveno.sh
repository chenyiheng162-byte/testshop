#!/bin/bash
# offline tests + real requests, then click through the built GUI under Xvfb
export PATH=$PATH; git checkout -qf origin/nf/y1-b-haveno
cp -r /tmp/labp3 lab-p3
bash lab-p3/fast.sh
mkdir -p bin; cp /tmp/bin/neroshop-haveno bin/neroshop; bash lab-p3/ui.sh
cp -r shots logs/shots; rm -rf lab-p3 bin shots home; git checkout -qf origin/nf/y1-main
