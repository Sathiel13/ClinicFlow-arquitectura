# Plan de pruebas — semana 11 (citas, confirmaciones y respuestas)

Actividad 07 del cronograma. Cambios en `scripts/n8n/fix_week11.py` (más los de la semana 10 y `fix_groq_models.py`, `fix_lid_routing.py`, `fix_cf15_loop.py`).
Antes de probar en WhatsApp, las pruebas offline deben pasar:

```
python scripts/n8n/fix_week11.py n8n/workflows /tmp/w11
node tests/n8n/router.test.js /tmp/w11     # 57 casos del router
node tests/n8n/nodes.test.js /tmp/w11      # 21 casos de los demás nodos
```

Despliegue: `scripts/n8n/deploy_patch.sh scripts/n8n/fix_week11.py` (aplicado en producción el 24 de noviembre de 2026; como el parche ya está aplicado, las pruebas offline se pueden correr directo sobre `n8n/workflows`).

## 1. Seguridad y atención humana

| # | Escribir | Esperado | OK |
|---|---|---|---|
| S1 | `me duele el pecho y no puedo respirar` | Mensaje fijo con **911** y teléfono de la clínica (sin IA) | ☐ |
| S2 | `¿atienden urgencias?` | Respuesta de preguntas frecuentes (no el mensaje de emergencia) | ☐ |
| S3 | `quiero hablar con una persona` | Teléfono de recepción y aviso de que el bot se pausa 4 h | ☐ |
| S4 | Después de S3: `hola?` desde el paciente / escribirle desde el teléfono de la clínica | El bot **no** contesta; el personal puede escribir a mano | ☐ |
| S5 | `menú` | El bot vuelve a responder con el menú | ☐ |
| S6 | `privacidad` | Aviso de privacidad completo | ☐ |
| S7 | Primer `hola` desde un número nuevo | Bienvenida + línea corta de privacidad | ☐ |

## 2. Agendar y confirmar

| # | Escribir | Esperado | OK |
|---|---|---|---|
| A1 | `hola` | Menú con 4 opciones (🩺 servicios, 🗓️ Mis citas), sin 🦷 | ☐ |
| A2 | `¿cuánto cuesta la consulta?` | Lista de servicios con precio (antes mostraba horarios) | ☐ |
| A3 | Agendar hasta ver horarios y escribir `el viernes a las 5 de la tarde` | "¿Confirmas tu cita el …?" con 1/2 | ☐ |
| A4 | `1` | Cita creada; confirmación con la misma fecha y hora | ☐ |
| A5 | Repetir A3 y responder `2` | Vuelve a mostrar los horarios | ☐ |
| A6 | `4` | "Tus próximas citas" con servicio y médico | ☐ |
| A7 | `cancelar` → número de la cita | "¿Seguro que quieres cancelar…?" (antes cancelaba directo) | ☐ |
| A8 | `2` | "Tu cita se mantiene" | ☐ |
| A9 | `cancelar` → número → `1` | Cita cancelada en Cal.com y en Supabase | ☐ |
| A10 | `¿cuál es la política de cancelación?` | Respuesta con la política (no abre la cancelación) | ☐ |

### 2b. Día y hora escritos por el paciente (`fix_preferencias_horario.py`)

| # | Escribir | Esperado | OK |
|---|---|---|---|
| H1 | `1` → en la lista de servicios escribir `el viernes a las 5` | "📝 Anotado: prefieres el viernes … a las 5:00 p.m." y vuelve a pedir el servicio | ☐ |
| H2 | Elegir `3` (pediátrica) → nombre del paciente | En vez de la lista: "✅ ¡Hay lugar en el horario que pediste!" con 1/2 | ☐ |
| H3 | Al pedir el nombre, escribir `el viernes a las 5` | Lo anota y vuelve a pedir el nombre (no crea un paciente con ese texto) | ☐ |
| H4 | En la lista de horarios: `el sábado` | Solo los horarios del sábado, numerados de nuevo | ☐ |
| H5 | En la lista de horarios: `el viernes a las 9 de la mañana` (el Dr. Luis no atiende a esa hora) | "No tengo lugar …; los horarios más cercanos son:" con 3 opciones | ☐ |
| H6 | Con "¿Confirmas …?" en pantalla: `mejor a las 7` | Propone el mismo día a las 7:00 p.m. | ☐ |
| H7 | Desde el menú: `quiero cita mañana en la tarde` | Muestra servicios; al llegar a horarios, mañana sale primero | ☐ |
| H8 | `¿atienden el sábado?` | Respuesta de preguntas frecuentes (no empieza a agendar) | ☐ |

### 2c. Correo opcional y agradecimientos (`fix_correo_gracias.py`)

| # | Escribir | Esperado | OK |
|---|---|---|---|
| C1 | `hola` (primera vez de un número sin correo) | Bienvenida que pide el correo con sus beneficios, y el menú abajo | ☐ |
| C2 | `juan@gmail` | "Ese correo parece incompleto…" | ☐ |
| C3 | `juan@gmail.com` | "✅ Guardamos tu correo…"; en Supabase `users.email` y `marketing_opt_in = true` | ☐ |
| C4 | Agendar una cita | Cal.com envía la confirmación a ese correo | ☐ |
| C5 | Desde otro número: `hola` → `omitir` | "Sin problema 👍" + menú; un nuevo `hola` ya no vuelve a pedir el correo | ☐ |
| C6 | `baja promociones` | "Ya no te enviaremos promociones"; `marketing_opt_in = false` | ☐ |
| C7 | Al terminar de agendar: `gracias` | Respuesta recíproca con el nombre (varía entre 3 frases) | ☐ |
| C8 | `👍` / `ok` / `adiós` | Respuesta corta y amable | ☐ |
| C9 | A mitad de agendar: `gracias` | "Seguimos donde nos quedamos…" | ☐ |

## 3. Recordatorio con confirmación

| # | Prueba | Esperado | OK |
|---|---|---|---|
| R1 | Agendar una cita para dentro de ~24 h 10 min | El recordatorio de 24 h termina con "1. Sí, ahí estaré / 2. Cancelar / 3. Reagendar" | ☐ |
| R2 | Responder `1` (aunque pasen más de 30 min) | "Confirmamos tu asistencia"; `appointments.status = confirmed`; en *Mis citas* aparece ✅ | ☐ |
| R3 | En otra cita, responder `2` al recordatorio | Pide confirmar la cancelación | ☐ |
| R4 | En otra cita, responder `3` | Muestra horarios para reagendar | ☐ |

## 4. Respuestas con IA

| # | Escribir | Esperado | OK |
|---|---|---|---|
| I1 | `¿tienen pediatra?` y luego `¿y cuánto cuesta?` | La segunda respuesta entiende que es la consulta pediátrica ($600) | ☐ |
| I2 | `¿dónde están?` | Dirección configurada; no inventa otra | ☐ |
| I3 | `¿hacen cirugías?` | Dice que no tiene ese dato y ofrece recepción o agendar | ☐ |
| I4 | Revisar cualquier respuesta con IA | Negritas con un solo `*` (no `**`), sin títulos `###` | ☐ |
| I5 | `cuándo es mi cita` | Lista de *Mis citas* | ☐ |
