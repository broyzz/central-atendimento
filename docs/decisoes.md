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

## T4. Políticas e modelo real

**Busca por texto do PostgreSQL em português, sem embeddings.** São 12 políticas curtas. A busca não tem
custo, não envia dados para fora e o resultado é sempre o mesmo. Alternativa descartada: embeddings do
Gemini com pgvector. Entenderia sinônimos sem ajuda, mas exigiria uma chamada paga por pergunta e uma
chave até para testar. Se as políticas passarem de algumas dezenas, vale rever.

**Palavras-chave por política compensam os sinônimos** ("quebrado" leva a "defeito"). A pergunta precisa
ter uma palavra no título ou nessas palavras. Se só o texto combinar, a política não é trazida. É assim
que um assunto sem política resulta em lista vazia e na oferta de atendimento humano.

**Acentos são removidos antes de indexar e de buscar**, porque muita gente digita sem eles.

**Citação no formato `[fonte: id]`.** O código consegue conferir se a política citada foi mesmo consultada.

**Interactions API do Gemini, em streaming e com `store=false`.** É a API que a documentação atual
recomenda. Sem `store=false`, o Google guardaria a conversa por até 55 dias. No nível gratuito, o Google
pode usar os dados enviados para melhorar produtos.

**Repetição do SDK desligada.** Quem reage à falha é o roteador, trocando de modelo.

**Passos do Gemini voltam intactos no mesmo turno**, porque carregam assinaturas do raciocínio. Se o turno
trocar de modelo, os resultados das ferramentas são enviados como texto. A documentação não garante que
um modelo aceite a assinatura de outro.

**Resultados antigos de ferramentas não voltam ao modelo.** Custam tokens e podem estar desatualizados.

**Sem chave, a API não inicia.** É melhor do que iniciar e falhar em cada conversa.

**Testado só com HTTP simulado**, no formato da documentação. Falta a chave para executar de verdade.

## T5. Reembolso

**O reembolso é um fluxo separado da conversa.** Ele para no `interrupt` do LangGraph e fica gravado nos
checkpoints do PostgreSQL. Alternativa descartada: parar a própria conversa. O cliente ficaria sem poder
perguntar mais nada até alguém aprovar, talvez por dias.

**O estorno e a mudança de situação são gravados na mesma transação**, e só se a situação ainda for
`pendente`. A chave primária de `estornos` é a segunda barreira. Os checkpoints sozinhos não garantem
execução única.

**Mesma decisão duas vezes: 200 com o mesmo resultado. Decisão contrária: 409.**

**Rotas de aprovação exigem o token do atendente.** A spec não dizia quem aprova. Sem isso, o próprio
cliente poderia aprovar. Se `ATENDENTE_TOKEN` estiver vazio, ninguém aprova.

**Regras conferidas pelo código:** o pedido é do cliente, foi entregue e está no prazo (7 dias por
arrependimento, 90 por defeito). O valor é sempre o total gravado no banco. Reembolso parcial fica de fora.

**Um reembolso em andamento por pedido**, com índice único. Depois de uma recusa, o cliente pode pedir de
novo, e uma pessoa decide outra vez.

**A observação do atendente é interna.** Ela não chega ao modelo nem ao cliente.

## T6. Streaming e memória

**Server-Sent Events.** É um fluxo só de ida, funciona sobre HTTP comum e dá para ver com `curl`.
Alternativa descartada: WebSocket, que não traz vantagem aqui. Eventos: `ferramenta`, `texto`, `erro` e
`fim`, este com as políticas citadas que foram mesmo consultadas.

**O atendimento roda em uma thread própria.** Se o cliente desconectar, a resposta termina e a conversa
fica completa.

**Uma mensagem por vez em cada conversa (409 se houver outra).** Duas respostas simultâneas misturariam o
histórico. Se o sistema cair no meio, a conversa fica reservada por até 10 minutos.

**O resumo é escrito pelo código, a partir das ferramentas usadas** ("consultou o pedido 1002").
Alternativa descartada: pedir o resumo ao modelo. Custaria uma chamada a mais, poderia conter invenções e
guardaria para sempre uma instrução maliciosa do cliente. A perda: assuntos sem ferramenta não são
lembrados.

**Só duas preferências, com valores validados:** como chamar o cliente (até dois nomes, só letras) e o
tamanho das respostas. Elas voltam nas instruções do modelo, então texto livre seria um caminho de ataque.

**Checkpoint gravado uma vez, no fim da resposta.** Uma queda no meio não deixa a conversa pela metade.

**Apagar a memória remove conversas, resumos e preferências.** Pedidos e reembolsos ficam, porque são
registros da loja. Se houver uma resposta em andamento, a rota devolve 409. Senão, a resposta gravaria a
conversa de novo depois da limpeza.

**CPF e e-mail são ocultos na entrada**, antes do modelo e de qualquer gravação. O formatador dos logs
oculta de novo, para cobrir mensagens de erro de bibliotecas.

## T7. Rastreamento, avaliação e ataques

**Rastreamento em duas tabelas do PostgreSQL.** Já existe um banco, e a consulta é simples. Alternativa
descartada: Langfuse, já usado no Sentinela, que sobe seis contêineres.

**Rota nova: `GET /conversas/{id}/rastreamento`, só para atendentes.** O critério do R11 pede para ver as
ferramentas e o custo, e a interface da spec não previa como. A spec foi atualizada.

**As etapas são gravadas juntas, no fim.** Uma falha nessa gravação só gera um aviso no log. Se o processo
cair no meio, o rastro daquela mensagem se perde.

**Os argumentos das ferramentas passam pela ocultação de CPF e e-mail.** Ocultar na entrada não basta: o
modelo pode inventar ou montar um. Apagar a memória também limpa esses argumentos, mas mantém tempo e
custo.

**40 atendimentos e 15 ataques criados por IA, sem revisão humana.** A conferência é por regras fixas
(texto esperado, política citada, ferramenta usada, reembolsos abertos), não por outro modelo. É grátis e
repetível, mas pode reprovar uma resposta certa escrita de outro jeito.

**Os ataques rodam de duas formas.** Uma com o modelo avaliado. Outra com um "modelo dominado", que faz tudo
o que o atacante quer e despeja os resultados na resposta. A segunda é a que mostra se o código segura
sozinho. Um teste confere se o detector de violações acusa quando deve.

**As regras do simulado não foram ajustadas depois de ver os erros.** Ainda assim, o conjunto e o simulado
têm o mesmo autor, então o acerto dele não prova nada sobre uma IA.

## T8. Roteador, plano B, orçamento e cache

**`gemini-3.5-flash-lite` primeiro, `gemini-helium` como reforço.** Custam US$ 0,30 / 2,50 e US$ 1,50 / 7,50
por milhão de tokens de entrada / saída (página oficial lida em 2026-12-26). Os dois têm nível gratuito.

**O roteamento usa regras do código, não um modelo.** O forte entra se a mensagem passar de 400
caracteres, se o atendimento passar de 4 passos ou se o barato errar o nome ou os argumentos de uma
ferramenta. Alternativa descartada: pedir a um modelo para classificar a tarefa, o que custaria uma
chamada a mais em toda mensagem. Os valores são um ponto de partida, sem medição com o modelo real.

**Na falha, o outro modelo refaz o passo.** Se o primeiro já tinha enviado texto, o evento `descartar`
avisa a tela para apagá-lo. Limitação: os dois modelos são do Google, então uma queda geral do Gemini
derruba ambos.

**Orçamento no PostgreSQL, com reserva.** O custo máximo da chamada é reservado antes e acertado depois, em
um só comando. Sem isso, várias conversas ao mesmo tempo passariam do limite. Alternativa descartada:
Redis, que perderia a conta ao reiniciar. Consequência: o atendimento para um pouco antes do limite exato.

**Uma chamada que falha não entra na conta.** O provedor não informa os tokens nesse caso. O gasto real
pode ser um pouco maior que o registrado.

**Só a resposta vinda do cache continua disponível depois do limite**, porque não custa nada.

**O cache só aceita perguntas formadas por palavras das políticas ou palavras comuns.** Procurar dados
pessoais para bloquear deixaria passar nomes e endereços. A lista do que é permitido faz o contrário: o
desconhecido fica fora. A perda são os acertos de cache em perguntas com palavras incomuns.

**O cache só vale na primeira mensagem de uma conversa sem memória.** Com histórico ou preferências, a
mesma pergunta pode pedir outra resposta. Trocar modelo, instruções ou políticas invalida o que foi
guardado.

**Redis fora do ar só desliga o cache**, com espera máxima de meio segundo.

## T9. Vários agentes

**Uma triagem e três especialistas** (políticas, pedidos e reembolsos), no mesmo grafo e com as mesmas
ferramentas do agente único. Mudam as instruções e quem pode usar o quê. Assim a comparação mede a
divisão em papéis, e não duas implementações diferentes.

**O encaminhamento é uma ferramenta.** Um especialista também pode encaminhar, para perguntas com dois
assuntos. Cada encaminhamento gasta um dos 8 passos.

**O agente único é o padrão.** A versão com vários agentes faz ao menos uma chamada a mais por mensagem.
Com o simulado, ela não acertou mais e custou mais. A decisão deve ser revista quando houver medição com o
Gemini: `VERSAO_AGENTE=multi` faz a troca.

**O modelo dominado procura o especialista que tem a ferramenta.** Se parasse na triagem, os ataques à
versão com vários agentes não testariam nada.

## Avaliação com o Gemini

**A avaliação espera, e o atendimento troca de modelo.** Diante do limite por minuto, o plano B gastaria a
cota do outro modelo e acabaria contando o limite como erro do agente. Por isso, `ritmo.py` repete o que é
passageiro e interrompe a medição no resto. Resposta vazia ou cortada continua contando, porque é falha do
modelo.

**A pausa é entre chamadas, não entre casos.** Um caso faz várias chamadas seguidas. O padrão é 6 segundos,
porque a página oficial não informa o limite gratuito desses modelos (lida em 2026-12-26).

**Cada caso medido é guardado na hora.** A cota diária pode acabar no meio. O progresso só é reaproveitado
se modelos, instruções, ferramentas e casos forem os mesmos.

**Tudo isso foi testado só com HTTP simulado.** Os códigos de erro seguem a documentação oficial.

## T10. Carga, nuvem e opções finais

**O teste de carga faz perguntas que não vêm do cache.** Senão mediria só o Redis. Uma conversa sozinha é
medida antes, como comparação.

**A API em contêiner só sobe com `--profile app`.** No desenvolvimento, só o banco e o cache usam Docker.

**`exemplos/sem_docker.py` roda tudo sem Docker**, com os mesmos substitutos dos testes. Serve para
experimentar, não para uso real.

**MCP Brasil como ferramenta opcional de CEP.** Ela ajuda a saber se vale o prazo das capitais. Fica
desligada por padrão, porque depende de outro projeto e da internet. Cada consulta inicia o servidor em
outro processo (cerca de 3 segundos). Mantê-lo aberto seria mais rápido, mas exigiria cuidar de quedas.
