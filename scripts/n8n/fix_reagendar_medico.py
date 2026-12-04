"""Reagendar con el médico correcto (sigue a fix_confirmaciones.py).

Uso: python fix_reagendar_medico.py <carpeta_entrada> <carpeta_salida>   (idempotente)

Bug: al reagendar, CF-13 solo guardaba el id de la reserva; CF-11 no sabía de qué médico era la cita y usaba
el calendario por defecto de la clínica (Dra. Ana Torres, 9–14 h). Mostraba horarios de otro médico y
Cal.com rechazaba el cambio ("User either already has booking at this time or is not available").

  CF-13  Lee médico, servicio y su tipo de evento de Cal.com (provider_services) y los guarda en la sesión
         para que CF-11 muestre la agenda de ESE médico y CF-12 reagende en su calendario.
  CF-06  En la lista de horarios, "agendar", "horarios", "actualizar"… vuelven a consultar la agenda
         (antes decía "No encontré ese horario").
  CF-12  Si Cal.com rechaza el horario, el mensaje lo explica y ofrece *horarios* para ver los actualizados.
"""
import glob, json, os, sys

SRC, DST = sys.argv[1], sys.argv[2]
os.makedirs(DST, exist_ok=True)
wfs, files = {}, {}
for f in glob.glob(os.path.join(SRC, "*.json")):
    w = json.load(open(f, encoding="utf-8"))
    if w.get("active"):
        wfs[w["name"]] = w
        files[w["name"]] = os.path.basename(f)
changed, log = set(), []


def wf(prefix):
    return next(x for name, x in wfs.items() if name.startswith(prefix))


def node(w, name):
    return next(n for n in w["nodes"] if n["name"] == name)


def patch(w, n, old, new, tag, done_marker):
    code = n["parameters"]["jsCode"]
    if done_marker in code:
        return
    if code.count(old) != 1:
        raise SystemExit(f"[{tag}] {n['name']}: esperaba 1 vez, hay {code.count(old)}: {old[:70]!r}")
    n["parameters"]["jsCode"] = code.replace(old, new)
    changed.add(w["name"])
    log.append(f"{tag}: {w['name']} / {n['name']}")


# ── CF-13 ────────────────────────────────────────────────────────────
w = wf("[CF] 13")
g = node(w, "Supabase — GET appointment")
SELECT = ("id,start_at,end_at,status,calendar_event_id,service_id,patient_id,provider_id,providers(name),"
          "services(name,duration_minutes,provider_services(provider_id,calcom_event_type_id))")
for p in g["parameters"]["queryParameters"]["parameters"]:
    if p["name"] == "select" and p["value"] != SELECT:
        p["value"] = SELECT
        changed.add(w["name"])
        log.append("RESCH-select: [CF] 13 / Supabase — GET appointment")

pr = node(w, "Prep Reagendar")
patch(w, pr,
    "const e = $('Recover appointment').item.json;",
    r"""const e = $('Recover appointment').item.json;

// Médico y calendario de Cal.com de la cita original (sin esto se usaba el calendario por defecto de la clínica)
const appt      = e._cr_appt ?? {};
const links     = appt.services?.provider_services ?? [];
const link      = links.find(l => l.provider_id === appt.provider_id) ?? (links.length === 1 ? links[0] : null);
const resched   = {
  reschedule_uid: e._cr_booking_uid,
  reschedule_appt_id: appt.id,
  provider_id: appt.provider_id ?? link?.provider_id ?? null,
  active_provider_id: appt.provider_id ?? link?.provider_id ?? null,
  provider_name: appt.providers?.name ?? null,
  service_name: appt.services?.name ?? null,
  service_duration: appt.services?.duration_minutes ?? null,
  calcom_event_type_id: link?.calcom_event_type_id ?? null,
};""",
    "RESCH-ctx", "const resched   = {")
code = pr["parameters"]["jsCode"]
old_ctx = "      pending_context: {\n        reschedule_uid: e._cr_booking_uid,\n        reschedule_appt_id: e._cr_appt.id\n      }"
if old_ctx in code:
    code = code.replace(old_ctx, "      pending_context: resched")
    code = code.replace("    session: {\n      ...e.session,\n      current_step: 'select_slot',",
                        "    session: {\n      ...e.session,\n      current_step: 'select_slot',\n      active_provider_id: resched.active_provider_id,", 1)
    pr["parameters"]["jsCode"] = code
    changed.add(w["name"])
    log.append("RESCH-pending: [CF] 13 / Prep Reagendar")
elif "pending_context: resched" not in code:
    raise SystemExit("No encontré el pending_context de Prep Reagendar")

us = node(w, "Supabase — UPDATE session (Reagenda)")
b = us["parameters"]["body"]
if "active_provider_id" not in b:
    us["parameters"]["body"] = b.replace(
        "  active_patient_id: $json._session_update.active_patient_id ?? null,",
        "  active_patient_id: $json._session_update.active_patient_id ?? null,\n"
        "  active_provider_id: $json._session_update.pending_context?.active_provider_id ?? null,")
    changed.add(w["name"])
    log.append("RESCH-session: [CF] 13 / UPDATE session (Reagenda)")

# ── CF-06: "agendar"/"horarios" en la lista de horarios = consultar de nuevo ──
w = wf("[CF] 06")
r = node(w, "Determinar Ruta")
patch(w, r,
    "  if (!slot && !isInt(messageText)) {\n    const viaText = trySlotText(whenUsable ? when : null);",
    "  // \"agendar\", \"horarios\", \"actualizar\"… sin día/hora → volver a consultar la agenda\n"
    "  if (!slot && !whenUsable && (wantsBooking || /\\b(horarios|ver horarios|actualizar|actualiza|otra vez|de nuevo|mas horarios|otros horarios)\\b/.test(normalizedWords))) {\n"
    "    return routeToAvailability();\n  }\n"
    "  if (!slot && !isInt(messageText)) {\n    const viaText = trySlotText(whenUsable ? when : null);",
    "SLOTS-refresh", "volver a consultar la agenda")

# ── CF-12: mensaje cuando Cal.com rechaza el horario ──
w = wf("[CF] 12")
e = node(w, "Build Error Booking")
patch(w, e,
    "  calcom_failed:      '⚠️ No pude reservar ese horario; es posible que se acabe de ocupar.\\n\\nEscribe *agendar* para ver horarios actualizados o *hola* para volver al menú.'",
    "  calcom_failed:      '⚠️ Ese horario ya no está disponible en la agenda del médico (es posible que se acabe de ocupar).\\n\\n'\n"
    "                    + 'Responde *horarios* para ver los horarios actualizados o *menú* para volver al inicio.'",
    "BOOK-msg", "Responde *horarios* para ver los horarios actualizados")

for name in sorted(changed):
    with open(os.path.join(DST, files[name]), "w", encoding="utf-8") as out:
        json.dump(wfs[name], out, ensure_ascii=False, indent=2)
for l in log:
    print("  ", l)
print(f"workflows modificados: {len(changed)}")
