#!/usr/bin/env bash
# Aplica un script de parches (fix_*.py) a los workflows EN VIVO del servidor y los publica.
#
# Uso:  scripts/n8n/deploy_patch.sh scripts/n8n/fix_week11.py
#
# 1. Exporta todos los workflows de n8n en el servidor (con secretos, sin pasar por git)
# 2. Corre el parche localmente y deja solo los que cambiaron
# 3. Los importa y publica, y reinicia n8n
# Requiere: acceso SSH como deploy@SERVIDOR, python y tar locales.
set -euo pipefail

PATCH="${1:?Falta el script de parches, p. ej. scripts/n8n/fix_week11.py}"
HOST="${CF_SERVER:-deploy@62.83.235.70}"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

echo "→ Exportando workflows de $HOST"
ssh -o BatchMode=yes "$HOST" 'docker exec clinicflow-n8n sh -c "rm -rf /tmp/rg && mkdir /tmp/rg && n8n export:workflow --all --separate --output=/tmp/rg/ >/dev/null 2>&1 && cd /tmp && tar cf - rg && rm -rf /tmp/rg"' \
  | tar xf - -C "$WORK"

echo "→ Aplicando $PATCH"
mkdir -p "$WORK/out"
python -I -X utf8 "$PATCH" "$WORK/rg" "$WORK/out"

if [ -z "$(ls -A "$WORK/out")" ]; then
  echo "Nada que desplegar: el parche ya estaba aplicado."
  exit 0
fi

echo "→ Importando y publicando: $(ls "$WORK/out" | tr '\n' ' ')"
(cd "$WORK" && tar cf - out) | ssh -o BatchMode=yes "$HOST" 'docker exec -i clinicflow-n8n sh -c "rm -rf /tmp/out; cd /tmp && tar xf - && for f in /tmp/out/*.json; do id=\$(basename \$f .json); n8n import:workflow --input=\$f 2>&1 | grep -iE \"success|error\"; n8n publish:workflow --id=\$id 2>&1 | grep -iE \"error|publish\"; done; rm -rf /tmp/out"'

echo "→ Reiniciando n8n"
ssh -o BatchMode=yes "$HOST" 'docker restart clinicflow-n8n >/dev/null && sleep 20 && docker ps --format "{{.Names}} {{.Status}}" | grep n8n'
echo "Listo. El respaldo de las 3:30 a. m. sube la versión limpia a GitHub."
