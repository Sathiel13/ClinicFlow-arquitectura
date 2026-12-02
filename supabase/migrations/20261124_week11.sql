-- Semana 11. Opcional: si no se aplica, el bot usa un aviso de privacidad genérico.
-- Texto propio del aviso de privacidad de cada clínica (se muestra al escribir "privacidad").
alter table public.tenant_settings add column if not exists privacy_notice text;

comment on column public.tenant_settings.privacy_notice is
  'Aviso de privacidad que el bot envía al escribir "privacidad". Null = aviso genérico.';

-- Estados de cita que usa el bot:
--   reserved   recién agendada
--   confirmed  el paciente confirmó desde el recordatorio de 24 h
--   cancelled  cancelada
--   no_show    no asistió
-- Pasos de conversación nuevos (session_state.current_step):
--   confirm_slot, confirm_cancel, reminder_reply, human_handoff
