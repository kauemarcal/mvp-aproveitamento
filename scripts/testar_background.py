import time
from config.settings import settings
from packages.llm.foundry import cliente_openai
HIST = open("scripts/smoke_real.py", encoding="utf-8").read().split('HIST = """')[1].split('"""')[0]
oc = cliente_openai().with_options(max_retries=0, timeout=60)
extra = {"agent_reference": {"name": settings.agente_extrator_nome, "type": "agent_reference"}}
conv = oc.conversations.create(); t0 = time.time()
try:
    r = oc.responses.create(conversation=conv.id, input=HIST, extra_body=extra, background=True)
    print(f"POST voltou em {time.time()-t0:.1f}s | status={r.status} | id={r.id[:18]}...")
    while r.status in ("queued", "in_progress"):
        time.sleep(3); r = oc.responses.retrieve(r.id)
        print(f"  +{time.time()-t0:4.0f}s status={r.status}")
    print("final:", r.status, [o.type for o in r.output])
except Exception as e:
    print("FALHOU:", type(e).__name__, str(getattr(e, 'body', e))[:300])
