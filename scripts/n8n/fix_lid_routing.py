"""Responder al LID de WhatsApp en lugar del número.

Uso: python fix_lid_routing.py <carpeta_entrada> <carpeta_salida>
  - Lee workflows exportados de n8n (crudos) y escribe SOLO los que cambiaron.
  - Idempotente. Requiere la columna users.wa_jid (supabase/migrations/20261112_users_wa_jid.sql).

Problema: WhatsApp identifica a muchos contactos con un ID interno ("213619392422036@lid").
Evolution v2.3.7 manda a n8n el número, pero los envíos al número quedan en ERROR;
al LID sí se entregan. El webhook no trae el LID, pero Evolution lo guarda con el mensaje.

CF-14E  Antes de enviar busca el mensaje entrante en Evolution (findMessages por id), toma su LID,
        envía ahí y lo guarda en users.wa_jid. Sin LID usa users.wa_jid y, al final, el número.
CF-04   Pasa users.wa_jid al envelope (user.wa_jid).
CF-15   Los recordatorios van a users.wa_jid si existe.
"""
import copy, glob, json, os, sys, uuid

SRC, DST = sys.argv[1], sys.argv[2]
os.makedirs(DST, exist_ok=True)

wfs = {}
files = {}
for f in glob.glob(os.path.join(SRC, "*.json")):
    w = json.load(open(f, encoding="utf-8"))
    if w.get("active"):
        wfs[w["name"]] = w
        files[w["name"]] = os.path.basename(f)
changed = set()


def wf(prefix):
    hits = [w for n, w in wfs.items() if n.startswith(prefix)]
    if len(hits) != 1:
        raise SystemExit(f"Esperaba 1 workflow activo que empiece con '{prefix}', hay {len(hits)}")
    return hits[0]


def node(w, name, required=True):
    for n in w["nodes"]:
        if n["name"] == name:
            return n
    if required:
        raise SystemExit(f"No existe el nodo '{name}' en {w['name']}")
    return None


def replace_once(w, n, old, new):
    code = n["parameters"]["jsCode"]
    if new in code:
        return False
    if code.count(old) != 1:
        raise SystemExit(f"{w['name']} / {n['name']}: no encontré exactamente una vez: {old!r}")
    n["parameters"]["jsCode"] = code.replace(old, new)
    changed.add(w["name"])
    return True


# ── CF-14E ───────────────────────────────────────────────────────────
w = wf("[CF] 14E")
if not node(w, "Resolver destino (LID)", required=False):
    send = node(w, "Evolution API — Send")
    build = node(w, "Build Payload")
    log = node(w, "Supabase — Log outbound")
    sx, sy = send["position"]

    find = copy.deepcopy(send)
    find.update({
        "id": str(uuid.uuid4()),
        "name": "Evolution — Buscar LID",
        "position": [sx, sy - 220],
        "onError": "continueRegularOutput",
        "alwaysOutputData": True,
    })
    find["parameters"].update({
        "url": "=http://clinicflow-evolution:8080/chat/findMessages/{{ $json.tenant?.evo_instance_name }}",
        "body": "={{ JSON.stringify({ where: { key: { id: $json.message?.message_id || 'sin-id' } } }) }}",
        "options": {"timeout": 5000},
    })
    find["parameters"]["headerParameters"] = {"parameters": [
        {"name": "apikey", "value": "={{ $env.CF_EVO_API_KEY }}"},
        {"name": "Content-Type", "value": "application/json"},
    ]}

    resolve = copy.deepcopy(build)
    resolve.update({"id": str(uuid.uuid4()), "name": "Resolver destino (LID)", "position": [sx + 220, sy - 220]})
    resolve["parameters"] = {"jsCode": """// WhatsApp identifica a muchos contactos con un LID ("123...@lid").
// Evolution v2.3.7 no entrega los envíos al número de esos contactos, pero sí al LID.
const e = $('Build Payload').first().json;
const r = $input.first().json || {};
const recs = r?.messages?.records || [];
const found = recs.map(m => m?.key?.remoteJid).find(j => typeof j === 'string' && j.endsWith('@lid')) || null;
const known = e.user?.wa_jid || null;
const to = found || known || e._payload.number;
return [{ json: {
  ...e,
  _payload: { ...e._payload, number: to },
  _save_jid: (found && found !== known && e.user?.user_id) ? found : null,
} }];
"""}

    save = copy.deepcopy(log)
    save.update({
        "id": str(uuid.uuid4()),
        "name": "Supabase — Guardar LID",
        "position": [log["position"][0] + 220, log["position"][1] + 220],
        "onError": "continueRegularOutput",
    })
    save["parameters"].update({
        "method": "PATCH",
        # Sin LID nuevo, el filtro no coincide con ninguna fila y no cambia nada
        "url": "=https://sfybvsgworojwobdrnss.supabase.co/rest/v1/users?id=eq.{{ $('Resolver destino (LID)').first().json._save_jid ? $('Resolver destino (LID)').first().json.user.user_id : '00000000-0000-0000-0000-000000000000' }}",
        "body": "={{ JSON.stringify({ wa_jid: $('Resolver destino (LID)').first().json._save_jid }) }}",
    })
    save["parameters"]["headerParameters"] = {"parameters": [
        {"name": "apikey", "value": "={{ $env.CF_SUPABASE_SERVICE_KEY }}"},
        {"name": "Authorization", "value": "=Bearer {{ $env.CF_SUPABASE_SERVICE_KEY }}"},
        {"name": "Content-Type", "value": "application/json"},
        {"name": "Prefer", "value": "return=minimal"},
    ]}

    w["nodes"] += [find, resolve, save]
    c = w["connections"]
    link = lambda a, b: {"main": [[{"node": b, "type": "main", "index": 0}]]}
    # ¿Hay mensaje? (sí) → Buscar LID → Resolver → Send → Log → Guardar LID → Recover Envelope
    c["¿Hay mensaje?"]["main"][0] = [{"node": "Evolution — Buscar LID", "type": "main", "index": 0}]
    c["Evolution — Buscar LID"] = link(None, "Resolver destino (LID)")
    c["Resolver destino (LID)"] = link(None, "Evolution API — Send")
    c["Supabase — Log outbound"] = link(None, "Supabase — Guardar LID")
    c["Supabase — Guardar LID"] = link(None, "Recover Envelope")
    changed.add(w["name"])

# ── CF-04 ────────────────────────────────────────────────────────────
w = wf("[CF] 04")
replace_once(w, node(w, "Recover user_id"),
             "      user_id: user.id\n",
             "      user_id: user.id,\n      wa_jid: user.wa_jid ?? null\n")

# ── CF-15 ────────────────────────────────────────────────────────────
w = wf("[CF] 15")
replace_once(w, node(w, "Build & Send Reminder"),
             "const waNumber    = user?.wa_number    ?? null;",
             "const waNumber    = user?.wa_jid || user?.wa_number || null;  // LID si existe")
g = node(w, "Supabase — GET User")
for p in g["parameters"]["queryParameters"]["parameters"]:
    if p["name"] == "select" and "wa_jid" not in p["value"]:
        p["value"] = "id,wa_number,wa_jid,wa_name"
        changed.add(w["name"])

for name in sorted(changed):
    with open(os.path.join(DST, files[name]), "w", encoding="utf-8") as out:
        json.dump(wfs[name], out, ensure_ascii=False, indent=2)
    print("  cambió:", name)
print(f"workflows modificados: {len(changed)}")
