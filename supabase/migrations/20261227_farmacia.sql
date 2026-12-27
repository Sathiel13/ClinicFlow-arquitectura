-- Farmacia del consultorio: horario y página donde consultar medicamentos y precios.
-- Si un paciente pregunta por medicamentos, el bot responde con esto (sin IA) y nunca recomienda medicamentos.
alter table public.tenant_settings add column if not exists pharmacy_hours text;
alter table public.tenant_settings add column if not exists medications_url text;

comment on column public.tenant_settings.pharmacy_hours is 'Horario de la farmacia, p. ej. "lunes a domingo de 8:00 a.m. a 8:00 p.m.". Null = no tiene farmacia.';
comment on column public.tenant_settings.medications_url is 'Página con medicamentos disponibles y precios. Null = todavía no existe (se pide llamar).';
