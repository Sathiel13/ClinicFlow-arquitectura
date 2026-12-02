# Contexto de workflows n8n

Fuente: `n8n/workflows/`, exportación del servidor de producción del 24 de noviembre de 2026 (`deploy/backup.sh`). Incluye las correcciones de la semana 10 y las mejoras de la semana 11.

## Workflows activos (19)

| Workflow | Trigger | Nodos | Qué hace |
| --- | --- | ---: | --- |
| [CF] 01E - Evolution Inbound Entry | Webhook POST (Evolution) | 16 | Filtra eventos, descarta duplicados (`claim_inbound_message`), frena ciclos con otros bots (ráfagas, texto repetido, respuestas automáticas) y envía el audio a 01EA o el texto a 01BE. |
| [CF] 01EA - Evolution Audio Transcribe | Execute Workflow | 13 | Descarga la nota de voz, la transcribe con Whisper (Groq, `whisper-large-v3-turbo`) y la continúa como texto. |
| [CF] 01BE - Evolution Normalize Payload | Execute Workflow | 3 | Convierte el payload de Evolution al envelope común (número, LID, instancia, texto). |
| [CF] 02 - Tenant Resolver (v2 Meta + Evolution) | Execute Workflow | 11 | Identifica la clínica por la instancia de Evolution (o el número de Meta), valida que esté activa y carga `tenant_settings`. |
| [CF] 03 - Message Logger Inbound | Execute Workflow | 5 | Registra el mensaje entrante en `message_log`. |
| [CF] 04 - User & Session Bootstrap | Execute Workflow | 11 | Crea o actualiza el usuario (incluido `wa_jid` para contactos con LID) y recupera o crea su `session_state`. |
| [CF] 05 - Session Expiration Guard | Execute Workflow | 8 | Reinicia la sesión tras 30 min sin actividad y procesa el mensaje en vez de perderlo. No expira las esperas con fecha límite (respuesta al recordatorio, chat con recepción). |
| [CF] 06 - Router (State + Button-first) | Execute Workflow | 25 | Decide la ruta según el paso de la conversación y el texto. Atiende sin IA: emergencias (911), hablar con recepción, aviso de privacidad, confirmación de horario, confirmación de cancelación, respuesta al recordatorio y modo administrador. Menú: 1 Agendar · 2 Servicios y precios · 3 Preguntas frecuentes · 4 Mis citas. |
| [CF] 07 - Patient Manager | Execute Workflow | 17 | Lista o registra pacientes del número (un número puede agendar para varias personas); extrae el nombre con IA. |
| [CF] 08 - Catalog Engine | Execute Workflow | 13 | Muestra servicios con precio, interpreta el servicio por número, nombre, sinónimo o IA, y pregunta el médico si hay varios (`providers`). |
| [CF] 09 - Intent Helper (GROQ) | Execute Workflow | 10 | Clasifica la intención (agendar, servicios, cancelar, reagendar, mis citas, FAQ, saludo) con `gpt-oss-20b`. |
| [CF] 10 - FAQ Helper (GROQ + tenant context) | Execute Workflow | 7 | Responde preguntas con `gpt-oss-120b` usando solo datos de la clínica (FAQ, horario, dirección, servicios reales con precio y médico) y el historial reciente de la conversación. |
| [CF] 11 - Availability Engine (Cal.com) | Execute Workflow | 22 | Consulta Cal.com (próximos 14 días, hasta 8 horarios por día) e interpreta horarios en texto libre. |
| [CF] 12 - Booking Processor (Cal.com + Supabase) | Execute Workflow | 15 | Crea la reserva en Cal.com y la cita en Supabase y confirma. La confirmación redactada con IA solo se usa si conserva fecha, hora y nombre. |
| [CF] 13 - Cancel / Reschedule Processor | Execute Workflow | 27 | "Mis citas", cancelación (con confirmación previa) y reagendado; sincroniza con Cal.com. |
| [CF] 14E - WhatsApp Outbound Sender (Evolution) | Execute Workflow | 10 | Envía la respuesta (al LID cuando existe) y la registra en `message_log` como `outbound`. |
| [CF] 15 - Reminder System | Schedule (cada 15 min) | 26 | Recordatorios 24 h (con opciones 1 confirmar / 2 cancelar / 3 reagendar) y 2 h antes; deja la sesión en `reminder_reply`. |
| [CF] 16 - Admin Flow | Execute Workflow | 31 | Panel por WhatsApp para números de `tenant_admins`: agenda de hoy/mañana, estadísticas, pacientes, pausar y reactivar el bot. Se entra con "administrar" y se sale con "salir". |
| [CF] 17 - Tally Onboarding Intake | Webhook POST (Tally) | 13 | Alta de clínica desde el formulario: tenant, administrador, configuración y servicios; avisa al administrador por WhatsApp. |

Modelos de IA (Groq): `gpt-oss-20b` para clasificar e interpretar, `gpt-oss-120b` para respuestas y textos, `whisper-large-v3-turbo` para audio. Los modelos llama se retiraron en noviembre de 2026 (`scripts/n8n/fix_groq_models.py`).

## Workflows que existen en n8n pero están inactivos

| Workflow | Motivo |
| --- | --- |
| [CF] 00 - Meta Webhook Verify, [CF] 01-01B - WhatsApp Inbound Entry + Normalize | Entrada por la API oficial de Meta. Hoy todas las clínicas usan Evolution; se reactivan al migrar a Meta Cloud API. |
| [CF] 00E - Evolution Health Check | Endpoint de salud, sin uso. |
| Versiones anteriores de 02, 03, 04, 05, 06, 07, 08 y 14E | Reemplazadas por las versiones activas. |
| My workflow, Prueba-EVOLUTION, Tally test | Pruebas iniciales. |
