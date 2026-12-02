-- Correo opcional y consentimiento para promociones (base para el panel de marketing).
-- users.email ya existía; se agrega cuándo se pidió y si aceptó promociones.
alter table public.users add column if not exists email_asked_at timestamptz;
alter table public.users add column if not exists marketing_opt_in boolean;
alter table public.users add column if not exists marketing_opt_in_at timestamptz;

comment on column public.users.email_asked_at is
  'Cuándo el bot pidió el correo (se pide una sola vez; dar el correo es opcional).';
comment on column public.users.marketing_opt_in is
  'true = aceptó promociones (al dar su correo); false = pidió la baja ("baja promociones"); null = no ha decidido. '
  'El panel de marketing solo debe enviar a true.';
comment on column public.users.marketing_opt_in_at is 'Fecha del último cambio de marketing_opt_in.';

create index if not exists users_tenant_marketing_idx on public.users (tenant_id) where marketing_opt_in;
