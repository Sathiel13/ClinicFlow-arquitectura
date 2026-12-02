-- Métricas públicas para la landing (landing/index.html).
-- Devuelve números agregados de todo el historial y la lista de citas (fecha, servicio, especialidad y estado).
-- Ningún nombre, teléfono ni dato de pacientes, médicos o clínicas.
-- La página la llama con la anon key: POST /rest/v1/rpc/public_metrics
-- security definer: corre con permisos del dueño, así el rol anon no necesita leer ninguna tabla.

create or replace function public.public_metrics()
returns jsonb
language sql
stable
security definer
set search_path = public
as $$
  with
  appt as (
    select
      count(*)                                                     as total,
      count(*) filter (where status = 'reserved')                  as reserved,
      count(*) filter (where status = 'confirmed')                 as confirmed,
      count(*) filter (where status = 'cancelled')                 as cancelled,
      count(*) filter (where status = 'no_show')                   as no_show,
      count(*) filter (where start_at > now() and status in ('reserved', 'confirmed')) as upcoming,
      count(*) filter (where reminder_24h_sent)                    as reminders_24h,
      count(*) filter (where reminder_2h_sent)                     as reminders_2h,
      min(created_at)                                              as first_at
    from appointments
  ),
  msg as (
    select
      count(*)                                           as total,
      count(*) filter (where direction = 'inbound')      as inbound,
      count(*) filter (where direction = 'outbound')     as outbound,
      count(distinct user_wa)                            as conversations,
      min(created_at)                                    as first_at,
      max(created_at)                                    as last_at
    from message_log
  ),
  -- Serie diaria de los últimos 90 días (zona horaria de México).
  days as (
    select generate_series(
      greatest((now() at time zone 'America/Mexico_City')::date - 89,
               coalesce((select (min(created_at) at time zone 'America/Mexico_City')::date from message_log),
                        (now() at time zone 'America/Mexico_City')::date)),
      (now() at time zone 'America/Mexico_City')::date,
      interval '1 day')::date as d
  ),
  daily as (
    select
      days.d,
      (select count(*) from message_log m
        where (m.created_at at time zone 'America/Mexico_City')::date = days.d) as messages,
      (select count(*) from appointments a
        where (a.created_at at time zone 'America/Mexico_City')::date = days.d) as appointments
    from days
  )
  select jsonb_build_object(
    'generated_at', now(),
    'since',        least((select first_at from appt), (select first_at from msg)),
    'last_activity_at', (select last_at from msg),
    'clinics',      (select count(*) from tenants   where status = 'active'),
    'providers',    (select count(*) from providers where is_active),
    'services',     (select count(*) from services  where is_active),
    'patients',     (select count(*) from patients),
    'contacts',     (select count(*) from users),
    'messages',     jsonb_build_object(
                      'total', msg.total, 'inbound', msg.inbound, 'outbound', msg.outbound,
                      'conversations', msg.conversations),
    'appointments', jsonb_build_object(
                      'total', appt.total, 'reserved', appt.reserved, 'confirmed', appt.confirmed,
                      'cancelled', appt.cancelled, 'no_show', appt.no_show, 'upcoming', appt.upcoming),
    'reminders',    jsonb_build_object('h24', appt.reminders_24h, 'h2', appt.reminders_2h),
    -- Todas las citas del historial, sin datos del paciente ni nombres de médicos.
    'appointments_list', coalesce((
      select jsonb_agg(jsonb_build_object(
               'start_at',   ap.start_at,
               'created_at', ap.created_at,
               'status',     ap.status,
               'service',    sv.name,
               'specialty',  pr.specialty) order by ap.start_at desc)
      from appointments ap
      left join services  sv on sv.id = ap.service_id
      left join providers pr on pr.id = ap.provider_id), '[]'::jsonb),
    'daily',        coalesce((select jsonb_agg(jsonb_build_object(
                                'date', d, 'messages', messages, 'appointments', appointments) order by d)
                              from daily), '[]'::jsonb)
  )
  from appt, msg;
$$;

revoke all on function public.public_metrics() from public;
grant execute on function public.public_metrics() to anon, authenticated;

comment on function public.public_metrics() is
  'Métricas agregadas (sin datos personales) para la landing pública de ClinicFlow.';
