#!/bin/bash
# Dubbelklik om het Astro-paneel te starten (opent op http://localhost:8765)
cd "$(dirname "$0")"
[ -d node_modules ] || npm install
(sleep 3; open http://localhost:8765) &
npm run start
