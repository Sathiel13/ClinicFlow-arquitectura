"""Confirmaciones a prueba de audios y frases (sigue a fix_correo_gracias.py).

Uso: python fix_confirmaciones.py <carpeta_entrada> <carpeta_salida>   (idempotente)

Bug: al "¿Confirmas tu cita…? 1/2" el paciente mandó un audio: "Sí, confirmado por favor."
Solo se aceptaba "sí"/"1" exacto; la frase pasó al clasificador de IA, que la tomó como
"quiere agendar" y reinició en la lista de servicios: la cita nunca se creó.

Ahora:
  - Sí/no por intención: "sí, confirmado por favor", "claro que sí", "dale", "1 sí", "confírmalo",
    "ok perfecto" → sí;  "no", "mejor otro horario", "cámbialo", "2" → no. La negación gana.
  - Si en una confirmación no se entiende la respuesta, se vuelve a preguntar (no se pierde el avance).
    "menú", "cancelar", "reagendar", hablar con una persona, privacidad y "gracias" siguen funcionando.
  - Recordatorio: "ahí estaré", "sí voy" confirman; "no podré ir" pide confirmar la cancelación.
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


def patch(w, n, old, new, tag, done_marker):
    code = n["parameters"]["jsCode"]
    if done_marker in code:
        return
    if code.count(old) != 1:
        raise SystemExit(f"[{tag}] {n['name']}: esperaba 1 vez, hay {code.count(old)}: {old[:70]!r}")
    n["parameters"]["jsCode"] = code.replace(old, new)
    changed.add(w["name"])
    log.append(f"{tag}: {w['name']} / {n['name']}")


w = next(x for name, x in wfs.items() if name.startswith("[CF] 06"))
r = next(n for n in w["nodes"] if n["name"] == "Determinar Ruta")

patch(w, r,
    "const isYes = SI_WORDS.map(normalize).includes(normalizedWords);\nconst isNo  = NO_WORDS.map(normalize).includes(normalizedWords);",
    r"""// Sí/no por intención (audios y frases: "Sí, confirmado por favor", "mejor otro horario"). La negación gana.
const NEG_RX = /^(no|nop|nel|nah|nope)\b|\b(no (quiero|puedo|gracias|confirmo|me queda|me sirve|me acomoda)|otro horario|otra hora|otro dia|otra fecha|ver otros|ver otras|ver mas|cambiar|cambialo|cambiala|mejor no|todavia no|aun no|ninguno|ninguna)\b/;
const YES_RX = /\b(si|sii+|sip|simon|confirmo|confirmar|confirmado|confirmada|confirmalo|confirmala|confirmen|confirmame|claro|adelante|dale|va|vale|ok|okay|okey|de acuerdo|esta bien|perfecto|correcto|exacto|afirmativo|por supuesto|me parece bien|asi esta bien|ese mero|ese esta bien|ese me queda|agendalo|agendala|agendamela|reservalo|reservala|apartalo|apartala|me sirve|me acomoda|listo)\b/;
const isNo  = NO_WORDS.map(normalize).includes(normalizedWords) || /^2\b/.test(normalizedWords) || NEG_RX.test(normalizedWords);
const isYes = !isNo && (SI_WORDS.map(normalize).includes(normalizedWords) || /^1\b/.test(normalizedWords) || YES_RX.test(normalizedWords));""",
    "YESNO", "const YES_RX =")

# confirm_slot: si no se entiende, se vuelve a preguntar
patch(w, r,
    "    const viaText = trySlotText(w0);\n    if (viaText) return viaText;\n  }\n}",
    """    const viaText = trySlotText(w0);
    if (viaText) return viaText;
  }
  if (!wantsMenu && !wantsCancel && !wantsResched && !wantsHuman && !wantsPrivacy && !isThanks && !isBye) {
    return directReply(`🤔 No te entendí. ¿Confirmas tu cita el *${fmtLong(pending.slot_to_confirm.start)}*${provLabel}?\\n\\n` +
      '1. Sí, confirmar\\n2. Ver otros horarios\\n\\n_También puedes escribir otro día y hora._');
  }
}""",
    "CONFIRM-reask", "No te entendí. ¿Confirmas tu cita")

# confirm_cancel: igual
patch(w, r,
    "    return directReply('👍 Perfecto, tu cita se mantiene sin cambios.\\n\\nEscribe *menú* si necesitas algo más.', { session: IDLE });\n  }\n}",
    """    return directReply('👍 Perfecto, tu cita se mantiene sin cambios.\\n\\nEscribe *menú* si necesitas algo más.', { session: IDLE });
  }
  if (!wantsMenu && !wantsResched && !wantsHuman && !wantsPrivacy && !isThanks && !isBye) {
    return directReply(`🤔 No te entendí. ¿Cancelamos tu cita del *${fmtLong(pending.cancel_appt.start_at)}*?\\n\\n1. Sí, cancelar\\n2. No, mantenerla`);
  }
}""",
    "CANCEL-reask", "No te entendí. ¿Cancelamos tu cita")

# Recordatorio: frases de asistencia / inasistencia
patch(w, r,
    "  if (isYes || normalizedWords === 'asistire' || normalizedWords === 'ahi estare') {",
    "  const willGo   = /\\b(asistire|ahi estare|alli estare|si voy|ahi nos vemos|alla nos vemos|si asisto|si llego)\\b/.test(normalizedWords);\n"
    "  const wontGo   = /\\b(no (voy|podre|puedo|llego|alcanzo|asistire)|no voy a poder)\\b/.test(normalizedWords);\n"
    "  if (!wontGo && (isYes || willGo)) {",
    "REMINDER-yes", "const willGo")
patch(w, r,
    "  if (normalizedWords === '2' || wantsCancel) {",
    "  if (normalizedWords === '2' || wantsCancel || wontGo || (isNo && !wantsResched)) {",
    "REMINDER-no", "|| wontGo ||")

for name in sorted(changed):
    with open(os.path.join(DST, files[name]), "w", encoding="utf-8") as out:
        json.dump(wfs[name], out, ensure_ascii=False, indent=2)
for l in log:
    print("  ", l)
print(f"workflows modificados: {len(changed)}")
