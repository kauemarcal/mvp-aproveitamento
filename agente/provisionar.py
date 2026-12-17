"""Cria/atualiza os agentes no Foundry (uma nova versão a cada execução).
Uso: python -m agente.provisionar"""
from azure.ai.projects.models import FunctionTool, PromptAgentDefinition, Reasoning

from agente import funcoes
from agente.prompts import comparador, extrator
from config.settings import settings
from packages.llm.foundry import projeto

AGENTES = {
    "extrator": (settings.agente_extrator_nome, lambda: settings.azure_openai_deployment_extrator,
                 extrator.PROMPT, funcoes.TOOLS_EXTRATOR, lambda: settings.esforco_raciocinio_extrator),
    "comparador": (settings.agente_comparador_nome, lambda: settings.azure_openai_deployment_comparador,
                   comparador.PROMPT, funcoes.TOOLS_COMPARADOR, lambda: settings.esforco_raciocinio_comparador),
}


def provisionar() -> dict[str, str]:
    cli = projeto()
    versoes = {}
    for chave, (nome, deployment, prompt, tools, esforco) in AGENTES.items():
        definicao = PromptAgentDefinition(
            model=deployment(), instructions=prompt,
            tools=[FunctionTool(name=t["name"], description=t["description"], parameters=t["parameters"], strict=False)
                   for t in tools],
            **({"reasoning": Reasoning(effort=esforco())} if esforco() else {}))
        v = cli.agents.create_version(agent_name=nome, definition=definicao,
                                      description=f"Aproveitamento de estudos - {chave}")
        versoes[nome] = str(getattr(v, "version", "?"))
        print(f"{nome}: versão {versoes[nome]}")
    return versoes


if __name__ == "__main__":
    provisionar()
