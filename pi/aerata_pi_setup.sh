#!/bin/bash
# AERATA – maakt van deze Raspberry Pi een beamer-ontvanger.
#
# Wat dit doet:
#   1. GStreamer installeren (de Pi heeft internet nodig, via de UniFi + iPhone)
#   2. de ontvanger instellen als dienst die vanzelf start bij het opstarten
#      en vanzelf herstart als hij ooit stopt
#   3. de Pi laten opstarten zonder bureaublad (lichter, nodig voor het beeld)
#
# Gebruik (op de Pi, of via ssh vanaf de Mac):
#   bash aerata_pi_setup.sh
#   sudo reboot

set -e
PORT=1234

echo "== 1/3  GStreamer installeren =="
sudo apt-get -o Acquire::ForceIPv4=true update
sudo apt-get install -y --no-install-recommends -o Acquire::ForceIPv4=true gstreamer1.0-tools gstreamer1.0-plugins-base \
  gstreamer1.0-plugins-good gstreamer1.0-plugins-bad gstreamer1.0-libav

# Pi 3 en Pi 4 decoderen H.264 met de videochip. Een Pi 5 heeft daar geen
# videochip voor en doet het met de processor (dat kan hij makkelijk aan).
MODEL=$(tr -d '\0' < /proc/device-tree/model)
if echo "$MODEL" | grep -q "Raspberry Pi 5"; then
  DEC="avdec_h264 ! videoconvert"
else
  DEC="v4l2h264dec"
fi
echo "   Model: $MODEL"
echo "   Decoder: $DEC"

echo "== 2/3  Ontvanger als dienst instellen =="
sudo tee /usr/local/bin/aerata-beamer > /dev/null <<EOF
#!/bin/sh
exec gst-launch-1.0 -q udpsrc port=$PORT buffer-size=300000 caps="video/mpegts,systemstream=(boolean)true" ! tsdemux ! h264parse ! $DEC ! queue max-size-buffers=3 max-size-time=0 max-size-bytes=0 leaky=downstream ! kmssink sync=false
EOF
sudo chmod +x /usr/local/bin/aerata-beamer

sudo tee /etc/systemd/system/aerata-beamer.service > /dev/null <<'EOF'
[Unit]
Description=AERATA beamer-ontvanger
After=network-online.target
Wants=network-online.target

[Service]
ExecStart=/usr/local/bin/aerata-beamer
Restart=always
RestartSec=2

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable aerata-beamer

echo "== 3/3  Opstarten zonder bureaublad =="
sudo systemctl set-default multi-user.target
# scherm nooit zwart laten worden na 10 minuten
CMDLINE=/boot/firmware/cmdline.txt
[ -f "$CMDLINE" ] || CMDLINE=/boot/cmdline.txt
if ! grep -q "consoleblank=0" "$CMDLINE"; then
  sudo sed -i '1 s/$/ consoleblank=0/' "$CMDLINE"
fi

echo
echo "Klaar! Herstart nu met:  sudo reboot"
echo "Na het herstarten wacht deze Pi vanzelf op beeld op poort $PORT."
echo "IP van deze Pi: $(hostname -I)"
