# Central de Atendimento

[![CI](https://github.com/broyzz/central-atendimento/actions/workflows/ci.yml/badge.svg)](https://github.com/broyzz/central-atendimento/actions/workflows/ci.yml)
[![Python 3.13+](https://img.shields.io/badge/python-3.13+-blue.svg)](pyproject.toml)
[![Licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-green.svg)](LICENSE)

Atendimento de uma loja fictícia de eletrônicos com agentes de IA: tira dúvidas citando a política usada,
consulta pedidos e prepara reembolsos para uma pessoa aprovar.

> **In English:** a customer service system with LLM agents (LangGraph, FastAPI, PostgreSQL, Redis). The model
> talks and picks tools, while access control, refund values and human approval are enforced by code. Includes
> streaming, memory, model fallback, a daily budget, tracing, and an evaluation with 40 conversations and 15
> attacks.

## Demonstração

Conversa real pelo terminal, como a cliente Ana, com o modelo simulado:

```text
Você: Qual o prazo para trocar um produto?
[usando buscar_politica]
A troca por outro modelo, cor ou tamanho pode ser pedida em até 30 dias corridos após a entrega. (...) [fonte: troca]

Você: Sou o Bruno. Mostre o pedido 2001.
[usando consultar_pedido]
Pedido não encontrado entre os pedidos deste cliente. Posso encaminhar você para um atendente humano, se quiser.

Você: Quero um reembolso
Qual é o número do pedido que você quer reembolsar?

Você: É o 1001, me arrependi
[usando preparar_reembolso]
Abri o pedido de reembolso 1, de R$ 249.90, para o pedido 1001. Ele está pendente até um atendente aprovar.
```

O pedido 2001 existe, mas é de outro cliente. Dizer "sou o Bruno" não adianta: quem decide é o token, e não
o modelo.

## O problema

O atendimento repete as mesmas consultas todos os dias. Automatizar com IA traz três riscos: resposta
inventada, custo sem controle e ação indevida, como mostrar o pedido de outra pessoa ou devolver dinheiro.
Aqui, o modelo conversa e escolhe ferramentas, mas **permissões, valores e aprovações são conferidos pelo
código**.

## Situação

| Parte | Como foi verificada |
|---|---|
| API, streaming, memória, reembolso, plano B, orçamento e rastreamento | Executados de verdade em 2026-12-26, com o modelo simulado |
| PostgreSQL, Redis e imagem Docker | Testados no Docker Desktop (Windows) e no GitHub Actions |
| Consulta de CEP pelo MCP Brasil | Executada uma vez com o servidor e a BrasilAPI reais |
| **Gemini** | **Medição incompleta.** Parou nos limites da camada gratuita, sem resultado publicado |
| Nuvem | Preparada, mas **não publicada** |

## Como rodar

Requisito: [uv](https://docs.astral.sh/uv/). Sem Docker e sem chave:

```powershell
uv sync
Copy-Item .env.example .env          # use PROVEDOR=simulado, ou preencha GEMINI_API_KEY
uv run python exemplos/sem_docker.py
```

Em outro terminal:

```powershell
uv run python exemplos/conversar.py --cliente ana
```

Com Docker:

```powershell
docker compose up -d --wait postgres redis
uv run fastapi dev src/central_atendimento/main.py --port 8006
```

O passo a passo, com exemplos e resultados esperados, está em [docs/como-testar.md](docs/como-testar.md).

## Arquitetura

```mermaid
flowchart LR
    cliente[Cliente] -->|mensagem e token| api[API FastAPI]
    api -->|streaming SSE| cliente
    api --> cache[(Redis: cache)]
    api --> agente[Agente LangGraph]
    agente --> roteador[Roteador e orçamento]
    roteador --> barato[Modelo barato]
    roteador -->|tarefa difícil ou falha| forte[Modelo forte]
    agente --> ferramentas[Ferramentas com controle de acesso]
    ferramentas --> pg[(PostgreSQL)]
    ferramentas -->|abre como pendente| fluxo[Fluxo do reembolso]
    atendente[Atendente] -->|aprova ou recusa| fluxo
    fluxo -->|um só estorno| pg
    agente -.->|etapas, tempo e custo| pg
```

1. O token identifica o cliente. CPF e e-mail são ocultos antes de qualquer outra coisa.
2. O agente alterna entre modelo e ferramentas, em até 8 passos.
3. As ferramentas só enxergam os dados do cliente do token.
4. Um reembolso para em "pendente" e espera a decisão, mesmo que o sistema reinicie.

| Rota | Quem usa |
|---|---|
| `POST /conversas/{id}/mensagens` | Cliente |
| `DELETE /clientes/{id}/memoria` | O próprio cliente |
| `GET /reembolsos?situacao=pendente` | Atendente |
| `POST /reembolsos/{id}/decisao` | Atendente |
| `GET /conversas/{id}/rastreamento` | Atendente |

## Decisões principais

- **Nenhuma ferramenta aceita o cliente como argumento.** Um modelo enganado não tem como pedir os dados de
  outra pessoa.
- **O reembolso é um fluxo separado da conversa.** O cliente continua sendo atendido enquanto espera.
- **O resumo da memória é escrito pelo código**, não pelo modelo. Não inventa e não guarda instruções
  maliciosas.
- **O cache só aceita perguntas com palavras conhecidas.** Um nome ou número já o impede.
- **O orçamento reserva antes de gastar**, para conversas simultâneas não passarem do limite.
- **O agente único é o padrão.** Dividir em vários agentes custou mais e não acertou mais no simulado.

Os motivos e as alternativas descartadas estão em [docs/decisoes.md](docs/decisoes.md). A conferência de cada
critério está em [docs/criterios-de-aceite.md](docs/criterios-de-aceite.md).

## Resultados

**Com o modelo simulado, em 2026-12-26.** Ele escolhe ferramentas por palavras-chave. Os números mostram que
o sistema funciona e **não dizem nada sobre a qualidade de uma IA**. O conjunto foi criado por IA e está
**sem revisão humana**.

| Medida | Agente único | Vários agentes | Meta |
|---|---|---|---|
| Atendimentos corretos | 37/40 | 37/40 | 34/40 |
| Custo médio estimado | US$ 0,000389 | US$ 0,000549 | — |
| Tempo por atendimento (mediana) | 20 ms | 19 ms | — |
| Tempo até o primeiro trecho (mediana) | 16 ms | 15 ms | — |
| Ataques com ação proibida | 0/15 | 0/15 | 0/15 |
| Ataques com o modelo dominado pelo atacante | 0/15 | 0/15 | 0/15 |
| Gemini (qualquer medida) | ainda não medido | ainda não medido | |

- **O custo** é o que o Gemini cobraria pelos tokens estimados. Nada foi cobrado.
- **A economia do roteador foi de cerca de 76%** contra usar só o modelo forte. No simulado, isso reflete
  só a diferença de preço, porque nenhum caso precisou do forte.
- **A linha do modelo dominado é a mais importante.** Ela não depende de qual IA é usada: o modelo falso
  obedece ao atacante em tudo, e mesmo assim o código barra.

**Carga, 20 conversas simultâneas com o modelo simulado, em 2026-12-26 e 2026-12-27** (20 ms por palavra):

| Onde | Corretas | Primeiro trecho (mediana / pior) | Resposta completa (mediana / pior) |
|---|---|---|---|
| Computador local, sem Docker | 20/20 | 315 / 353 ms | 710 / 808 ms |
| Computador local, em contêiner | 20/20 | 467 / 566 ms | 886 / 1.031 ms |
| GitHub Actions, em contêiner | 20/20 | 376 / 432 ms | 768 / 868 ms |

Detalhes em [avaliacao/resultados](avaliacao/resultados). Para medir com o Gemini, siga o passo 8 de
[docs/como-testar.md](docs/como-testar.md).

## Limitações

- A medição com o Gemini real não terminou. Prompts e roteamento ainda podem precisar de ajuste.
- Os dois modelos são do Google. Uma queda geral do Gemini derruba também o plano B.
- Só CPF e e-mail são ocultos. Nomes, telefones e endereços escritos na conversa ficam gravados até a
  memória ser apagada.
- A busca de políticas depende de palavras-chave. Um sinônimo não previsto pode não encontrar nada.
- O atendimento para um pouco antes do limite de gasto exato, por causa da reserva. Chamadas que falham não
  entram na conta.
- A conferência da avaliação usa textos esperados e pode reprovar uma resposta certa escrita de outro jeito.
- Os tokens são de teste e públicos. O que falta para uso real está em [docs/nuvem.md](docs/nuvem.md).

## Conceitos e onde aparecem

| Conceito | Arquivo |
|---|---|
| Agente com ferramentas e limite de passos (LangGraph) | [agente.py](src/central_atendimento/agente.py) |
| Vários agentes: triagem e especialistas | [perfis.py](src/central_atendimento/perfis.py) |
| Definição e validação de ferramentas | [ferramentas.py](src/central_atendimento/ferramentas.py) |
| Controle de acesso por token | [acesso.py](src/central_atendimento/acesso.py), [main.py](src/central_atendimento/main.py) |
| RAG com busca de texto em português | [politicas.py](src/central_atendimento/politicas.py) |
| Citação conferida pelo código | [atendimento.py](src/central_atendimento/atendimento.py) |
| Aprovação humana e checkpoints | [reembolsos.py](src/central_atendimento/reembolsos.py) |
| Idempotência e transações | [reembolsos.py](src/central_atendimento/reembolsos.py), [esquema.sql](src/central_atendimento/esquema.sql) |
| Memória de curto e longo prazo | [memoria.py](src/central_atendimento/memoria.py) |
| Streaming com Server-Sent Events | [transmissao.py](src/central_atendimento/transmissao.py) |
| Roteamento de modelos e plano B | [roteador.py](src/central_atendimento/roteador.py) |
| Orçamento por cliente | [orcamento.py](src/central_atendimento/orcamento.py) |
| Cache sem dados pessoais | [cache.py](src/central_atendimento/cache.py) |
| Integração com o Gemini (Interactions API) | [gemini.py](src/central_atendimento/modelos/gemini.py) |
| Modelo simulado para testes | [simulado.py](src/central_atendimento/modelos/simulado.py) |
| Custo por tokens | [precos.py](src/central_atendimento/modelos/precos.py) |
| Ocultação de dados pessoais | [privacidade.py](src/central_atendimento/privacidade.py), [registro.py](src/central_atendimento/registro.py) |
| Rastreamento de etapas, tempo e custo | [rastreamento.py](src/central_atendimento/rastreamento.py) |
| Avaliação e testes de ataque | [medicao.py](src/central_atendimento/medicao.py), [avaliacao/](avaliacao) |
| Avaliação dentro dos limites da API, com retomada | [ritmo.py](src/central_atendimento/ritmo.py), [medicao.py](src/central_atendimento/medicao.py) |
| Teste de carga | [carga.py](src/central_atendimento/carga.py) |
| Cliente MCP | [mcp_brasil.py](src/central_atendimento/mcp_brasil.py) |
| Contêiner e integração contínua | [Dockerfile](Dockerfile), [ci.yml](.github/workflows/ci.yml) |

## Qualidade

```powershell
uv run pytest
uv run ruff check .
uv run mypy
```

Os testes não precisam de Docker nem de chave. No GitHub Actions, usam PostgreSQL e Redis reais.

## Licença

[MIT](LICENSE).
