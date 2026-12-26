# Preparação para a nuvem

O projeto está pronto para ser implantado, mas **não foi publicado em nenhum provedor**. O que existe foi
testado só no GitHub Actions: a imagem é construída, sobe com PostgreSQL e Redis reais e atende 20
conversas simultâneas.

## O que já está pronto

- **Imagem** (`Dockerfile`): dependências travadas, usuário sem privilégios, verificação de saúde e porta
  definida pela variável `PORT`.
- **Configuração só por variáveis de ambiente.** A lista está em `.env.example`.
- **Sem estado no contêiner.** Conversas, aprovações e gastos ficam no PostgreSQL. O cache fica no Redis e
  pode ser perdido.
- **Mais de uma cópia pode rodar ao mesmo tempo.** A reserva da conversa, o orçamento e a aprovação são
  resolvidos no banco.
- **Encerramento limpo.** A API espera as respostas em andamento antes de fechar o banco.

## Para implantar

1. Crie um PostgreSQL 16 ou mais novo e, se quiser o cache, um Redis 7.
2. Guarde `DATABASE_URL`, `GEMINI_API_KEY` e `ATENDENTE_TOKEN` no cofre de segredos do provedor.
3. Construa e envie a imagem: `docker build -t central-atendimento .`
4. Desative o armazenamento temporário (*buffering*) de respostas no balanceador. Sem isso, o streaming
   chega de uma vez só.
5. Dê ao menos 60 segundos de tempo máximo por requisição e de espera no encerramento.

As tabelas e a loja fictícia são criadas na primeira inicialização.

## O que falta antes de receber gente de verdade

- **Login real.** Os tokens de teste são públicos, porque estão neste repositório.
- **Atendentes identificados.** Hoje há um token único, e a decisão não registra quem a tomou.
- **Limite de requisições por endereço.** O orçamento limita o gasto com modelos, não o número de pedidos.
- **Migrações do banco.** `CREATE TABLE IF NOT EXISTS` não altera colunas de uma tabela existente.
- **Prazo de guarda** para conversas e rastros, conforme a LGPD.
- **Nível pago do Gemini.** No gratuito, o Google pode usar os dados enviados.
