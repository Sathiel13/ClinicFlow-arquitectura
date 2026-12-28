"""Prepara los workflows del repo (sin secretos) para importarlos en un n8n nuevo.

Uso: python restore_workflows.py <carpeta n8n/workflows> <carpeta_salida>

Los workflows del repo tienen las llaves reemplazadas por {{REDACTED:VARIABLE}} (sanitize_workflows.py).
En vez de volver a escribir las llaves dentro de los nodos, cada encabezado pasa a leerla del .env del
servidor con $env, así ningún workflow guarda una llave y rotarla es solo cambiar el .env:

  "={{REDACTED:CF_SUPABASE_SERVICE_KEY}}"   →  "={{ $env.CF_SUPABASE_SERVICE_KEY }}"
  "=Bearer {{REDACTED:GROQ_API_KEY}}"        →  "=Bearer {{ $env.CF_GROQ_API_KEY }}"

Falla si queda algún REDACTED que no sepa traducir (salvo números de teléfono en comentarios de código).
"""
import json, os, re, sys

SRC, DST = sys.argv[1], sys.argv[2]
os.makedirs(DST, exist_ok=True)
# Opcional: un .env para rellenar valores que no pueden ser $env, como la ruta secreta del webhook de CF-18
ENV_FILE = {}
if len(sys.argv) > 3:
    for line in open(sys.argv[3], encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            ENV_FILE[k.strip()] = v.strip().strip('"').strip("'")

ENV_NAME = {
    "CF_SUPABASE_SERVICE_KEY": "CF_SUPABASE_SERVICE_KEY",
    "SUPABASE_SECRET_KEY": "CF_SUPABASE_SERVICE_KEY",
    "CF_EVO_API_KEY": "CF_EVO_API_KEY",
    "GROQ_API_KEY": "CF_GROQ_API_KEY",
    "CF_CALCOM_API_KEY": "CF_CALCOM_API_KEY",
    "CALCOM_API_KEY": "CF_CALCOM_API_KEY",
}
RX = re.compile(r"\{\{REDACTED:([A-Z0-9_]+)\}\}")
left = []


def fix(value, where):
    def sub(m):
        name = m.group(1)
        if name not in ENV_NAME:
            left.append(f"{where}: {name}")
            return m.group(0)
        return "{{ $env." + ENV_NAME[name] + " }}"
    out = RX.sub(sub, value).rstrip()
    if out != value.rstrip() and not out.startswith("="):
        out = "=" + out          # la expresión {{ }} solo se evalúa si el valor empieza con "="
    return out


def walk(o, where):
    if isinstance(o, dict):
        for k, v in o.items():
            if k == "path" and isinstance(v, str) and "REDACTED:" in v:
                # La ruta de un webhook no admite expresiones: se rellena con el valor real del .env
                def fill(m):
                    if m.group(1) not in ENV_FILE:
                        left.append(f"{where}: {m.group(1)} (pasa el .env como tercer argumento)")
                        return m.group(0)
                    return ENV_FILE[m.group(1)]
                o[k] = RX.sub(fill, v)
            elif isinstance(v, str) and "REDACTED:" in v:
                if k == "jsCode" and "REDACTED:PHONE" in v and not RX.sub("", v.replace("{{REDACTED:PHONE}}", "")).count("REDACTED:"):
                    continue     # teléfonos de ejemplo en comentarios: se quedan así
                o[k] = fix(v, where)
            else:
                walk(v, where)
    elif isinstance(o, list):
        for v in o:
            walk(v, where)


n = 0
for f in sorted(os.listdir(SRC)):
    if not f.endswith(".json"):
        continue
    w = json.load(open(os.path.join(SRC, f), encoding="utf-8"))
    for node in w["nodes"]:
        walk(node["parameters"], f"{w['name']} / {node['name']}")
    with open(os.path.join(DST, f"{w['id']}.json"), "w", encoding="utf-8") as out:
        json.dump(w, out, ensure_ascii=False, indent=2)
    n += 1

print(f"workflows preparados: {n}")
if left:
    print("SIN TRADUCIR:", *left, sep="\n  ")
    sys.exit(1)
