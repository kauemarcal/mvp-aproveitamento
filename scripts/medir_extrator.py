import json, time
from agente.funcoes import FuncoesCaso
from config.settings import settings
from packages.llm.foundry import cliente_openai
HIST = open("scripts/smoke_real.py", encoding="utf-8").read().split('HIST = """')[1].split('"""')[0]
oc = cliente_openai().with_options(max_retries=0, timeout=900)
extra = {"agent_reference": {"name": settings.agente_extrator_nome, "type": "agent_reference"}}
conv = oc.conversations.create(); f = FuncoesCaso(); t = time.time()
resp = oc.responses.create(conversation=conv.id, input=HIST, extra_body=extra)
for n in (1, 2, 3):
    u = resp.usage
    print(f"rodada {n}: {time.time()-t:5.1f}s | entrada {u.input_tokens} | saída {u.output_tokens} | raciocínio {u.output_tokens_details.reasoning_tokens} | tipos {[o.type for o in resp.output]}")
    calls = [o for o in resp.output if o.type == "function_call"]
    if not calls: break
    outs = [{"type": "function_call_output", "call_id": c.call_id, "output": json.dumps(f.chamar(c.name, json.loads(c.arguments)))} for c in calls]
    t = time.time(); resp = oc.responses.create(conversation=conv.id, input=outs, extra_body=extra)
