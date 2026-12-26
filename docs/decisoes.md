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
