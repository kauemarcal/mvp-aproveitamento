"""Extrai o histórico sintético (30 disciplinas) e mostra os campos extraídos, para comparar modos."""
import pathlib, re, sys, collections
from workflow.foundry import ExtratorFoundry
from config.settings import settings
settings.extrator_blocos = int(sys.argv[1]) if len(sys.argv) > 1 else 3
ds = sorted(pathlib.Path("pedagogia/disciplinas").rglob("disciplina.md"))[:30]
l, e = ["FACULDADE EXEMPLO - HISTÓRICO ESCOLAR - Aluna: Ana Teste"], ["EMENTAS"]
for i, p in enumerate(ds):
    t = p.read_text(encoding="utf-8"); nome = t.splitlines()[0][2:]
    em = re.search(r"## Ementa.*?\n\n(.+?)\n\n", t, re.S); em = em.group(1) if em else ""
    l.append(f"{nome} | {60+i%4*10} horas | Nota {6+i%4:.1f} | Aprovado | {2020+i%6}/{1+i%2}"); e.append(f"{nome}: {em}")
r = ExtratorFoundry().extrair({"historico.txt": "\n".join(l + e)})
print(len(r), collections.Counter((d.situacao, d.carga_horaria is not None, d.ano_conclusao is not None, bool(d.ementa)) for d in r))
for d in r[:3]: print(d.model_dump(exclude={"ementa"}), len(d.ementa or ""))
