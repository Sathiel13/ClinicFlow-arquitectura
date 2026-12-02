"""CF-15: los recordatorios nunca se enviaban.

Uso: python fix_cf15_loop.py <carpeta_entrada> <carpeta_salida>
  - Lee workflows exportados de n8n (crudos) y escribe SOLO los que cambiaron. Idempotente.

El nodo "SplitInBatches" (Loop Over Items, versión 3) tiene la salida 0 = "done" y la 1 = "loop".
El workflow estaba conectado al revés: cada cita encontrada salía por "loop" hacia
"Done — Todos procesados" y nunca llegaba a "Prep Reminder Item" (ni a Evolution).
"""
import glob, json, os, sys

SRC, DST = sys.argv[1], sys.argv[2]
os.makedirs(DST, exist_ok=True)

for f in glob.glob(os.path.join(SRC, "*.json")):
    w = json.load(open(f, encoding="utf-8"))
    if not (w.get("active") and w["name"].startswith("[CF] 15")):
        continue
    loop = next(n for n in w["nodes"] if n["name"] == "SplitInBatches")
    if loop["typeVersion"] < 3:
        raise SystemExit("SplitInBatches no es v3: revisar a mano")
    outs = w["connections"]["SplitInBatches"]["main"]
    targets = [[t["node"] for t in (o or [])] for o in outs]
    if targets == [["Done — Todos procesados"], ["Prep Reminder Item"]]:
        print("CF-15 ya estaba corregido")
        continue
    if targets != [["Prep Reminder Item"], ["Done — Todos procesados"]]:
        raise SystemExit(f"Conexiones inesperadas en SplitInBatches: {targets}")
    w["connections"]["SplitInBatches"]["main"] = [outs[1], outs[0]]
    with open(os.path.join(DST, os.path.basename(f)), "w", encoding="utf-8") as out:
        json.dump(w, out, ensure_ascii=False, indent=2)
    print("CF-15 corregido: done -> Done, loop -> Prep Reminder Item")
