# Alta de una clínica

Tiempo: ~30 minutos con los datos listos. Cada consultorio usa **su propia cuenta de Cal.com** y **su propio número de WhatsApp**.

## 1. Antes de la cita con el consultorio (lo que tienen que traer)

| Dato | Ejemplo | Obligatorio |
|---|---|---|
| Nombre del consultorio como lo verán los pacientes | Consultorio Médico Ejemplo | Sí |
| Teléfono de recepción | 492 123 4567 | Sí |
| Dirección y enlace de Google Maps | Av. Hidalgo 123, Centro | Sí |
| Correo del consultorio (para reservas de pacientes sin correo) | citas@consultorio.com | Sí |
| Horario general de atención | L–V 9–14 y 16–20, S 9–13 | Sí |
| **Por cada médico:** nombre como quiere aparecer, especialidad y horario semanal (bloques por día) | Dra. Ana Torres · Medicina general · L–V 9–14 | Sí |
| **Por cada servicio:** nombre, descripción corta, duración, precio y qué médicos lo dan | Consulta pediátrica · 30 min · $600 · Dr. Luis | Sí |
| Anticipación mínima para agendar | 1 hora | Sí (por defecto 60 min) |
| Política de cancelación | Sin costo hasta 3 h antes | Recomendado |
| Preguntas frecuentes (pagos, estacionamiento, qué llevar…) | — | Recomendado |
| Números de WhatsApp de quienes administran (dueño, recepción) | 5214921234567 | Recomendado |
| Texto propio de aviso de privacidad | — | Opcional (hay uno genérico) |
| Mensaje de bienvenida y descripción del consultorio | — | Opcional |

Además:
- **Un teléfono con un chip dedicado** para el bot, con WhatsApp activo. Úsenlo a mano unos días antes para que WhatsApp no lo desvincule.
- **El dueño crea su cuenta de Cal.com** (cal.com → Sign up, plan gratuito) con el correo del consultorio y activa *Holidays* para México si no atienden en días festivos.
- Acuerdo firmado: el consultorio es dueño de los datos de sus pacientes; ClinicFlow los administra por su cuenta.

## 2. El día del alta

1. **Llave de Cal.com del consultorio.** El dueño entra a cal.com → *Settings → Developer → API Keys → New*, sin fecha de expiración, y copia la llave.
   Guárdala en `privado/clinicas/<clinica>.calcom_key` (una sola línea). No la mandes por chat ni la subas a git.
2. **Datos.** Copia `docs/alta-clinica/plantilla.json` a `privado/clinicas/<clinica>.json` y llénalo. `instancia_whatsapp` es un nombre corto sin espacios, por ejemplo `CF-Torres`.
3. **Revisión:**
   ```bash
   node scripts/onboarding/alta_clinica.mjs privado/clinicas/<clinica>.json
   ```
   Corrige lo que marque y repite hasta que diga "Revisión correcta".
4. **Crear todo:**
   ```bash
   node scripts/onboarding/alta_clinica.mjs privado/clinicas/<clinica>.json --aplicar
   ```
   Crea en su Cal.com un horario por médico y un evento por médico × servicio; en Supabase el consultorio con su llave, servicios, médicos y administradores; y su instancia de WhatsApp.
   Si algo cambia después (precio, horario, otro médico), edita el JSON y vuelve a correrlo: actualiza sin duplicar.
5. **WhatsApp:** https://evo.62-83-235-70.sslip.io/manager → la instancia → **QR** → en el teléfono del consultorio: *Dispositivos vinculados → Vincular*.
6. **Prueba** desde otro número: `hola` → agendar una cita → revisar que aparezca en **su** Cal.com → cancelarla.

## 3. Qué ve cada quien

- **Médicos y recepción:** su agenda en su cuenta de Cal.com (web o app, y se puede conectar a Google Calendar). No ven otros consultorios.
- **Administradores registrados:** escriben `administrar` al bot para ver la agenda de hoy o de mañana, pausar o activar el bot.
- **Pacientes:** reciben la confirmación por WhatsApp y, si dieron correo, también por correo de Cal.com, a nombre del consultorio.
