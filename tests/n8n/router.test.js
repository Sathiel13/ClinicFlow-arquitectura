// Pruebas offline de los workflows parchados. Uso:
//   python scripts/n8n/fix_week11.py n8n/workflows /tmp/w11 && node tests/n8n/router.test.js /tmp/w11
const fs = require('fs'), path = require('path');
const dir = process.argv[2];
const wf = (p) => JSON.parse(fs.readFileSync(path.join(dir, fs.readdirSync(dir).find(f => f.includes(p))), 'utf8'));
// 1) syntax check of every code node in changed workflows
let syntaxErr = 0;
for (const f of fs.readdirSync(dir)) {
  const w = JSON.parse(fs.readFileSync(path.join(dir, f), 'utf8'));
  for (const n of w.nodes) if (n.parameters?.jsCode) {
    try { new Function('$', '$input', 'DateTime', `return (async()=>{${n.parameters.jsCode}\n})`); }
    catch (e) { syntaxErr++; console.log('SYNTAX', w.name, '/', n.name, e.message); }
  }
}
// 2) router cases
const router = wf('3LTDnXPdGt04TJSd').nodes.find(n => n.name === 'Determinar Ruta').parameters.jsCode;
const run = (env) => new Function('$input', router)({ first: () => ({ json: env }) })[0].json;
const tz = 'America/Mexico_City';
// Horarios del próximo viernes (16:00–19:30, hora de México) y sábado (9:00–12:30), relativos a hoy
const mx = (d) => new Intl.DateTimeFormat('en-CA', { timeZone: tz, year: 'numeric', month: '2-digit', day: '2-digit' }).format(d);
const wdMx = new Date(new Date().toLocaleString('en-US', { timeZone: tz })).getDay();
const dayAhead = (n) => mx(new Date(Date.now() + n * 864e5));
let toFri = (5 - wdMx + 7) % 7; if (toFri === 0) toFri = 7;
const FRI = dayAhead(toFri), SAT = dayAhead(toFri + 1);
const at = (ymd, hh, mm) => ({ start: new Date(`${ymd}T${String(hh).padStart(2, '0')}:${String(mm).padStart(2, '0')}:00-06:00`).toISOString(), end: null, date: ymd });
const allSlots = [];
for (let h = 16; h < 20; h++) for (const m of [0, 30]) allSlots.push(at(FRI, h, m));
for (let h = 9; h < 13; h++) for (const m of [0, 30]) allSlots.push(at(SAT, h, m));
const slots = [allSlots[0], allSlots[1], allSlots[4], allSlots[8]]; // los "mostrados": vie 16:00, 16:30, 18:00, sáb 9:00
const appt = { id: 'a1', start_at: allSlots[4].start, patient_name: 'Juan Ramos' };
const base = (text, step = 'idle', pending = {}, extra = {}) => ({
  tenant: { name: 'Clínica Pruebas', timezone: tz, settings: { is_bot_enabled: extra.botOff ? false : true, phone_contact: '33 1234 5678', pharmacy_hours: extra.noPharmacy ? null : 'lunes a domingo de 8:00 a.m. a 8:00 p.m.', medications_url: extra.medUrl ?? null } },
  user: { wa_number: '521', user_id: 'u1', wa_name: 'Juan Ramos', email_asked_at: extra.newUser ? null : '2026-11-01T00:00:00Z', email: extra.email ?? null },
  session: { session_id: 's1', current_step: step, pending_context: pending, active_service_id: 'svc', active_patient_id: 'pat' },
  patient: { active_patient_id: 'pat' },
  message: { message_id: 'm' + Math.random(), text, interactive: {} },
});
const cases = [
  ['hola', base('hola'), r => r._route === 'welcome_menu'],
  // ── Correo opcional y gracias (fix_correo_gracias.py) ──
  ['primer saludo sin correo → lo pide (opcional) con menú', base('hola', 'idle', {}, { newUser: true }), r => r._route === 'direct_reply' && r._session_update.current_step === 'ask_email' && !!r._user_update?.email_asked_at && /correo electrónico/.test(r._outbound.body) && /4\. 🗓️ Mis citas/.test(r._outbound.body)],
  ['saludo con correo ya pedido → menú normal', base('hola'), r => r._route === 'welcome_menu'],
  ['da su correo → se guarda con promociones', base('Juan.Ramos@Gmail.com', 'ask_email'), r => r._user_update?.email === 'juan.ramos@gmail.com' && r._user_update.marketing_opt_in === true && r._session_update.current_step === 'idle' && /Guardamos tu correo/.test(r._outbound.body)],
  ['"mi correo es x@y.com" en reposo', base('mi correo es ana@hotmail.com'), r => r._user_update?.email === 'ana@hotmail.com'],
  ['omitir correo → menú', base('omitir', 'ask_email'), r => r._route === 'direct_reply' && r._session_update.current_step === 'idle' && !r._user_update?.email && /Sin problema/.test(r._outbound.body)],
  ['correo incompleto → pide corregir', base('juan@gmail', 'ask_email'), r => r._route === 'direct_reply' && /incompleto/.test(r._outbound.body) && !r._session_update],
  ['al pedir correo responde "1" → agenda', base('1', 'ask_email'), r => r._route === 'catalog_engine'],
  ['"baja promociones" → opt-out', base('baja promociones'), r => r._user_update?.marketing_opt_in === false && r._route === 'direct_reply'],
  ['"ya no quiero recibir promociones" (no cancela citas)', base('ya no quiero recibir promociones'), r => r._user_update?.marketing_opt_in === false],
  ['"cancelar promociones" no cancela citas', base('cancelar promociones'), r => r._user_update?.marketing_opt_in === false && r._route !== 'cancel_reschedule'],
  ['"quiero promociones" con correo', base('quiero promociones', 'idle', {}, { email: 'a@b.com' }), r => r._user_update?.marketing_opt_in === true],
  ['"gracias" → respuesta recíproca con nombre', base('muchas gracias'), r => r._route === 'direct_reply' && /Juan/.test(r._outbound.body) && !r._session_update],
  ['"👍" → respuesta', base('👍'), r => r._route === 'direct_reply'],
  ['"ok gracias" → respuesta', base('ok, gracias!'), r => r._route === 'direct_reply'],
  ['"adiós" → despedida', base('adiós'), r => r._route === 'direct_reply' && /(Hasta pronto|vaya muy bien)/.test(r._outbound.body)],
  ['"gracias" a mitad de agenda → recuerda continuar', base('gracias', 'select_service'), r => r._route === 'direct_reply' && /donde nos quedamos/.test(r._outbound.body)],
  ['"ok" al confirmar horario sigue siendo sí', base('ok', 'confirm_slot', { available_slots: slots, slot_to_confirm: slots[2] }), r => r._route === 'booking'],
  ['"gracias doctora, quiero otra cita" no es solo gracias', base('gracias doctora, quiero otra cita'), r => r._route !== 'direct_reply'],
  // ── Confirmaciones por intención (fix_confirmaciones.py) ──
  ['audio "Sí, confirmado por favor." → reserva', base('Sí, confirmado por favor.', 'confirm_slot', { available_slots: slots, slot_to_confirm: slots[2] }), r => r._route === 'booking' && r._selected_slot.start === slots[2].start],
  ['"claro que sí, agéndalo" → reserva', base('claro que sí, agéndalo', 'confirm_slot', { available_slots: slots, slot_to_confirm: slots[2] }), r => r._route === 'booking'],
  ['"1 sí" → reserva', base('1 sí', 'confirm_slot', { available_slots: slots, slot_to_confirm: slots[2] }), r => r._route === 'booking'],
  ['"no, mejor otro horario" → horarios', base('no, mejor otro horario', 'confirm_slot', { available_slots: slots, slot_to_confirm: slots[2] }), r => r._route === 'availability'],
  ['"no puedo a esa hora" → horarios (la negación gana)', base('no puedo a esa hora, perfecto que me lo cambien', 'confirm_slot', { available_slots: slots, slot_to_confirm: slots[2] }), r => r._route === 'availability'],
  ['respuesta rara al confirmar → vuelve a preguntar', base('mmm déjame ver con mi esposa', 'confirm_slot', { available_slots: slots, slot_to_confirm: slots[2] }), r => r._route === 'direct_reply' && /No te entendí/.test(r._outbound.body) && !r._session_update],
  ['"menú" al confirmar sí sale', base('menú', 'confirm_slot', { available_slots: slots, slot_to_confirm: slots[2] }), r => r._route === 'welcome_menu'],
  ['cancelar: "sí, cancélala por favor" → cancela', base('sí, cancélala por favor', 'confirm_cancel', { cancel_appt: appt }), r => r._route === 'cancel_reschedule' && r._cr_action === 'cancel'],
  ['cancelar: respuesta rara → vuelve a preguntar', base('a ver', 'confirm_cancel', { cancel_appt: appt }), r => r._route === 'direct_reply' && /Cancelamos tu cita/.test(r._outbound.body)],
  ['recordatorio: "sí, ahí estaré" → confirmada', base('sí, ahí estaré', 'reminder_reply', { reminder_appt: appt }), r => r._appt_update?.patch?.status === 'confirmed'],
  ['recordatorio: "no voy a poder ir" → confirmar cancelación', base('no voy a poder ir', 'reminder_reply', { reminder_appt: appt }), r => r._session_update?.current_step === 'confirm_cancel'],
  // ── Reagendar (fix_reagendar_medico.py) ──
  ['"agendar" en la lista de horarios → consulta de nuevo', base('agendar', 'awaiting_slot_selection', { available_slots: slots, all_slots: allSlots }), r => r._route === 'availability' && !r._slot_selection_invalid],
  ['"horarios" tras un error → consulta de nuevo', base('horarios', 'awaiting_slot_selection', { available_slots: slots }), r => r._route === 'availability' && !r._slot_selection_invalid],
  ['texto sin sentido en la lista sigue marcando inválido', base('blablabla', 'awaiting_slot_selection', { available_slots: slots, all_slots: allSlots }), r => r._route === 'availability' && r._slot_selection_invalid === true],
  // ── Medicamentos y farmacia (fix_farmacia.py) ──
  ['"¿tienen paracetamol?" → farmacia (sin página aún)', base('¿tienen paracetamol?'), r => r._route === 'direct_reply' && /farmacia/.test(r._outbound.body) && /33 1234 5678/.test(r._outbound.body) && /8:00 a\.m\./.test(r._outbound.body)],
  ['"precio del omeprazol" con página → link', base('cuál es el precio del omeprazol', 'idle', {}, { medUrl: 'https://farmacia.ejemplo.mx' }), r => r._route === 'direct_reply' && /https:\/\/farmacia\.ejemplo\.mx/.test(r._outbound.body)],
  ['"¿qué medicina le doy a mi hijo?" → no recomienda', base('¿qué medicina le doy a mi hijo para la tos?'), r => r._route === 'direct_reply' && /no puedo recomendarte/.test(r._outbound.body)],
  ['"consulta de medicina general" NO es farmacia', base('quiero consulta de medicina general'), r => r._route !== 'direct_reply'],
  ['clínica sin farmacia configurada sigue normal', base('¿tienen paracetamol?', 'idle', {}, { noPharmacy: true }), r => r._route !== 'direct_reply' || !/farmacia/.test(r._outbound.body)],
  ['emergencia', base('no puedo respirar y me duele el pecho'), r => r._route === 'direct_reply' && /911/.test(r._outbound.body)],
  ['emergencia con bot pausado', base('mi hijo tuvo una convulsión', 'idle', {}, { botOff: true }), r => r._route === 'direct_reply' && /911/.test(r._outbound.body)],
  ['pregunta sobre urgencias NO es emergencia', base('¿atienden emergencias?'), r => r._route !== 'direct_reply'],
  ['hablar con recepción', base('quiero hablar con una persona'), r => r._route === 'direct_reply' && r._session_update.current_step === 'human_handoff' && r._session_update.pending_context.hold_until],
  ['handoff: silencio', base('gracias, espero', 'human_handoff', { hold_until: new Date(Date.now() + 3e6).toISOString() }), r => r._route === 'bot_disabled'],
  ['handoff: "Buenas noches" sigue en pausa', base('Buenas noches', 'human_handoff', { hold_until: new Date(Date.now() + 3e6).toISOString() }), r => r._route === 'bot_disabled'],
  ['handoff: "hola" sigue en pausa', base('hola', 'human_handoff', { hold_until: new Date(Date.now() + 3e6).toISOString() }), r => r._route === 'bot_disabled'],
  ['handoff: emergencia sí responde', base('mi papá no puede respirar', 'human_handoff', { hold_until: new Date(Date.now() + 3e6).toISOString() }), r => r._route === 'direct_reply' && /911/.test(r._outbound.body)],
  ['handoff vencido: "hola" vuelve al menú', base('hola', 'human_handoff', { hold_until: new Date(Date.now() - 6e4).toISOString() }), r => r._route === 'welcome_menu'],
  ['handoff: menú reactiva', base('menu', 'human_handoff', { hold_until: new Date(Date.now() + 3e6).toISOString() }), r => r._route === 'welcome_menu'],
  ['slot por número', base('3', 'awaiting_slot_selection', { available_slots: slots }), r => r._route === 'booking' && r._selected_slot.start === slots[2].start],
  ['slot en texto libre pide confirmar', base('el viernes a las 6 de la tarde', 'awaiting_slot_selection', { available_slots: slots }), r => r._route === 'direct_reply' && r._session_update.current_step === 'confirm_slot' && r._session_update.pending_context.slot_to_confirm.start === slots[2].start && /Confirmas/.test(r._outbound.body)],
  // ── Preferencias de día/hora (fix_preferencias_horario.py) ──
  ['"el viernes a las 5" (sin p.m.) = 5 p.m.', base('el viernes a las 5', 'awaiting_slot_selection', { available_slots: slots, all_slots: allSlots }), r => r._session_update?.pending_context?.slot_to_confirm?.start === allSlots[2].start],
  ['horario no mostrado pero libre ("viernes 7:30 pm")', base('viernes 7:30 pm', 'awaiting_slot_selection', { available_slots: slots, all_slots: allSlots }), r => r._session_update?.pending_context?.slot_to_confirm?.start === allSlots[7].start],
  ['"el sábado a las 10 y media"', base('el sábado a las 10 y media', 'awaiting_slot_selection', { available_slots: slots, all_slots: allSlots }), r => r._session_update?.pending_context?.slot_to_confirm?.start === allSlots[11].start],
  ['solo el día → lista de ese día', base('el sábado', 'awaiting_slot_selection', { available_slots: slots, all_slots: allSlots }), r => r._session_update?.current_step === 'awaiting_slot_selection' && r._session_update.pending_context.available_slots.length === 8 && /sábado/.test(r._outbound.body)],
  ['horario ocupado → 3 alternativas numeradas', base('el viernes a las 9 de la mañana', 'awaiting_slot_selection', { available_slots: slots, all_slots: allSlots }), r => r._session_update?.pending_context?.available_slots?.length === 3 && /No tengo lugar/.test(r._outbound.body) && !/\.\./.test(r._outbound.body)],
  ['después de alternativas, "2" elige la 2.ª', base('2', 'awaiting_slot_selection', { available_slots: [allSlots[0], allSlots[1], allSlots[2]], all_slots: allSlots }), r => r._route === 'booking' && r._selected_slot.start === allSlots[1].start],
  ['confirmando, "mejor a las 7" = mismo día 7 p.m.', base('mejor a las 7', 'confirm_slot', { available_slots: slots, all_slots: allSlots, slot_to_confirm: allSlots[2] }), r => r._session_update?.pending_context?.slot_to_confirm?.start === allSlots[6].start],
  ['al elegir servicio: anota y pide servicio', base('el viernes a las 5', 'select_service'), r => r._route === 'direct_reply' && r._session_update.pending_context.preferred?.hour === 17 && /servicio/.test(r._outbound.body) && r._session_update.current_step === undefined],
  ['al pedir nombre: NO lo registra como paciente', base('el viernes a las 5 de la tarde', 'awaiting_patient_name'), r => r._route === 'direct_reply' && /nombre completo/.test(r._outbound.body)],
  ['servicio + hora: va al catálogo y guarda la hora', base('consulta pediátrica el viernes a las 5', 'select_service'), r => r._route === 'catalog_engine' && r.session.pending_context.preferred?.hour === 17],
  ['en reposo "el viernes a las 5" inicia agenda', base('el viernes a las 5'), r => r._route === 'catalog_engine' && r.session.pending_context.preferred?.hour === 17],
  ['"quiero cita mañana en la tarde"', base('quiero cita mañana en la tarde'), r => r._route === 'catalog_engine' && r.session.pending_context.preferred?.part === 'tarde' && !!r.session.pending_context.preferred?.date],
  ['"¿atienden el sábado?" no es preferencia', base('¿atienden el sábado?'), r => r._route !== 'catalog_engine' && !r.session.pending_context?.preferred],
  ['nombre real sigue funcionando', base('María Viernes López', 'awaiting_patient_name'), r => r._route === 'patient_manager'],
  ['slot "el primero"', base('el primero', 'awaiting_slot_selection', { available_slots: slots }), r => r._session_update?.pending_context?.slot_to_confirm?.start === slots[0].start],
  ['confirm_slot sí → reserva', base('sí', 'confirm_slot', { available_slots: slots, slot_to_confirm: slots[2] }), r => r._route === 'booking' && r._selected_slot.start === slots[2].start],
  ['confirm_slot no → horarios', base('2', 'confirm_slot', { available_slots: slots, slot_to_confirm: slots[2] }), r => r._route === 'availability'],
  ['elegir cita a cancelar pide confirmar', base('1', 'select_cancel_appointment', { appointments_for_action: [appt] }), r => r._route === 'direct_reply' && r._session_update.current_step === 'confirm_cancel'],
  ['confirm_cancel sí → cancela', base('1', 'confirm_cancel', { cancel_appt: appt }), r => r._route === 'cancel_reschedule' && r._cr_action === 'cancel' && r._cr_appointment_id === 'a1'],
  ['confirm_cancel no → se mantiene', base('no', 'confirm_cancel', { cancel_appt: appt }), r => r._route === 'direct_reply' && r._session_update.current_step === 'idle'],
  ['recordatorio 1 → confirmada', base('1', 'reminder_reply', { reminder_appt: appt }), r => r._route === 'direct_reply' && r._appt_update?.patch?.status === 'confirmed'],
  ['recordatorio 2 → confirmar cancelación', base('2', 'reminder_reply', { reminder_appt: appt }), r => r._session_update?.current_step === 'confirm_cancel'],
  ['recordatorio 3 → reagendar', base('3', 'reminder_reply', { reminder_appt: appt }), r => r._route === 'cancel_reschedule' && r._cr_action === 'reschedule'],
  ['menú 4 → mis citas', base('4'), r => r._route === 'cancel_reschedule' && r._cr_action === 'list_lookup'],
  ['"mis citas"', base('cuando es mi cita'), r => r._cr_action === 'list_lookup'],
  ['precio → servicios', base('¿cuánto cuesta la consulta?'), r => r._route === 'catalog_engine'],
  ['política de cancelación → no cancela', base('¿cuál es la política de cancelación?'), r => r._route !== 'cancel_reschedule'],
  ['privacidad', base('aviso de privacidad'), r => r._route === 'direct_reply' && /privacidad/i.test(r._outbound.body)],
  ['nombre "Paola" (B1)', base('Paola Hernández', 'awaiting_patient_name'), r => r._route === 'patient_manager'],
  ['cancelar (global)', base('quiero cancelar mi cita'), r => r._cr_action === 'cancel_lookup'],
];
let fail = 0;
for (const [name, env, ok] of cases) {
  let r; try { r = run(env); } catch (e) { r = { _err: e.message }; }
  const pass = !r._err && ok(r);
  if (!pass) fail++;
  console.log(pass ? 'OK  ' : 'FAIL', name, pass ? '' : JSON.stringify({ route: r._route, err: r._err, step: r._session_update?.current_step, body: r._outbound?.body?.slice(0, 80) }));
}
console.log(`\n${cases.length - fail}/${cases.length} casos OK, errores de sintaxis: ${syntaxErr}`);
process.exit(fail || syntaxErr ? 1 : 0);
