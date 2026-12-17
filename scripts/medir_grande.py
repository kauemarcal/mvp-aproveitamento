"""Histórico sintético grande (30 disciplinas com ementa) para medir tempo e queda de conexão."""
import json, pathlib, re, sys, time
from agente.funcoes import FuncoesCaso
from config.settings import settings
from packages.llm.foundry import cliente_openai
N = int(sys.argv[1]); modo = sys.argv[2]
ds = sorted(pathlib.Path("pedagogia/disciplinas").rglob("disciplina.md"))[:N]
linhas, ementas = ["FACULDADE EXEMPLO - HISTÓRICO ESCOLAR - Aluna: Ana Teste"], ["EMENTAS"]
for i, p in enumerate(ds):
    t = p.read_text(encoding="utf-8"); nome = t.splitlines()[0][2:]
    em = re.search(r"## Ementa.*?\n\n(.+?)\n\n", t, re.S); em = em.group(1) if em else ""
    linhas.append(f"{nome} | {60+i%4*10} horas | Nota {6+i%4:.1f} | Aprovado | {2020+i%6}/{1+i%2}")
    ementas.append(f"{nome}: {em}")
texto = "\n".join(linhas + ementas); print("entrada:", len(texto), "caracteres,", N, "disciplinas")
oc = cliente_openai().with_options(max_retries=0, timeout=900)
extra = {"agent_reference": {"name": settings.agente_extrator_nome, "type": "agent_reference"}}
conv = oc.conversations.create(); t0 = time.time()
try:
    if modo == "stream":
        resp = None
        for ev in oc.responses.create(conversation=conv.id, input=texto, extra_body=extra, stream=True):
            if ev.type == "response.completed": resp = ev.response
    elif modo == "bg":
        from agente.execucao import _criar
        resp = _criar(oc, "extrator", conversation=conv.id, input=texto, extra_body=extra)
    else:
        resp = oc.responses.create(conversation=conv.id, input=texto, extra_body=extra)
    f = FuncoesCaso(); c = [o for o in resp.output if o.type == "function_call"]
    f.chamar(c[0].name, json.loads(c[0].arguments)) if c else None
    print(f"OK ({modo}) em {time.time()-t0:.0f}s | saída {resp.usage.output_tokens} tokens | disciplinas registradas: {len(f.disciplinas or [])}")
except Exception as e:
    print(f"FALHOU ({modo}) após {time.time()-t0:.0f}s:", type(e).__name__, str(e)[:150])
import collections
nomes = [d.nome for d in (f.disciplinas or [])]
ent = [l.split(" | ")[0] for l in linhas[1:]]
print("entrada únicos:", len(set(ent)), "| saída:", len(nomes), "| saída únicos:", len(set(nomes)))
print("na saída e NÃO na entrada:", [n for n in nomes if n not in ent][:8])
print("repetidos na saída:", [n for n, c in collections.Counter(nomes).items() if c > 1][:8])
print("entradas ausentes na saída:", [n for n in ent if n not in nomes][:8])
