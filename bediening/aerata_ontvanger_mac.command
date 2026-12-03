#!/bin/bash
# AERATA – deze Mac als ontvanger voor een beamer.
# Dubbelklik. mpv opent schermvullend en wacht op beeld (UDP poort 1234).
# Stoppen: q in het mpv-venster, of sluit dit Terminal-venster.
MPV="$(command -v mpv || echo /opt/homebrew/bin/mpv)"
if [ ! -x "$MPV" ]; then
  echo "mpv niet gevonden. Typ eerst: brew install mpv"
  read -p "Druk op Enter om te sluiten"
  exit 1
fi
caffeinate -dimsu &
WAKKER=$!
trap 'kill $WAKKER 2>/dev/null' EXIT
echo "# wacht op beeld op poort 1234 (IP van deze Mac: $(ipconfig getifaddr en0 2>/dev/null) / kabel: $(ifconfig | grep 'inet 192.168.29' | awk '{print $2}'))"
"$MPV" --fs --untimed --profile=low-latency --hwdec=videotoolbox --no-cache "udp://@:1234?overrun_nonfatal=1"
