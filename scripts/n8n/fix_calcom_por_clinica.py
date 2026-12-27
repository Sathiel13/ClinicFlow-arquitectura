"""Cal.com por clínica (sigue a fix_dia_semana_siguiente.py).

Uso: python fix_calcom_por_clinica.py <carpeta_entrada> <carpeta_salida>   (idempotente)
Requiere supabase/migrations/20261227_calcom_por_clinica.sql.

  CF-02  Pasa tenant_settings.calcom_api_key y booking_fallback_email al envelope.
  CF-11/12/13  Usan la llave de Cal.com de la clínica; si no tiene, la global CF_CALCOM_API_KEY.
  CF-12  Si el paciente no dio correo, la reserva usa el correo del consultorio (antes: el del desarrollador).
"""
import glob, json, os, sys

SRC, DST = sys.argv[1], sys.argv[2]
os.makedirs(DST, exist_ok=True)
wfs, files = {}, {}
for f in glob.glob(os.path.join(SRC, "*.json")):
    w = json.load(open(f, encoding="utf-8"))
    if w.get("active"):
        wfs[w["name"]] = w
        files[w["name"]] = os.path.basename(f)
changed, log = set(), []
GLOBAL = "=Bearer {{$env.CF_CALCOM_API_KEY}}"


def wf(prefix):
    return next(x for name, x in wfs.items() if name.startswith(prefix))


def node(w, name):
    return next(n for n in w["nodes"] if n["name"] == name)


def set_auth(w, node_name, tenant_expr):
    n = node(w, node_name)
    for h in n["parameters"]["headerParameters"]["parameters"]:
        if h["name"] == "Authorization":
            new = "=Bearer {{ " + tenant_expr + " || $env.CF_CALCOM_API_KEY }}"
            if h["value"] == new:
                return
            if h["value"] != GLOBAL:
                raise SystemExit(f"{w['name']} / {node_name}: Authorization inesperado: {h['value']!r}")
            h["value"] = new
            changed.add(w["name"])
            log.append(f"KEY: {w['name']} / {node_name}")


# CF-02: settings
w = wf("[CF] 02")
for n in w["nodes"]:
    code = n["parameters"].get("jsCode", "")
    if "privacy_notice:         settings.privacy_notice" in code and "calcom_api_key" not in code:
        n["parameters"]["jsCode"] = code.replace(
            "      privacy_notice:         settings.privacy_notice         ?? null,\n",
            "      privacy_notice:         settings.privacy_notice         ?? null,\n"
            "      calcom_api_key:         settings.calcom_api_key         ?? null,  // secreta: solo para Cal.com\n"
            "      booking_fallback_email: settings.booking_fallback_email ?? null,\n", 1)
        changed.add(w["name"])
        log.append(f"SETTINGS: {w['name']} / {n['name']}")

set_auth(wf("[CF] 11"), "Cal.com — GET slots", "$('Preparar ventana').item.json.tenant?.settings?.calcom_api_key")
set_auth(wf("[CF] 12"), "Cal.com — POST booking", "$json.tenant?.settings?.calcom_api_key")
set_auth(wf("[CF] 13"), "Cal.com — Cancel booking", "$json.tenant?.settings?.calcom_api_key")

w = wf("[CF] 12")
b = node(w, "Cal.com — POST booking")
body = b["parameters"]["body"]
old = "            $json._patient_email ??\n            'cristiansathiel@gmail.com'"
if old in body:
    b["parameters"]["body"] = body.replace(old,
        "            $json._patient_email ??\n            $json.tenant?.settings?.booking_fallback_email ??\n            'cristiansathiel@gmail.com'")
    changed.add(w["name"])
    log.append(f"EMAIL: {w['name']} / Cal.com — POST booking")
elif "booking_fallback_email" not in body:
    raise SystemExit("No encontré el correo de respaldo en CF-12")

for name in sorted(changed):
    json.dump(wfs[name], open(os.path.join(DST, files[name]), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
for l in log:
    print("  ", l)
print(f"workflows modificados: {len(changed)}")
