#!/bin/bash
# AERATA - geeft deze Pi een vast IP-adres in hetzelfde netwerk als de router.
# Gebruik:  bash aerata_vast_ip.sh 201      (-> 192.168.29.201)
set -e
NR="$1"
if [ -z "$NR" ]; then
  echo "Gebruik: bash aerata_vast_ip.sh 201"
  exit 1
fi

CON=$(nmcli -t -f NAME,DEVICE con show --active | awk -F: '$2=="eth0"{print $1; exit}')
GW=$(ip route show default dev eth0 | awk '{print $3; exit}')
if [ -z "$CON" ] || [ -z "$GW" ]; then
  echo "Kon de kabelverbinding of de router niet vinden. Zit de netwerkkabel erin?"
  exit 1
fi
IP="${GW%.*}.$NR"
echo "Kabelverbinding: $CON"
echo "Router:          $GW"
echo "Nieuw vast IP:   $IP"

# controleren of een ander toestel dit IP al gebruikt
if ! hostname -I | tr ' ' '\n' | grep -qx "$IP"; then
  if ping -c 2 -W 1 "$IP" > /dev/null 2>&1; then
    echo "STOP: $IP is al in gebruik door een ander toestel. Kies een ander nummer."
    exit 1
  fi
fi

sudo nmcli con mod "$CON" ipv4.method manual ipv4.addresses "$IP/24" ipv4.gateway "$GW" ipv4.dns "$GW,1.1.1.1"
echo
echo "Klaar. De Pi herstart nu en is daarna bereikbaar op $IP"
sleep 2
sudo reboot
