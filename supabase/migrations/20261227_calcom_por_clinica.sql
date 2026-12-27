-- Cada clínica con su propia cuenta de Cal.com.
-- calcom_api_key: llave de la cuenta de Cal.com del consultorio (secreta; solo la lee n8n con la service key).
--   Null = se usa la llave global CF_CALCOM_API_KEY del servidor (clínica de pruebas).
-- booking_fallback_email: correo que se pone en la reserva cuando el paciente no dio el suyo
--   (Cal.com exige uno). Debe ser del consultorio, nunca de una persona ajena a él.
alter table public.tenant_settings add column if not exists calcom_api_key text;
alter table public.tenant_settings add column if not exists booking_fallback_email text;

comment on column public.tenant_settings.calcom_api_key is
  'Llave de API de la cuenta de Cal.com del consultorio. Secreta. Null = llave global del servidor.';
comment on column public.tenant_settings.booking_fallback_email is
  'Correo para reservas de pacientes sin correo (Cal.com lo exige). Debe ser del consultorio.';
