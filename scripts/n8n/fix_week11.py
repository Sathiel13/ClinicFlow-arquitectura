"""Mejoras de la semana 11 (ver docs/revision-funcional-2026-11.md).

Uso: python fix_week11.py <carpeta_entrada> <carpeta_salida>
  - Lee workflows exportados de n8n (crudos o del repo) y escribe SOLO los que cambiaron.
  - Idempotente: si una mejora ya está aplicada, la salta.
  - Requiere supabase/migrations/20261124_week11.sql (tenant_settings.privacy_notice).

F3  Emergencias: "no puedo respirar", "dolor en el pecho"… → respuesta fija con 911, sin IA (aunque el bot esté pausado)
F5  Hablar con recepción: da el teléfono y pausa el bot 4 h en ese chat para que el personal conteste
F6  Menú opción 4 "Mis citas": lista las próximas citas con servicio y médico
F1  Recordatorio de 24 h pide confirmar (1), cancelar (2) o reagendar (3); "1" marca la cita como confirmada
F4  Aviso de privacidad: línea corta en la primera bienvenida y aviso completo con "privacidad"
B6  Horario en texto libre ("el viernes a las 5") → se pide confirmar antes de reservar
B8  Cancelar pide confirmación antes de cancelar
B9  "¿cuánto cuesta la consulta?" mostraba horarios para agendar; ahora muestra servicios y precios
B10 "¿cuál es la política de cancelación?" abría la cancelación; ahora va a preguntas frecuentes
M2  Sin 🦷 ni "clínica dental" en menús y transcripción
IA  FAQ con historial de la conversación (F7), servicios reales, dirección y reglas contra inventar datos;
    el clasificador entiende "mis citas"; las confirmaciones con IA solo se usan si conservan hora y nombre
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
changed = set()
log = []
NIL = "00000000-0000-0000-0000-000000000000"

MENU = ("\\n\\n1. 📅 Agendar cita\\n2. 🩺 Servicios y precios\\n3. ❓ Preguntas frecuentes\\n"
        "4. 🗓️ Mis citas\\n\\n_Responde con el número o escribe tu opción._")
MENU_JS = MENU  # dentro de strings JS con comillas simples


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


def code_replace(w, n, old, new, tag):
    """Reemplaza old por new una sola vez en el jsCode del nodo. Si new ya está, lo salta."""
    code = n["parameters"]["jsCode"]
    marker = new if isinstance(new, str) else None
    if marker and marker in code:
        return
    cnt = code.count(old)
    if cnt != 1:
        raise SystemExit(f"[{tag}] {w['name']} / {n['name']}: esperaba 1 vez, hay {cnt}: {old[:80]!r}")
    n["parameters"]["jsCode"] = code.replace(old, new)
    changed.add(w["name"])
    log.append(f"{tag}: {w['name']} / {n['name']}")


def set_code(w, n, code, tag):
    if n["parameters"].get("jsCode") == code:
        return
    n["parameters"]["jsCode"] = code
    changed.add(w["name"])
    log.append(f"{tag}: {w['name']} / {n['name']}")


def supabase_headers(minimal=True):
    h = [
        {"name": "apikey", "value": "={{ $env.CF_SUPABASE_SERVICE_KEY }}"},
        {"name": "Authorization", "value": "=Bearer {{ $env.CF_SUPABASE_SERVICE_KEY }}"},
        {"name": "Content-Type", "value": "application/json"},
    ]
    if minimal:
        h.append({"name": "Prefer", "value": "return=minimal"})
    return {"parameters": h}


def http_node(template, name, position, **params):
    n = copy.deepcopy(template)
    n.update({"id": str(uuid.uuid4()), "name": name, "position": position,
              "onError": "continueRegularOutput", "alwaysOutputData": True})
    n["parameters"].pop("queryParameters", None)
    n["parameters"]["sendQuery"] = False
    n["parameters"].update(params)
    n["parameters"].pop("authentication", None)
    n["parameters"].pop("genericAuthType", None)
    return n


def code_node(template, name, position, code):
    n = copy.deepcopy(template)
    n.update({"id": str(uuid.uuid4()), "name": name, "position": position})
    n["parameters"] = {"jsCode": code}
    n.pop("onError", None)
    return n


def link(w, a, b, out=0):
    c = w["connections"].setdefault(a, {"main": []})
    while len(c["main"]) <= out:
        c["main"].append([])
    c["main"][out] = [{"node": b, "type": "main", "index": 0}]


SB = "https://sfybvsgworojwobdrnss.supabase.co/rest/v1"

# ═════════════════════════════════════════════════════════════════════
# CF-06 Router
# ═════════════════════════════════════════════════════════════════════
w = wf("[CF] 06")
r = node(w, "Determinar Ruta")

# 1) Ayudantes y palabras clave nuevas
code_replace(w, r,
    "const menuWords    = [",
    r"""// ── SEMANA 11: ayudantes ─────────────────────────────────────────────
const settingsAll = envelope.tenant?.settings ?? {};
const clinicName  = envelope.tenant?.name ?? 'la clínica';
const clinicPhone = settingsAll.phone_contact ?? null;
const SI_WORDS  = ['1', 'si', 'sí', 'confirmo', 'confirmar', 'ok', 'va', 'claro', 'correcto', 'de acuerdo', 'si confirmo'];
const NO_WORDS  = ['2', 'no', 'otro', 'otra', 'cambiar', 'no gracias'];
const isYes = SI_WORDS.map(normalize).includes(normalizedWords);
const isNo  = NO_WORDS.map(normalize).includes(normalizedWords);
const fmtLong = (iso) => {
  try {
    const s = new Intl.DateTimeFormat('es-MX', { timeZone: tz, weekday: 'long', day: 'numeric', month: 'long',
      hour: '2-digit', minute: '2-digit', hour12: true }).format(new Date(iso));
    return s.charAt(0).toUpperCase() + s.slice(1);
  } catch { return ''; }
};
// Respuesta directa: el router contesta y (opcional) actualiza la sesión y/o una cita
const directReply = (body, opts = {}) => [{ json: {
  ...envelope,
  ...(opts.session ? { session: { ...session, ...opts.session } } : {}),
  _session_update: opts.session ?? null,
  _appt_update: opts.appt ?? null,
  _outbound: { type: 'text', body },
  _route: 'direct_reply',
} }];
const IDLE = { current_step: 'idle', pending_context: {}, pending_slot_start: null, pending_slot_end: null,
  active_service_id: null, active_patient_id: null, active_provider_id: null };

// F3 Emergencias (frases claras; se revisan antes que todo y sin IA)
const emergencyPhrases = ['no puedo respirar', 'no puede respirar', 'me falta el aire', 'dolor en el pecho', 'dolor de pecho',
  'me duele el pecho', 'le duele el pecho', 'infarto', 'paro cardiaco', 'me desmaye', 'se desmayo', 'desmayo', 'convulsion',
  'convulsiona', 'inconsciente', 'perdio el conocimiento', 'no responde', 'sangrado abundante', 'mucha sangre', 'hemorragia',
  'sobredosis', 'envenen', 'intoxicad', 'quiero morir', 'suicid', 'quitarme la vida', 'derrame cerebral', 'embolia',
  'accidente grave', 'es una emergencia', 'tengo una emergencia', 'emergencia medica'];
const asksAboutService = /(atienden|tienen|hay|manejan|aceptan)\b/.test(normalizedWords);
const isEmergency = emergencyPhrases.some(p => normalizedText.includes(p)) && !asksAboutService;
const emergencyBody = '🚨 *Si es una emergencia, llama al 911 ahora* o acude al hospital más cercano.\n\n' +
  'Este chat es solo para citas y no puede atender emergencias médicas.' +
  (clinicPhone ? `\n\n📞 Teléfono de ${clinicName}: ${clinicPhone}` : '') +
  '\n\n_Si no es una emergencia, escribe *menú* para continuar._';

// F5 Hablar con una persona
const humanPhrases = ['hablar con alguien', 'hablar con una persona', 'hablar con un humano', 'hablar con recepcion',
  'hablar con la recepcion', 'persona real', 'un humano', 'recepcionista', 'asesor', 'operador', 'atencion personalizada',
  'quiero hablar con', 'comunicarme con', 'me pueden llamar', 'llamenme'];
const wantsHuman = humanPhrases.some(p => normalizedText.includes(p));
const HANDOFF_HOURS = 4;

// F4 Aviso de privacidad
const wantsPrivacy = ['privacidad', 'aviso de privacidad', 'mis datos', 'datos personales', 'proteccion de datos']
  .some(p => normalizedText.includes(p));
const privacyBody = settingsAll.privacy_notice ??
  (`🔒 *Aviso de privacidad — ${clinicName}*\n\n` +
   'Usamos tu nombre, tu número de WhatsApp y los datos de tus citas solo para agendarlas, recordártelas y darte seguimiento. ' +
   'No los compartimos con terceros ni los usamos para publicidad.\n\n' +
   'Puedes pedir que corrijamos o borremos tus datos escribiendo a la clínica' + (clinicPhone ? ` al ${clinicPhone}` : '') + '.');

// B9 / B10 preguntas que no son para agendar
const wantsPrice  = /\b(cuanto|precio|precios|costo|costos|cuesta|cobran|tarifa)\b/.test(normalizedWords);
const asksPolicy  = /\b(politica|anticipacion|cuanto tiempo antes|se puede cancelar|puedo cancelar sin)\b/.test(normalizedWords);

const menuWords    = [""",
    "S11-helpers")

# 2) Emergencias y pausa por atención humana (antes de revisar si el bot está pausado)
code_replace(w, r,
    "if (!botEnabled && !wantsAdmin) {",
    r"""// F3: emergencias primero, aun con el bot pausado
if (isEmergency) return directReply(emergencyBody);

// F5: conversación en manos de recepción → el bot calla hasta "menú" o hasta que venza la pausa
if (step === 'human_handoff') {
  const until = pending.hold_until ? new Date(pending.hold_until) : null;
  if (wantsMenu || ['bot', 'asistente', 'menu'].includes(normalizedWords)) return cleanToMenu();
  if (until && until > new Date()) return [{ json: { ...envelope, _route: 'bot_disabled' } }];
}

if (!botEnabled && !wantsAdmin) {""",
    "S11-emergency")

# 3) Pasos nuevos: confirmar horario, confirmar cancelación, respuesta al recordatorio; atención humana y privacidad
code_replace(w, r,
    "// ── PRIORIDAD 2: COMANDOS GLOBALES ───────────────────────────────────",
    r"""// ── SEMANA 11: pasos de confirmación ─────────────────────────────────
if (step === 'confirm_slot' && pending.slot_to_confirm) {
  if (isYes) {
    if (!activeServiceId) return routeToCatalog({ _repair_reason: 'confirm_slot_without_service' });
    if (!activePatientId) return routeToPatientManager({ _repair_reason: 'confirm_slot_without_patient' });
    return routeToBooking(pending.slot_to_confirm);
  }
  if (isNo) {
    return routeToAvailability({ session: { ...session, current_step: 'awaiting_slot_selection' } });
  }
}

if (step === 'confirm_cancel' && pending.cancel_appt?.id) {
  if (isYes) {
    return [{ json: { ...envelope, _route: 'cancel_reschedule', _cr_action: 'cancel',
      _cr_appointment_id: pending.cancel_appt.id, _selected_appointment: pending.cancel_appt } }];
  }
  if (isNo) {
    return directReply('👍 Perfecto, tu cita se mantiene sin cambios.\n\nEscribe *menú* si necesitas algo más.', { session: IDLE });
  }
}

if (step === 'reminder_reply' && pending.reminder_appt?.id) {
  const appt = pending.reminder_appt;
  if (isYes || normalizedWords === 'asistire' || normalizedWords === 'ahi estare') {
    return directReply(
      `✅ ¡Gracias! Confirmamos tu asistencia para el *${fmtLong(appt.start_at)}*.\n\nTe esperamos en *${clinicName}*. 😊`,
      { session: IDLE, appt: { id: appt.id, patch: { status: 'confirmed' } } });
  }
  if (normalizedWords === '2' || wantsCancel) {
    return directReply(
      `¿Seguro que quieres *cancelar* tu cita del *${fmtLong(appt.start_at)}*${appt.patient_name ? ` (${appt.patient_name})` : ''}?\n\n1. Sí, cancelar\n2. No, mantenerla`,
      { session: { current_step: 'confirm_cancel', pending_context: { cancel_appt: appt } } });
  }
  if (normalizedWords === '3' || wantsResched) {
    return [{ json: { ...envelope, _route: 'cancel_reschedule', _cr_action: 'reschedule', _cr_appointment_id: appt.id } }];
  }
}

if (wantsHuman) {
  const until = new Date(Date.now() + HANDOFF_HOURS * 3600_000).toISOString();
  return directReply(
    '👩‍💼 Con gusto. ' +
    (clinicPhone ? `Puedes llamar o escribir a recepción al *${clinicPhone}*, o dejar aquí tu mensaje: ` : 'Deja aquí tu mensaje: ') +
    `el personal de ${clinicName} lo verá en este chat.\n\n` +
    `_El asistente automático se pausa en esta conversación por ${HANDOFF_HOURS} horas. Escribe *menú* para volver a usarlo._`,
    { session: { ...IDLE, current_step: 'human_handoff', pending_context: { hold_until: until } } });
}

if (wantsPrivacy) return directReply(privacyBody + '\n\n_Escribe *menú* para continuar._');

// ── PRIORIDAD 2: COMANDOS GLOBALES ───────────────────────────────────""",
    "S11-steps")

# B10: preguntas sobre la política no abren la cancelación
code_replace(w, r,
    "if (wantsCancel) {\n  return [{\n    json: {\n      ...envelope,\n      _route: 'cancel_reschedule',\n      _cr_action: 'cancel_lookup',",
    "if (wantsCancel && !asksPolicy) {\n  return [{\n    json: {\n      ...envelope,\n      _route: 'cancel_reschedule',\n      _cr_action: 'cancel_lookup',",
    "B10")

# B6: horario en texto libre → confirmar antes de reservar
code_replace(w, r,
    "  if (!slot) {\n    return routeToAvailability({ _slot_selection_invalid: true });\n  }",
    r"""  // B6: "el viernes a las 5", "mañana 10:30", "el primero"… → se pide confirmación
  let fromText = null;
  if (!slot && !isInt(messageText) && availableSlots.length > 0) {
    const ord = { 'el primero': 0, 'primero': 0, 'la primera': 0, 'el segundo': 1, 'el tercero': 2, 'el ultimo': availableSlots.length - 1 };
    const ordKey = Object.keys(ord).find(k => normalizedWords === k || normalizedWords === k + ' horario');
    fromText = ordKey != null ? availableSlots[ord[ordKey]] : parseSlotRequest(normalizedText, availableSlots, tz);
  }
  if (fromText) {
    return directReply(
      `¿Confirmas tu cita el *${fmtLong(fromText.start)}*${pending.provider_name ? ` con *${pending.provider_name}*` : ''}?\n\n1. Sí, confirmar\n2. Elegir otro horario`,
      { session: { current_step: 'confirm_slot', pending_context: { ...pending, slot_to_confirm: fromText } } });
  }

  if (!slot) {
    return routeToAvailability({ _slot_selection_invalid: true });
  }""",
    "B6")

# B8: confirmar antes de cancelar
code_replace(w, r,
    "  return [{\n    json: {\n      ...envelope,\n      _route: 'cancel_reschedule',\n      _cr_action: isCancel ? 'cancel' : 'reschedule',",
    r"""  if (isCancel) {
    return directReply(
      `¿Seguro que quieres *cancelar* la cita del *${fmtLong(appt.start_at)}*${appt.patient_name ? ` (${appt.patient_name})` : ''}?\n\n1. Sí, cancelar\n2. No, mantenerla`,
      { session: { current_step: 'confirm_cancel', pending_context: { cancel_appt: appt } } });
  }

  return [{
    json: {
      ...envelope,
      _route: 'cancel_reschedule',
      _cr_action: isCancel ? 'cancel' : 'reschedule',""",
    "B8")

# B9: preguntas de precio → servicios y precios (antes que "agendar")
code_replace(w, r,
    "// ── PRIORIDAD 4: TEXTO LIBRE ─────────────────────────────────────────\nif (wantsBooking) {",
    "// ── PRIORIDAD 4: TEXTO LIBRE ─────────────────────────────────────────\n"
    "if (wantsPrice) {\n  return routeToCatalog({ ...consumeCurrentInput(), _catalog_origin: 'main_menu_catalog' });\n}\n\n"
    "if (wantsBooking) {",
    "B9")

# F6: opción 4 del menú
code_replace(w, r,
    "  // 3 = FAQ\n  if (n === 3) {",
    "  // 4 = Mis citas (F6)\n  if (n === 4) {\n    return [{ json: { ...envelope, _route: 'cancel_reschedule', _cr_action: 'list_lookup' } }];\n  }\n\n"
    "  // 3 = FAQ\n  if (n === 3) {",
    "F6")

# Palabras "mis citas" en texto libre
code_replace(w, r,
    "if (wantsMenu && !wantsBooking && !wantsCatalog && !normalizedText.includes('cita')) {",
    "if (/\\b(mis citas|mi cita|tengo cita|ver citas|ver mi cita|cuando es mi cita|proxima cita)\\b/.test(normalizedWords)) {\n"
    "  return [{ json: { ...envelope, _route: 'cancel_reschedule', _cr_action: 'list_lookup' } }];\n}\n\n"
    "if (wantsMenu && !wantsBooking && !wantsCatalog && !normalizedText.includes('cita')) {",
    "F6-text")

# Menús (M2 + F6) y aviso corto de privacidad la primera vez (F4)
wm = node(w, "Build Welcome Menu")
code_replace(w, wm,
    "const menuOptions = '\\n\\n1. 📅 Agendar cita\\n2. 🦷 Ver servicios\\n3. ❓ Preguntas frecuentes\\n\\n_Responde con el número o escribe tu opción._';",
    "const privacyLine = e.user?.is_new\n"
    "  ? '\\n\\n🔒 _Usamos tus datos solo para gestionar tus citas. Escribe *privacidad* para ver el aviso completo._'\n"
    "  : '';\n"
    f"const menuOptions = '{MENU_JS}' + privacyLine;",
    "M2-welcome")
fb = node(w, "Build Fallback")
code = fb["parameters"]["jsCode"]
new = code.replace("'1. 📅 Agendar cita\\n2. 🦷 Ver servicios\\n3. ❓ Preguntas\\n\\n' +\n  '_Responde con el número o escribe tu opción_'",
                   "'1. 📅 Agendar cita\\n2. 🩺 Servicios y precios\\n3. ❓ Preguntas frecuentes\\n4. 🗓️ Mis citas\\n\\n' +\n  '_Responde con el número o escribe tu opción._'"
                   ).replace("'\\n\\n1. 📅 Agendar cita\\n2. 🦷 Ver servicios\\n3. ❓ Preguntas\\n\\n_Responde con el número o escribe tu opción_'",
                             f"'{MENU_JS}'")
if new != code:
    set_code(w, fb, new, "M2-fallback")

# Ruta nueva "direct_reply": Switch → Preparar → PATCH sesión → PATCH cita → Recover → CF-14
sw = node(w, "Switch Ruta")
rules = sw["parameters"]["rules"]["values"]
if not any(x.get("outputKey") == "direct_reply" for x in rules):
    rule = copy.deepcopy(rules[-1])
    rule["outputKey"] = "direct_reply"
    rule["conditions"]["conditions"][0]["rightValue"] = "direct_reply"
    rule["conditions"]["conditions"][0]["id"] = str(uuid.uuid4())
    rules.append(rule)
    out_idx = len(rules) - 1

    tpl_code = node(w, "Build Welcome Menu")
    tpl_http = node(w, "Supabase — Reset session (menú)")
    x, y = node(w, "Build Stub Response")["position"]
    prep = code_node(tpl_code, "Preparar respuesta directa", [x, y + 220],
        "// Respuesta armada por el router (emergencias, confirmaciones, recepción, privacidad)\n"
        "return [{ json: $input.first().json }];")
    ses = http_node(tpl_http, "Supabase — Sesión (respuesta directa)", [x + 220, y + 220],
        method="PATCH",
        url=f"={SB}/session_state?id=eq.{{{{ $json._session_update ? $json.session.session_id : '{NIL}' }}}}",
        headerParameters=supabase_headers(),
        body="={{ JSON.stringify({ ...($json._session_update ?? {}), updated_at: new Date().toISOString() }) }}")
    apt = http_node(tpl_http, "Supabase — Cita (respuesta directa)", [x + 440, y + 220],
        method="PATCH",
        url=f"={SB}/appointments?id=eq.{{{{ $('Preparar respuesta directa').first().json._appt_update?.id ?? '{NIL}' }}}}",
        headerParameters=supabase_headers(),
        body="={{ JSON.stringify({ ...($('Preparar respuesta directa').first().json._appt_update?.patch ?? {}), updated_at: new Date().toISOString() }) }}")
    rec = code_node(tpl_code, "Recover Envelope — Directa", [x + 660, y + 220],
        "const e = $('Preparar respuesta directa').first().json;\n"
        "return [{ json: { ...e, _session_update: undefined, _appt_update: undefined } }];")
    w["nodes"] += [prep, ses, apt, rec]
    main = w["connections"]["Switch Ruta"]["main"]
    while len(main) <= out_idx:
        main.append([])
    main[out_idx] = [{"node": prep["name"], "type": "main", "index": 0}]
    link(w, prep["name"], ses["name"])
    link(w, ses["name"], apt["name"])
    link(w, apt["name"], rec["name"])
    link(w, rec["name"], "→ CF-14 Outbound Sender")
    changed.add(w["name"])
    log.append("direct_reply: [CF] 06 nodos nuevos")

# ═════════════════════════════════════════════════════════════════════
# CF-04: marcar usuario nuevo (F4)
# ═════════════════════════════════════════════════════════════════════
w = wf("[CF] 04")
code_replace(w, node(w, "Recover user_id"),
    "      wa_jid: user.wa_jid ?? null\n",
    "      wa_jid: user.wa_jid ?? null,\n"
    "      // F4: recién creado → la bienvenida muestra el aviso corto de privacidad\n"
    "      is_new: !!user.created_at && (Date.now() - new Date(user.created_at).getTime()) < 10 * 60 * 1000\n",
    "F4-new-user")

# ═════════════════════════════════════════════════════════════════════
# CF-02: pasar dirección y aviso de privacidad en settings
# ═════════════════════════════════════════════════════════════════════
w = wf("[CF] 02")
for n in w["nodes"]:
    if n["type"].endswith(".code") and "welcome_message:        settings.welcome_message" in n["parameters"].get("jsCode", ""):
        code_replace(w, n,
            "      welcome_message:        settings.welcome_message        ?? null,\n",
            "      welcome_message:        settings.welcome_message        ?? null,\n"
            "      business_address:       settings.business_address       ?? null,\n"
            "      privacy_notice:         settings.privacy_notice         ?? null,\n",
            "settings-02")

# ═════════════════════════════════════════════════════════════════════
# CF-05: no expirar las pausas/confirmaciones con fecha límite (F1, F5)
# ═════════════════════════════════════════════════════════════════════
w = wf("[CF] 05")
code_replace(w, node(w, "Evaluar expiración"),
    "const expired = mins > 30 && session.current_step !== 'idle';",
    "// F1/F5: \"recordatorio pendiente de respuesta\" y \"chat con recepción\" duran hasta hold_until\n"
    "const holdUntil = session.pending_context?.hold_until ? new Date(session.pending_context.hold_until) : null;\n"
    "const onHold  = !!holdUntil && holdUntil > new Date();\n"
    "const expired = mins > 30 && session.current_step !== 'idle' && !onHold;",
    "F1-hold")

# ═════════════════════════════════════════════════════════════════════
# CF-13: "Mis citas" y lookups desde el router
# ═════════════════════════════════════════════════════════════════════
w = wf("[CF] 13")
code_replace(w, node(w, "Detectar acción"),
    "} else if (['cancelar','cancela','cancel','baja','eliminar cita'].some(w => text.includes(w))) {",
    "} else if (['cancel_lookup', 'reschedule_lookup', 'list_lookup'].includes(envelope._cr_action)) {\n"
    "  action = envelope._cr_action;  // el router ya decidió (menú 4, \"mis citas\", recordatorio)\n"
    "} else if (['cancelar','cancela','cancel','baja','eliminar cita'].some(w => text.includes(w))) {",
    "F6-13")
g = node(w, "Supabase — GET citas activas")
for p in g["parameters"]["queryParameters"]["parameters"]:
    if p["name"] == "select" and "services(" not in p["value"]:
        p["value"] = "id,start_at,end_at,status,calendar_event_id,patient_id,service_id,patients(full_name),services(name),providers(name)"
        changed.add(w["name"])
bl = node(w, "Build Lista Citas")
code_replace(w, bl,
    "const tz       = envelope.tenant?.timezone ?? 'America/Mexico_City';\nconst verb",
    r"""const tz       = envelope.tenant?.timezone ?? 'America/Mexico_City';

// F6: "Mis citas" → solo informa y explica cómo cancelar o reagendar
if (action === 'list_lookup') {
  const lines = appts.map((a) => {
    const when = new Date(a.start_at).toLocaleString('es-MX', { timeZone: tz, weekday: 'long', day: 'numeric',
      month: 'long', hour: '2-digit', minute: '2-digit', hour12: true });
    const extra = [a.services?.name, a.providers?.name].filter(Boolean).join(' · ');
    const who = a.patients?.full_name ? ` — ${a.patients.full_name}` : '';
    const ok = a.status === 'confirmed' ? ' ✅' : '';
    return `📅 *${when.charAt(0).toUpperCase() + when.slice(1)}*${ok}\n   ${extra}${who}`;
  }).join('\n\n');
  return [{ json: {
    ...envelope,
    session: { ...envelope.session, current_step: 'idle', pending_context: {} },
    _session_update: { current_step: 'idle', pending_context: {} },
    _outbound: { type: 'text', body:
      `🗓️ *Tus próximas citas*\n\n${lines}\n\n` +
      'Para cambiar una, escribe *reagendar*; para cancelarla, *cancelar*.\n_Escribe *menú* para volver._' },
  } }];
}

const verb""",
    "F6-list")
code_replace(w, bl,
    "        body:'ℹ️ No encontré citas próximas para tu número.\\n\\nEscribe *hola* para volver al menú.'",
    "        body:'ℹ️ No tienes citas próximas registradas con este número.\\n\\nResponde *1* para agendar una o *menú* para ver las opciones.'",
    "F6-empty")
code_replace(w, bl,
    "  return `• ${i + 1}. ${fmt}${patLabel}`;",
    "  const svc = a.services?.name ? ` · ${a.services.name}` : '';\n  return `${i + 1}. ${fmt}${svc}${patLabel}`;",
    "F6-label")
# Humanizado de cancelación: solo si conserva la hora
rc = node(w, "Resolve Cancelación Final")
code_replace(w, rc,
    "      body: aiText && aiText.length >= 15 ? aiText : fallback.body",
    "      // Solo se usa la versión de la IA si conserva la fecha/hora exacta\n"
    "      body: aiText && aiText.length >= 15 && aiText.length <= 600 &&\n"
    "            (!e._humanizer?.formatted_datetime || aiText.includes((e._humanizer.formatted_datetime.match(/\\d{1,2}:\\d{2}/) ?? [''])[0]))\n"
    "            ? aiText : fallback.body",
    "IA-cancel")

# ═════════════════════════════════════════════════════════════════════
# CF-12: la confirmación con IA solo si conserva hora y nombre
# ═════════════════════════════════════════════════════════════════════
w = wf("[CF] 12")
code_replace(w, node(w, "Resolve Confirmación Final"),
    "const finalBody =\n  aiText && aiText.length >= 15\n    ? aiText\n    : fallback.body;",
    "// La IA solo da el tono: si cambia o pierde la hora, el día o el nombre, se usa el mensaje fijo\n"
    "const fmtDt   = e._humanizer?.formatted_datetime ?? '';\n"
    "const hourStr = (fmtDt.match(/\\d{1,2}:\\d{2}/) ?? [''])[0];\n"
    "const dayNum  = (fmtDt.match(/\\b\\d{1,2}\\b(?= de )/) ?? [''])[0];\n"
    "const first   = String(e._humanizer?.patient_name ?? '').split(' ')[0];\n"
    "const keeps   = (s) => (!hourStr || s.includes(hourStr)) && (!dayNum || s.includes(dayNum)) && (!first || s.includes(first));\n"
    "const finalBody =\n  aiText && aiText.length >= 15 && aiText.length <= 900 && keeps(aiText)\n    ? aiText\n    : fallback.body;",
    "IA-confirm")

# ═════════════════════════════════════════════════════════════════════
# CF-15: el recordatorio de 24 h pide confirmar (F1)
# ═════════════════════════════════════════════════════════════════════
w = wf("[CF] 15")
rm = node(w, "Resolve Mensaje Final")
if "askConfirm" not in rm["parameters"]["jsCode"]:
  code_replace(w, rm,
    "const isValid     = aiText && aiText.length >= 30 && namePresent;\n\nconst finalBody = isValid ? aiText : ctx._base_message;",
    "const hourStr     = (String(ctx._fmt_datetime ?? '').match(/\\d{1,2}:\\d{2}/) ?? [''])[0];\n"
    "const isValid     = aiText && aiText.length >= 30 && aiText.length <= 700 && namePresent && (!hourStr || aiText.includes(hourStr));\n\n"
    "// F1: el de 24 h termina siempre con las opciones (fuera de la IA para que no se pierdan)\n"
    "const askConfirm  = ctx._reminder_type === '24h'\n"
    "  ? '\\n\\n¿Nos confirmas tu asistencia?\\n1. ✅ Sí, ahí estaré\\n2. ❌ Cancelar\\n3. 🔄 Reagendar'\n"
    "  : '';\n"
    "const finalBody = (isValid ? aiText : ctx._base_message) + askConfirm;",
    "F1-text")
bs = node(w, "Build & Send Reminder")
old_tail = "\\n\\nSi necesitas cancelar o reagendar escribe *cancelar* o *reagendar*.`"
if old_tail in bs["parameters"]["jsCode"]:
    # Las opciones 1/2/3 se agregan en "Resolve Mensaje Final"
    set_code(w, bs, bs["parameters"]["jsCode"].replace(old_tail, "`", 1), "F1-base")
if not node(w, "Supabase — Esperar confirmación", required=False):
    logn = node(w, "Supabase — Log recordatorio")
    x, y = logn["position"]
    ses = http_node(logn, "Supabase — Esperar confirmación", [x + 220, y + 200],
        method="PATCH",
        # Solo recordatorios de 24 h enviados; sin esa condición el filtro no coincide con ninguna fila
        url=(f"={SB}/session_state?tenant_id=eq.{{{{ $('Build & Send Reminder').item.json._tenant_id }}}}"
             f"&user_id=eq.{{{{ ($('Build & Send Reminder').item.json._reminder_type === '24h' && !$('Build & Send Reminder').item.json._skip_send) ? $('Build & Send Reminder').item.json._user_id : '{NIL}' }}}}"
             "&current_step=in.(idle,human_handoff)"),
        headerParameters=supabase_headers(),
        body=("={{ JSON.stringify({ current_step: 'reminder_reply', last_interaction_at: new Date().toISOString(), "
              "updated_at: new Date().toISOString(), pending_context: { "
              "hold_until: $('Build & Send Reminder').item.json._start_at, "
              "reminder_appt: { id: $('Build & Send Reminder').item.json._appt_id, start_at: $('Build & Send Reminder').item.json._start_at, "
              "patient_name: $('Build & Send Reminder').item.json._patient_name } } }) }}"))
    w["nodes"].append(ses)
    after = w["connections"]["Supabase — Log recordatorio"]["main"][0]
    link(w, "Supabase — Log recordatorio", ses["name"])
    w["connections"][ses["name"]] = {"main": [after]}
    changed.add(w["name"])
    log.append("F1-session: [CF] 15 nodo nuevo")

# ═════════════════════════════════════════════════════════════════════
# CF-09: clasificador entiende "mis citas"; menú sin 🦷
# ═════════════════════════════════════════════════════════════════════
w = wf("[CF] 09")
bp = node(w, "Build GROQ Prompt")
code_replace(w, bp,
    "  `- reschedule: reprogramar, cambiar o mover una cita existente\\n` +",
    "  `- reschedule: reprogramar, cambiar o mover una cita existente\\n` +\n"
    "  `- my_appointments: quiere saber cuándo es su cita o ver sus citas agendadas\\n` +",
    "IA-intent")
pr = node(w, "Parse & Route Intent")
code_replace(w, pr,
    "const validIntents = ['booking', 'catalog', 'cancel', 'reschedule', 'faq', 'greeting', 'other'];",
    "const validIntents = ['booking', 'catalog', 'cancel', 'reschedule', 'my_appointments', 'faq', 'greeting', 'other'];",
    "IA-intent-valid")
code_replace(w, pr,
    "  case 'greeting':\n    route = 'greeting';",
    "  case 'my_appointments':\n    route   = 'cancel_reschedule';\n    crExtra = { _cr_action: 'list_lookup' };\n    break;\n"
    "  case 'greeting':\n    route = 'greeting';",
    "IA-intent-route")
gr = node(w, "Build Greeting Response")
code_replace(w, gr,
    "      body: body + '\\n\\n1. 📅 Agendar cita\\n2. 🦷 Ver servicios\\n3. ❓ Preguntas frecuentes\\n\\n_Responde con el número o escribe tu opción._'",
    f"      body: body + '{MENU_JS}'",
    "M2-greeting")

# ═════════════════════════════════════════════════════════════════════
# CF-10 FAQ: historial (F7), servicios reales, dirección, reglas
# ═════════════════════════════════════════════════════════════════════
w = wf("[CF] 10")
if not node(w, "Supabase — Historial", required=False):
    trig = "Execute Workflow Trigger"
    ctx = node(w, "Build FAQ Context")
    tpl = node(w, "GROQ — Answer FAQ")
    x, y = ctx["position"]
    hist = http_node(tpl, "Supabase — Historial", [x - 440, y - 200], method="GET",
        url=(f"={SB}/message_log?tenant_id=eq.{{{{ $json.tenant.tenant_id }}}}&user_wa=eq.{{{{ $json.user.wa_number }}}}"
             "&select=direction,payload,created_at&order=created_at.desc&limit=9"),
        headerParameters=supabase_headers(minimal=False), sendBody=False)
    for k in ("body", "contentType", "rawContentType"):
        hist["parameters"].pop(k, None)
    svc = http_node(tpl, "Supabase — Servicios", [x - 220, y - 200], method="GET",
        url=(f"={SB}/services?tenant_id=eq.{{{{ $('Execute Workflow Trigger').first().json.tenant.tenant_id }}}}"
             "&is_active=eq.true&select=name,description,duration_minutes,price,provider_services(providers(name,specialty))&order=name"),
        headerParameters=supabase_headers(minimal=False), sendBody=False)
    for k in ("body", "contentType", "rawContentType"):
        svc["parameters"].pop(k, None)
    w["nodes"] += [hist, svc]
    link(w, trig, hist["name"])
    link(w, hist["name"], svc["name"])
    link(w, svc["name"], ctx["name"])
    changed.add(w["name"])
    log.append("F7: [CF] 10 nodos nuevos")

set_code(w, node(w, "Build FAQ Context"), r"""// CF-10 · Contexto para preguntas frecuentes (semana 11)
// Usa: datos de la clínica, servicios reales con precio y médicos, y las últimas líneas de la conversación.
const envelope   = $('Execute Workflow Trigger').first().json;
const settings   = envelope.tenant?.settings ?? {};
const clinicName = envelope.tenant?.name ?? 'la clínica';
const rawText    = String(envelope.message?.text ?? '').trim();

const menuAliases = { '3': 'Dame información general de la clínica: qué servicios tienen, horarios y cómo agendar.' };
const msgText = /^\d{1,2}$/.test(rawText) ? (menuAliases[rawText] ?? 'Dame información de la clínica.') : (rawText || 'Dame información de la clínica.');

const rows = (name) => {
  try { return $(name).all().map(i => i.json).flatMap(j => Array.isArray(j) ? j : (j && typeof j === 'object' && Object.keys(j).length ? [j] : [])); }
  catch (_) { return []; }
};

// Servicios reales
const services = rows('Supabase — Servicios').filter(s => s?.name);
const svcLines = services.map(s => {
  const docs = (s.provider_services ?? []).map(ps => ps?.providers?.name).filter(Boolean);
  const price = s.price != null ? ` — $${Number(s.price).toLocaleString('es-MX')} MXN` : '';
  const dur = s.duration_minutes ? ` (${s.duration_minutes} min)` : '';
  return `- ${s.name}${dur}${price}${docs.length ? ` · con ${docs.join(', ')}` : ''}${s.description ? `: ${s.description}` : ''}`;
});

// FAQ configuradas
const faqItems = Array.isArray(settings.faq_json) ? settings.faq_json : [];
const faqLines = faqItems.map(i => (i.q ?? i.question) && (i.a ?? i.answer) ? `P: ${i.q ?? i.question}\nR: ${i.a ?? i.answer}` : null).filter(Boolean);

// Horario
const dayMap = { mon: 'Lunes', tue: 'Martes', wed: 'Miércoles', thu: 'Jueves', fri: 'Viernes', sat: 'Sábado', sun: 'Domingo' };
const wh = settings.working_hours_json ?? {};
const hours = Object.entries(wh).map(([d, h]) => `${dayMap[d] ?? d}: ${h}`).join(' | ');

// Historial (sin el mensaje actual, en orden cronológico)
const hist = rows('Supabase — Historial')
  .filter(m => m?.payload)
  .slice(0, 9).reverse()
  .map(m => {
    const t = String(m.payload.text ?? m.payload.body ?? '').replace(/\s+/g, ' ').slice(0, 300);
    return t ? { role: m.direction === 'outbound' ? 'assistant' : 'user', content: t } : null;
  })
  .filter(Boolean);
if (hist.length && hist[hist.length - 1].role === 'user' && hist[hist.length - 1].content === rawText.replace(/\s+/g, ' ')) hist.pop();

const facts = [
  settings.about_text ? `Sobre la clínica: ${settings.about_text}` : null,
  settings.business_address ? `Dirección: ${settings.business_address}` : null,
  settings.google_maps_url ? `Mapa: ${settings.google_maps_url}` : null,
  settings.phone_contact ? `Teléfono de recepción: ${settings.phone_contact}` : null,
  hours ? `Horario de atención: ${hours}` : null,
  settings.cancellation_policy ? `Política de cancelación: ${settings.cancellation_policy}` : null,
  svcLines.length ? `Servicios (precio y médicos):\n${svcLines.join('\n')}` : null,
  faqLines.length ? `Preguntas frecuentes:\n${faqLines.join('\n\n')}` : null,
].filter(Boolean).join('\n\n');

const system =
  (settings.assistant_prompt || `Eres el asistente virtual de ${clinicName}. Respondes en español, con calidez y en mensajes cortos para WhatsApp.`) +
  `\n\n=== DATOS DE ${clinicName.toUpperCase()} (única fuente de verdad) ===\n${facts || '(sin datos configurados)'}\n=== FIN DE DATOS ===\n\n` +
  `Cómo responder:\n` +
  `- Usa SOLO los datos de arriba. Si la respuesta no está ahí, dilo en una frase y ofrece hablar con recepción` +
  (settings.phone_contact ? ` (${settings.phone_contact})` : '') + ` o agendar. Nunca inventes precios, horarios, direcciones, médicos ni teléfonos.\n` +
  `- Toma en cuenta la conversación previa para entender preguntas de seguimiento ("¿y cuánto cuesta?").\n` +
  `- Síntomas, medicamentos o diagnósticos: no des indicaciones médicas; sugiere agendar consulta. Si describe algo grave (dolor en el pecho, falta de aire, sangrado fuerte), dile que llame al 911.\n` +
  `- Si quiere agendar, dile que responda *1*. Menciona *4* solo si pregunta por SUS citas ya agendadas; nunca para "más información".\n` +
  `- Máximo 5 líneas cortas, sin encabezados ni tablas. Usa *negritas* de WhatsApp solo para datos clave. 1 emoji como máximo.\n` +
  `- No repitas el menú; el sistema lo agrega después.`;

return [{ json: {
  ...envelope,
  _faq_has_configured_info: !!facts,
  _groq_messages: [{ role: 'system', content: system }, ...hist, { role: 'user', content: msgText }],
} }];
""", "IA-faq-context")

ob = node(w, "Build FAQ Outbound")
code = ob["parameters"]["jsCode"]
new = code.replace(
    "'\\n\\n─────────────────\\n¿En qué más puedo ayudarte?\\n\\n1. 📅 Agendar cita\\n2. 🏥 Ver servicios\\n3. ❓ Más preguntas\\n\\n_Responde con el número o escribe tu opción._'",
    "'\\n\\n¿Algo más?" + MENU_JS + "'")
new = new.replace(
    "`\\n\\nPara ver servicios y precios, responde *2*. Para agendar, responde *1*.`;",
    "'';")
if new != code:
    set_code(w, ob, new, "IA-faq-footer")
gq = node(w, "GROQ — Answer FAQ")
b = gq["parameters"]["body"]
nb = b.replace("temperature: 0.7", "temperature: 0.3").replace("temperature: 0.5", "temperature: 0.3")
if nb != b:
    gq["parameters"]["body"] = nb
    changed.add(w["name"])
    log.append("IA-faq-temp")

# ═════════════════════════════════════════════════════════════════════
# CF-14E: formato de WhatsApp en todo lo que sale (la IA escribe Markdown)
# ═════════════════════════════════════════════════════════════════════
w = wf("[CF] 14E")
code_replace(w, node(w, "Build Payload"),
    "const endpoint = `/message/sendText/${instance}`;",
    r"""// La IA (gpt-oss) escribe Markdown: **negritas**, ### títulos, "  " al final de línea.
// WhatsApp usa *negritas* y no tiene títulos.
finalText = String(finalText ?? '')
  .replace(/\*\*([^*\n]+?)\*\*/g, '*$1*')
  .replace(/__([^_\n]+?)__/g, '_$1_')
  .replace(/^#{1,6}\s*(.+)$/gm, '*$1*')
  .replace(/^\s*[-*]\s+(?=\S)/gm, '• ')
  .replace(/[ \t]+\n/g, '\n')
  .replace(/\n{3,}/g, '\n\n')
  .trim();

const endpoint = `/message/sendText/${instance}`;""",
    "WA-format")

# CF-15 envía directo a Evolution (no pasa por CF-14E): mismo formato
w = wf("[CF] 15")
code_replace(w, node(w, "Resolve Mensaje Final"),
    "const finalBody = (isValid ? aiText : ctx._base_message) + askConfirm;",
    "const waFormat = (s) => String(s ?? '').replace(/\\*\\*([^*\\n]+?)\\*\\*/g, '*$1*').replace(/^#{1,6}\\s*(.+)$/gm, '*$1*')\n"
    "  .replace(/[ \\t]+\\n/g, '\\n').replace(/\\n{3,}/g, '\\n\\n').trim();\n"
    "const finalBody = waFormat(isValid ? aiText : ctx._base_message) + askConfirm;",
    "WA-format-15")

# ═════════════════════════════════════════════════════════════════════
# CF-01EA: transcripción sin "clínica dental" (M2)
# ═════════════════════════════════════════════════════════════════════
w = wf("[CF] 01EA")
for n in w["nodes"]:
    c = n["parameters"].get("jsCode", "")
    if "clínica dental" in c:
        set_code(w, n, c.replace("pacientes de una clínica dental", "pacientes que agendan citas en una clínica"), "M2-audio")

for name in sorted(changed):
    with open(os.path.join(DST, files[name]), "w", encoding="utf-8") as out:
        json.dump(wfs[name], out, ensure_ascii=False, indent=2)
for l in log:
    print("  ", l)
print(f"workflows modificados: {len(changed)}")
