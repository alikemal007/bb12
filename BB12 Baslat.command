#!/bin/bash
# BB12'yi başlatır. Bu pencere açık kaldığı sürece program çalışır.
cd "$(dirname "$0")" || exit 1
PY=""
for p in /opt/homebrew/bin/python3 /usr/local/bin/python3 /Library/Frameworks/Python.framework/Versions/Current/bin/python3; do
  [ -x "$p" ] && "$p" -c 'import sys,sqlite3; sys.exit(sys.version_info < (3,9))' 2>/dev/null && PY="$p" && break
done
if [ -z "$PY" ] && xcode-select -p >/dev/null 2>&1 && /usr/bin/python3 -c 'import sys,sqlite3; sys.exit(sys.version_info < (3,9))' 2>/dev/null; then PY=/usr/bin/python3; fi
if [ -z "$PY" ]; then
  echo "BB12 için Python gerekli ve bu Mac'te bulunamadı."
  echo "python.org/downloads adresinden macOS sürümünü kurup bu dosyayı yeniden açın."
  read -r -p "Kapatmak için Enter'a basın."
  exit 1
fi
"$PY" bb12.py
read -r -p "Program durdu. Kapatmak için Enter'a basın."
