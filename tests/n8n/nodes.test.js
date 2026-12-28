// Pruebas offline de los workflows parchados. Uso:
//   python scripts/n8n/fix_week11.py n8n/workflows /tmp/w11 && node tests/n8n/nodes.test.js /tmp/w11
const fs = require('fs'), path = require('path');
const dir = process.argv[2];
const wf = (p) => JSON.parse(fs.readFileSync(path.join(dir, fs.readdirSync(dir).find(f => f.includes(p))), 'utf8'));
const code = (w, n) => w.nodes.find(x => x.name === n).parameters.jsCode;
const mk$ = (map) => (name) => ({ first: () => ({ json: map[name] }), item: { json: map[name] }, all: () => [].concat(map[name] ?? []).map(j => ({ json: j })) });
let fail = 0; const check = (name, cond, info) => { if (!cond) fail++; console.log(cond ? 'OK  ' : 'FAIL', name, cond ? '' : info ?? ''); };
const env = { tenant: { tenant_id: 't', name: 'Clínica Pruebas', timezone: 'America/Mexico_City', settings: { phone_contact: '33 1234 5678', business_address: 'Av. Siempre Viva 123', faq_json: [{ q: '¿Pagos?', a: 'Efectivo y tarjeta' }], working_hours_json: { mon: '09:00-14:00' } } }, user: { wa_number: '521', user_id: 'u1' }, session: {}, message: { text: '¿y cuánto cuesta?' } };

// CF-13 Mis citas
{
  const w = wf('vo8DMR34ff68xDnS');
  const c = code(w, 'Build Lista Citas');
  const appts = [{ id: 'a', start_at: '2026-11-28T00:00:00Z', status: 'confirmed', services: { name: 'Consulta pediátrica' }, providers: { name: 'Dr. Luis Méndez' }, patients: { full_name: 'Juan' } }];
  const r = new Function('$', '$input', c)(mk$({ 'Detectar acción': { ...env, _cr_action: 'list_lookup' } }), { all: () => [{ json: appts }] })[0].json;
  check('Mis citas lista', /Tus próximas citas/.test(r._outbound.body) && /Consulta pediátrica · Dr\. Luis Méndez/.test(r._outbound.body) && /✅/.test(r._outbound.body), r._outbound.body);
  const r2 = new Function('$', '$input', c)(mk$({ 'Detectar acción': { ...env, _cr_action: 'cancel_lookup' } }), { all: () => [{ json: appts }] })[0].json;
  check('Lista para cancelar', /1\. .*Consulta pediátrica/.test(r2._outbound.body) && r2._session_update.current_step === 'select_cancel_appointment', r2._outbound.body);
  const r3 = new Function('$', '$input', c)(mk$({ 'Detectar acción': { ...env, _cr_action: 'list_lookup' } }), { all: () => [{ json: [] }] })[0].json;
  check('Sin citas', /No tienes citas próximas/.test(r3._outbound.body));
  const d = code(w, 'Detectar acción');
  const r4 = new Function('$input', d)({ first: () => ({ json: { ...env, message: { text: '4' }, _cr_action: 'list_lookup' } }) })[0].json;
  check('Detectar acción respeta list_lookup', r4._cr_action === 'list_lookup');
}
// CF-13 reagendar conserva médico y calendario
{
  const c = code(wf('vo8DMR34ff68xDnS'), 'Prep Reagendar');
  const appt = { id: 'a6', service_id: 's1', patient_id: 'p1', provider_id: 'luis', providers: { name: 'Dr. Luis Méndez' },
    services: { name: 'Consulta pediátrica', duration_minutes: 30, provider_services: [{ provider_id: 'ana', calcom_event_type_id: '111' }, { provider_id: 'luis', calcom_event_type_id: '7743888' }] } };
  const r = new Function('$', '$input', c)(mk$({ 'Recover appointment': { ...env, session: {}, _cr_booking_uid: 'uid1', _cr_appt: appt } }), {})[0].json;
  const pc = r._session_update.pending_context;
  check('Reagendar: usa el calendario del médico de la cita', pc.calcom_event_type_id === '7743888' && pc.provider_id === 'luis' && pc.provider_name === 'Dr. Luis Méndez' && pc.reschedule_uid === 'uid1', JSON.stringify(pc));
  check('Reagendar: médico activo en la sesión', r.session.active_provider_id === 'luis' && r._session_update.current_step === 'select_slot');
  const r2 = new Function('$', '$input', c)(mk$({ 'Recover appointment': { ...env, session: {}, _cr_booking_uid: 'u', _cr_appt: { ...appt, provider_id: null, services: { name: 'X', provider_services: [{ provider_id: 'solo', calcom_event_type_id: '999' }] } } } }), {})[0].json;
  check('Reagendar: cita vieja sin médico → único médico del servicio', r2._session_update.pending_context.calcom_event_type_id === '999');
}
// CF-16 agenda del administrador por médico y con confirmación
{
  const c = code(wf('tGp3irtUKdygpZGg'), 'Build Agenda Mañana');
  const appts = [
    { id: '1', start_at: '2026-12-29T15:00:00Z', status: 'confirmed', patients: { full_name: 'Juan Pérez', phone: '5214920000001' }, services: { name: 'Consulta pediátrica' }, providers: { name: 'Dr. Cristian Ortega' } },
    { id: '2', start_at: '2026-12-29T16:30:00Z', status: 'reserved', patients: { full_name: 'Ana López', phone: '5214920000002' }, services: { name: 'Consulta pediátrica' }, providers: { name: 'Dr. Cristian Ortega' } },
    { id: '3', start_at: '2026-12-29T15:30:00Z', status: 'confirmed', patients: { full_name: 'Luis Ruiz' }, services: { name: 'Consulta de neumología' }, providers: { name: 'Dr. Hugo De Ávila' } },
  ];
  const run = (list) => new Function('$', '$input', c)(mk$({ 'Switch Comando Admin': { ...env, _admin_cmd: 'agenda_manana' } }), { all: () => [{ json: list }] })[0].json._outbound.body;
  const b = run(appts);
  check('Admin: agenda agrupada por médico', /👨‍⚕️ \*Dr\. Cristian Ortega\*[\s\S]*Juan Pérez[\s\S]*Ana López[\s\S]*👨‍⚕️ \*Dr\. Hugo De Ávila\*[\s\S]*Luis Ruiz/.test(b), b);
  check('Admin: marca confirmadas y sin confirmar (con teléfono)', /Juan Pérez\* \(Consulta pediátrica\) ✅/.test(b) && /Ana López\* \(Consulta pediátrica\) ⏳ sin confirmar · 5214920000002/.test(b));
  check('Admin: resumen de pendientes', /1 sin confirmar/.test(b) && /\(3 citas\)/.test(b));
  check('Admin: sin citas', /No hay citas programadas para mañana/.test(run([])));
}
// CF-10 FAQ context
{
  const w = wf('M5CToAdeEBxfYnvz');
  const c = code(w, 'Build FAQ Context');
  const hist = [
    { direction: 'inbound', payload: { text: '¿y cuánto cuesta?' }, created_at: '3' },
    { direction: 'outbound', payload: { body: 'Sí, tenemos pediatría con el Dr. Luis.' }, created_at: '2' },
    { direction: 'inbound', payload: { text: '¿tienen pediatra?' }, created_at: '1' },
  ];
  const svcs = [{ name: 'Consulta pediátrica', duration_minutes: 30, price: 600, provider_services: [{ providers: { name: 'Dr. Luis Méndez' } }] }];
  const r = new Function('$', '$input', c)(mk$({ 'Execute Workflow Trigger': env, 'Supabase — Historial': hist, 'Supabase — Servicios': svcs }), {})[0].json;
  const m = r._groq_messages;
  check('FAQ: servicios con precio en el prompt', /Consulta pediátrica \(30 min\) — \$600 MXN · con Dr\. Luis Méndez/.test(m[0].content), m[0].content.slice(0, 400));
  check('FAQ: dirección y teléfono', /Av\. Siempre Viva/.test(m[0].content) && /33 1234 5678/.test(m[0].content));
  check('FAQ: historial sin duplicar el mensaje actual', m.length === 4 && m[1].content === '¿tienen pediatra?' && m[2].role === 'assistant' && m[3].content === '¿y cuánto cuesta?', JSON.stringify(m.slice(1)));
  const rEmpty = new Function('$', '$input', c)(mk$({ 'Execute Workflow Trigger': env, 'Supabase — Historial': {}, 'Supabase — Servicios': {} }), {})[0].json;
  check('FAQ: sin historial ni servicios no falla', rEmpty._groq_messages.length === 2);
}
// CF-12 confirmación
{
  const c = code(wf('wCjeF0Xd7vUXZq7c'), 'Resolve Confirmación Final');
  const e = { _fallback_outbound: { type: 'text', body: 'FIJO' }, _humanizer: { formatted_datetime: 'viernes, 27 de noviembre de 2026, 06:00 p.m.', patient_name: 'Juan Ramos' } };
  const run = (txt) => new Function('$', '$input', c)(mk$({ 'Build Confirmación': e }), { first: () => ({ json: { choices: [{ message: { content: txt } }] } }) })[0].json._outbound.body;
  check('Confirmación IA válida', run('✅ ¡Listo, Juan! Tu cita es el viernes 27 de noviembre a las 06:00 p.m. con el Dr. Luis.') !== 'FIJO');
  check('Confirmación IA con otra hora → fijo', run('✅ ¡Listo, Juan! Tu cita es el viernes 27 de noviembre a las 07:00 p.m.') === 'FIJO');
  check('Confirmación IA sin nombre → fijo', run('✅ Tu cita es el viernes 27 de noviembre a las 06:00 p.m.') === 'FIJO');
}
// CF-15 recordatorio
{
  const c = code(wf('UBvE1gzVINp72g4l'), 'Resolve Mensaje Final');
  const ctx = { _patient_name: 'Juan Ramos', _base_message: 'BASE', _fmt_datetime: 'viernes, 27 de noviembre, 06:00 p.m.', _reminder_type: '24h' };
  const run = (txt, t = '24h') => new Function('$', '$input', c)(mk$({ 'Build & Send Reminder': { ...ctx, _reminder_type: t } }), { first: () => ({ json: { choices: [{ message: { content: txt } }] } }) })[0].json._final_message;
  const a = run('Hola Juan 👋 mañana a las 06:00 p.m. te esperamos para tu consulta pediátrica.');
  check('Recordatorio 24h con opciones', /06:00/.test(a) && /1\. ✅ Sí/.test(a) && /3\. 🔄 Reagendar/.test(a), a);
  check('Recordatorio IA con hora mal → base + opciones', run('Hola Juan, mañana a las 7 te esperamos.').startsWith('BASE\n\n¿Nos confirmas'));
  check('Recordatorio 2h sin opciones', run('Hola Juan ⏰ en 2 horas, a las 06:00 p.m., es tu cita.', '2h').indexOf('¿Nos confirmas') === -1);
}
// CF-11 horarios con preferencia del paciente (fix_preferencias_horario.py)
{
  const w = wf('FZhU5iobUVOHPOEG');
  const c = code(w, 'Procesar slots');
  const tz = 'America/Mexico_City';
  const mx = (d) => new Intl.DateTimeFormat('en-CA', { timeZone: tz, year: 'numeric', month: '2-digit', day: '2-digit' }).format(d);
  const wdMx = new Date(new Date().toLocaleString('en-US', { timeZone: tz })).getDay();
  let toFri = (5 - wdMx + 7) % 7; if (toFri === 0) toFri = 7;
  const FRI = mx(new Date(Date.now() + toFri * 864e5)), SAT = mx(new Date(Date.now() + (toFri + 1) * 864e5));
  const [fy, fm, fd] = FRI.split('-').map(Number);
  const at = (ymd, hh, mm) => ({ start: new Date(`${ymd}T${String(hh).padStart(2, '0')}:${String(mm).padStart(2, '0')}:00-06:00`).toISOString() });
  const data = { [FRI]: [], [SAT]: [] };
  for (let h = 16; h < 20; h++) for (const m of [0, 30]) data[FRI].push(at(FRI, h, m));
  for (let h = 9; h < 13; h++) for (const m of [0, 30]) data[SAT].push(at(SAT, h, m));
  const run = (pref, extra = {}) => {
    const envP = { ...env, session: { pending_context: pref ? { preferred: pref } : {} }, ...extra };
    const raw = { _calcom_response: { status: 'success', data }, _patient_name: 'Juan', _service_name: 'Consulta pediátrica', _provider_name: 'Dr. Luis Méndez' };
    return new Function('$', '$input', c)(mk$({ 'Preparar ventana': envP }), { first: () => ({ json: raw }) })[0].json;
  };
  const friDate = { y: fy, m: fm, d: fd };
  const a = run({ date: friDate, hour: 17, minute: 0 });
  check('CF-11: hora pedida libre → propone confirmar', a._session_update.current_step === 'confirm_slot' && /Hay lugar en el horario que pediste/.test(a._outbound.body)
    && new Date(a._session_update.pending_context.slot_to_confirm.start).toISOString() === at(FRI, 17, 0).start, a._outbound.body);
  check('CF-11: la preferencia se usa una vez', !('preferred' in a._session_update.pending_context));
  check('CF-11: guarda todos los horarios libres', a._session_update.pending_context.all_slots.length === 16);
  const b = run({ date: friDate, hour: 9, minute: 0 });
  check('CF-11: hora ocupada → lo dice y muestra horarios', b._session_update.current_step === 'awaiting_slot_selection' && /No hay lugar el viernes .* a las 9:00 a\.m\.; te muestro/.test(b._outbound.body), b._outbound.body.slice(0, 160));
  const d = run({ date: { y: Number(SAT.slice(0, 4)), m: Number(SAT.slice(5, 7)), d: Number(SAT.slice(8, 10)) }, hour: null, minute: 0 });
  check('CF-11: solo el día → ese día primero', /^Aquí están .*\n\n📍 \*Sábado.*\(el día que pediste\)/s.test(d._outbound.body), d._outbound.body.slice(0, 200));
  const e = run(null);
  const fridayLines = e._outbound.body.split('📅')[0];
  check('CF-11: sin preferencia, horarios repartidos en el día', /04:00 p\.\s?m\./.test(fridayLines) && /07:30 p\.\s?m\./.test(fridayLines), fridayLines);
  check('CF-11: el pie invita a escribir día y hora', /escribe el día y la hora que prefieras/.test(e._outbound.body));
}
console.log(fail ? `\n${fail} FALLAS` : '\nTodo OK'); process.exit(fail ? 1 : 0);
