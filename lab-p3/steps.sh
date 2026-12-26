gear() { xdotool mousemove 1132 797 click 1; sleep 2; }
start first; conf start
gear; xdotool mousemove 838 443 click 1; sleep 1; shot 3-open; xdotool key Down; sleep 1; xdotool key Return; sleep 9; shot 4-haveno; conf picked
grep price_source $HOME/.config/neroshop/settings.json
kill $P; sleep 2
start second; gear; shot 5-restarted; conf restarted
xdotool mousemove 838 443 click 1; sleep 1; xdotool key Up; sleep 1; xdotool key Return; sleep 9; shot 6-automatic; conf back
kill $P; sleep 2
sed -i /price_source/d $C; start old-config; gear; shot 7-old-config; conf old-config; kill $P
curl -s 'https://api.kraken.com/0/public/Ticker?pair=XMRUSD' | head -c 200
