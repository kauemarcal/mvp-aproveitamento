# Plano de desenvolvimento: Agente de Aproveitamento de Estudos (MVP)

Base: `aproveitamento-estudos-mvp.md` v0.2. Este plano divide o trabalho em fases. Cada fase tem entregas, critério de pronto e o que depende de credenciais ou decisões externas.

## Estratégia

1. **Núcleo local primeiro.** Domínio, máquina de estados, regras determinísticas, validação de citações, persistência, API e relatório não dependem de Azure. Constroem-se e testam-se sem credenciais.
2. **Azure atrás de interfaces.** Cada serviço (Document Intelligence, AI Search, Foundry Agents, Blob) fica atrás de uma interface (`Protocol`) com uma implementação Azure e uma implementação fake/local. O MVP roda de ponta a ponta em modo `fake`, e troca-se para Azure por configuração (`MODO_SERVICOS=fake|azure`).
3. **Só PPC como fonte normativa.** Citação sem correspondência no contexto recuperado rebaixa o item para `requer_analise` (critério de aceite).

## Fases

| Fase | Conteúdo | Credenciais necessárias | Estado |
|---|---|---|---|
| 0. Fundação | Repo, `pyproject`, settings, modelos de domínio, enum de estados e transições, `regras.yaml`, persistência SQLAlchemy (SQLite), testes | Nenhuma | Feita |
| 1. Núcleo do fluxo | Regras determinísticas, validação de schema e de citações, etapas do workflow com serviços fake, auditoria, API FastAPI (`/casos`, `/propostas`, `/decisoes`, `/relatorio`) | Nenhuma | Feita (modo fake) |
| 2. Relatório | Relatório Markdown e DOCX (`python-docx`) com versão do PPC e identidade de quem decidiu | Nenhuma | Feita |
| 3. Tela de revisão | Streamlit conforme seção 12 | Nenhuma | Feita (sem teste automatizado) |
| 4. Foundry | `provisionar.py`, `execucao.py` (threads, runs, `requires_action`), agentes Extrator e Comparador | **Endpoint do projeto Foundry, deployments de chat e embedding** | Feita e testada com os modelos reais |
| 5. Conhecimento (PPC) | Parser e chunking do PPC, índice no AI Search, ferramenta de busca no agente | **AI Search (endpoint), arquivo do PPC com versão** | Parcial: `conhecimento/busca.py` escrito, sem teste. Falta endpoint correto e o PPC |
| 6. Extração real | Document Intelligence + agente Extrator, pendências | **Endpoint do Document Intelligence, Blob Storage** | Leitor Document Intelligence feito e testado. Blob não usado (arquivos processados em memória) |
| 7. Avaliação | Casos dourados, concordância, validade de citações, Azure AI Evaluation | **Casos históricos anonimizados** | |
| 8. Observabilidade e deploy | OpenTelemetry/App Insights, Dockerfile, Bicep, CI/CD, Container Apps | **Subscription, resource group, App Insights** | |

## Decisões tomadas por padrão (reversíveis)

- Python 3.12+ (ambiente local tem 3.13).
- Autenticação por `DefaultAzureCredential`; em desenvolvimento, `az login`. Sem chaves no repositório.
- SQLite em dev, PostgreSQL via `DATABASE_URL`.
- Identidade do coordenador: header `X-Usuario` no MVP, a ser trocado por Entra ID.
- Pastas seguem a seção 15 do documento.

## Pendências externas (do doc, seção 21)

Seção formal de aproveitamento no PPC, limiares de carga horária e nota, formato do RA, base legal e retenção, região Brazil South para o Foundry Agent Service. Até lá, `config/regras.yaml` tem valores provisórios marcados como tal.

## Ordem em que vou pedir credenciais

1. Fase 4: endpoint do projeto Foundry e nomes dos deployments.
2. Fase 5: endpoint e índice do AI Search, e o arquivo do PPC.
3. Fase 6: Document Intelligence e Storage.
4. Fase 8: dados de deploy.

## Desvios do documento original (por causa do SDK instalado)

- `azure-ai-projects` 2.x usa a API de agentes nova: agentes versionados por nome (`agents.create_version`) e execução via Responses API com `conversation`. Não há `threads/runs/requires_action`. O equivalente (conversa por caso, `function_call` respondido pelo backend) está em `agente/execucao.py`.
- A busca no PPC é uma função do agente (`buscar_ppc`) executada pelo backend, e não a ferramenta nativa do AI Search. Assim o backend fixa `ppc_versao` e `curso` e guarda os chunks recuperados para validar as citações.
- A comparação roda uma vez por caso (e não por disciplina), porque o prompt exige combinações de disciplinas e o controle de 2/3. Grupos A/B/C do prompt viram os status: A aproveitável, B não aproveitável, C requer análise.
- Data atual: ferramenta `obter_data_atual` e `verificar_prazo_10_anos`. O backend também reaplica R1, R2 e R3 por conta própria e prevalece sobre o agente.

## Base de conhecimento: Pedagogia (feito)

- `python -m conhecimento.montar_curso ppc/_PEDAGOGIA pedagogia Pedagogia 2025-2` gera a pasta `pedagogia/` a partir dos arquivos oficiais:
  `ppc-pedagogia.md`, `curso/` (resolução CEPE 017/2025 completa, matriz, equivalências, regras de aproveitamento), `disciplinas/etapa-N/<disciplina>/` (disciplina.md, plano-de-ensino.pdf, meta.json) e `manifesto.json`.
- 45 disciplinas (43 com plano de ensino 2026/1). CH semestral confere com os subtotais da matriz.
- O PPC **não tem seção formal de aproveitamento**; os critérios R1-R5 vêm do prompt e de `config/regras.yaml`.
- Próximo: `conhecimento/ingestao_ppc.py` (chunking por `manifesto.json`) e `indice.py` (índice `ppc` em `mvp-search-aproveitamento`).

## Estado da fase 5 (índice do PPC)

- `conhecimento/indice.py` e `conhecimento/ingestao_ppc.py` prontos: 290 chunks (211 resolução, 64 disciplinas, 8 regras, 7 matriz).
- Índice `ppc` criado em `mvp-search-aproveitamento`. Embeddings (3072 dim) funcionam pela rota do recurso (`packages/llm/foundry.py::cliente_embeddings`).
- **Bloqueio:** o upload retorna 403. A identidade do usuário precisa do papel *Search Index Data Contributor* no serviço de busca.
- Persistência do MVP: somente memória (`DATABASE_URL=sqlite:///:memory:`). Cosmos DB e Blob estão configurados no `.env`, mas desligados (`COSMOS_HABILITADO=false`, `BLOB_HABILITADO=false`).
