"""Agenda del panel de administración agrupada por médico y con confirmación (sigue a fix_pausa_saludos.py).

Uso: python fix_admin_agenda.py <carpeta_entrada> <carpeta_salida>   (idempotente)

Antes: "• 10:00 a.m. — Juan Pérez (Consulta)", sin médico ni estado.
Ahora, en "agenda hoy" y "agenda mañana":
  👨‍⚕️ Dr. Cristian Ortega de la Torre
  • 09:00 a.m. — Juan Pérez (Consulta pediátrica) ✅
  • 10:30 a.m. — Ana López (Consulta pediátrica) ⏳ sin confirmar
y al final cuántas citas faltan por confirmar, para llamarles.
"""
import glob, json, os, sys

SRC, DST = sys.argv[1], sys.argv[2]
os.makedirs(DST, exist_ok=True)
SELECT = "id,start_at,end_at,status,patients(full_name,phone),services(name),providers(name)"

BUILD = r"""
// Agenda del día (hoy o mañana) agrupada por médico, con estado de confirmación
const envelope  = $('Switch Comando Admin').item.json;
const items     = $input.all().map(i => i.json);
const appts     = items.flatMap(j => Array.isArray(j) ? j : (j?.id ? [j] : []));
const cmd       = envelope._admin_cmd;
const tz        = envelope.tenant?.timezone ?? 'America/Mexico_City';
const label     = cmd === 'agenda_hoy' ? 'Hoy' : 'Mañana';

if (appts.length === 0) {
  return [{ json: {
    ...envelope,
    _outbound: { type: 'text',
      body: `📅 *Agenda — ${label}*\n\nNo hay citas programadas para ${label.toLowerCase()}.\n\n_Escribe *ayuda* para ver más opciones._` }
  }}];
}

const hour = (iso) => new Date(iso).toLocaleString('es-MX', { timeZone: tz, hour: '2-digit', minute: '2-digit', hour12: true });
const byDoc = {};
for (const a of appts.sort((x, y) => new Date(x.start_at) - new Date(y.start_at))) {
  const doc = a.providers?.name ?? 'Sin médico asignado';
  (byDoc[doc] ??= []).push(a);
}
const pending = appts.filter(a => a.status !== 'confirmed').length;
const blocks = Object.entries(byDoc).map(([doc, list]) =>
  `👨‍⚕️ *${doc}*\n` + list.map(a => {
    const state = a.status === 'confirmed' ? '✅' : '⏳ sin confirmar';
    const phone = a.status !== 'confirmed' && a.patients?.phone ? ` · ${a.patients.phone}` : '';
    return `• ${hour(a.start_at)} — *${a.patients?.full_name ?? 'Paciente'}* (${a.services?.name ?? 'Cita'}) ${state}${phone}`;
  }).join('\n')
).join('\n\n');

const summary = pending
  ? `\n\n⏳ *${pending} sin confirmar* — conviene llamarles para confirmar.`
  : '\n\n✅ Todas las citas están confirmadas.';

return [{ json: {
  ...envelope,
  _outbound: { type: 'text',
    body: `📅 *Agenda — ${label}* (${appts.length} cita${appts.length > 1 ? 's' : ''})\n\n${blocks}${summary}\n\n_Escribe *ayuda* para ver más opciones._`
  }
}}];
"""

changed = 0
for f in glob.glob(os.path.join(SRC, "*.json")):
    w = json.load(open(f, encoding="utf-8"))
    if not (w.get("active") and w["name"].startswith("[CF] 16")):
        continue
    touched = False
    for n in w["nodes"]:
        if n["name"] in ("Supabase — GET Agenda Hoy", "Supabase — GET Agenda Mañana"):
            for p in n["parameters"]["queryParameters"]["parameters"]:
                if p["name"] == "select" and p["value"] != SELECT:
                    p["value"] = SELECT
                    touched = True
        if n["name"] in ("Build Agenda Hoy", "Build Agenda Mañana") and n["parameters"].get("jsCode") != BUILD.strip() + "\n":
            n["parameters"]["jsCode"] = BUILD.strip() + "\n"
            touched = True
    if touched:
        json.dump(w, open(os.path.join(DST, os.path.basename(f)), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        changed += 1
        print("   agenda admin: [CF] 16")
print(f"workflows modificados: {changed}")
