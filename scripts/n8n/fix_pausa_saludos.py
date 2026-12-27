"""La pausa de "hablar con una persona" no se rompe con un saludo (sigue a fix_farmacia.py).

Uso: python fix_pausa_saludos.py <carpeta_entrada> <carpeta_salida>   (idempotente)

Bug: con el bot pausado (human_handoff), "Buenas noches" u "hola" contaban como "volver al menú"
y el bot respondía encima del personal. Ahora solo lo reactiva escribir explícitamente
"menú" (o "bot", "asistente", "volver al menú"); los saludos quedan para el personal.
"""
import glob, json, os, sys

SRC, DST = sys.argv[1], sys.argv[2]
os.makedirs(DST, exist_ok=True)
OLD = "  if (wantsMenu || ['bot', 'asistente', 'menu'].includes(normalizedWords)) return cleanToMenu();"
NEW = ("  // Solo una petición explícita reactiva el bot; un saludo (\"buenas noches\") es para el personal\n"
       "  if (['menu', 'el menu', 'ver menu', 'volver al menu', 'menu principal', 'bot', 'asistente', 'activar bot'].includes(normalizedWords)) return cleanToMenu();")
n_changed = 0
for f in glob.glob(os.path.join(SRC, "*.json")):
    w = json.load(open(f, encoding="utf-8"))
    if not (w.get("active") and w["name"].startswith("[CF] 06")):
        continue
    n = next(x for x in w["nodes"] if x["name"] == "Determinar Ruta")
    code = n["parameters"]["jsCode"]
    if NEW in code:
        continue
    if code.count(OLD) != 1:
        raise SystemExit("No encontré la condición de la pausa en el router")
    n["parameters"]["jsCode"] = code.replace(OLD, NEW)
    json.dump(w, open(os.path.join(DST, os.path.basename(f)), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    n_changed += 1
    print("   pausa: [CF] 06 / Determinar Ruta")
print(f"workflows modificados: {n_changed}")
