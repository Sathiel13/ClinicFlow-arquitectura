// Pruebas offline de CF-18 (avisos de Cal.com). Uso: node tests/n8n/cf18.test.js [workflow.json]
const w = JSON.parse(require('fs').readFileSync(process.argv[2] || require("path").join(__dirname, "..", "..", "n8n", "workflows", require("fs").readdirSync(require("path").join(__dirname, "..", "..", "n8n", "workflows")).find(f => f.includes("Cf18CalcomHooks1"))), 'utf8'));
const code = (n) => w.nodes.find(x => x.name === n).parameters.jsCode;
const norm = (body) => new Function('$input', code('Normalizar evento'))({ first: () => ({ json: { body } }) })[0].json;
const decide = (e, rows) => new Function('$', '$input', code('Decidir'))(() => ({ first: () => ({ json: e }) }), { all: () => [{ json: rows }] })[0].json;
const future = new Date(Date.now() + 5 * 864e5).toISOString(), future2 = new Date(Date.now() + 7 * 864e5).toISOString();
const appt = (o = {}) => ({ id: 'a1', tenant_id: 't', user_id: 'u', status: 'reserved', start_at: future, end_at: future, calendar_event_id: 'OLDuid123',
  patients: { full_name: 'Juan Ramos' }, services: { name: 'Consulta pediátrica' }, providers: { name: 'Dr. Luis' },
  users: { wa_number: '5214991009605', wa_jid: '213619392422036@lid' }, tenants: { name: 'Clínica', timezone: 'America/Mexico_City', evo_instance_name: 'Inst' }, ...o });
let fail = 0; const ok = (n, c, info) => { if (!c) fail++; console.log(c ? 'OK  ' : 'FAIL', n, c ? '' : JSON.stringify(info).slice(0, 300)); };
let e = norm({ triggerEvent: 'BOOKING_CANCELLED', payload: { uid: 'OLDuid123', cancellationReason: 'El doctor tuvo una emergencia' } });
let r = decide(e, [appt()]);
ok('clínica cancela → cancela y avisa con motivo', r._act && r._patch.status === 'cancelled' && r._notify && /cancelada por la clínica/.test(r._body) && /emergencia/.test(r._body) && r._to === '213619392422036@lid', r);
r = decide(norm({ triggerEvent: 'BOOKING_CANCELLED', payload: { uid: 'OLDuid123', cancellationReason: 'User requested cancellation' } }), [appt()]);
ok('el bot canceló → solo sincroniza', r._act && r._patch.status === 'cancelled' && !r._notify, r);
r = decide(e, [appt({ status: 'cancelled' })]);
ok('ya cancelada → no hace nada', !r._act, r);
r = decide(norm({ triggerEvent: 'BOOKING_CANCELLED', payload: { uid: 'OLDuid123', requestReschedule: true } }), [appt()]);
ok('clínica pide reprogramar → mensaje de elegir horario', r._notify && /necesita cambiar tu cita/.test(r._body), r);
e = norm({ triggerEvent: 'BOOKING_RESCHEDULED', payload: { uid: 'NEWuid456', rescheduleUid: 'OLDuid123', startTime: future2, endTime: future2, rescheduleStartTime: future } });
r = decide(e, [appt()]);
ok('clínica reprograma → nueva fecha, recordatorios reiniciados y aviso', r._patch.calendar_event_id === 'NEWuid456' && r._patch.start_at === future2 && r._patch.reminder_24h_sent === false && r._notify && /reprogramada por la clínica/.test(r._body) && /Antes:/.test(r._body), r);
r = decide(norm({ triggerEvent: 'BOOKING_RESCHEDULED', payload: { uid: 'NEWuid456', rescheduleUid: 'OLDuid123', startTime: future2, endTime: future2, reschedulingReason: 'User requested reschedule via WhatsApp' } }), [appt({ calendar_event_id: 'NEWuid456', start_at: future2 })]);
ok('el bot reagendó → reinicia recordatorios sin avisar', r._act && r._patch.reminder_24h_sent === false && !r._notify, r);
r = decide(norm({ triggerEvent: 'BOOKING_CANCELLED', payload: { uid: 'OTROuid999' } }), []);
ok('cita que no es de ClinicFlow → ignora', !r._act, r);
r = decide(norm({ triggerEvent: 'BOOKING_CANCELLED', payload: { uid: 'OLDuid123' } }), [appt({ calendar_event_id: 'NEWuid456' })]);
ok('cancelación de la reserva vieja de una reprogramación → ignora', !r._act, r);
ok('evento desconocido o uid inválido → descarta', norm({ triggerEvent: 'BOOKING_CREATED', payload: { uid: 'x' } })._ok === false && norm({ triggerEvent: 'BOOKING_CANCELLED', payload: { uid: 'a);drop' } })._ok === false);
console.log(fail ? `${fail} FALLAS` : 'Todo OK'); process.exit(fail ? 1 : 0);
