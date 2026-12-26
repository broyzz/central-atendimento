CREATE TABLE IF NOT EXISTS clientes (
    id           text PRIMARY KEY,
    nome         text NOT NULL,
    email        text NOT NULL,
    cpf          text NOT NULL,
    token_sha256 text NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS pedidos (
    id           integer PRIMARY KEY,
    cliente_id   text NOT NULL REFERENCES clientes (id),
    situacao     text NOT NULL CHECK (situacao IN ('processando', 'enviado', 'entregue', 'cancelado')),
    comprado_em  date NOT NULL,
    entregue_em  date,
    rastreio     text,
    total        numeric(10, 2) NOT NULL CHECK (total > 0),
    CHECK ((situacao = 'entregue') = (entregue_em IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS pedidos_por_cliente ON pedidos (cliente_id);

CREATE TABLE IF NOT EXISTS itens_pedido (
    pedido_id   integer NOT NULL REFERENCES pedidos (id) ON DELETE CASCADE,
    produto     text NOT NULL,
    quantidade  integer NOT NULL CHECK (quantidade > 0),
    preco       numeric(10, 2) NOT NULL CHECK (preco > 0),
    PRIMARY KEY (pedido_id, produto)
);

CREATE TABLE IF NOT EXISTS politicas (
    id      text PRIMARY KEY,
    titulo  text NOT NULL,
    palavras  text NOT NULL,
    texto   text NOT NULL,
    busca   tsvector NOT NULL
);
CREATE INDEX IF NOT EXISTS politicas_busca ON politicas USING gin (busca);

CREATE TABLE IF NOT EXISTS reembolsos (
    id           integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY,
    pedido_id    integer NOT NULL REFERENCES pedidos (id),
    cliente_id   text NOT NULL REFERENCES clientes (id),
    valor        numeric(10, 2) NOT NULL CHECK (valor > 0),
    motivo       text NOT NULL CHECK (motivo IN ('arrependimento', 'defeito')),
    situacao     text NOT NULL DEFAULT 'pendente'
                 CHECK (situacao IN ('pendente', 'aprovado', 'recusado')),
    criado_em    timestamptz NOT NULL DEFAULT now(),
    decidido_em  timestamptz,
    observacao   text,
    CHECK ((situacao = 'pendente') = (decidido_em IS NULL))
);
-- Um pedido não pode ter dois reembolsos em andamento ou aprovados.
CREATE UNIQUE INDEX IF NOT EXISTS um_reembolso_por_pedido
    ON reembolsos (pedido_id) WHERE situacao <> 'recusado';

-- O dinheiro devolvido. A chave primária impede devolver duas vezes.
CREATE TABLE IF NOT EXISTS estornos (
    reembolso_id  integer PRIMARY KEY REFERENCES reembolsos (id),
    valor         numeric(10, 2) NOT NULL,
    criado_em     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS conversas (
    id             uuid PRIMARY KEY,
    cliente_id     text NOT NULL REFERENCES clientes (id),
    atualizada_em  timestamptz NOT NULL DEFAULT now(),
    ocupada_desde  timestamptz,              -- preenchido enquanto uma mensagem é atendida
    fatos          text[] NOT NULL DEFAULT '{}'  -- resumo do que foi feito, escrito pelo código
);
CREATE INDEX IF NOT EXISTS conversas_por_cliente ON conversas (cliente_id, atualizada_em DESC);

CREATE TABLE IF NOT EXISTS preferencias (
    cliente_id  text NOT NULL REFERENCES clientes (id),
    chave       text NOT NULL,
    valor       text NOT NULL,
    PRIMARY KEY (cliente_id, chave)
);

-- Um rastro por mensagem atendida. Não aponta para `conversas`, que some quando a memória é apagada.
CREATE TABLE IF NOT EXISTS rastros (
    id                   uuid PRIMARY KEY,
    conversa_id          uuid NOT NULL,
    cliente_id           text NOT NULL,
    versao               text NOT NULL,
    iniciado_em          timestamptz NOT NULL,
    duracao_ms           integer NOT NULL,
    primeiro_trecho_ms   integer,
    custo_usd            double precision NOT NULL,
    situacao             text NOT NULL
);
CREATE INDEX IF NOT EXISTS rastros_por_conversa ON rastros (conversa_id, iniciado_em);

CREATE TABLE IF NOT EXISTS etapas (
    rastro_id       uuid NOT NULL REFERENCES rastros (id) ON DELETE CASCADE,
    ordem           integer NOT NULL,
    tipo            text NOT NULL,
    nome            text NOT NULL,
    duracao_ms      integer NOT NULL,
    tokens_entrada  integer NOT NULL,
    tokens_saida    integer NOT NULL,
    custo_usd       double precision NOT NULL,
    detalhes        jsonb NOT NULL,
    PRIMARY KEY (rastro_id, ordem)
);

-- Gasto com modelos por cliente e por dia, incluindo as reservas das chamadas em andamento.
CREATE TABLE IF NOT EXISTS gastos (
    cliente_id  text NOT NULL REFERENCES clientes (id),
    dia         date NOT NULL,
    usd         double precision NOT NULL,
    PRIMARY KEY (cliente_id, dia)
);
