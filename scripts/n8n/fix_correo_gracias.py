"""Correo opcional con consentimiento de promociones + respuesta a "gracias" (sigue a fix_preferencias_horario.py).

Uso: python fix_correo_gracias.py <carpeta_entrada> <carpeta_salida>
  - Escribe SOLO los workflows que cambiaron. Idempotente.
  - Requiere supabase/migrations/20261201_users_marketing.sql.

Correo (opcional, se pide UNA sola vez):
  - En el primer saludo de alguien sin correo, la bienvenida explica los beneficios (confirmación y
    recordatorios por correo, promociones) e invita a escribirlo, con el menú abajo para seguir sin darlo.
  - Si escribe un correo válido → users.email + marketing_opt_in = true (se usa como correo del paciente en Cal.com).
  - "omitir", "no", "después"… → sigue sin correo. Cualquier otra cosa (p. ej. "1") se procesa normal.
  - Correo incompleto ("juan@gmail") → pide corregirlo o escribir *omitir*.
  - En cualquier momento puede escribir su correo, o "baja promociones" para dejar de recibirlas (marketing_opt_in = false).
Gracias / adiós:
  - "gracias", "muchas gracias", "ok", "perfecto", "👍", "adiós"… → respuesta cálida (varía); a mitad de un
    proceso, recuerda que puede continuar donde se quedó.
"""
import copy, glob, json, os, sys, uuid

SRC, DST = sys.argv[1], sys.argv[2]
os.makedirs(DST, exist_ok=True)
wfs, files = {}, {}
for f in glob.glob(os.path.join(SRC, "*.json")):
    w = json.load(open(f, encoding="utf-8"))
    if w.get("active"):
        wfs[w["name"]] = w
        files[w["name"]] = os.path.basename(f)
changed, log = set(), []
NIL = "00000000-0000-0000-0000-000000000000"
SB = "https://sfybvsgworojwobdrnss.supabase.co/rest/v1"


def wf(prefix):
    hits = [w for n, w in wfs.items() if n.startswith(prefix)]
    if len(hits) != 1:
        raise SystemExit(f"Esperaba 1 workflow activo '{prefix}', hay {len(hits)}")
    return hits[0]


def node(w, name, required=True):
    for n in w["nodes"]:
        if n["name"] == name:
            return n
    if required:
        raise SystemExit(f"No existe el nodo '{name}' en {w['name']}")


def patch(w, n, old, new, tag, done_marker):
    code = n["parameters"]["jsCode"]
    if done_marker in code:
        return
    if code.count(old) != 1:
        raise SystemExit(f"[{tag}] {w['name']} / {n['name']}: esperaba 1 vez, hay {code.count(old)}: {old[:70]!r}")
    n["parameters"]["jsCode"] = code.replace(old, new)
    changed.add(w["name"])
    log.append(f"{tag}: {w['name']} / {n['name']}")


MENU = ("\\n\\n1. 📅 Agendar cita\\n2. 🩺 Servicios y precios\\n3. ❓ Preguntas frecuentes\\n"
        "4. 🗓️ Mis citas\\n\\n_Responde con el número o escribe tu opción._")

# ═════════════════════════════════════════════════════════════════════
# CF-06 Router
# ═════════════════════════════════════════════════════════════════════
w = wf("[CF] 06")
r = node(w, "Determinar Ruta")

patch(w, r, "const step        = session.current_step ?? 'idle';",
    "let step          = session.current_step ?? 'idle';  // \"let\": ask_email puede seguir como idle",
    "STEP-let", "let step          = session.current_step")

patch(w, r, "  _appt_update: opts.appt ?? null,",
    "  _appt_update: opts.appt ?? null,\n  _user_update: opts.user ?? null,",
    "DIRECT-user", "_user_update: opts.user ?? null")

patch(w, r,
    "   'No los compartimos con terceros ni los usamos para publicidad.\\n\\n' +",
    "   'Si nos das tu correo, lo usamos para enviarte la confirmación de tus citas y, si lo aceptas, promociones de la clínica ' +\n"
    "   '(escribe *baja promociones* para dejar de recibirlas). No compartimos tus datos con terceros.\\n\\n' +",
    "PRIVACY-email", "baja promociones* para dejar de recibirlas). No compartimos")

patch(w, r, "// B9 / B10 preguntas que no son para agendar",
    r"""// ── Correo opcional, promociones y agradecimientos ──────────────────
const userInfo   = envelope.user ?? {};
const nowIso     = new Date().toISOString();
const EMAIL_RX   = /[a-z0-9._%+-]+@[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}/i;
const emailInText = (messageText.match(EMAIL_RX) ?? [null])[0]?.toLowerCase() ?? null;
const looksLikeEmailTry = !emailInText && /@|\b(gmail|hotmail|outlook|yahoo|icloud|live)\b|\.com\b/i.test(messageText);
const SKIP_WORDS = ['omitir', 'omito', 'no', 'no gracias', 'despues', 'luego', 'mas tarde', 'ahorita no', 'paso', 'saltar',
  'siguiente', 'continuar', 'sin correo', 'no tengo', 'no tengo correo', 'prefiero no', 'no quiero', 'en otra ocasion'];
const wantsSkip  = SKIP_WORDS.includes(normalizedWords);
const firstName  = (() => { const n = String(userInfo.wa_name ?? '').trim().split(/\s+/)[0] ?? ''; return /^\p{L}{2,}$/u.test(n) ? n : ''; })();
const nm         = firstName ? `, ${firstName}` : '';
const pick       = (arr) => arr[Math.floor(Math.random() * arr.length)];
const THANKS_RX  = /^((muchas|mil|muchisimas|muy amable) )?gracias( (por todo|por la ayuda|por tu ayuda|por su ayuda|doctor|doctora|igualmente|muy amable|de nuevo|nuevamente))*$|^(ok|okay|okey|oki|vale|perfecto|excelente|listo|genial|sale|super|de acuerdo|entendido|muy bien|esta bien|bien|gracias a ti|gracias a usted|thank you|thanks)( (gracias|muchas gracias|mil gracias))?$/;
const onlyEmoji  = !normalizedWords && /^[\s\u{1F44D}\u{1F64F}\u{1F44C}\u{2764}\u{FE0F}\u{1F60A}\u{1F642}\u{1F600}\u{1F917}\u{2705}\u{1F44F}\u{1F499}\u{1F49A}\u{1F970}\u{263A}]+$/u.test(messageText);
const isThanks   = THANKS_RX.test(normalizedWords) || onlyEmoji;
const isBye      = /^(adios|bye|hasta luego|hasta pronto|nos vemos|chao|chau|bonito dia|que tenga buen dia|que tengas buen dia|que tenga bonito dia|que tengas bonito dia|saludos)( (gracias|muchas gracias))?$/.test(normalizedWords);
const wantsPromoOut = /\b(no quiero|ya no quiero|dejar de recibir|cancelar|darme de baja|dar de baja|baja de|quitar|quitenme|stop|no me (envien|manden))\b.{0,30}\b(promo|promos|promocion|promociones|publicidad|correos|ofertas|anuncios)\b/.test(normalizedWords)
  || ['stop', 'baja promociones', 'baja de promociones', 'baja promocion'].includes(normalizedWords);
const askEmail = () => directReply(
  `👋 ¡Hola${nm}! Bienvenido/a a *${clinicName}*.\n\n` +
  '📧 ¿Nos compartes tu *correo electrónico*? Es opcional y te sirve para:\n' +
  '• Recibir la confirmación y los recordatorios de tus citas también por correo\n' +
  '• Enterarte primero de promociones y novedades de la clínica\n\n' +
  'Escríbelo aquí (ej. *nombre@gmail.com*) o, si prefieres, elige una opción para continuar sin él:' +
  '""" + MENU + r"""' +
  '\n\n🔒 _Escribe *privacidad* para ver cómo usamos tus datos._',
  { session: { ...IDLE, current_step: 'ask_email' }, user: { email_asked_at: nowIso } });

// B9 / B10 preguntas que no son para agendar""",
    "EMAIL-helpers", "const askEmail = () => directReply(")

# Baja de promociones (antes de los comandos globales: "cancelar promociones" no es cancelar una cita)
patch(w, r,
    "if (wantsPrivacy) return directReply(privacyBody + '\\n\\n_Escribe *menú* para continuar._');",
    "if (wantsPrivacy) return directReply(privacyBody + '\\n\\n_Escribe *menú* para continuar._');\n\n"
    "if (wantsPromoOut) {\n"
    "  return directReply('✅ Listo, ya no te enviaremos promociones. Seguirás recibiendo solo los avisos de tus citas.\\n\\n'"
    " + '_Si cambias de opinión, escribe tu correo o *quiero promociones*._',\n"
    "    { user: { marketing_opt_in: false, marketing_opt_in_at: nowIso } });\n}\n"
    "if (/\\b(quiero|acepto|si quiero) (recibir )?(promo|promos|promociones|ofertas)\\b/.test(normalizedWords)) {\n"
    "  if (!userInfo.email) return directReply('📧 ¡Claro! Escríbenos tu correo (ej. *nombre@gmail.com*) y te enviaremos nuestras promociones.',\n"
    "    { session: { ...IDLE, current_step: 'ask_email' }, user: { marketing_opt_in: true, marketing_opt_in_at: nowIso, email_asked_at: nowIso } });\n"
    "  return directReply(`✅ ¡Listo! Te enviaremos nuestras promociones a *${userInfo.email}*.`, { user: { marketing_opt_in: true, marketing_opt_in_at: nowIso } });\n}",
    "PROMO-out", "if (wantsPromoOut) {")

# Primer saludo: pedir correo (una sola vez)
patch(w, r,
    "if (wantsMenu && !wantsBooking && !wantsCatalog && !normalizedText.includes('cita')) {\n  return cleanToMenu();\n}",
    "if (wantsMenu && !wantsBooking && !wantsCatalog && !normalizedText.includes('cita')) {\n"
    "  if (!userInfo.email && !userInfo.email_asked_at && userInfo.user_id) return askEmail();\n"
    "  return cleanToMenu();\n}",
    "EMAIL-ask", "return askEmail();")

# Respuesta al correo, gracias/adiós (antes de los pasos de agenda)
patch(w, r,
    "// ── PREFERENCIA DE DÍA/HORA antes de ver horarios (se usa en CF-11) ──",
    r"""// ── CORREO: se guarda si lo escribe al pedírselo o estando en reposo ──
if (emailInText && ['idle', 'ask_email', 'reminder_reply'].includes(step)) {
  return directReply(
    `✅ ¡Gracias${nm}! Guardamos tu correo *${emailInText}*.\n` +
    'Te llegará ahí la confirmación de tus citas y te avisaremos de nuestras promociones. ' +
    'Si algún día no quieres recibirlas, escribe *baja promociones*.' +
    '""" + MENU + r"""',
    { session: IDLE, user: { email: emailInText, marketing_opt_in: true, marketing_opt_in_at: nowIso, email_asked_at: userInfo.email_asked_at ?? nowIso } });
}
if (step === 'ask_email') {
  if (wantsSkip) {
    return directReply('Sin problema 👍 Si más adelante quieres darnos tu correo, solo escríbelo aquí.' + '""" + MENU + r"""', { session: IDLE });
  }
  if (looksLikeEmailTry) {
    return directReply('🤔 Ese correo parece incompleto. Escríbelo completo, por ejemplo *nombre@gmail.com*, o escribe *omitir* para continuar sin él.');
  }
  // Cualquier otra cosa ("1", "quiero cita"…) sigue como si estuviera en el menú
  step = 'idle';
  session.current_step = 'idle';
}

// ── GRACIAS / ADIÓS ─────────────────────────────────────────────────
if ((isThanks || isBye) && !(['confirm_slot', 'confirm_cancel'].includes(step) && normalizedWords === 'ok')) {
  if (['idle', 'reminder_reply'].includes(step)) {
    const body = isBye
      ? pick([`¡Hasta pronto${nm}! 👋 Cuídate mucho; aquí estaremos cuando nos necesites.`,
              `¡Que te vaya muy bien${nm}! 😊 Cuando quieras volver, escribe *menú*.`])
      : pick([`¡Con mucho gusto${nm}! 😊 Fue un placer ayudarte. Si necesitas algo más, solo escribe *menú*.`,
              `¡A ti${nm}! 🙌 Que tengas un excelente día. Cuando quieras agendar o revisar tus citas, escribe *menú*.`,
              `¡De nada${nm}! 💙 En *${clinicName}* estamos para servirte. Escribe *menú* cuando lo necesites.`]);
    return directReply(body);
  }
  return directReply(`¡Con gusto${nm}! 😊 Seguimos donde nos quedamos: responde a la pregunta anterior, o escribe *menú* para empezar de nuevo.`);
}

// ── PREFERENCIA DE DÍA/HORA antes de ver horarios (se usa en CF-11) ──""",
    "EMAIL-THANKS", "// ── GRACIAS / ADIÓS ──")

# Nodo nuevo en la cadena de respuesta directa: actualizar users
if not node(w, "Supabase — Usuario (respuesta directa)", required=False):
    apt = node(w, "Supabase — Cita (respuesta directa)")
    rec = node(w, "Recover Envelope — Directa")
    usr = copy.deepcopy(apt)
    usr.update({"id": str(uuid.uuid4()), "name": "Supabase — Usuario (respuesta directa)",
                "position": [apt["position"][0] + 220, apt["position"][1] + 160]})
    usr["parameters"]["url"] = (f"={SB}/users?id=eq.{{{{ $('Preparar respuesta directa').first().json._user_update "
                                f"? $('Preparar respuesta directa').first().json.user.user_id : '{NIL}' }}}}")
    usr["parameters"]["body"] = ("={{ JSON.stringify({ ...($('Preparar respuesta directa').first().json._user_update ?? {}), "
                                 "updated_at: new Date().toISOString() }) }}")
    w["nodes"].append(usr)
    w["connections"][apt["name"]] = {"main": [[{"node": usr["name"], "type": "main", "index": 0}]]}
    w["connections"][usr["name"]] = {"main": [[{"node": rec["name"], "type": "main", "index": 0}]]}
    rc = rec["parameters"]["jsCode"]
    rec["parameters"]["jsCode"] = rc.replace("_appt_update: undefined }", "_appt_update: undefined, _user_update: undefined }")
    changed.add(w["name"])
    log.append("USER-node: [CF] 06 nodo nuevo")

# ═════════════════════════════════════════════════════════════════════
# CF-04: pasar correo y consentimiento al envelope
# ═════════════════════════════════════════════════════════════════════
w = wf("[CF] 04")
patch(w, node(w, "Recover user_id"),
    "      // F4: recién creado",
    "      email: user.email ?? null,\n      email_asked_at: user.email_asked_at ?? null,\n"
    "      marketing_opt_in: user.marketing_opt_in ?? null,\n      // F4: recién creado",
    "USER-fields", "email_asked_at: user.email_asked_at")

# ═════════════════════════════════════════════════════════════════════
# CF-12: el correo del usuario va a Cal.com (le llegan confirmación y recordatorios por correo)
# ═════════════════════════════════════════════════════════════════════
w = wf("[CF] 12")
patch(w, node(w, "Validar datos booking"),
    "const patientEmail = pending.patient_email ?? null;",
    "const patientEmail = pending.patient_email ?? envelope.user?.email ?? null;  // correo opcional del paciente",
    "BOOK-email", "envelope.user?.email ?? null;  // correo opcional")

for name in sorted(changed):
    with open(os.path.join(DST, files[name]), "w", encoding="utf-8") as out:
        json.dump(wfs[name], out, ensure_ascii=False, indent=2)
for l in log:
    print("  ", l)
print(f"workflows modificados: {len(changed)}")
