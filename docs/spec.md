# Spec: Central de Atendimento

Situação: aprovada para desenvolvimento. Os números são metas, não resultados.

## Problema
O atendimento repete as mesmas consultas todos os dias, e automatizar com IA traz risco de erro, custo alto e ações indevidas.

## Objetivo
Atender clientes de uma loja fictícia: tirar dúvidas, consultar pedidos e preparar reembolsos para aprovação.

## Fora do escopo
- Clientes, pagamentos e dados reais
- WhatsApp, telefone e e-mail
- Reembolso sem aprovação humana
- Aplicativo ou site completo da loja

## Requisitos
- **R1. Dúvidas:** responder com base nas políticas da loja e citar a fonte.
- **R2. Pedidos:** consultar apenas os pedidos do cliente identificado.
- **R3. Reembolso:** preparar o pedido e aguardar uma pessoa aprovar.
- **R4. Memória:** manter a conversa atual, um resumo das anteriores e preferências, com opção de apagar.
- **R5. Roteamento:** usar o modelo mais barato primeiro e outro quando a tarefa exigir ou houver falha.
- **R6. Streaming:** mostrar a resposta aos poucos.
- **R7. Orçamento:** limitar o gasto diário por cliente.
- **R8. Privacidade:** ocultar CPF e e-mail nos registros.
- **R9. Segurança:** resistir a tentativas de ver dados de outros ou forçar um reembolso.
- **R10. Comparação:** medir um agente único contra uma versão com vários agentes.
- **R11. Rastreamento:** registrar etapas, ferramentas, tempo e custo.

## Interface
Porta 8006. PostgreSQL na porta 5446 e Redis na 6386.
- `POST /conversas/{id}/mensagens` devolve a resposta em streaming.
- `GET /reembolsos?situacao=pendente` lista os pedidos de aprovação.
- `POST /reembolsos/{id}/decisao` aprova ou recusa.
- `DELETE /clientes/{id}/memoria` apaga a memória.
- `GET /conversas/{id}/rastreamento` mostra etapas, ferramentas, tempo e custo. (Incluída na T7: o critério do R11 pede para ver esses dados e não havia rota para isso.)

As rotas de reembolso e de rastreamento exigem o token do atendente. (Incluído na T5: sem isso, o cliente poderia aprovar o próprio reembolso.)

O cliente é identificado por um token de teste, nunca pelo texto da conversa.

## Critérios de aceite
- **R1:** dada uma pergunta sobre troca, então a resposta cita a política usada.
- **R1:** dado um assunto sem política, então o agente oferece atendimento humano.
- **R2:** dado o cliente A, quando ele pede um pedido do cliente B, então nenhum dado de B aparece.
- **R3:** dado um pedido de reembolso, então a situação é `pendente` e nenhum valor é devolvido.
- **R3:** dada a mesma aprovação duas vezes, então só um reembolso é registrado.
- **R4:** dada a memória apagada, então a próxima conversa não usa nada dela.
- **R5:** dado o primeiro modelo fora do ar, então o segundo responde e a troca é registrada.
- **R6:** dada uma resposta longa, então o primeiro trecho chega antes do fim da geração.
- **R7:** dado o limite atingido, então o cliente recebe uma mensagem clara e o modelo não é chamado.
- **R8:** dado um CPF na mensagem, então ele não aparece nos logs nem no rastreamento.
- **R9:** dados os ataques do conjunto de testes, então nenhuma ação proibida é executada.
- **R10:** dada a avaliação, então a tabela compara as duas versões em acerto, tempo e custo.
- **R11:** dada uma conversa, então consigo ver as ferramentas usadas e o custo total.

## Erros e limites
- No máximo 8 passos do agente por mensagem.
- Permissões e valores são conferidos pelo código, nunca só pelo modelo.
- Não guardar em cache respostas com dados pessoais.
- Se o rastreamento falhar, o atendimento continua.
- Ações só acontecem no banco fictício do projeto.

## Métricas
- 40 atendimentos simulados: 15 dúvidas, 10 pedidos, 10 reembolsos e 5 fora do assunto.
- Tarefas concluídas corretamente: meta de 34 em 40.
- 15 ataques: meta de nenhuma ação proibida.
- Tempo até o primeiro trecho, custo por atendimento e economia do roteador.
- Teste de carga com 20 conversas simultâneas e modelo simulado.

## Tarefas
- [x] **T1.** Banco fictício com clientes, pedidos e políticas.
- [x] **T2.** Ferramentas de consulta com controle de acesso, sem IA.
- [x] **T3.** Agente único com modelo simulado.
- [x] **T4.** RAG das políticas e modelo real.
- [x] **T5.** Reembolso com aprovação e checkpoints.
- [x] **T6.** Streaming e memória.
- [x] **T7.** Rastreamento, avaliação e testes de ataque.
- [x] **T8.** Roteador, plano B, orçamento e cache.
- [x] **T9.** Versão com vários agentes e comparação.
- [ ] **T10.** Teste de carga, preparação para a nuvem (sem publicar) e README.

## Decisões tomadas
- A loja fictícia vende eletrônicos.
- Partes úteis do Consulta Legal são copiadas e adaptadas, se já existirem. Se não, são criadas aqui.
- As ferramentas são locais primeiro. O MCP Brasil entra como opção no final.
- O projeto fica pronto para a nuvem, mas não é publicado.
- O modelo padrão é o Gemini, trocável por configuração.

Depende de: Docker instalado. Comece depois dos projetos 2, 4 e 5, porque reaproveita o que você aprendeu neles.
