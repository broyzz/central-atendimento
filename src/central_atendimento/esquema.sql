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
    texto   text NOT NULL,
    busca   tsvector NOT NULL
);
CREATE INDEX IF NOT EXISTS politicas_busca ON politicas USING gin (busca);
