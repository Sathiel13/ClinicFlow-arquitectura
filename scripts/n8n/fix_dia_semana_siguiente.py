"""'el sábado' dicho en sábado (sin horarios hoy) = el sábado siguiente (sigue a fix_reagendar_medico.py).

Uso: python fix_dia_semana_siguiente.py <carpeta_entrada> <carpeta_salida>   (idempotente)

Bug: un sábado sin horarios libres ese día, "el sábado a las 10" se interpretaba como HOY y el bot
respondía "No hay horarios libres el sábado 26 de diciembre". Si el día de la semana mencionado no tiene
ningún horario en esa fecha, ahora se usa la misma fecha de la semana siguiente (router CF-06 y CF-11).
"""
import glob, json, os, sys

SRC, DST = sys.argv[1], sys.argv[2]
os.makedirs(DST, exist_ok=True)
changed, log = {}, []

R = [
    ("      date = cfAddDays(today, diff);\n    }\n  }",
     "      date = cfAddDays(today, diff);\n      date.fromWeekday = true;   // \"el sábado\": puede pasar a la semana siguiente\n    }\n  }"),
    ("  const sameDate = (p) => !w.date || (p.y === w.date.y && p.m === w.date.m && p.d === w.date.d);",
     "  // \"el sábado\" dicho un sábado sin horarios hoy → el sábado siguiente\n"
     "  if (w.date?.fromWeekday && !items.some(i => i.p.y === w.date.y && i.p.m === w.date.m && i.p.d === w.date.d)) {\n"
     "    w = { ...w, date: cfAddDays(w.date, 7) };\n  }\n"
     "  const sameDate = (p) => !w.date || (p.y === w.date.y && p.m === w.date.m && p.d === w.date.d);"),
    ("  return { exact, sameDay: w.date ? dayItems.map(i => i.s) : [], nearest };",
     "  return { exact, sameDay: w.date ? dayItems.map(i => i.s) : [], nearest, when: w };"),
]
# Las etiquetas usan la fecha ya ajustada
R_ROUTER = [
    ("    return offerSlots(`Estos son los horarios libres ${whenLabel(w0)}:`, m.sameDay.slice(0, 8));",
     "    return offerSlots(`Estos son los horarios libres ${whenLabel(m.when)}:`, m.sameDay.slice(0, 8));"),
    ("    return offerSlots(`😕 No tengo lugar ${whenLabel(w0)}; los horarios más cercanos son:`, m.nearest);",
     "    return offerSlots(`😕 No tengo lugar ${whenLabel(m.when)}; los horarios más cercanos son:`, m.nearest);"),
]
R_CF11 = [
    ("    if (pref.hour != null || !pm.sameDay.length) prefNote = `😕 No hay lugar ${whenLabel(pref)}; te muestro los horarios más cercanos:\\n\\n`;",
     "    if (pref.hour != null || !pm.sameDay.length) prefNote = `😕 No hay lugar ${whenLabel(pm.when)}; te muestro los horarios más cercanos:\\n\\n`;"),
]

for f in glob.glob(os.path.join(SRC, "*.json")):
    w = json.load(open(f, encoding="utf-8"))
    if not w.get("active"):
        continue
    target = {"[CF] 06": ("Determinar Ruta", R + R_ROUTER), "[CF] 11": ("Procesar slots", R + R_CF11)}
    for prefix, (node_name, reps) in target.items():
        if not w["name"].startswith(prefix):
            continue
        n = next(x for x in w["nodes"] if x["name"] == node_name)
        code = n["parameters"]["jsCode"]
        if "date.fromWeekday = true" in code:
            continue
        for old, new in reps:
            if code.count(old) != 1:
                raise SystemExit(f"{w['name']} / {node_name}: esperaba 1 vez: {old[:60]!r}")
            code = code.replace(old, new)
        n["parameters"]["jsCode"] = code
        changed[w["name"]] = (os.path.basename(f), w)
        log.append(f"{w['name']} / {node_name}")

for name, (fname, w) in changed.items():
    json.dump(w, open(os.path.join(DST, fname), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
for l in log:
    print("  ", l)
print(f"workflows modificados: {len(changed)}")
