"""Genera el workflow [CF] 18 - Cal.com Webhooks (cambios hechos por la clínica en Cal.com).

Uso: python build_cf18_calcom_webhooks.py <archivo_salida.json> <token_de_la_url>

Cal.com llama a https://<n8n>/webhook/calcom/<token> cuando una cita se cancela o se reprograma.
  - BOOKING_CANCELLED   → appointments.status = cancelled y, si NO fue el bot, avisa al paciente por WhatsApp
                          ("cancelada por la clínica" o, si la clínica pidió reprogramar, "elige otro horario").
  - BOOKING_RESCHEDULED → nueva fecha/uid en appointments, recordatorios reiniciados (también arregla que al
                          reagendar por el bot no llegaban recordatorios) y, si NO fue el bot, avisa al paciente.
Cambios hechos por el bot (motivo "User requested cancellation" / "... via WhatsApp") solo se sincronizan.
Espera 8 s antes de leer Supabase para no pisarse con el bot cuando él mismo hizo el cambio.
"""
import json, sys, uuid

OUT, TOKEN = sys.argv[1], sys.argv[2]
SB = "https://sfybvsgworojwobdrnss.supabase.co/rest/v1"
NIL = "00000000-0000-0000-0000-000000000000"
H = lambda minimal=True: {"parameters": [
    {"name": "apikey", "value": "={{ $env.CF_SUPABASE_SERVICE_KEY }}"},
    {"name": "Authorization", "value": "=Bearer {{ $env.CF_SUPABASE_SERVICE_KEY }}"},
    {"name": "Content-Type", "value": "application/json"},
] + ([{"name": "Prefer", "value": "return=minimal"}] if minimal else [])}

NORMALIZE = r"""
// Cal.com: { triggerEvent, createdAt, payload: { uid, startTime, endTime, rescheduleUid, cancellationReason, requestReschedule, ... } }
const b = $input.first().json.body ?? $input.first().json;
const ev = String(b.triggerEvent ?? '');
const p = b.payload ?? {};
const uid = p.uid ?? null;
const oldUid = p.rescheduleUid ?? p.fromReschedule ?? null;
const reason = String(p.cancellationReason ?? p.reschedulingReason ?? p.responses?.rescheduleReason?.value ?? '').trim();
const ok = ['BOOKING_CANCELLED', 'BOOKING_RESCHEDULED'].includes(ev) && /^[A-Za-z0-9_-]{6,64}$/.test(uid ?? '')
  && (!oldUid || /^[A-Za-z0-9_-]{6,64}$/.test(oldUid));
return [{ json: {
  _ok: ok, _event: ev, _uid: uid, _old_uid: oldUid,
  _uids: [uid, oldUid].filter(Boolean).join(','),
  _start: p.startTime ?? null, _end: p.endTime ?? null, _old_start: p.rescheduleStartTime ?? null,
  _reason: reason,
  // El bot cancela con "User requested cancellation" y reagenda con "User requested reschedule via WhatsApp"
  _by_bot: /via whatsapp|^user requested cancellation$/i.test(reason),
  _request_reschedule: p.requestReschedule === true,
} }];
"""

DECIDE = r"""
const e = $('Normalizar evento').first().json;
const rows = $input.all().map(i => i.json).flatMap(j => Array.isArray(j) ? j : (j?.id ? [j] : []));
const appt = rows.find(r => r.calendar_event_id === e._uid) ?? rows.find(r => r.calendar_event_id === e._old_uid) ?? null;
const skip = (why) => [{ json: { _act: false, _why: why, _event: e._event, _uid: e._uid } }];
if (!appt) return skip('la cita no es de ClinicFlow');

const tz = appt.tenants?.timezone ?? 'America/Mexico_City';
const clinic = appt.tenants?.name ?? 'la clínica';
const fmt = (iso) => { const s = new Date(iso).toLocaleString('es-MX', { timeZone: tz, weekday: 'long', day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit', hour12: true }); return s.charAt(0).toUpperCase() + s.slice(1); };
const doc = appt.providers?.name ? `\n👨‍⚕️ ${appt.providers.name}` : '';
const svc = appt.services?.name ? `\n🩺 ${appt.services.name}` : '';
const pat = appt.patients?.full_name ? `\n👤 ${appt.patients.full_name}` : '';
const now = new Date().toISOString();
let patch = null, body = null, clearReminderSession = false;

if (e._event === 'BOOKING_CANCELLED') {
  if (appt.calendar_event_id !== e._uid) return skip('se canceló la reserva anterior de una reprogramación');
  if (appt.status === 'cancelled') return skip('ya estaba cancelada');
  patch = { status: 'cancelled', updated_at: now,
    cancel_reason: e._by_bot ? 'Cancelado por paciente vía WhatsApp' : ('Cancelada por la clínica en Cal.com' + (e._reason ? `: ${e._reason}` : '')) };
  clearReminderSession = true;
  if (!e._by_bot) {
    const motivo = e._reason && !/^user requested/i.test(e._reason) ? `\n\nMotivo: ${e._reason}` : '';
    body = e._request_reschedule
      ? `📅 *${clinic} necesita cambiar tu cita*\n\nTu cita del *${fmt(appt.start_at)}*${appt.providers?.name ? ` con *${appt.providers.name}*` : ''} ya no está disponible.${motivo}\n\nEscribe *agendar* y te muestro nuevos horarios. 🙏`
      : `⚠️ *Tu cita fue cancelada por la clínica*\n\n📅 ${fmt(appt.start_at)}${doc}${svc}${pat}${motivo}\n\nSi quieres agendar una nueva cita, escribe *agendar*.`;
  }
} else {
  if (!e._start) return skip('reprogramación sin fecha nueva');
  const same = appt.calendar_event_id === e._uid && new Date(appt.start_at).getTime() === new Date(e._start).getTime();
  const msTo = new Date(e._start).getTime() - Date.now();
  patch = { start_at: e._start, end_at: e._end ?? appt.end_at, calendar_event_id: e._uid, status: 'reserved', updated_at: now,
    // Recordatorios para la fecha nueva (solo si todavía no pasa su ventana)
    ...(msTo > 24.5 * 3600e3 ? { reminder_24h_sent: false } : {}),
    ...(msTo > 2.25 * 3600e3 ? { reminder_2h_sent: false } : {}) };
  clearReminderSession = true;
  if (!e._by_bot && !same) {
    const antes = e._old_start ?? appt.start_at;
    body = `🔄 *Tu cita fue reprogramada por la clínica*\n\nAntes: ~${fmt(antes)}~\nAhora: *${fmt(e._start)}*${doc}${svc}${pat}\n\nSi el nuevo horario no te queda, escribe *reagendar* o *cancelar*.`;
  }
}

const to = appt.users?.wa_jid || appt.users?.wa_number || null;
const instance = appt.tenants?.evo_instance_name ?? null;
return [{ json: {
  _act: true, _event: e._event, _by_bot: e._by_bot,
  _appt_id: appt.id, _user_id: appt.user_id, _tenant_id: appt.tenant_id, _user_wa: appt.users?.wa_number ?? null,
  _patch: patch, _clear_session: clearReminderSession,
  _notify: !!(body && to && instance), _to: to, _instance: instance, _body: body,
} }];
"""

def node(name, type_, ver, pos, params, **extra):
    n = {"parameters": params, "id": str(uuid.uuid4()), "name": name, "type": type_, "typeVersion": ver, "position": pos}
    n.update(extra)
    return n

def http(name, pos, method, url, body=None, minimal=True):
    p = {"method": method, "url": url, "sendHeaders": True, "headerParameters": H(minimal), "options": {"timeout": 10000}}
    if body is not None:
        p.update({"sendBody": True, "contentType": "raw", "rawContentType": "application/json", "body": body})
    return node(name, "n8n-nodes-base.httpRequest", 4.2, pos, p, onError="continueRegularOutput", alwaysOutputData=True)

def if_node(name, pos, expr):
    return node(name, "n8n-nodes-base.if", 2.2, pos, {
        "conditions": {"options": {"caseSensitive": True, "leftValue": "", "typeValidation": "strict", "version": 2},
                       "conditions": [{"id": str(uuid.uuid4()), "leftValue": expr, "rightValue": True,
                                       "operator": {"type": "boolean", "operation": "true", "singleValue": True}}],
                       "combinator": "and"}, "options": {}})

D = "$('Decidir').first().json"
nodes = [
    node("Webhook — Cal.com", "n8n-nodes-base.webhook", 2, [0, 300],
         {"httpMethod": "POST", "path": f"calcom/{TOKEN}", "responseMode": "onReceived", "options": {}},
         webhookId=str(uuid.uuid4())),
    node("Normalizar evento", "n8n-nodes-base.code", 2, [220, 300], {"jsCode": NORMALIZE.strip()}),
    if_node("¿Cancelación o reprogramación?", [440, 300], "={{ $json._ok }}"),
    node("Esperar al bot (8 s)", "n8n-nodes-base.wait", 1.1, [660, 280], {"amount": 8}, webhookId=str(uuid.uuid4())),
    http("Supabase — GET cita", [880, 280], "GET",
         f"={SB}/appointments?calendar_event_id=in.({{{{ $('Normalizar evento').first().json._uids }}}})"
         "&select=id,tenant_id,user_id,status,start_at,end_at,calendar_event_id,reminder_24h_sent,reminder_2h_sent,"
         "patients(full_name),services(name),providers(name),users(wa_number,wa_jid),tenants(name,timezone,evo_instance_name)",
         minimal=False),
    node("Decidir", "n8n-nodes-base.code", 2, [1100, 280], {"jsCode": DECIDE.strip()}),
    if_node("¿Es de ClinicFlow?", [1320, 280], "={{ $json._act }}"),
    http("Supabase — Actualizar cita", [1540, 260], "PATCH",
         f"={SB}/appointments?id=eq.{{{{ {D}._appt_id }}}}", body=f"={{{{ JSON.stringify({D}._patch) }}}}"),
    http("Supabase — Quitar recordatorio pendiente", [1760, 260], "PATCH",
         f"={SB}/session_state?user_id=eq.{{{{ {D}._clear_session ? {D}._user_id : '{NIL}' }}}}"
         f"&current_step=in.(reminder_reply,confirm_cancel)&pending_context->reminder_appt->>id=eq.{{{{ {D}._appt_id }}}}",
         body="={{ JSON.stringify({ current_step: 'idle', pending_context: {}, updated_at: new Date().toISOString() }) }}"),
    if_node("¿Avisar al paciente?", [1980, 260], f"={{{{ {D}._notify }}}}"),
    node("Evolution — Avisar por WhatsApp", "n8n-nodes-base.httpRequest", 4.2, [2200, 240], {
        "method": "POST", "url": f"=http://clinicflow-evolution:8080/message/sendText/{{{{ {D}._instance }}}}",
        "sendHeaders": True, "headerParameters": {"parameters": [
            {"name": "apikey", "value": "={{ $env.CF_EVO_API_KEY }}"}, {"name": "Content-Type", "value": "application/json"}]},
        "sendBody": True, "contentType": "raw", "rawContentType": "application/json",
        "body": f"={{{{ JSON.stringify({{ number: {D}._to, text: {D}._body }}) }}}}", "options": {"timeout": 15000}},
        onError="continueRegularOutput", alwaysOutputData=True),
    http("Supabase — Log aviso", [2420, 240], "POST", f"={SB}/message_log",
         body=(f"={{{{ JSON.stringify({{ tenant_id: {D}._tenant_id, user_wa: {D}._user_wa, direction: 'outbound', message_id: null, "
               f"payload: {{ type: 'calcom_' + {D}._event.toLowerCase(), body: {D}._body, channel: 'evolution' }} }}) }}}}")),
]
chain = [("Webhook — Cal.com", "Normalizar evento"), ("Normalizar evento", "¿Cancelación o reprogramación?"),
         ("Esperar al bot (8 s)", "Supabase — GET cita"), ("Supabase — GET cita", "Decidir"), ("Decidir", "¿Es de ClinicFlow?"),
         ("Supabase — Actualizar cita", "Supabase — Quitar recordatorio pendiente"),
         ("Supabase — Quitar recordatorio pendiente", "¿Avisar al paciente?"),
         ("Evolution — Avisar por WhatsApp", "Supabase — Log aviso")]
conn = {a: {"main": [[{"node": b, "type": "main", "index": 0}]]} for a, b in chain}
conn["¿Cancelación o reprogramación?"] = {"main": [[{"node": "Esperar al bot (8 s)", "type": "main", "index": 0}], []]}
conn["¿Es de ClinicFlow?"] = {"main": [[{"node": "Supabase — Actualizar cita", "type": "main", "index": 0}], []]}
conn["¿Avisar al paciente?"] = {"main": [[{"node": "Evolution — Avisar por WhatsApp", "type": "main", "index": 0}], []]}

wf = {"id": "Cf18CalcomHooks1", "name": "[CF] 18 - Cal.com Webhooks (cambios de la clínica)", "active": True,
      "nodes": nodes, "connections": conn, "settings": {"executionOrder": "v1"}, "pinData": {}, "tags": []}
json.dump(wf, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print(f"workflow generado: {OUT} ({len(nodes)} nodos)")
