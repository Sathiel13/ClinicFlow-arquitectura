"""Día y hora en texto libre, a prueba de usuarios (sigue a fix_week11.py).

Uso: python fix_preferencias_horario.py <carpeta_entrada> <carpeta_salida>
  - Lee workflows exportados (crudos o del repo), escribe SOLO los que cambiaron. Idempotente.

Problema: si el paciente escribía "el viernes a las 5" antes de ver los horarios (al elegir servicio,
médico o nombre), el bot respondía "No pude identificar el servicio" y lo olvidaba. Con el nombre
era peor: podía registrar a un paciente llamado "el viernes a las 5".

Ahora:
  - En cualquier paso antes de los horarios, el día/hora se ANOTA (pending_context.preferred) y el bot
    pide lo que falta ("Anotado: prefieres el viernes 4 de diciembre a las 5:00 p. m. Ahora dime el servicio").
  - Al mostrar horarios (CF-11): si ese horario está libre, lo propone directo para confirmar;
    si solo dio el día, ese día sale primero; si está ocupado, lo dice y muestra los más cercanos.
  - En la lista de horarios entiende "viernes 6:30 pm", "a las 5" (= 5 p. m.), "mañana en la mañana",
    "el 4 de diciembre a mediodía", "el primero"… también horarios que no se mostraron en la lista.
  - Si el horario pedido no existe, ofrece los 3 más cercanos con números nuevos.
  - Al confirmar, "mejor a las 6" vuelve a proponer el mismo día a las 6.
  - Cada día muestra horarios repartidos (mañana a tarde) en lugar de solo los primeros 5.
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
    hits = [w for n, w in wfs.items() if n.startswith(prefix)]
    if len(hits) != 1:
        raise SystemExit(f"Esperaba 1 workflow activo '{prefix}', hay {len(hits)}")
    return hits[0]


def node(w, name):
    for n in w["nodes"]:
        if n["name"] == name:
            return n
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


# ── Utilidades compartidas (router y CF-11) ─────────────────────────────────
WHEN_JS = r"""
// ── Día y hora en texto libre (mismo código en el router CF-06 y en CF-11) ──
const CF_WD = ['domingo', 'lunes', 'martes', 'miercoles', 'jueves', 'viernes', 'sabado'];
const CF_MONTHS = { enero: 1, febrero: 2, marzo: 3, abril: 4, mayo: 5, junio: 6, julio: 7, agosto: 8,
  septiembre: 9, setiembre: 9, octubre: 10, noviembre: 11, diciembre: 12 };
const cfNorm = (v) => String(v ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
  .replace(/[¿?¡!,;]/g, ' ').replace(/\.(?!\d)/g, ' ').replace(/\s+/g, ' ').trim();
const cfLocal = (date, timeZone) => {
  const p = new Intl.DateTimeFormat('en-US', { timeZone, year: 'numeric', month: 'numeric', day: 'numeric',
    hour: 'numeric', minute: 'numeric', weekday: 'short', hourCycle: 'h23' }).formatToParts(date)
    .reduce((a, x) => { a[x.type] = x.value; return a; }, {});
  return { y: +p.year, m: +p.month, d: +p.day, h: +p.hour % 24, min: +p.minute,
    wd: ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].indexOf(p.weekday) };
};
const cfDate = (y, m, d) => { const t = new Date(Date.UTC(y, m - 1, d, 12));
  return { y: t.getUTCFullYear(), m: t.getUTCMonth() + 1, d: t.getUTCDate(), wd: t.getUTCDay() }; };
const cfAddDays = (b, n) => cfDate(b.y, b.m, b.d + n);
const parseWhen = (raw, timeZone) => {
  const t = ' ' + cfNorm(raw) + ' ';
  const today = cfLocal(new Date(), timeZone);
  let date = null, part = null, m;
  if (/ (en|por|de) la manana | temprano /.test(t)) part = 'manana';
  if (/ (en|por|de) la tarde /.test(t)) part = 'tarde';
  if (/ (en|por|de) la noche /.test(t)) part = 'noche';
  const tDay = t.replace(/ (en|por|de) la manana /g, ' ');
  if (/ pasado manana /.test(tDay)) date = cfAddDays(today, 2);
  else if (/ manana /.test(tDay)) date = cfAddDays(today, 1);
  else if (/ hoy /.test(t)) date = cfAddDays(today, 0);
  if (!date && (m = t.match(/ (\d{1,2}) (?:de )?(enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre|noviembre|diciembre) /))) {
    const mo = CF_MONTHS[m[2]], d = +m[1];
    date = cfDate((mo < today.m || (mo === today.m && d < today.d)) ? today.y + 1 : today.y, mo, d);
  }
  if (!date && (m = t.match(/ (\d{1,2})\/(\d{1,2})(?:\/\d{2,4})? /))) {
    const d = +m[1], mo = +m[2];
    if (mo >= 1 && mo <= 12) date = cfDate((mo < today.m || (mo === today.m && d < today.d)) ? today.y + 1 : today.y, mo, d);
  }
  if (!date && (m = t.match(/ (?:el )?dia (\d{1,2}) /))) {
    const d = +m[1];
    date = d >= today.d ? cfDate(today.y, today.m, d) : cfDate(today.y, today.m + 1, d);
  }
  if (!date) {
    const wi = CF_WD.findIndex(w => t.includes(' ' + w + ' '));
    if (wi >= 0) {
      let diff = (wi - today.wd + 7) % 7;
      if (diff === 0 && / (proximo|siguiente) /.test(t)) diff = 7;
      date = cfAddDays(today, diff);
    }
  }
  // Hora: solo con una señal clara ("a las 5", "5:30", "5 pm", "17 hrs", "5 de la tarde", "mediodía")
  let hour = null, minute = 0, mer = null, h24 = false;
  const MER = '(am|pm|a m|p m|hrs|hr|horas|h)';
  const setT = (h, mm, extra, merRaw) => {
    hour = +h; minute = mm ? +mm : (extra === 'media' ? 30 : extra === 'cuarto' ? 15 : 0);
    const mr = (merRaw || '').replace(' ', '');
    if (mr === 'am' || mr === 'pm') mer = mr; else if (mr) h24 = true;
  };
  if (/ (mediodia|medio dia) /.test(t)) { hour = 12; minute = 0; }
  else if ((m = t.match(new RegExp(' (\\d{1,2}):(\\d{2}) ?' + MER + '? ')))) setT(m[1], m[2], null, m[3]);
  else if ((m = t.match(new RegExp(' (?:a las|a la|las|la|como a las|tipo) (\\d{1,2})(?: y (media|cuarto))? ?' + MER + '? ')))) setT(m[1], null, m[2], m[3]);
  else if ((m = t.match(new RegExp(' (\\d{1,2})(?: y (media|cuarto))? ?' + MER + ' ')))) setT(m[1], null, m[2], m[3]);
  else if ((m = t.match(/ (\d{1,2})(?: y (media|cuarto))? de la (manana|tarde|noche) /))) { setT(m[1], null, m[2], null); part = m[3]; }
  if (hour != null) {
    if (mer === 'pm' && hour < 12) hour += 12;
    else if (mer === 'am' && hour === 12) hour = 0;
    else if (!mer && !h24) {
      if ((part === 'tarde' || part === 'noche') && hour < 12) hour += 12;
      else if (part !== 'manana' && hour >= 1 && hour <= 7) hour += 12;  // "a las 5" en una clínica = 5 p. m.
    }
    if (hour > 23 || minute > 59) { hour = null; minute = 0; }
  }
  if (!date && hour == null && !part) return null;
  return { date, hour, minute, part };
};
// ¿El mensaje es SOLO día/hora? (para no confundirlo con un nombre o un servicio)
const CF_FILLER = new Set(('el la los las lo a al de del en por para me mi gustaria quiero querria puede podria pudiera ser seria mejor ' +
  'prefiero preferible si se dia hora horario cita turno que tal ok esta este proximo siguiente como tipo hrs hr horas h am pm a m p y media ' +
  'cuarto hoy manana pasado tarde noche mediodia medio temprano porfa favor gracias o u entre antes despues de una consulta agendar agenda ' +
  'reservar puedo ir ahi cualquier ').split(' ').filter(Boolean).concat(CF_WD, Object.keys(CF_MONTHS)));
const isPureWhen = (raw) => cfNorm(raw).replace(/\d{1,2}(:\d{2})?/g, ' ').replace(/\//g, ' ').split(' ').filter(Boolean).every(x => CF_FILLER.has(x));
const matchWhen = (w, slots, timeZone) => {
  const items = (Array.isArray(slots) ? slots : []).filter(s => s?.start).map(s => ({ s, p: cfLocal(new Date(s.start), timeZone) }))
    .sort((a, b) => new Date(a.s.start) - new Date(b.s.start));
  const sameDate = (p) => !w.date || (p.y === w.date.y && p.m === w.date.m && p.d === w.date.d);
  const inPart = (p) => !w.part || (w.part === 'manana' ? p.h < 12 : w.part === 'tarde' ? (p.h >= 12 && p.h < 19) : p.h >= 18);
  const dayItems = items.filter(i => sameDate(i.p) && inPart(i.p));
  const exact = w.hour != null ? (dayItems.find(i => i.p.h === w.hour && i.p.min === w.minute)?.s ?? null) : null;
  let nearest = [];
  if (w.hour != null) {
    const target = w.hour * 60 + w.minute;
    const pool = w.date ? items.filter(i => sameDate(i.p)) : items;
    nearest = pool.slice().sort((a, b) => Math.abs(a.p.h * 60 + a.p.min - target) - Math.abs(b.p.h * 60 + b.p.min - target)
      || (new Date(a.s.start) - new Date(b.s.start))).slice(0, 3).map(i => i.s);
    if (!nearest.length && w.date) {
      const ts = Date.UTC(w.date.y, w.date.m - 1, w.date.d, w.hour, w.minute);
      const asUtc = (p) => Date.UTC(p.y, p.m - 1, p.d, p.h, p.min);
      nearest = items.slice().sort((a, b) => Math.abs(asUtc(a.p) - ts) - Math.abs(asUtc(b.p) - ts)).slice(0, 3)
        .map(i => i.s).sort((a, b) => new Date(a.start) - new Date(b.start));
    }
  } else if (w.part && !w.date) {
    nearest = items.filter(i => inPart(i.p)).slice(0, 3).map(i => i.s);
  }
  return { exact, sameDay: w.date ? dayItems.map(i => i.s) : [], nearest };
};
const whenLabel = (w) => {
  const out = [];
  if (w?.date) out.push('el ' + new Intl.DateTimeFormat('es-MX', { timeZone: 'UTC', weekday: 'long', day: 'numeric', month: 'long' })
    .format(new Date(Date.UTC(w.date.y, w.date.m - 1, w.date.d, 12))).replace(',', ''));
  if (w?.hour != null) out.push(`a las ${((w.hour + 11) % 12) + 1}:${String(w.minute).padStart(2, '0')} ${w.hour < 12 ? 'a.m.' : 'p.m.'}`);
  else if (w?.part) out.push({ manana: 'en la mañana', tarde: 'en la tarde', noche: 'en la noche' }[w.part]);
  return out.join(' ') || 'ese horario';
};
"""

# ═════════════════════════════════════════════════════════════════════
# CF-06 Router
# ═════════════════════════════════════════════════════════════════════
w = wf("[CF] 06")
r = node(w, "Determinar Ruta")

patch(w, r, "// B9 / B10 preguntas que no son para agendar",
    WHEN_JS + r"""
const when        = parseWhen(messageText, tz);
const asksHours   = /\b(atienden|abren|cierran|horario de atencion|horarios de atencion|trabajan|estan abiertos|abierto)\b/.test(normalizedWords);
const whenUsable  = !!when && !asksHours;
const pureWhen    = whenUsable && isPureWhen(messageText);
const slotPool    = Array.isArray(pending.all_slots) && pending.all_slots.length ? pending.all_slots : availableSlots;
const provLabel   = pending.provider_name ? ` con *${pending.provider_name}*` : '';
const confirmSlot = (s) => directReply(
  `¿Confirmas tu cita el *${fmtLong(s.start)}*${provLabel}?\n\n1. Sí, confirmar\n2. Ver otros horarios`,
  { session: { current_step: 'confirm_slot', pending_context: { ...pending, slot_to_confirm: s } } });
const offerSlots = (intro, list) => directReply(
  `${intro}\n\n${list.map((s, i) => `${i + 1}. ${fmtLong(s.start)}`).join('\n')}\n\n_Responde con el número, o escribe otro día y hora._`,
  { session: { current_step: 'awaiting_slot_selection', pending_context: { ...pending, available_slots: list } } });
// Interpreta "el viernes a las 5", "mañana en la tarde", "el primero"… contra los horarios libres
const trySlotText = (w0) => {
  if (!slotPool.length) return null;
  const ord = { 'el primero': 0, 'primero': 0, 'la primera': 0, 'el primer horario': 0, 'el segundo': 1, 'el tercero': 2,
    'el ultimo': availableSlots.length - 1, 'el mas cercano': 0, 'lo mas pronto': 0, 'el mas pronto': 0 };
  const ordKey = Object.keys(ord).find(k => normalizedWords === k || normalizedWords === k + ' horario' || normalizedWords === k + ' por favor');
  if (ordKey != null && availableSlots[ord[ordKey]]) return confirmSlot(availableSlots[ord[ordKey]]);
  if (!w0) return null;
  const m = matchWhen(w0, slotPool, tz);
  if (m.exact) return confirmSlot(m.exact);
  if (w0.hour == null && m.sameDay.length) {
    return offerSlots(`Estos son los horarios libres ${whenLabel(w0)}:`, m.sameDay.slice(0, 8));
  }
  if (m.nearest.length) {
    return offerSlots(`😕 No tengo lugar ${whenLabel(w0)}; los horarios más cercanos son:`, m.nearest);
  }
  if (w0.date) return offerSlots(`😕 No hay horarios libres ${whenLabel({ date: w0.date })}; los más próximos son:`, slotPool.slice(0, 3));
  return null;
};

// B9 / B10 preguntas que no son para agendar""",
    "WHEN-helpers", "const trySlotText")

# Antes de los horarios: anotar la preferencia y pedir lo que falta
patch(w, r, "// ── PRIORIDAD 3: ESTADO DE SESIÓN ────────────────────────────────────",
    r"""// ── PREFERENCIA DE DÍA/HORA antes de ver horarios (se usa en CF-11) ──
const PRE_SLOT = ['select_service', 'select_provider', 'select_patient', 'awaiting_patient_name'];
if (whenUsable && (PRE_SLOT.includes(step) || (step === 'idle' && (pureWhen || wantsBooking)))) {
  session.pending_context = { ...pending, preferred: { ...when, text: messageText } };
  if (pureWhen && step !== 'idle') {
    const next = {
      select_service: 'Ahora dime qué *servicio* necesitas: responde con el número o el nombre de la lista.',
      select_provider: 'Ahora elige al *médico*: responde con el número de la lista.',
      select_patient: 'Ahora elige al *paciente* de la lista (o escribe *nuevo*).',
      awaiting_patient_name: 'Ahora escribe el *nombre completo* del paciente.',
    }[step];
    return directReply(`📝 Anotado: prefieres *${whenLabel(when)}*\nCuando veamos los horarios lo busco primero.\n\n${next}`,
      { session: { pending_context: session.pending_context } });
  }
  if (step === 'idle' && pureWhen) {
    return routeToCatalog({ ...consumeCurrentInput(), _catalog_origin: 'main_menu_booking' });
  }
}

// ── PRIORIDAD 3: ESTADO DE SESIÓN ────────────────────────────────────""",
    "PREF-store", "PREFERENCIA DE DÍA/HORA")

# En la lista de horarios: reemplaza el bloque B6 de la semana 11
patch(w, r,
    """  // B6: "el viernes a las 5", "mañana 10:30", "el primero"… → se pide confirmación
  let fromText = null;
  if (!slot && !isInt(messageText) && availableSlots.length > 0) {
    const ord = { 'el primero': 0, 'primero': 0, 'la primera': 0, 'el segundo': 1, 'el tercero': 2, 'el ultimo': availableSlots.length - 1 };
    const ordKey = Object.keys(ord).find(k => normalizedWords === k || normalizedWords === k + ' horario');
    fromText = ordKey != null ? availableSlots[ord[ordKey]] : parseSlotRequest(normalizedText, availableSlots, tz);
  }
  if (fromText) {
    return directReply(
      `¿Confirmas tu cita el *${fmtLong(fromText.start)}*${pending.provider_name ? ` con *${pending.provider_name}*` : ''}?\\n\\n1. Sí, confirmar\\n2. Elegir otro horario`,
      { session: { current_step: 'confirm_slot', pending_context: { ...pending, slot_to_confirm: fromText } } });
  }
""",
    """  // B6: día/hora en texto libre (también horarios que no se mostraron) → confirmar; si no existe, alternativas
  if (!slot && !isInt(messageText)) {
    const viaText = trySlotText(whenUsable ? when : null);
    if (viaText) return viaText;
  }
""",
    "B6-v2", "const viaText = trySlotText")

# Al confirmar: "mejor a las 6" → mismo día a las 6
patch(w, r,
    "  if (isNo) {\n    return routeToAvailability({ session: { ...session, current_step: 'awaiting_slot_selection' } });\n  }\n}",
    """  if (isNo) {
    return routeToAvailability({ session: { ...session, current_step: 'awaiting_slot_selection' } });
  }
  if (whenUsable) {
    const w0 = { ...when };
    if (!w0.date) { const p = cfLocal(new Date(pending.slot_to_confirm.start), tz); w0.date = cfDate(p.y, p.m, p.d); }
    const viaText = trySlotText(w0);
    if (viaText) return viaText;
  }
}""",
    "CONFIRM-retime", "const w0 = { ...when };")

# ═════════════════════════════════════════════════════════════════════
# CF-11 Procesar slots
# ═════════════════════════════════════════════════════════════════════
w = wf("[CF] 11")
p = node(w, "Procesar slots")

patch(w, p, "const fmtDayShort = (iso) => fmt(iso, { weekday: 'short', day: 'numeric', month: 'short' });",
    "const fmtDayShort = (iso) => fmt(iso, { weekday: 'short', day: 'numeric', month: 'short' });\n" + WHEN_JS,
    "CF11-helpers", "const matchWhen")

patch(w, p,
    "// ── Tomar varios días disponibles, respetando lo que Cal.com devuelve ─────",
    r"""// ── Preferencia que el paciente dio antes (pending_context.preferred) ──
const pref = (!invalidSelection && pending.preferred) ? pending.preferred : null;
let prefExact = null, prefDayKey = null, prefNote = '';
if (pref) {
  const pm = matchWhen(pref, dedup, tz);
  if (pm.exact) prefExact = pm.exact;
  else {
    // Pidió una hora que no está libre, o un día sin lugar → avisarlo y poner primero el día más cercano
    if (pref.hour != null || !pm.sameDay.length) prefNote = `😕 No hay lugar ${whenLabel(pref)}; te muestro los horarios más cercanos:\n\n`;
    const first = pm.sameDay[0] ?? pm.nearest[0] ?? null;
    if (first) prefDayKey = first.date || first.start.slice(0, 10);
  }
}

// ── Tomar varios días disponibles, respetando lo que Cal.com devuelve ─────""",
    "CF11-pref", "const pref = (!invalidSelection")

patch(w, p,
    "const selectedDays = Object.keys(byDayAll)\n  .sort()\n  .slice(0, MAX_DAYS_TO_SHOW);",
    """let dayOrder = Object.keys(byDayAll).sort();
if (prefDayKey && byDayAll[prefDayKey]) dayOrder = [prefDayKey, ...dayOrder.filter(d => d !== prefDayKey)];
const selectedDays = dayOrder.slice(0, MAX_DAYS_TO_SHOW);
// Horarios repartidos en el día (mañana a tarde), no solo los primeros
const spread = (arr, k) => arr.length <= k ? arr : Array.from({ length: k }, (_, i) => arr[Math.round(i * (arr.length - 1) / (k - 1))]);""",
    "CF11-days", "let dayOrder")

patch(w, p,
    "  const slotsForDay = byDayAll[day].slice(0, MAX_SLOTS_PER_DAY);",
    "  const slotsForDay = spread(byDayAll[day], day === prefDayKey ? 8 : MAX_SLOTS_PER_DAY);",
    "CF11-spread", "spread(byDayAll[day]")

patch(w, p,
    "const days = Object.keys(byDay).sort();",
    "const days = selectedDays.filter(d => byDay[d]);",
    "CF11-order", "const days = selectedDays.filter")

patch(w, p,
    "  const isFirstDay = day === days[0];\n  const dayHeader = isFirstDay\n    ? `📍 *${dayLabelCap}* _(más cercano)_`\n    : `📅 *${dayLabelCap}*`;",
    "  const isFirstDay = day === days[0];\n  const dayHeader = day === prefDayKey\n    ? `📍 *${dayLabelCap}* _(el día que pediste)_`\n    : (isFirstDay && !prefDayKey)\n    ? `📍 *${dayLabelCap}* _(más cercano)_`\n    : `📅 *${dayLabelCap}*`;",
    "CF11-header", "(el día que pediste)")

patch(w, p,
    "  intro = '⚠️ No pude identificar el número de horario que elegiste. Aquí están las opciones de nuevo:\\n\\n';\n} else if (patientName && serviceName) {",
    "  intro = '⚠️ No encontré ese horario. Aquí están las opciones de nuevo:\\n\\n';\n} else if (prefNote) {\n  intro = prefNote;\n} else if (patientName && serviceName) {",
    "CF11-intro", "intro = prefNote;")

patch(w, p,
    "  `\\n\\n_Responde solo con el número del horario que prefieras._`;",
    "  `\\n\\n_Responde con el número del horario, o escribe el día y la hora que prefieras (p. ej. *viernes 5:30 pm*)._`;",
    "CF11-footer", "escribe el día y la hora que prefieras")

patch(w, p,
    "  calcom_event_type_id: envelope._calcom_event_type_id ?? pending.calcom_event_type_id ?? null,\n};",
    r"""  calcom_event_type_id: envelope._calcom_event_type_id ?? pending.calcom_event_type_id ?? null,
  // Todos los horarios libres (para entender "viernes 6:30" aunque no se haya mostrado)
  all_slots: dedup.slice(0, 160).map(s => ({ start: s.start, end: s.end ?? null, date: s.date ?? null })),
};
delete pendingContext.preferred;  // la preferencia se usa una sola vez

// Si el horario que pidió antes está libre, se propone directo
if (prefExact) {
  if (!topSlots.some(s => s.start === prefExact.start)) pendingContext.available_slots = [...topSlots, prefExact];
  const when = fmt(prefExact.start, { weekday: 'long', day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit', hour12: true });
  const ctx = { ...pendingContext, slot_to_confirm: prefExact };
  return [{ json: {
    ...envelope,
    _patient_name: patientName,
    _service_name: serviceName,
    session: { ...session, current_step: 'confirm_slot', pending_context: ctx },
    _session_update: { current_step: 'confirm_slot', pending_context: ctx },
    _outbound: { type: 'text', body:
      `✅ ¡Hay lugar en el horario que pediste!\n\n📅 *${when.charAt(0).toUpperCase() + when.slice(1)}*` +
      `${serviceName ? `\n🩺 ${serviceName}` : ''}${providerName ? `\n👨‍⚕️ ${providerName}` : ''}${patientName ? `\n👤 ${patientName}` : ''}` +
      `\n\n¿Lo confirmo?\n1. Sí, confirmar\n2. Ver otros horarios` },
  } }];
}""",
    "CF11-exact", "if (prefExact) {")

for name in sorted(changed):
    with open(os.path.join(DST, files[name]), "w", encoding="utf-8") as out:
        json.dump(wfs[name], out, ensure_ascii=False, indent=2)
for l in log:
    print("  ", l)
print(f"workflows modificados: {len(changed)}")
