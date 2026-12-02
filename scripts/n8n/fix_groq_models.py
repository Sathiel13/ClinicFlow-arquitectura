"""Groq retiró llama-3.1-8b-instant y llama-3.3-70b-versatile (404 model_not_found).

Uso: python fix_groq_models.py <carpeta_entrada> <carpeta_salida>
  - Lee workflows exportados de n8n (crudos) y escribe SOLO los que cambiaron.
  - Idempotente.

llama-3.1-8b-instant     -> openai/gpt-oss-20b   (clasificar, extraer, humanizar textos cortos)
llama-3.3-70b-versatile  -> openai/gpt-oss-120b  (FAQ y confirmaciones)
Los gpt-oss "razonan" antes de responder y ese razonamiento cuenta en max_tokens:
se pide reasoning_effort 'low' y se suman 200 tokens al límite para que no quede vacía la respuesta.
"""
import glob, json, os, re, sys

SRC, DST = sys.argv[1], sys.argv[2]
os.makedirs(DST, exist_ok=True)

MODELS = {
    "llama-3.1-8b-instant": "openai/gpt-oss-20b",
    "llama-3.3-70b-versatile": "openai/gpt-oss-120b",
}
EXTRA_TOKENS = 200
model_rx = re.compile(r"model:\s*'(" + "|".join(re.escape(m) for m in MODELS) + r")'")
tokens_rx = re.compile(r"max_tokens:\s*(\d+)")

total = 0
for f in sorted(glob.glob(os.path.join(SRC, "*.json"))):
    w = json.load(open(f, encoding="utf-8"))
    if not w.get("active"):
        continue
    hits = 0
    for n in w["nodes"]:
        body = n.get("parameters", {}).get("body")
        if not isinstance(body, str) or not model_rx.search(body):
            continue
        body = model_rx.sub(lambda m: f"model: '{MODELS[m.group(1)]}', reasoning_effort: 'low'", body)
        body = tokens_rx.sub(lambda m: f"max_tokens: {int(m.group(1)) + EXTRA_TOKENS}", body)
        n["parameters"]["body"] = body
        hits += 1
        print(f"  {w['name']}: {n['name']}")
    if hits:
        total += hits
        with open(os.path.join(DST, os.path.basename(f)), "w", encoding="utf-8") as out:
            json.dump(w, out, ensure_ascii=False, indent=2)

print(f"nodos corregidos: {total}")
