-- WhatsApp ahora identifica a muchos contactos con un ID interno (LID, "123...@lid") en vez del número.
-- Evolution v2.3.7 no logra entregar mensajes al número de esos contactos (quedan en ERROR),
-- pero sí al LID. Se guarda aquí el destino real para responder y para los recordatorios.
alter table public.users add column if not exists wa_jid text;

comment on column public.users.wa_jid is
  'Destino de WhatsApp para enviar (p. ej. 213619392422036@lid). Si es null se usa wa_number.';
