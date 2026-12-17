# MVP – Agente de Aproveitamento de Estudos

Agente multi-agente (Azure AI Foundry + Document Intelligence + AI Search) que lê o histórico e os conteúdos
programáticos de um aluno, compara com o PPC vigente do curso de destino e gera uma **análise técnica em texto**
(grupos A/B/C, regras R1–R5, controle de 2/3 e tabela-resumo). A decisão final é sempre da coordenação.

- Plano e decisões: `docs/plano-desenvolvimento.md`
- Especificação: `aproveitamento-estudos-mvp.md`
- Rodar local: `rodar_local.ps1` (modo simulado com `-Fake`); configuração em `.env` (modelo em `.env.example`)

## Fluxo de contribuição

Uma branch por feature (`feat/...`, `fix/...`, `docs/...`, `test/...`), sempre a partir da `main` atualizada,
e entrega por Pull Request para a `main`. Não há commit direto na `main`.
