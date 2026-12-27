"""Preguntas por medicamentos → página de medicamentos y horario de farmacia (sigue a fix_calcom_por_clinica.py).

Uso: python fix_farmacia.py <carpeta_entrada> <carpeta_salida>   (idempotente)
Requiere supabase/migrations/20261227_farmacia.sql.

  CF-02  Pasa pharmacy_hours y medications_url al envelope.
  CF-06  "¿tienen paracetamol?", "precio del omeprazol", "¿a qué hora abre la farmacia?"… → respuesta fija:
         link a la página de medicamentos (o el teléfono si aún no hay página) y el horario de la farmacia.
         Nunca recomienda medicamentos. "Medicina general" / "medicina interna" no cuentan.
  CF-10  La IA de preguntas frecuentes conoce la farmacia y manda a la página en vez de opinar.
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


def wf(prefix):
    return next(x for name, x in wfs.items() if name.startswith(prefix))


def node(w, name):
    return next(n for n in w["nodes"] if n["name"] == name)


def patch(w, n, old, new, tag, marker):
    code = n["parameters"]["jsCode"]
    if marker in code:
        return
    if code.count(old) != 1:
        raise SystemExit(f"[{tag}] {w['name']} / {n['name']}: esperaba 1 vez, hay {code.count(old)}: {old[:70]!r}")
    n["parameters"]["jsCode"] = code.replace(old, new)
    changed.add(w["name"])
    log.append(f"{tag}: {w['name']} / {n['name']}")


# CF-02
w = wf("[CF] 02")
for n in w["nodes"]:
    if "booking_fallback_email: settings.booking_fallback_email" in n["parameters"].get("jsCode", ""):
        patch(w, n,
            "      booking_fallback_email: settings.booking_fallback_email ?? null,\n",
            "      booking_fallback_email: settings.booking_fallback_email ?? null,\n"
            "      pharmacy_hours:         settings.pharmacy_hours         ?? null,\n"
            "      medications_url:        settings.medications_url        ?? null,\n",
            "SETTINGS", "pharmacy_hours:         settings.pharmacy_hours")

# CF-06
w = wf("[CF] 06")
r = node(w, "Determinar Ruta")
patch(w, r,
    "if (wantsPrivacy) return directReply(privacyBody + '\\n\\n_Escribe *menú* para continuar._');",
    r"""if (wantsPrivacy) return directReply(privacyBody + '\n\n_Escribe *menú* para continuar._');

// ── MEDICAMENTOS / FARMACIA: respuesta fija, sin IA y sin recomendar medicamentos ──
const medWords = /\b(medicamento|medicamentos|farmacia|farmacias|pastilla|pastillas|jarabe|jarabes|tableta|tabletas|capsula|capsulas|antibiotico|antibioticos|ampolleta|ampolletas|inyeccion|inyecciones|pomada|pomadas|ungüento|unguento|gotas|suero|vitaminas|paracetamol|ibuprofeno|amoxicilina|naproxeno|omeprazol|losartan|metformina|diclofenaco|ketorolaco|loratadina|insulina|aspirina|clonazepam|sildenafil)\b/;
const asksMedicine = (medWords.test(normalizedWords) || /\bmedicinas?\b(?! (general|interna|familiar|preventiva))/.test(normalizedWords))
  && !['awaiting_patient_name', 'select_patient'].includes(step);
if (asksMedicine && (settingsAll.pharmacy_hours || settingsAll.medications_url)) {
  const medUrl = settingsAll.medications_url;
  return directReply(
    (medUrl
      ? `💊 Puedes consultar los medicamentos disponibles y sus precios en nuestra página:\n${medUrl}`
      : `💊 Para saber si tenemos un medicamento y su precio, comunícate con la farmacia de *${clinicName}*` + (clinicPhone ? ` al *${clinicPhone}*.` : '.')) +
    (settingsAll.pharmacy_hours ? `\n\n🕗 Horario de farmacia: ${settingsAll.pharmacy_hours}.` : '') +
    '\n\nPor tu seguridad no puedo recomendarte medicamentos; si necesitas uno, un médico puede valorarte. Responde *1* para agendar una consulta.');
}""",
    "MED-router", "MEDICAMENTOS / FARMACIA")

# CF-10
w = wf("[CF] 10")
c = node(w, "Build FAQ Context")
patch(w, c,
    "  settings.cancellation_policy ? `Política de cancelación: ${settings.cancellation_policy}` : null,",
    "  settings.cancellation_policy ? `Política de cancelación: ${settings.cancellation_policy}` : null,\n"
    "  settings.pharmacy_hours ? `Farmacia: horario ${settings.pharmacy_hours}.` +\n"
    "    (settings.medications_url ? ` Medicamentos disponibles y precios: ${settings.medications_url}` : ' Para disponibilidad y precios de medicamentos, llamar a la clínica.') : null,",
    "MED-faq", "Farmacia: horario")
patch(w, c,
    "  `- Síntomas, medicamentos o diagnósticos: no des indicaciones médicas;",
    "  `- Si pregunta por un medicamento (si hay, precio, alternativas), manda a la página de medicamentos o a la farmacia; nunca recomiendes ni dosifiques.\\n` +\n"
    "  `- Síntomas, medicamentos o diagnósticos: no des indicaciones médicas;",
    "MED-rule", "manda a la página de medicamentos")

for name in sorted(changed):
    json.dump(wfs[name], open(os.path.join(DST, files[name]), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
for l in log:
    print("  ", l)
print(f"workflows modificados: {len(changed)}")
