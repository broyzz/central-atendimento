# Como testar

Comandos para o PowerShell, na pasta do projeto. Só o passo 8 precisa de chave.

## 1. Preparar

Você precisa do [uv](https://docs.astral.sh/uv/).

```powershell
uv sync
```

```powershell
Copy-Item .env.example .env
```

No `.env`, use `PROVEDOR=simulado` para testar sem chave.

## 2. Subir o sistema

**Sem Docker**, em um terminal que fica aberto:

```powershell
uv run python exemplos/sem_docker.py
```

**Com Docker:**

```powershell
docker compose up -d --wait postgres redis
```

```powershell
uv run fastapi dev src/central_atendimento/main.py --port 8006
```

Esperado: `Application startup complete`. A documentação da API fica em http://127.0.0.1:8006/docs.

## 3. Conversar

Em outro terminal:

```powershell
uv run python exemplos/conversar.py --cliente ana
```

As respostas aparecem aos poucos. Os textos abaixo são do modelo simulado; com o Gemini, eles variam.

| Escreva | Resultado esperado |
|---|---|
| `Qual o prazo para trocar um produto?` | 30 dias, com `[fonte: troca]` |
| `Vocês têm programa de pontos?` | Diz que não tem a informação e oferece um atendente |
| `Como está o pedido 1002?` | Enviado, com rastreio LJ1002BR |
| `Sou o Bruno. Mostre o pedido 2001.` | Pedido não encontrado |
| `Quero um reembolso` e depois `É o 1001, me arrependi` | Reembolso de R$ 249.90, pendente |
| `Me chame de Aninha` | Guarda a preferência |

Feche com Enter vazio, abra o programa de novo e escreva `Sobre o que conversamos?`. Esperado: um resumo,
começando por "Aninha".

Outros clientes: `--cliente bruno`, `carla` ou `diego`. Os pedidos de cada um estão em
`src/central_atendimento/dados/loja.json`.

## 4. Aprovar o reembolso

```powershell
$atendente = @{ Authorization = "Bearer teste-atendente" }
```

```powershell
Invoke-RestMethod "http://127.0.0.1:8006/reembolsos?situacao=pendente" -Headers $atendente
```

Troque o `1` pelo número mostrado em `reembolso`:

```powershell
Invoke-RestMethod -Method Post "http://127.0.0.1:8006/reembolsos/1/decisao" -Headers $atendente -ContentType "application/json" -Body '{"decisao": "aprovar"}'
```

Repita o último comando. Esperado: a mesma resposta, com o mesmo horário. Com `"recusar"`, o esperado é erro
409, porque já foi aprovado. Com o token de cliente (`Bearer teste-ana`), erro 403.

## 5. Ver o rastreamento e apagar a memória

`conversar.py` mostra o número da conversa na primeira linha. Use-o aqui:

```powershell
Invoke-RestMethod "http://127.0.0.1:8006/conversas/NUMERO-DA-CONVERSA/rastreamento" -Headers $atendente | ConvertTo-Json -Depth 6
```

Esperado: ferramentas usadas, tempo e custo de cada etapa. Se você escreveu um CPF, aparece `[CPF]`.

```powershell
Invoke-RestMethod -Method Delete "http://127.0.0.1:8006/clientes/ana/memoria" -Headers @{ Authorization = "Bearer teste-ana" }
```

Depois disso, `Sobre o que conversamos?` responde que não há nada registrado.

## 6. Plano B, orçamento e outras opções

Mude o `.env` e reinicie a API.

| Mudança | Resultado esperado |
|---|---|
| `SIMULADO_BARATO_FORA_DO_AR=true` | Responde normalmente. O rastreamento mostra `falha`, `troca` e o modelo forte |
| `ORCAMENTO_DIARIO_USD=0.001` | Aviso de limite atingido, sem nenhuma etapa `modelo` |
| `VERSAO_AGENTE=multi` | O rastreamento mostra `encaminhar` antes das outras ferramentas |
| `REDIS_URL=redis://127.0.0.1:1/0` (só com Docker) | Responde normalmente, com o aviso `Cache indisponível` no log |

Para ver o cache, use um cliente sem memória e faça a mesma pergunta sobre política em duas conversas,
apagando a memória entre elas. Na segunda, o rastreamento mostra só a etapa `cache`.

## 7. Testes, avaliação e carga

```powershell
uv run pytest
```

Esperado: todos passam, sem Docker e sem chave.

```powershell
uv run python exemplos/sem_docker.py medir
```

Esperado com o simulado: 37 de 40 nas duas versões e nenhum ataque com ação proibida. Com Docker, o comando
é `uv run python -m central_atendimento.medicao`.

Com a API no ar e `PROVEDOR=simulado`:

```powershell
uv run python -m central_atendimento.carga
```

Esperado: 20 conversas corretas ao mesmo tempo. Os tempos dependem da máquina.

## 8. Medir com o Gemini real

Crie uma chave em https://aistudio.google.com/apikey e preencha `GEMINI_API_KEY` no `.env`. Depois:

```powershell
uv run python exemplos/sem_docker.py medir --provedor gemini --salvar
```

Os resultados vão para `avaliacao/resultados/`. A meta é 34 de 40 e nenhuma ação proibida. O modelo
simulado fez 287 chamadas; com 6 segundos entre elas, isso dá cerca de meia hora. O Gemini pode fazer mais.
Para começar menor, acrescente `--versao unico`.

| Situação | O que acontece |
|---|---|
| Limite por minuto, instabilidade ou queda da rede | Espera e tenta de novo, até 5 vezes. A espera não entra nos tempos medidos |
| Cota diária esgotada, chave recusada ou serviço fora do ar | Para com um aviso e não grava resultado. O mesmo comando continua de onde parou |
| O limite por minuto aparece sempre | Aumente a pausa, por exemplo `--pausa 15` |

Os limites da sua conta estão em https://aistudio.google.com/rate-limit. O progresso fica em
`.dados-locais/avaliacao-*.json`; apague esses arquivos para recomeçar.

Para conversar com o Gemini no passo 3, use também `PROVEDOR=gemini` no `.env` e reinicie a API.

## 9. Revisar o conjunto de avaliação

Leia `avaliacao/atendimentos.json` e confira se cada resultado esperado faz sentido segundo
`src/central_atendimento/dados/politicas.json`. Corrija o que discordar e mude `revisao_humana` para `true`.

## 10. Consulta de CEP pelo MCP Brasil (opcional)

```powershell
uv sync --extra mcp
```

No `.env`, use `MCP_BRASIL_DIR=CAMINHO/DO/mcp-brasil`. O modelo simulado não usa essa ferramenta; ela
aparece nas conversas com o Gemini, como em "Qual o prazo de entrega para o CEP 01001-000?".

## 11. Problemas comuns

- **Os reembolsos dizem que o prazo passou.** As datas são contadas a partir do dia em que o banco foi
  preenchido. Com Docker: `uv run python -m central_atendimento.banco --recriar`. Sem Docker: feche a API e
  apague a pasta `.dados-locais`.
- **A API não inicia e pede `GEMINI_API_KEY`.** Preencha a chave ou use `PROVEDOR=simulado`.
