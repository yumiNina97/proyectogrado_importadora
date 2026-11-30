#!/bin/bash
# Configura la integración Odoo <-> n8n sin usar el navegador:
#  1) crea en Odoo el usuario técnico n8n@leanova.local con sus permisos y le genera una clave de API
#  2) guarda la clave en .env y reinicia n8n para que la lea
#  3) importa en n8n los flujos WF-04 y WF-01..03 (ya enlazados entre sí)
#  4) ejecuta el flujo una vez
# Uso (desde la carpeta sipd):  ./sipd.sh configurar-n8n
cd "$(dirname "$0")/.." || exit 1
DB=$(grep '^ODOO_DB=' .env | cut -d= -f2)
DB=${DB:-leanova}
echo "== Base de Odoo: $DB"

echo "1) Creando el usuario técnico y su clave de API en Odoo..."
SALIDA=$(docker compose exec -T odoo sh -c "odoo shell -d $DB --db_host \"\$HOST\" --db_user \"\$USER\" --db_password \"\$PASSWORD\" --no-http --log-level=warn" <<'PY'
import secrets, datetime
U = env['res.users'].with_context(active_test=False)
campo = 'group_ids' if 'group_ids' in U._fields else 'groups_id'
grupos = [env.ref(x).id for x in ('base.group_user', 'sales_team.group_sale_salesman_all_leads',
                                   'stock.group_stock_user', 'sipd.group_sipd_admin')]
u = U.search([('login', '=', 'n8n@leanova.local')], limit=1)
if not u:
    u = U.create({'name': 'Integración n8n', 'login': 'n8n@leanova.local', 'email': 'n8n@leanova.local',
                  'password': secrets.token_urlsafe(18), campo: [(6, 0, grupos)]})
else:
    u.write({campo: [(4, g) for g in grupos]})
K = env['res.users.apikeys'].with_user(u)
vence = datetime.datetime.now() + datetime.timedelta(days=90)
try:
    clave = K._generate(None, 'n8n', vence)
except TypeError:
    clave = K._generate(None, 'n8n')
env.cr.commit()
print('CLAVE_API=' + clave)
PY
)
CLAVE=$(echo "$SALIDA" | grep -o 'CLAVE_API=[A-Za-z0-9_-]*' | tail -1 | cut -d= -f2)
if [ -z "$CLAVE" ]; then
  echo "✗ No se pudo crear la clave. Mensaje de Odoo:"; echo "$SALIDA" | tail -20; exit 1
fi
echo "   ✓ usuario n8n@leanova.local listo; clave creada (vence en 90 días)"

echo "2) Guardando la clave en .env y reiniciando n8n..."
python3 - "$CLAVE" <<'PY'
import sys, re
s = open('.env', encoding='utf-8').read()
s = re.sub(r'^ODOO_API_KEY=.*$', 'ODOO_API_KEY=' + sys.argv[1], s, flags=re.M)
open('.env', 'w', encoding='utf-8').write(s)
PY
docker compose up -d n8n >/dev/null 2>&1
echo "   ✓ n8n reiniciado con la clave"; sleep 15

echo "3) Importando los flujos en n8n..."
TMP=$(mktemp -d)
python3 - "$TMP" <<'PY'
import json, sys
tmp = sys.argv[1]
ERR, MAIN = 'SIPDwf04errores1', 'SIPDwf0103semana'
for src, dst, wid in [('n8n/SIPD_WF04_control_de_errores.json', 'wf04.json', ERR),
                      ('n8n/SIPD_WF01-03_actualizacion_semanal.json', 'wf0103.json', MAIN)]:
    d = json.load(open(src, encoding='utf-8'))
    d['id'] = wid
    d.setdefault('settings', {})
    if wid == MAIN:
        d['settings']['errorWorkflow'] = ERR
    for n in d['nodes']:
        if n['type'].endswith('emailSend'):
            n['onError'] = 'continueRegularOutput'   # si aún no hay credencial de correo, el flujo sigue
    json.dump(d, open(f'{tmp}/{dst}', 'w', encoding='utf-8'), ensure_ascii=False)
PY
for f in wf04 wf0103; do
  docker compose cp "$TMP/$f.json" n8n:/tmp/$f.json >/dev/null
  docker compose exec -T n8n n8n import:workflow --input=/tmp/$f.json 2>&1 | grep -v -i "deprecat" | tail -2
done
echo "   ✓ flujos importados (WF-04 y WF-01 a WF-03, enlazados)"

echo "4) Ejecutando el flujo (1 a 3 minutos)..."
# El n8n que ya está corriendo ocupa el puerto 5679 de su "task broker"; la ejecución desde
# la consola usa otro puerto para no chocar con él.
RES=$(docker compose exec -T -e N8N_RUNNERS_BROKER_PORT=5681 n8n n8n execute --id SIPDwf0103semana 2>&1)
if echo "$RES" | grep -q -i '"status": *"success"\|Execution was successful'; then
  echo "   ✓ El flujo terminó correctamente."
else
  echo "$RES" | tail -15
  echo "   Si arriba ves un error, cópialo y envíamelo. También puedes abrir n8n y pulsar Execute workflow."
fi
echo
echo "LISTO. Revisa en Odoo: SIPD → Panel de control, Predicción por producto, Alertas y Datos → Ejecuciones de flujos."
echo "Para recibir los correos de alertas falta crear en n8n la credencial SMTP (ver guía, paso 8)."
