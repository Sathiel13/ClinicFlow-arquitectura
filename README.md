# ClinicFlow — arquitectura

Plataforma multi-tenant de agendamiento de citas por WhatsApp: **n8n** (orquestación) + **Evolution API** (WhatsApp) + **Supabase/PostgreSQL** (datos) + **Cal.com** (agenda, se reemplazará por una API propia) + **Groq** (IA: intención, NLP, transcripción de audio).

## Estructura

| Carpeta | Contenido |
|---|---|
| `n8n/workflows/` | Los 19 workflows activos `[CF]`, exportados del servidor por `deploy/backup.sh` y **sin secretos** (`{{REDACTED:...}}`). Es la versión que corre en producción |
| `deploy/` | Producción: `docker-compose.prod.yml` (Caddy + n8n + Evolution + Postgres), `Caddyfile`, `backup.sh` |
| `docker-compose.yml` | Entorno local de desarrollo |
| `supabase/migrations/` | Cambios de esquema en orden: médicos (`providers`), identificador LID de WhatsApp (`users.wa_jid`), aviso de privacidad (`tenant_settings.privacy_notice`), correo y consentimiento de promociones (`users.email_asked_at`, `marketing_opt_in`) |
| `supabase/seeds/` | `clinica_pruebas.sql`: clínica de pruebas con dos médicos (sin datos reales) |
| `supabase/*.sql` | Consultas de inspección del esquema |
| `scripts/calcom/` | Utilidades de Cal.com (leen `CF_CALCOM_API_KEY` del entorno); `setup_clinica_pruebas.js` crea la clínica de pruebas |
| `scripts/n8n/` | Parches de workflows (`fix_week10.py`, `fix_groq_models.py`, `fix_lid_routing.py`, `fix_cf15_loop.py`, `fix_week11.py`, `fix_preferencias_horario.py`, `fix_correo_gracias.py`, `fix_confirmaciones.py`, `fix_reagendar_medico.py`, `fix_dia_semana_siguiente.py`, `fix_calcom_por_clinica.py`, `fix_farmacia.py`, `fix_pausa_saludos.py`, `fix_admin_agenda.py`), `build_cf18_calcom_webhooks.py` (genera CF-18), `restore_workflows.py` (prepara los workflows del repo para un n8n nuevo: las llaves se leen del `.env` con `$env`), `deploy_patch.sh` (aplica un parche en el servidor) y `sanitize_workflows.py` (limpia secretos antes de subir a git) |
| `scripts/onboarding/` | `alta_clinica.mjs`: da de alta un consultorio (su Cal.com, Supabase y WhatsApp) desde un JSON; guía en `docs/alta-clinica/` |
| `tests/n8n/` | 117 pruebas offline del código de los nodos (80 del router, 28 de los demás, 9 de CF-18) |
| `landing/` | Landing pública de métricas en vivo (solo agregados). Lee `public_metrics()` de Supabase con la anon key (`landing/config.js`); se publica en GitHub Pages con `.github/workflows/landing-pages.yml` |
| `docs/` | Revisión funcional de noviembre y planes de prueba con WhatsApp real (semanas 10 y 11) |
| `contexto_workflows_n8n.md` | Descripción de cada workflow activo |
| `.env.example` | Variables necesarias (sin valores) |

## Flujo de un mensaje

```
WhatsApp → Evolution → CF-01E (filtro + dedup) → CF-01EA (audio→texto) → CF-01BE (normalizar)
  → CF-02 (tenant) → CF-03 (log) → CF-04 (usuario/sesión) → CF-05 (expiración) → CF-06 (router)
  → CF-07 paciente · CF-08 catálogo · CF-09 intención · CF-10 FAQ · CF-11 disponibilidad
  → CF-12 reserva · CF-13 cancelar/reagendar/mis citas · CF-16 admin
  → CF-14E (respuesta por Evolution)
CF-15 recordatorios (cada 15 min) · CF-17 onboarding desde Tally · CF-18 cambios hechos en Cal.com (cancelar/reprogramar → avisa al paciente)
```

Antes de pasar a los módulos, el router (CF-06) atiende sin IA las emergencias (respuesta fija con 911), "hablar con una persona" (pausa el bot 4 h en ese chat), "privacidad" y las confirmaciones pendientes (horario elegido con texto libre, cancelación y respuesta al recordatorio de 24 h).

## Cambiar un workflow

Los cambios se hacen con un script de parches, no a mano en n8n, para que sean reproducibles:

```bash
python scripts/n8n/fix_week11.py n8n/workflows /tmp/out   # aplica el parche a una copia
node tests/n8n/router.test.js /tmp/out                      # 80 casos del router
node tests/n8n/nodes.test.js /tmp/out                       # 28 casos de los demás nodos
scripts/n8n/deploy_patch.sh scripts/n8n/fix_week11.py      # aplica en el servidor y publica
```

Si el parche ya está aplicado no escribe nada; para probar la versión en producción, corre las pruebas sobre `n8n/workflows`.

## Desplegar en un VPS

Servidor actual: VPS 500 G12.5 en Netcup (Manassas, EE. UU.) con Caddy 2.10, n8n 2.11.3, Evolution API v2.3.7 y PostgreSQL 16.

```bash
sudo install -d -o $USER /opt/clinicflow && cd /opt/clinicflow
# copiar deploy/* y crear .env a partir de .env.example (+ N8N_DOMAIN, EVO_DOMAIN, ACME_EMAIL)
docker compose -f docker-compose.prod.yml --env-file .env up -d
```

Para restaurar workflows desde este repo hay que reemplazar los `{{REDACTED:...}}` por las llaves reales (o, mejor, migrarlos a Credenciales de n8n). El respaldo completo y restaurable (base de n8n + llave de cifrado) lo genera `deploy/backup.sh` en el servidor.

## Qué NO está en este repo (a propósito)

- `.env` y cualquier llave o token.
- Datos de n8n, Evolution y Postgres (sesiones de WhatsApp, credenciales cifradas).
- `privado/`: seeds con datos reales de doctores y clínicas.
