// Crea en Cal.com los horarios y tipos de evento de la "Clínica ClinicFlow Pruebas" (datos ficticios).
// Idempotente: si un horario (por nombre) o evento (por slug) ya existe, lo reutiliza.
// Uso:  CF_CALCOM_API_KEY=cal_live_xxx node scripts/calcom/setup_clinica_pruebas.js
// Imprime un JSON con los ids, que usa supabase/seeds/clinica_pruebas.sql.
const KEY = process.env.CF_CALCOM_API_KEY;
if (!KEY) { console.error('Falta CF_CALCOM_API_KEY'); process.exit(1); }

const TZ = 'America/Mexico_City';
const SCHEDULES = [
  {
    key: 'ana',
    name: 'CFP - Dra. Ana Torres',
    availability: [{ days: ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday'], startTime: '09:00', endTime: '14:00' }],
  },
  {
    key: 'luis',
    name: 'CFP - Dr. Luis Mendez',
    availability: [
      { days: ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday'], startTime: '16:00', endTime: '20:00' },
      { days: ['Saturday'], startTime: '09:00', endTime: '13:00' },
    ],
  },
];
const EVENTS = [
  { key: 'ana_general', schedule: 'ana', slug: 'cfp-ana-consulta-general', title: 'CFP - Dra. Ana Torres - Consulta de medicina general', length: 30 },
  { key: 'ana_certificado', schedule: 'ana', slug: 'cfp-ana-certificado-medico', title: 'CFP - Dra. Ana Torres - Certificado medico', length: 20 },
  { key: 'luis_general', schedule: 'luis', slug: 'cfp-luis-consulta-general', title: 'CFP - Dr. Luis Mendez - Consulta de medicina general', length: 30 },
  { key: 'luis_pediatria', schedule: 'luis', slug: 'cfp-luis-consulta-pediatrica', title: 'CFP - Dr. Luis Mendez - Consulta pediatrica', length: 30 },
];

async function api(method, path, version, body) {
  const res = await fetch(`https://api.cal.com/v2${path}`, {
    method,
    headers: { Authorization: `Bearer ${KEY}`, 'cal-api-version': version, 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined,
  });
  const text = await res.text();
  let json; try { json = JSON.parse(text); } catch { json = { raw: text.slice(0, 300) }; }
  if (res.status >= 300) throw new Error(`${method} ${path} → ${res.status} ${JSON.stringify(json).slice(0, 300)}`);
  return json;
}
const list = (j) => (Array.isArray(j?.data) ? j.data : []);

(async () => {
  const out = { schedules: {}, eventTypes: {} };

  const existingSch = list(await api('GET', '/schedules', '2024-06-11'));
  for (const s of SCHEDULES) {
    let sch = existingSch.find((x) => x.name === s.name);
    if (!sch) {
      sch = (await api('POST', '/schedules', '2024-06-11', {
        name: s.name, timeZone: TZ, isDefault: false, availability: s.availability,
      })).data;
    }
    out.schedules[s.key] = sch.id;
  }

  const existingEt = list(await api('GET', '/event-types', '2024-06-14'));
  for (const e of EVENTS) {
    let et = existingEt.find((x) => x.slug === e.slug);
    if (!et) {
      et = (await api('POST', '/event-types', '2024-06-14', {
        title: e.title,
        slug: e.slug,
        lengthInMinutes: e.length,
        scheduleId: out.schedules[e.schedule],
        minimumBookingNotice: 60,
        // Sin esto Cal.com pone videollamada (Cal Video) y la cita trae un link de reunión
        locations: [{ type: 'address', address: 'Consultorio de Clínica ClinicFlow Pruebas', public: true }],
        description: 'Clínica ClinicFlow Pruebas (datos ficticios para pruebas de ClinicFlow).',
      })).data;
    }
    out.eventTypes[e.key] = et.id;
  }

  console.log(JSON.stringify(out, null, 2));
})().catch((err) => { console.error(err.message); process.exit(1); });
