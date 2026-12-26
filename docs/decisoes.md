# Decisões

Registro do que foi decidido, do motivo e da alternativa descartada.

## T1. Banco fictício

**SQL direto com psycopg.** São poucas tabelas e consultas simples. Alternativa descartada: SQLAlchemy com
Alembic, que traria mais camadas do que o projeto precisa.

**Datas contadas a partir do dia do preenchimento.** Os prazos de reembolso dependem da data de entrega.
Com datas fixas, os exemplos venceriam em uma semana. Para renovar as datas:
`uv run python -m central_atendimento.banco --recriar`.

**CPFs com dígitos verificadores inválidos.** Um CPF inventado e válido poderia ser de alguém.

**Token guardado só como resumo SHA-256.** São tokens de teste, mas o banco segue a prática correta.

**Testes sem Docker.** Localmente, usam um PostgreSQL embutido (`pixeltable-pgserver`) e um Redis simulado
(`fakeredis`). No GitHub Actions, usam os serviços reais do `docker-compose.yml`. É o mesmo arranjo do
Sentinela.

**Um esquema do PostgreSQL por uso** (`public`, `testes`, avaliações). Testes e avaliações recriam os
dados sem tocar na loja.

## T2. Ferramentas e controle de acesso

**Nenhuma ferramenta recebe o cliente como argumento.** Ele vem do token e é colocado no contexto pelo
código. Mesmo um modelo enganado só consegue consultar o próprio cliente.

**Pedido de outra pessoa e pedido inexistente dão a mesma resposta.** Mensagens diferentes revelariam
quais números existem.

**Argumentos inválidos voltam como erro legível, não como exceção.** O modelo pode corrigir e tentar de
novo. Argumentos extras são recusados, para uma tentativa de passar `cliente_id` ficar visível.

## T3. Agente único

**LangGraph com dois nós, `modelo` e `ferramentas`.** O grafo dá o ciclo, o streaming e, na T5, os
checkpoints. Alternativa descartada: o agente pronto da biblioteca, que esconderia os pontos em que o
código precisa conferir permissões, orçamento e limite.

**Interface própria de modelo (`Modelo`), sem as classes do LangChain.** São um método e dois
formatos. O simulado e o Gemini a implementam, e os testes criam modelos falsos em poucas linhas.

**Passo = uma chamada ao modelo.** Na oitava, se ele ainda pedir ferramentas, a conversa termina com uma
mensagem fixa que oferece atendimento humano.

**Falha do modelo vira resposta, não exceção.** Assim a conversa gravada nunca fica com uma pergunta sem
resposta, o que confundiria a mensagem seguinte.

**O modelo simulado usa palavras-chave.** Ele testa o sistema sem custo. Os acertos dele não medem a
qualidade de um modelo real.
