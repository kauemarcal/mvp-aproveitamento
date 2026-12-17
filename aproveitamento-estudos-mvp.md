# Agente de Aproveitamento de Estudos: Documentação do MVP

> Versão: 0.2 (rascunho) · Data: 2026-12-15 · Status: em definição

---

## 1. Visão geral

O coordenador informa **nome** e **RA** do aluno e envia os **documentos acadêmicos** de origem (histórico escolar, programas de disciplinas, declarações). O agente compara cada disciplina de origem com o **PPC (Projeto Pedagógico do Curso)** da nossa instituição, que fica na **base de conhecimento**, e gera uma **proposta de aproveitamento** com justificativa e referência ao trecho do PPC que embasa cada decisão.

O PPC é a fonte de verdade. O agente não aproveita nada por conta própria: ele sugere, cita e o coordenador decide.

### Princípios

1. **PPC como única referência normativa.** Toda sugestão precisa citar um trecho do PPC. Sem citação válida, o item vai para "Requer análise".
2. **Decisão humana obrigatória.** Nenhuma disciplina é aproveitada sem aprovação explícita do coordenador.
3. **Rastreabilidade.** Cada caso registra a versão do PPC, os documentos usados, as sugestões do agente e as decisões humanas.
4. **Fluxo previsível.** O backend conduz o caso por uma máquina de estados explícita. Os agentes do Foundry executam apenas as etapas de linguagem (extração e comparação), não decidem a sequência do processo.

---

## 2. Escopo do MVP

### Dentro do escopo

- Cadastro do caso com nome, RA e upload de documentos (PDF, DOCX, imagens).
- Extração de disciplinas de origem: nome, código, carga horária, nota ou conceito e, quando existir, a ementa.
- Ingestão e indexação do PPC na base de conhecimento.
- Comparação disciplina a disciplina, com resultado em um dos status da seção 7.
- Revisão humana com aprovar, alterar ou rejeitar por item.
- Geração de relatório de aproveitamento (Markdown e DOCX).
- Trilha de auditoria de cada caso.

### Fora do escopo (MVP)

- Integração com o sistema acadêmico (o MVP recebe arquivos).
- Comunicação automática com o aluno.
- Recurso do aluno e fluxo de contestação.
- Aproveitamento em múltiplos cursos simultaneamente (um PPC por caso).
- Interface avançada: o MVP usa uma tela simples de revisão.

---

## 3. Stack tecnológica

| Camada | Tecnologia | Observação |
|---|---|---|
| Linguagem | Python 3.12 | |
| API | FastAPI + Pydantic v2 | Contratos tipados |
| Interface (MVP) | Streamlit | Substituível por React depois |
| Agentes | **Microsoft Foundry Agent Service** | Agentes definidos, versionados e executados via SDK |
| SDK de agentes | `azure-ai-projects` | Criação de agentes, threads, mensagens e execuções |
| Modelos | Microsoft Foundry (deployments Azure OpenAI) | Chat para extração e comparação; embeddings para o PPC |
| Busca (base do PPC) | Azure AI Search | Conectado ao agente comparador como ferramenta; busca híbrida com semantic ranker |
| Leitura de documentos | Azure AI Document Intelligence | PDFs digitais e escaneados |
| Arquivos | Azure Blob Storage | |
| Máquina de estados do caso | Código Python próprio | Status e transições no PostgreSQL |
| Banco de dados | PostgreSQL (prod) / SQLite (dev) | Casos, status, decisões e auditoria |
| Segredos e identidade | Azure Key Vault + Managed Identity (`DefaultAzureCredential`) | Sem chaves no código |
| Observabilidade | Application Insights + OpenTelemetry | Tracing das execuções dos agentes e das transições de estado |
| Avaliação | Azure AI Evaluation SDK | Groundedness e relevância |
| Testes | pytest | |
| Deploy | Docker + Azure Container Apps | |

### Por que Foundry Agent Service

- **Agentes gerenciados no Microsoft Foundry**, com definição, versão, threads (histórico) e execuções no próprio serviço.
- **Integração nativa com Azure AI Search** como ferramenta do agente comparador, sem código próprio de recuperação.
- **Pausa para revisão humana** via chamadas de função: a execução fica em `requires_action` até o backend enviar a saída da ferramenta.
- **Governança e tracing** no Foundry, junto com as avaliações e o controle de acesso.
- **Código gerenciado:** agentes são criados e atualizados pelo SDK, com definições versionadas no repositório.

### O que fica no nosso backend

O Foundry Agent Service não conduz o caso. Ficam no nosso código:

- A máquina de estados do caso (status e transições).
- As regras determinísticas do PPC.
- A validação de citações.
- A revisão humana (API e persistência das decisões).
- O relatório e a auditoria.

Essa separação mantém o fluxo auditável e independente do serviço de agentes.

**Requisito a confirmar:** disponibilidade do Foundry Agent Service e dos recursos usados (função, Azure AI Search como ferramenta) na região Brazil South, para atender a seção 12.

---

## 4. Arquitetura

```
┌──────────────┐     ┌──────────────────────────────────────────────┐
│ Streamlit    │────▶│ FastAPI                                      │
│ (coordenador)│◀────│  /casos  /decisoes  /relatorio               │
└──────────────┘     └───────────────┬──────────────────────────────┘
                                     │
                     ┌───────────────▼──────────────────────────────┐
                     │ Backend: máquina de estados do caso           │
                     │  INTAKE → EXTRAINDO → COMPARANDO →            │
                     │  AGUARDANDO_REVISAO → RELATORIO → CONCLUIDO   │
                     │  (regras, validação de citações, auditoria)   │
                     └──┬──────────────┬──────────────┬─────────────┘
                        │              │              │
             ┌──────────▼───────────┐  │  ┌───────────▼─────────────┐
             │ Foundry Agent Service│  │  │ Document Intelligence    │
             │  • Agente Extrator   │  │  │ (leitura de PDFs)        │
             │  • Agente Comparador │  │  └──────────────────────────┘
             │    └─ ferramenta ────┼──┼──▶ Azure AI Search (base do PPC)
             │       de busca       │  │
             └──────────┬───────────┘  │
                        │              │
             ┌──────────▼──────────────▼─────────────────────────────┐
             │ PostgreSQL (casos, status, decisões, auditoria)        │
             └───────────────────────────────────────────────────────┘
```

---

## 5. Agentes e fluxo do caso

### 5.1 Agentes no Foundry

| Agente | Tipo | Ferramentas | Responsabilidade |
|---|---|---|---|
| **Extrator** | LLM no Foundry | Funções de código (ex.: `registrar_disciplinas`) | Recebe o texto extraído pelo Document Intelligence e devolve `DisciplinaOrigem[]`. Campos incertos viram pendências. |
| **Comparador** | LLM no Foundry | Busca no Azure AI Search (índice do PPC); função `registrar_proposta` | Compara cada disciplina de origem com o PPC, segundo a rubrica (seção 8), e registra a proposta com as citações. |

Os agentes não têm permissão para decidir. A função `registrar_proposta` só grava a sugestão no backend.

### 5.2 Máquina de estados do caso (backend)

| Estado | Quem executa | Próxima transição |
|---|---|---|
| `INTAKE` | Código | Valida nome, RA (formato) e arquivos (tipo e tamanho). Cria o caso. |
| `EXTRAINDO` | Document Intelligence + agente Extrator | Ao registrar as disciplinas, vai para `COMPARANDO`. |
| `COMPARANDO` | Código (regras) + agente Comparador | Aplica regras determinísticas, valida citações e vai para `AGUARDANDO_REVISAO`. |
| `AGUARDANDO_REVISAO` | Coordenador (via API) | Só avança quando todos os itens têm decisão. |
| `RELATORIO` | Código + template | Gera o relatório em Markdown e DOCX. |
| `CONCLUIDO` | Código | Grava o fechamento da auditoria. |

Cada transição é gravada no PostgreSQL, com data, identidade de quem disparou e versões de PPC, modelo e prompt.

### 5.3 Ciclo de uma comparação

1. O backend cria uma **thread** no Foundry para o caso.
2. Para cada disciplina de origem, envia uma mensagem com a disciplina e as regras já aplicadas.
3. Inicia uma **execução** do agente Comparador.
4. O agente chama a ferramenta de busca no Azure AI Search e, depois, a função `registrar_proposta`.
5. A execução entra em `requires_action` quando o agente chama uma função nossa. O backend processa a chamada, grava a proposta e devolve a saída da ferramenta.
6. Ao terminar, o backend valida as citações (seção 8) e registra o item como proposta pendente de decisão.

### 5.4 Revisão humana com `requires_action`

- A revisão não fica dentro da execução do agente. O caso fica em `AGUARDANDO_REVISAO` no nosso banco, e a fonte de verdade é o PostgreSQL.
- As decisões chegam pela API (`POST /casos/{id}/decisoes`). Quando o caso está completo, o backend avança para `RELATORIO`.
- Se o agente precisar de uma informação do coordenador durante a comparação, a função correspondente devolve uma pendência e a execução aguarda a resposta pela API.

---

## 6. Agentes via SDK

### 6.1 Criação e atualização dos agentes

As definições dos agentes ficam no repositório (modelo, prompt e ferramentas), e um script de provisionamento as sincroniza com o Foundry.

```python
# agente/provisionar.py
from azure.identity import DefaultAzureCredential
from azure.ai.projects import AIProjectClient

client = AIProjectClient(
    endpoint=settings.AZURE_AI_PROJECT_ENDPOINT,
    credential=DefaultAzureCredential(),
)

agente_comparador = client.agents.create_agent(
    model=settings.AZURE_OPENAI_DEPLOYMENT_COMPARADOR,
    name="comparador-aproveitamento",
    instructions=carregar_prompt("comparador"),
    tools=[...],   # ferramenta de busca do Azure AI Search + função registrar_proposta
)
```

Os IDs dos agentes são guardados na configuração e a versão do prompt é registrada em cada caso.

### 6.2 Execução por caso

```python
# agente/execucao.py
thread = client.agents.threads.create()

client.agents.messages.create(thread_id=thread.id, role="user", content=payload)

run = client.agents.runs.create(thread_id=thread.id, agent_id=settings.AGENTE_COMPARADOR_ID)

while run.status in ("queued", "in_progress", "requires_action"):
    if run.status == "requires_action":
        saidas = processar_chamadas_de_funcao(run.required_action)   # grava no backend
        run = client.agents.runs.submit_tool_outputs(thread_id=thread.id, run_id=run.id, tool_outputs=saidas)
    else:
        run = client.agents.runs.get(thread_id=thread.id, run_id=run.id)
```

O laço acima é um esboço. Os nomes dos métodos e os formatos de `required_action` devem ser validados na versão do SDK instalada.

---

## 7. Base de conhecimento: PPC

### 7.1 Entrada

- Arquivo oficial do PPC (DOCX ou PDF), com **versão identificada** (ano e número da revisão).
- Cada caso registra a versão usada. Se o PPC mudar, casos antigos continuam referenciando a versão original.

### 7.2 Chunking

O PPC é dividido por estrutura, não por tamanho fixo:

| Tipo de chunk | Conteúdo | Metadados |
|---|---|---|
| `disciplina` | Ementa, objetivos, carga horária, período, pré-requisitos | `codigo`, `nome`, `periodo`, `carga_horaria`, `pagina` |
| `regra_aproveitamento` | Seção do PPC que trata de aproveitamento ou equivalência de estudos | `secao`, `pagina` |
| `matriz` | Grade curricular geral | `pagina` |
| `geral` | Perfil do curso, carga total, requisitos de integralização | `secao`, `pagina` |

Todos os chunks têm `chunk_id` estável e `ppc_versao`.

### 7.3 Índice no Azure AI Search

Campos principais: `id`, `conteudo`, `embedding` (vetor), `tipo`, `codigo`, `nome`, `secao`, `pagina`, `ppc_versao`.

Consulta: busca híbrida (texto + vetor) com semantic ranker, filtrada por `ppc_versao` e `tipo`. O agente Comparador acessa esse índice pela ferramenta de busca, e o filtro de `ppc_versao` é definido pelo backend, não pelo modelo.

### 7.4 Premissas a confirmar

- O PPC contém a matriz e as ementas em formato extraível.
- Se o PPC tiver uma seção formal de aproveitamento, ela será usada como regra. Caso contrário, os critérios vêm de `config/regras.yaml`, definidos pela coordenação, e isso fica registrado como pendência.

---

## 8. Status de aproveitamento

| Status | Critério |
|---|---|
| **Aproveitável** | Conteúdo equivalente, carga horária e nota atendidas, citação válida do PPC |
| **Aproveitável com complementação** | Conteúdo parcialmente equivalente ou carga horária menor que o mínimo |
| **Não aproveitável** | Conteúdo sem correspondência no PPC |
| **Requer análise** | Sem ementa de origem, baixa confiança, citação inválida ou regra ambígua |

Os limiares (por exemplo, percentual mínimo de carga horária e nota mínima) ficam em `config/regras.yaml` e precisam ser validados com a coordenação.

---

## 9. Rubrica de comparação

O Agente Comparador avalia cada par disciplina de origem × disciplina do PPC com os critérios abaixo:

1. **Objetivos:** a disciplina de origem busca as mesmas competências?
2. **Conteúdo:** os tópicos da ementa se sobrepõem? Em que proporção?
3. **Carga horária:** atende o mínimo definido nas regras?
4. **Nível:** é compatível com o nível do curso (graduação, pós)?

### Regras para o prompt

- Usar **somente** o contexto recuperado pela ferramenta de busca e a ementa de origem. Não usar conhecimento externo sobre a disciplina.
- Toda afirmação de equivalência precisa de **citação** (ID do chunk e trecho curto).
- Se faltar informação, responder "Requer análise". Não inferir conteúdo.
- Responder em português do Brasil, no schema definido.
- O agente **sugere**. Não usa frases de decisão como "aprovado".

### Saída (schema)

A proposta é enviada pela função `registrar_proposta`, cujo argumento segue este schema:

```python
class Citacao(BaseModel):
    chunk_id: str
    trecho: str          # no máximo 25 palavras, copiadas do contexto

class ItemProposta(BaseModel):
    disciplina_origem_id: str
    disciplina_ppc_codigo: str | None
    status: Literal["aproveitavel", "com_complementacao", "nao_aproveitavel", "requer_analise"]
    confianca: float     # 0 a 1
    justificativa: str
    citacoes: list[Citacao]
```

O backend valida o schema e as citações antes de gravar a proposta. Se a validação falhar, a proposta é gravada como `requer_analise`.

---

## 10. Modelos de dados principais

```python
class DisciplinaOrigem(BaseModel):
    id: str
    nome: str
    codigo: str | None
    carga_horaria: int | None
    nota_ou_conceito: str | None
    ementa: str | None
    instituicao: str
    documento_origem: str   # arquivo e página
    confianca_extracao: float

class DisciplinaPPC(BaseModel):
    codigo: str
    nome: str
    carga_horaria: int
    periodo: int | None
    ementa: str
    ppc_versao: str
    pagina: int

class Caso(BaseModel):
    id: str
    nome: str
    ra_mascarado: str
    ppc_versao: str
    thread_id: str          # thread do Foundry Agent Service
    estado: str             # ver seção 5.2
    criado_em: datetime
    propostas: list[ItemProposta]
    decisoes: list[Decisao]

class Decisao(BaseModel):
    item_id: str
    acao: Literal["aceitar", "alterar", "rejeitar"]
    status_final: str
    justificativa: str | None
    decidido_por: str       # identidade vinda do Entra ID
    decidido_em: datetime
```

---

## 11. API

| Método | Rota | Função |
|---|---|---|
| `POST` | `/casos` | Cria o caso com nome, RA e arquivos. Inicia o processamento. Retorna `caso_id`. |
| `GET` | `/casos/{id}` | Estado do caso e pendências. |
| `GET` | `/casos/{id}/propostas` | Lista de propostas com status, justificativa e citações. |
| `POST` | `/casos/{id}/decisoes` | Registra as decisões humanas. Quando o caso está completo, avança para o relatório. |
| `POST` | `/casos/{id}/relatorio` | Gera o relatório (se o caso estiver decidido). |
| `GET` | `/casos/{id}/relatorio.docx` | Baixa o relatório. |

---

## 12. Interface do MVP (revisão)

Tela única por caso:

- **Cabeçalho:** nome, RA mascarado, versão do PPC e estado do caso.
- **Pendências:** itens que a extração não conseguiu ler, com campo para correção.
- **Tabela de propostas:** disciplina de origem, disciplina sugerida do PPC, status, confiança.
- **Detalhe do item:** justificativa, citações com trecho e página do PPC, regras atendidas e falhas.
- **Ações por item:** Aceitar, Alterar status, Rejeitar, com justificativa opcional.
- **Botão "Concluir revisão"**: só habilitado quando todos os itens têm decisão.

---

## 13. Segurança e LGPD

- **Dados pessoais:** nome, RA e histórico. A base legal para o tratamento precisa ser confirmada com o jurídico.
- **Região:** Brazil South para todos os recursos Azure, incluindo o projeto do Foundry Agent Service. Confirmar a disponibilidade.
- **Identidade:** Managed Identity em produção. Nenhuma chave no código ou no repositório.
- **Logs:** RA sempre mascarado (ex.: `***4521`). Nomes e textos de documentos não entram em logs de nível INFO.
- **Dados em modelos:** usar os deployments do Foundry sob os termos da Microsoft para dados de clientes. Confirmar o uso antes do piloto.
- **Threads:** o histórico de cada caso fica no Foundry. Definir a retenção das threads e apagá-las junto com os arquivos ao fim do prazo de guarda.
- **Retenção:** definir o prazo de guarda dos casos e dos arquivos. Ao fim do prazo, apagar arquivos e threads e manter apenas a decisão e a trilha de auditoria.
- **Revisão de decisões:** a decisão final é humana e registrada com identidade de quem decidiu. Isso atende ao direito de revisão de decisões automatizadas (LGPD, art. 20).
- **Upload:** validar tipo de arquivo e tamanho; rejeitar arquivos fora da lista permitida.

---

## 14. Avaliação

### Conjunto de teste

- 20 a 30 casos históricos já decididos pela coordenação.
- Para cada caso: documentos, RA mascarado, PPC da época e decisões de referência.

### Métricas

| Métrica | Como medir | Meta sugerida (MVP) |
|---|---|---|
| Concordância de status | % de itens em que o status sugerido bate com a decisão humana | ≥ 80% (validar com a coordenação) |
| Validade das citações | % de citações que existem no contexto e sustentam a justificativa | 100% (validação automática) |
| Groundedness | Azure AI Evaluation SDK, sobre justificativas | Acompanhar a tendência |
| Taxa de "Requer análise" | % de itens nesse status | Acompanhar; alta taxa indica problema de extração ou de PPC |
| Tempo por caso | Do upload até a proposta | Acompanhar |

Os testes rodam em CI a cada mudança de prompt, de modelo, de definição de agente ou de chunking.

---

## 15. Estrutura do repositório

```
aproveitamento-estudos/
├─ app/
│  ├─ api/                    # FastAPI: rotas e schemas
│  ├─ ui/                     # Streamlit: tela de revisão
│  └─ main.py
├─ agente/
│  ├─ provisionar.py          # cria/atualiza agentes no Foundry via SDK
│  ├─ execucao.py             # threads, mensagens, runs e requires_action
│  ├─ funcoes.py              # funções chamadas pelos agentes (registrar_proposta, registrar_disciplinas)
│  └─ prompts/                # prompts versionados (YAML + Jinja)
├─ workflow/
│  ├─ estados.py              # enum e transições da máquina de estados do caso
│  ├─ etapas/                 # um arquivo por etapa: intake, extracao, comparacao, revisao, relatorio, auditoria
│  └─ validacao.py            # validação de schema e de citações
├─ conhecimento/
│  ├─ ingestao_ppc.py         # parser e chunking do PPC
│  ├─ indice.py               # criação e atualização do índice no AI Search
│  └─ busca.py                # consulta híbrida com filtros (usada pela ferramenta do agente)
├─ packages/
│  ├─ llm/foundry.py          # cliente do projeto do Foundry e embeddings
│  ├─ dominio/                # modelos Pydantic
│  └─ regras/                 # regras determinísticas
├─ config/
│  ├─ regras.yaml             # limiares e critérios de aproveitamento
│  └─ settings.py             # variáveis de ambiente (pydantic-settings)
├─ persistencia/              # repositórios e migrações (SQLAlchemy/Alembic)
├─ avaliacao/
│  ├─ casos_dourados/         # casos históricos anonimizados
│  └─ rodar_avaliacao.py
├─ tests/
├─ infra/                     # Bicep ou Terraform
├─ docs/                      # este documento e ADRs
├─ Dockerfile
├─ pyproject.toml
└─ .github/workflows/         # CI: testes e avaliação; CD: deploy com aprovação
```

---

## 16. Configuração (variáveis de ambiente)

| Variável | Uso |
|---|---|
| `AZURE_AI_PROJECT_ENDPOINT` | Projeto do Foundry Agent Service |
| `AGENTE_EXTRATOR_ID` | ID do agente Extrator (gerado pelo provisionamento) |
| `AGENTE_COMPARADOR_ID` | ID do agente Comparador (gerado pelo provisionamento) |
| `AZURE_OPENAI_DEPLOYMENT_EXTRATOR` | Deployment de chat usado pelo agente Extrator |
| `AZURE_OPENAI_DEPLOYMENT_COMPARADOR` | Deployment de chat usado pelo agente Comparador |
| `AZURE_OPENAI_DEPLOYMENT_EMBEDDING` | Deployment de embeddings |
| `AZURE_SEARCH_ENDPOINT` / `AZURE_SEARCH_INDEX_PPC` | Índice do PPC (usado pela ferramenta do agente) |
| `AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT` | Leitura de documentos |
| `AZURE_STORAGE_ACCOUNT_URL` | Container de arquivos |
| `DATABASE_URL` | PostgreSQL (prod) ou SQLite (dev) |
| `APPLICATIONINSIGHTS_CONNECTION_STRING` | Telemetria |
| `PPC_VERSAO_ATIVA` | Versão do PPC usada em novos casos |

Autenticação: `DefaultAzureCredential` em todos os serviços.

---

## 17. Critérios de aceite do MVP

- [ ] Coordenador cria um caso com nome, RA e documentos, e recebe a proposta sem intervenção técnica.
- [ ] Cada item da proposta tem status, justificativa e pelo menos uma citação válida do PPC.
- [ ] Citação sem correspondência no contexto recuperado é rebaixada automaticamente para "Requer análise".
- [ ] Nenhum item é aproveitado sem decisão humana.
- [ ] Relatório DOCX gerado com as decisões, a versão do PPC e a identificação de quem decidiu.
- [ ] Trilha de auditoria completa por caso, incluindo transições de estado e IDs das execuções do Foundry.
- [ ] RA mascarado nos logs.
- [ ] Avaliação no conjunto de teste atinge a meta de concordância definida na seção 14.
- [ ] Deploy em Container Apps com Managed Identity, sem segredos no código.

---

## 18. Roadmap sugerido

| Etapa | Entregas |
|---|---|
| **Semana 1–2: fundação** | Repositório, configuração, projeto no Foundry, provisionamento dos agentes via SDK, modelo de dados, CI |
| **Semana 3: conhecimento** | Parser e chunking do PPC, índice no AI Search, ferramenta de busca conectada ao agente Comparador |
| **Semana 4: extração** | Agente Extrator, leitura de históricos reais, pendências, métricas de extração |
| **Semana 5: comparação** | Agente Comparador com `requires_action`, regras determinísticas, validação de citações, avaliação inicial |
| **Semana 6: revisão e relatório** | Máquina de estados completa, tela de revisão, relatório DOCX, auditoria |
| **Semana 7: piloto** | Uso com a coordenação em casos reais, ajustes de prompt e regras |

Os prazos são estimativas e dependem da qualidade do PPC, dos documentos de origem e da disponibilidade dos recursos do Foundry Agent Service na região.

---

## 19. Decisões de arquitetura (resumo)

| Decisão | Escolha | Motivo |
|---|---|---|
| Agentes | Foundry Agent Service | Agentes gerenciados no Microsoft Foundry, com SDK, tracing e integração com AI Search |
| SDK | `azure-ai-projects` | Criação e execução de agentes por código, versionada no repositório |
| Condução do caso | Máquina de estados no backend | Regras, revisão humana e auditoria sob nosso controle |
| Revisão humana | Estado `AGUARDANDO_REVISAO` no PostgreSQL + `requires_action` para chamadas de função | Fonte de verdade no nosso banco, independente do serviço de agentes |
| Modelos | Microsoft Foundry | Requisito do projeto; governança e observabilidade Microsoft |
| Base do PPC | Azure AI Search, como ferramenta do agente | Busca híbrida com filtro por versão controlado pelo backend |
| Decisão | Sempre humana | Requisito acadêmico e LGPD |
| Interface MVP | Streamlit | Entrega rápida; trocável depois |

Histórico: a versão 0.1 usava LangGraph para orquestração. A troca foi feita para usar o Foundry Agent Service como plataforma de agentes.

---

## 20. Riscos

| Risco | Mitigação |
|---|---|
| Ementas de origem ausentes ou incompletas | Status "Requer análise" e pendência para o coordenador |
| Leitura ruim de documentos escaneados | Document Intelligence + correção manual de pendências |
| Equivalência inventada pelo modelo | Citações obrigatórias, validação automática e revisão humana |
| PPC desatualizado ou ambíguo | Versão registrada em cada caso; regras em `regras.yaml` |
| Mudança de modelo ou de definição de agente altera resultados | Avaliação em CI antes de publicar a nova versão |
| Recursos do Foundry Agent Service indisponíveis na região ou mudanças na API do SDK | Validar na fase 0; manter o acesso aos modelos isolado em `packages/llm/` |
| Custo de tokens | Recuperação filtrada, cache de embeddings e limite de tamanho por documento |

---

## 21. Questões em aberto

1. O PPC tem uma seção formal de aproveitamento de estudos? Se sim, onde fica e como é estruturada?
2. Quais são os limiares oficiais de carga horária e nota?
3. Qual é o formato do RA e quais instituições de origem são reconhecidas?
4. Qual a base legal e o prazo de retenção dos dados e das threads?
5. Quantos casos por mês são esperados no piloto?
6. A coordenação aceita a meta de 80% de concordância como critério inicial?
7. O Foundry Agent Service e a ferramenta de Azure AI Search estão disponíveis na região Brazil South para o projeto?

---

## Glossário

- **PPC:** Projeto Pedagógico do Curso. Documento oficial que define a matriz, as ementas e as regras do curso.
- **Aproveitamento de estudos:** reconhecimento de disciplinas cursadas em outra instituição ou curso.
- **Citação:** referência a um trecho específico do PPC que sustenta uma sugestão.
- **Thread:** histórico de uma conversa com um agente no Foundry. Cada caso usa uma thread.
- **`requires_action`:** estado da execução de um agente que aguarda a saída de uma função chamada por ele.
- **Human-in-the-loop:** etapa em que o processo espera uma decisão humana antes de continuar.
