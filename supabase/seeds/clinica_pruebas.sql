-- Clínica de pruebas de ClinicFlow (datos ficticios).
-- Requisitos:
--   1. Correr antes scripts/calcom/setup_clinica_pruebas.js y poner aquí los ids que imprime.
--   2. Instancia de Evolution llamada exactamente 'ClinicFlow-Pruebas-Demos'.
-- El administrador se agrega aparte (ver final del archivo).

begin;

with
t as (
  insert into public.tenants (name, status, wa_phone_number_id, evo_instance_name, timezone, default_language)
  values ('Clínica ClinicFlow Pruebas', 'active', 'evo:ClinicFlow-Pruebas-Demos', 'ClinicFlow-Pruebas-Demos',
          'America/Mexico_City', 'es')
  returning id
),
st as (
  insert into public.tenant_settings (
    tenant_id, welcome_message, about_text, faq_json, assistant_prompt, cancellation_policy,
    working_hours_json, booking_buffer_minutes, calcom_event_type_id, is_bot_enabled,
    phone_contact, business_address)
  select t.id,
    '👋 ¡Hola! Bienvenido/a a *Clínica ClinicFlow Pruebas*. Soy el asistente virtual y te ayudo a agendar, cancelar o reagendar tu cita.',
    'Clínica de medicina general y pediatría. Atendemos a niños y adultos con cita previa.',
    '[
      {"q": "¿Qué formas de pago aceptan?", "a": "Efectivo, tarjeta de débito y crédito, y transferencia."},
      {"q": "¿Qué debo llevar a mi consulta?", "a": "Una identificación, tus estudios o recetas anteriores si los tienes y, para niños, su cartilla de vacunación."},
      {"q": "¿Atienden urgencias?", "a": "No. Si es una emergencia, llama al 911 o acude al hospital más cercano."},
      {"q": "¿Con cuánta anticipación debo llegar?", "a": "Te recomendamos llegar 10 minutos antes de tu cita."}
    ]'::jsonb,
    'Eres el asistente virtual de Clínica ClinicFlow Pruebas, una clínica de medicina general y pediatría. Responde en español, con calidez y en mensajes cortos para WhatsApp. No des diagnósticos ni recomiendes medicamentos: invita a agendar consulta.',
    'Puedes cancelar o reagendar sin costo hasta 3 horas antes escribiendo *cancelar* o *reagendar*.',
    '{"mon": "09:00-14:00, 16:00-20:00", "tue": "09:00-14:00, 16:00-20:00", "wed": "09:00-14:00, 16:00-20:00",
      "thu": "09:00-14:00, 16:00-20:00", "fri": "09:00-14:00, 16:00-20:00", "sat": "09:00-13:00"}'::jsonb,
    0,
    '7743885',   -- respaldo: consulta general con la Dra. Ana Torres
    true,
    '33 2954 8447',  -- número de WhatsApp de la clínica de pruebas
    'Av. Hidalgo 123, Centro, Zacatecas (dirección ficticia de pruebas)'
  from t
  returning tenant_id
),
sv as (
  insert into public.services (tenant_id, name, description, duration_minutes, price, category, is_active)
  select t.id, v.name, v.description, v.duration, v.price, v.category, true
  from t, (values
    ('Consulta de medicina general', 'Valoración médica para adultos y niños: malestar general, seguimiento o revisión.', 30, 500, 'Medicina general'),
    ('Certificado médico',           'Examen breve y emisión de certificado médico (escolar, laboral o deportivo).',      20, 350, 'Medicina general'),
    ('Consulta pediátrica',          'Consulta para bebés, niños y adolescentes.',                                        30, 600, 'Pediatría')
  ) as v(name, description, duration, price, category)
  returning id, name, tenant_id
),
pv as (
  insert into public.providers (tenant_id, name, specialty, description, default_working_hours_json, is_active, sort_order)
  select t.id, v.name, v.specialty, v.description, v.hours::jsonb, true, v.ord
  from t, (values
    ('Dra. Ana Torres', 'Medicina general', 'Médica general.', '{"mon":"09:00-14:00","tue":"09:00-14:00","wed":"09:00-14:00","thu":"09:00-14:00","fri":"09:00-14:00"}', 10),
    ('Dr. Luis Méndez', 'Pediatría',        'Pediatra.',       '{"mon":"16:00-20:00","tue":"16:00-20:00","wed":"16:00-20:00","thu":"16:00-20:00","fri":"16:00-20:00","sat":"09:00-13:00"}', 20)
  ) as v(name, specialty, description, hours, ord)
  returning id, name, tenant_id
)
insert into public.provider_services (tenant_id, provider_id, service_id, calcom_event_type_id, duration_minutes, price, is_active, sort_order)
select pv.tenant_id, pv.id, sv.id, m.event_type, m.duration, m.price, true, m.ord
from (values
  ('Dra. Ana Torres', 'Consulta de medicina general', '7743885', 30, 500, 10),
  ('Dra. Ana Torres', 'Certificado médico',           '7743886', 20, 350, 10),
  ('Dr. Luis Méndez', 'Consulta de medicina general', '7743887', 30, 500, 20),
  ('Dr. Luis Méndez', 'Consulta pediátrica',          '7743888', 30, 600, 10)
) as m(provider, service, event_type, duration, price, ord)
join pv on pv.name = m.provider
join sv on sv.name = m.service;

commit;

-- Administrador (cambiar por el número real, formato 521XXXXXXXXXX sin '+'):
-- insert into public.tenant_admins (tenant_id, admin_wa, role)
-- select id, '521XXXXXXXXXX', 'owner' from public.tenants where evo_instance_name = 'ClinicFlow-Pruebas-Demos';
