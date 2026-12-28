// Alta de una clínica en ClinicFlow a partir de un archivo JSON (ver docs/alta-clinica/plantilla.json).
//
//   node scripts/onboarding/alta_clinica.mjs privado/clinicas/<clinica>.json            # revisa y muestra el plan
//   node scripts/onboarding/alta_clinica.mjs privado/clinicas/<clinica>.json --aplicar  # crea todo
//
// Hace, en este orden (idempotente: se puede volver a correr para corregir datos):
//   1. Cal.com (cuenta DEL CONSULTORIO): un horario por médico y un tipo de evento por médico × servicio.
//   2. Supabase: tenant, configuración (con su llave de Cal.com), servicios, médicos, relación médico-servicio
//      y administradores de WhatsApp.
//   3. Evolution: crea la instancia de WhatsApp (queda lista para escanear el QR).
//
// Llaves: lee CF_SUPABASE_URL, CF_SUPABASE_SERVICE_KEY y CF_EVO_API_KEY del .env del proyecto.
// La llave de Cal.com del consultorio va en el archivo privado/clinicas/<clinica>.calcom_key (una línea),
// nunca en el JSON ni en git.
import fs from 'node:fs';
import path from 'node:path';

const [file, ...flags] = process.argv.slice(2);
const APPLY = flags.includes('--aplicar');
if (!file) { console.error('Uso: node scripts/onboarding/alta_clinica.mjs <clinica.json> [--aplicar]'); process.exit(1); }

// ── Configuración ────────────────────────────────────────────────────
const root = path.resolve(path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1')), '..', '..');
const env = Object.fromEntries(fs.readFileSync(path.join(root, '.env'), 'utf8').split(/\r?\n/)
  .filter(l => l && !l.startsWith('#') && l.includes('='))
  .map(l => { const i = l.indexOf('='); return [l.slice(0, i).trim(), l.slice(i + 1).trim().replace(/^["']|["']$/g, '')]; }));
const SB = (env.CF_SUPABASE_URL || '').replace(/[^A-Za-z0-9:/._-]/g, '');
const SBK = env.CF_SUPABASE_SERVICE_KEY;
const EVO = process.env.CF_EVO_PUBLIC_URL || 'https://evo.62-83-235-70.sslip.io';
const EVOK = env.CF_EVO_API_KEY;
const c = JSON.parse(fs.readFileSync(file, 'utf8'));
const keyFile = file.replace(/\.json$/, '.calcom_key');
const CAL = fs.existsSync(keyFile) ? fs.readFileSync(keyFile, 'utf8').trim() : '';

// ── Validación ───────────────────────────────────────────────────────
const errs = [];
const DAYS = { mon: 'Monday', tue: 'Tuesday', wed: 'Wednesday', thu: 'Thursday', fri: 'Friday', sat: 'Saturday', sun: 'Sunday' };
const req = (v, m) => { if (v == null || v === '' || (Array.isArray(v) && !v.length)) errs.push(m); };
req(c.nombre, 'Falta "nombre" del consultorio');
req(c.instancia_whatsapp, 'Falta "instancia_whatsapp" (nombre corto, sin espacios)');
if (c.instancia_whatsapp && !/^[A-Za-z0-9-]{3,40}$/.test(c.instancia_whatsapp)) errs.push('"instancia_whatsapp": solo letras, números y guiones');
req(c.correo_avisos, 'Falta "correo_avisos" (correo del consultorio para reservas de pacientes sin correo)');
req(c.medicos, 'Falta al menos un médico');
req(c.servicios, 'Falta al menos un servicio');
if (!CAL) errs.push(`Falta la llave de Cal.com del consultorio en ${keyFile}`);
const docs = Object.fromEntries((c.medicos ?? []).map(m => [m.clave, m]));
for (const m of c.medicos ?? []) {
  req(m.clave, 'Médico sin "clave"'); req(m.nombre, `Médico ${m.clave}: falta "nombre"`);
  if (!m.horario || !Object.keys(m.horario).length) errs.push(`Médico ${m.clave}: falta "horario"`);
  for (const [d, bloques] of Object.entries(m.horario ?? {})) {
    if (!DAYS[d]) errs.push(`Médico ${m.clave}: día "${d}" inválido (usa mon, tue, wed, thu, fri, sat, sun)`);
    for (const b of [].concat(bloques)) if (!/^\d{2}:\d{2}-\d{2}:\d{2}$/.test(b)) errs.push(`Médico ${m.clave}, ${d}: bloque "${b}" debe ser HH:MM-HH:MM`);
  }
}
for (const s of c.servicios ?? []) {
  req(s.nombre, 'Servicio sin "nombre"');
  if (!(s.duracion_min > 0)) errs.push(`Servicio ${s.nombre}: "duracion_min" debe ser mayor a 0`);
  if (s.precio == null) errs.push(`Servicio ${s.nombre}: falta "precio" (usa 0 si no se muestra)`);
  if (!s.medicos?.length) errs.push(`Servicio ${s.nombre}: falta la lista "medicos"`);
  for (const k of s.medicos ?? []) if (!docs[k]) errs.push(`Servicio ${s.nombre}: el médico "${k}" no existe`);
}
for (const a of c.administradores ?? []) if (!/^521\d{10}$/.test(String(a))) errs.push(`Administrador ${a}: formato 521 + 10 dígitos`);
if (errs.length) { console.error('❌ Revisa el archivo:\n  - ' + errs.join('\n  - ')); process.exit(1); }

// ── Utilidades HTTP ──────────────────────────────────────────────────
async function http(method, url, headers, body) {
  const r = await fetch(url, { method, headers: { 'Content-Type': 'application/json', ...headers }, body: body ? JSON.stringify(body) : undefined });
  const t = await r.text(); let j; try { j = t ? JSON.parse(t) : null; } catch { j = { raw: t.slice(0, 300) }; }
  if (r.status >= 300) throw new Error(`${method} ${url.split('?')[0]} → ${r.status} ${JSON.stringify(j).slice(0, 300)}`);
  return j;
}
const cal = (m, p, v, b) => http(m, `https://api.cal.com/v2${p}`, { Authorization: `Bearer ${CAL}`, 'cal-api-version': v }, b);
const sbH = { apikey: SBK, Authorization: `Bearer ${SBK}`, Prefer: 'return=representation' };
const sb = (m, p, b) => http(m, `${SB}/rest/v1/${p}`, sbH, b);
const evo = (m, p, b) => http(m, `${EVO}${p}`, { apikey: EVOK }, b);
const slug = (s) => String(s).normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
const toAvailability = (h) => {        // {mon:["09:00-14:00","16:00-20:00"], ...} → bloques de Cal.com agrupados
  const groups = {};
  for (const [d, bloques] of Object.entries(h)) for (const b of [].concat(bloques)) {
    const [startTime, endTime] = b.split('-'); (groups[b] ??= { days: [], startTime, endTime }).days.push(DAYS[d]);
  }
  return Object.values(groups);
};
const wh = (h) => Object.fromEntries(Object.entries(h).map(([d, b]) => [d, [].concat(b).join(', ')]));

// ── Plan ─────────────────────────────────────────────────────────────
const pref = slug(c.slug || c.nombre).slice(0, 30);
const pairs = c.servicios.flatMap(s => s.medicos.map(k => ({ s, m: docs[k], slug: `${pref}-${slug(k)}-${slug(s.nombre)}`.slice(0, 60) })));
console.log(`\n🏥 ${c.nombre}  (WhatsApp: ${c.instancia_whatsapp})`);
console.log(`   ${c.medicos.length} médico(s), ${c.servicios.length} servicio(s), ${pairs.length} tipo(s) de evento en Cal.com, ${(c.administradores ?? []).length} admin(s)`);
for (const p of pairs) console.log(`   • ${p.s.nombre} — ${p.m.nombre}  (${p.s.duracion_min} min, $${p.s.precio})`);
if (!APPLY) { console.log('\nRevisión correcta. Para crear todo, vuelve a correr con --aplicar.\n'); process.exit(0); }

// ── 1. Cal.com ───────────────────────────────────────────────────────
const me = (await cal('GET', '/me', '2024-06-11')).data;
console.log(`\n1) Cal.com: cuenta de ${me?.name ?? me?.email ?? '¿?'}`);
const schedules = (await cal('GET', '/schedules', '2024-06-11')).data ?? [];
const schedId = {};
for (const m of c.medicos) {
  const name = `${c.nombre} - ${m.nombre}`.slice(0, 80);
  let s = schedules.find(x => x.name === name);
  const body = { name, timeZone: c.zona_horaria || 'America/Mexico_City', isDefault: false, availability: toAvailability(m.horario) };
  if (!s) { s = (await cal('POST', '/schedules', '2024-06-11', body)).data; console.log(`   + horario ${name}`); }
  else { await cal('PATCH', `/schedules/${s.id}`, '2024-06-11', { availability: body.availability, timeZone: body.timeZone }); console.log(`   = horario ${name} (actualizado)`); }
  schedId[m.clave] = s.id;
}
const ets = (await cal('GET', '/event-types', '2024-06-14')).data ?? [];
for (const p of pairs) {
  const body = {
    title: `${p.s.nombre} — ${p.m.nombre}`.slice(0, 100), slug: p.slug, lengthInMinutes: p.s.duracion_min,
    scheduleId: schedId[p.m.clave], minimumBookingNotice: c.anticipacion_minima_min ?? 60,
    description: p.s.descripcion || `${p.s.nombre} en ${c.nombre}`,
    locations: [{ type: 'address', address: c.direccion || c.nombre, public: true }],
  };
  let et = ets.find(x => x.slug === p.slug);
  if (!et) { et = (await cal('POST', '/event-types', '2024-06-14', body)).data; console.log(`   + evento ${body.title}`); }
  else { await cal('PATCH', `/event-types/${et.id}`, '2024-06-14', { title: body.title, lengthInMinutes: body.lengthInMinutes, scheduleId: body.scheduleId, minimumBookingNotice: body.minimumBookingNotice, locations: body.locations }); console.log(`   = evento ${body.title} (actualizado)`); }
  p.eventTypeId = String(et.id);
}

// Aviso de Cal.com → CF-18: si la clínica cancela o reprograma desde Cal.com, el paciente se entera por WhatsApp
if (env.CF_CALCOM_WEBHOOK_TOKEN) {
  const hookUrl = `${process.env.CF_N8N_PUBLIC_URL || 'https://n8n.62-83-235-70.sslip.io'}/webhook/calcom/${env.CF_CALCOM_WEBHOOK_TOKEN}`;
  const hooks = (await http('GET', 'https://api.cal.com/v2/webhooks', { Authorization: `Bearer ${CAL}` })).data ?? [];
  const triggers = ['BOOKING_CANCELLED', 'BOOKING_RESCHEDULED'];
  const ex = hooks.find(h => h.subscriberUrl === hookUrl);
  if (!ex) { await http('POST', 'https://api.cal.com/v2/webhooks', { Authorization: `Bearer ${CAL}` }, { subscriberUrl: hookUrl, triggers, active: true }); console.log('   + aviso de cancelaciones y reprogramaciones (CF-18)'); }
  else console.log('   = aviso de cancelaciones y reprogramaciones (CF-18) ya existe');
} else console.log('   ! Falta CF_CALCOM_WEBHOOK_TOKEN en .env: no se configuró el aviso de Cal.com (CF-18)');

// ── 2. Supabase ──────────────────────────────────────────────────────
console.log('\n2) Supabase');
const inst = encodeURIComponent(c.instancia_whatsapp);
let [tenant] = await sb('GET', `tenants?evo_instance_name=eq.${inst}&select=*`);
const tBody = { name: c.nombre, status: 'active', wa_phone_number_id: `evo:${c.instancia_whatsapp}`, evo_instance_name: c.instancia_whatsapp,
  timezone: c.zona_horaria || 'America/Mexico_City', default_language: 'es' };
tenant = tenant ? (await sb('PATCH', `tenants?id=eq.${tenant.id}`, tBody))[0] : (await sb('POST', 'tenants', tBody))[0];
console.log(`   tenant ${tenant.id}`);
const sBody = {
  tenant_id: tenant.id, welcome_message: c.bienvenida || null, about_text: c.acerca_de || null,
  faq_json: c.preguntas_frecuentes ?? [], assistant_prompt: c.prompt_asistente || null,
  cancellation_policy: c.politica_cancelacion || null, working_hours_json: wh(c.horario_general ?? {}),
  booking_buffer_minutes: 0, calcom_event_type_id: pairs[0].eventTypeId, is_bot_enabled: true,
  phone_contact: c.telefono_recepcion || null, business_address: c.direccion || null, google_maps_url: c.google_maps || null,
  privacy_notice: c.aviso_privacidad || null, calcom_api_key: CAL, booking_fallback_email: c.correo_avisos,
  pharmacy_hours: c.horario_farmacia || null, medications_url: c.pagina_medicamentos || null,
};
const [st] = await sb('GET', `tenant_settings?tenant_id=eq.${tenant.id}&select=id`);
if (st) await sb('PATCH', `tenant_settings?id=eq.${st.id}`, sBody); else await sb('POST', 'tenant_settings', sBody);
console.log('   configuración (con su llave de Cal.com)');
const svcId = {}, docId = {};
for (const [i, s] of c.servicios.entries()) {
  const b = { tenant_id: tenant.id, name: s.nombre, description: s.descripcion || null, duration_minutes: s.duracion_min, price: s.precio, category: s.categoria || null, is_active: true };
  const [ex] = await sb('GET', `services?tenant_id=eq.${tenant.id}&name=eq.${encodeURIComponent(s.nombre)}&select=id`);
  svcId[s.nombre] = ex ? (await sb('PATCH', `services?id=eq.${ex.id}`, b))[0].id : (await sb('POST', 'services', b))[0].id;
}
for (const [i, m] of c.medicos.entries()) {
  const b = { tenant_id: tenant.id, name: m.nombre, specialty: m.especialidad || null, description: m.descripcion || null,
    default_working_hours_json: wh(m.horario), is_active: true, sort_order: (i + 1) * 10 };
  const [ex] = await sb('GET', `providers?tenant_id=eq.${tenant.id}&name=eq.${encodeURIComponent(m.nombre)}&select=id`);
  docId[m.clave] = ex ? (await sb('PATCH', `providers?id=eq.${ex.id}`, b))[0].id : (await sb('POST', 'providers', b))[0].id;
}
for (const p of pairs) {
  const b = { tenant_id: tenant.id, provider_id: docId[p.m.clave], service_id: svcId[p.s.nombre], calcom_event_type_id: p.eventTypeId,
    duration_minutes: p.s.duracion_min, price: p.s.precio, is_active: true, sort_order: 10 };
  const [ex] = await sb('GET', `provider_services?provider_id=eq.${b.provider_id}&service_id=eq.${b.service_id}&select=id`);
  if (ex) await sb('PATCH', `provider_services?id=eq.${ex.id}`, b); else await sb('POST', 'provider_services', b);
}
for (const a of c.administradores ?? []) {
  const [ex] = await sb('GET', `tenant_admins?tenant_id=eq.${tenant.id}&admin_wa=eq.${a}&select=id`);
  if (!ex) await sb('POST', 'tenant_admins', { tenant_id: tenant.id, admin_wa: String(a), role: 'owner', is_active: true });
}
console.log(`   ${c.servicios.length} servicio(s), ${c.medicos.length} médico(s), ${pairs.length} relación(es), ${(c.administradores ?? []).length} admin(s)`);

// ── 3. Evolution ─────────────────────────────────────────────────────
console.log('\n3) WhatsApp (Evolution)');
const list = await evo('GET', `/instance/fetchInstances?instanceName=${inst}`).catch(() => []);
if (!Array.isArray(list) || !list.length) {
  await evo('POST', '/instance/create', { instanceName: c.instancia_whatsapp, integration: 'WHATSAPP-BAILEYS', qrcode: true });
  console.log(`   + instancia ${c.instancia_whatsapp}`);
} else console.log(`   = instancia ${c.instancia_whatsapp} ya existe (${list[0].connectionStatus})`);
await evo('POST', `/settings/set/${inst}`, { rejectCall: false, groupsIgnore: true, alwaysOnline: false, readMessages: false, readStatus: false, syncFullHistory: false });

console.log(`\n✅ Listo. Falta escanear el QR: ${EVO}/manager → ${c.instancia_whatsapp} → QR\n`);
