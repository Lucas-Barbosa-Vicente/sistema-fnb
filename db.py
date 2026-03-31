import os
import psycopg2
from psycopg2.extras import RealDictCursor

DATABASE_URL = os.environ.get('DATABASE_URL', '')

def get_conn():
    return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)

def query(sql, params=None, fetch='all'):
    conn = get_conn()
    try:
        cur = conn.cursor()
        cur.execute(sql, params or ())
        if fetch == 'one':
            return dict(cur.fetchone()) if cur.fetchone() else None
        rows = cur.fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()

def query_one(sql, params=None):
    conn = get_conn()
    try:
        cur = conn.cursor()
        cur.execute(sql, params or ())
        r = cur.fetchone()
        return dict(r) if r else None
    finally:
        conn.close()

def query_all(sql, params=None):
    conn = get_conn()
    try:
        cur = conn.cursor()
        cur.execute(sql, params or ())
        return [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()

def execute(sql, params=None):
    conn = get_conn()
    try:
        cur = conn.cursor()
        cur.execute(sql, params or ())
        conn.commit()
        try:
            r = cur.fetchone()
            return dict(r) if r else None
        except:
            return None
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()

def init_db():
    conn = get_conn()
    cur = conn.cursor()

    cur.execute("""
    CREATE TABLE IF NOT EXISTS empresa (
      id SERIAL PRIMARY KEY, nome VARCHAR(255), cnpj VARCHAR(20),
      telefone VARCHAR(20), whatsapp VARCHAR(20), email VARCHAR(255),
      site VARCHAR(255), instagram VARCHAR(255), endereco TEXT,
      cidade VARCHAR(100), estado VARCHAR(2), cep VARCHAR(10),
      capacidade_mesas INT DEFAULT 0, capacidade_lugares INT DEFAULT 0,
      tipo_estabelecimento VARCHAR(100), regime_tributario VARCHAR(50),
      responsavel_tecnico VARCHAR(255), created_at TIMESTAMP DEFAULT NOW()
    );
    CREATE TABLE IF NOT EXISTS usuarios (
      id SERIAL PRIMARY KEY, nome VARCHAR(255) NOT NULL,
      email VARCHAR(255) UNIQUE NOT NULL, senha_hash VARCHAR(255) NOT NULL,
      cargo VARCHAR(100), perfil VARCHAR(50) DEFAULT 'garcom',
      ativo BOOLEAN DEFAULT TRUE, created_at TIMESTAMP DEFAULT NOW()
    );
    CREATE TABLE IF NOT EXISTS categorias (
      id SERIAL PRIMARY KEY, nome VARCHAR(255) NOT NULL,
      descricao TEXT, ativo BOOLEAN DEFAULT TRUE, ordem INT DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS produtos (
      id SERIAL PRIMARY KEY, codigo VARCHAR(50), nome VARCHAR(255) NOT NULL,
      descricao TEXT, categoria_id INT REFERENCES categorias(id),
      preco_venda DECIMAL(10,2) DEFAULT 0, custo_producao DECIMAL(10,2) DEFAULT 0,
      tempo_preparo INT DEFAULT 0, disponivel BOOLEAN DEFAULT TRUE,
      disponivel_delivery BOOLEAN DEFAULT TRUE, imagem_url TEXT,
      calorias INT DEFAULT 0, tipo VARCHAR(50) DEFAULT 'prato',
      created_at TIMESTAMP DEFAULT NOW()
    );
    CREATE TABLE IF NOT EXISTS fornecedores (
      id SERIAL PRIMARY KEY, nome VARCHAR(255) NOT NULL, cnpj VARCHAR(20),
      categoria VARCHAR(100), telefone VARCHAR(20), whatsapp VARCHAR(20),
      email VARCHAR(255), prazo_entrega_dias INT DEFAULT 1,
      prazo_pagamento_dias INT DEFAULT 30, avaliacao DECIMAL(2,1) DEFAULT 5.0,
      observacoes TEXT, ativo BOOLEAN DEFAULT TRUE, created_at TIMESTAMP DEFAULT NOW()
    );
    CREATE TABLE IF NOT EXISTS insumos (
      id SERIAL PRIMARY KEY, codigo VARCHAR(50), nome VARCHAR(255) NOT NULL,
      categoria VARCHAR(100), fornecedor_id INT REFERENCES fornecedores(id),
      unidade_compra VARCHAR(20) DEFAULT 'kg', preco_compra DECIMAL(10,2) DEFAULT 0,
      estoque_atual DECIMAL(10,3) DEFAULT 0, estoque_minimo DECIMAL(10,3) DEFAULT 0,
      estoque_maximo DECIMAL(10,3) DEFAULT 0, validade_media_dias INT DEFAULT 30,
      rendimento_percentual DECIMAL(5,4) DEFAULT 1.0,
      condicao_armazenamento VARCHAR(50) DEFAULT 'temperatura_ambiente',
      ativo BOOLEAN DEFAULT TRUE, created_at TIMESTAMP DEFAULT NOW()
    );
    CREATE TABLE IF NOT EXISTS movimentacoes_estoque (
      id SERIAL PRIMARY KEY, insumo_id INT REFERENCES insumos(id),
      tipo VARCHAR(20) NOT NULL, quantidade DECIMAL(10,3) DEFAULT 0,
      motivo TEXT, usuario_id INT, data TIMESTAMP DEFAULT NOW()
    );
    CREATE TABLE IF NOT EXISTS mesas (
      id SERIAL PRIMARY KEY, numero INT NOT NULL, capacidade INT DEFAULT 4,
      area VARCHAR(100) DEFAULT 'salao', status VARCHAR(50) DEFAULT 'livre',
      ativa BOOLEAN DEFAULT TRUE
    );
    CREATE TABLE IF NOT EXISTS clientes (
      id SERIAL PRIMARY KEY, nome VARCHAR(255) NOT NULL,
      telefone VARCHAR(20), email VARCHAR(255), data_nascimento DATE,
      cpf VARCHAR(14), preferencias TEXT, restricoes_alimentares TEXT,
      nivel_fidelidade VARCHAR(20) DEFAULT 'bronze',
      pontos_fidelidade INT DEFAULT 0, total_gasto DECIMAL(12,2) DEFAULT 0,
      total_visitas INT DEFAULT 0, created_at TIMESTAMP DEFAULT NOW()
    );
    CREATE TABLE IF NOT EXISTS reservas (
      id SERIAL PRIMARY KEY, cliente_id INT REFERENCES clientes(id),
      mesa_id INT REFERENCES mesas(id), data DATE NOT NULL,
      horario TIME NOT NULL, num_pessoas INT DEFAULT 1,
      status VARCHAR(50) DEFAULT 'confirmada', ocasiao_especial VARCHAR(100),
      observacoes TEXT, canal_reserva VARCHAR(50) DEFAULT 'telefone',
      created_at TIMESTAMP DEFAULT NOW()
    );
    CREATE TABLE IF NOT EXISTS comandas (
      id SERIAL PRIMARY KEY, mesa_id INT REFERENCES mesas(id),
      garcom_id INT REFERENCES usuarios(id), num_clientes INT DEFAULT 1,
      canal VARCHAR(50) DEFAULT 'salao', status VARCHAR(50) DEFAULT 'aberta',
      subtotal DECIMAL(10,2) DEFAULT 0, desconto DECIMAL(10,2) DEFAULT 0,
      taxa_servico DECIMAL(10,2) DEFAULT 0, total DECIMAL(10,2) DEFAULT 0,
      forma_pagamento VARCHAR(50), observacoes TEXT,
      created_at TIMESTAMP DEFAULT NOW(), fechada_at TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS itens_comanda (
      id SERIAL PRIMARY KEY, comanda_id INT REFERENCES comandas(id),
      produto_id INT REFERENCES produtos(id), quantidade INT DEFAULT 1,
      preco_unitario DECIMAL(10,2) DEFAULT 0, subtotal DECIMAL(10,2) DEFAULT 0,
      observacoes TEXT, status VARCHAR(50) DEFAULT 'pendente',
      enviado_cozinha_at TIMESTAMP DEFAULT NOW(), pronto_at TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS lancamentos_financeiros (
      id SERIAL PRIMARY KEY, tipo VARCHAR(20) NOT NULL,
      categoria VARCHAR(100), descricao TEXT, valor DECIMAL(10,2) DEFAULT 0,
      data DATE DEFAULT CURRENT_DATE, forma_pagamento VARCHAR(50),
      comanda_id INT, status VARCHAR(50) DEFAULT 'confirmado',
      created_at TIMESTAMP DEFAULT NOW()
    );
    CREATE TABLE IF NOT EXISTS funcionarios (
      id SERIAL PRIMARY KEY, nome VARCHAR(255) NOT NULL,
      cargo VARCHAR(100), tipo_contrato VARCHAR(50) DEFAULT 'CLT',
      salario_base DECIMAL(10,2) DEFAULT 0, vale_transporte DECIMAL(10,2) DEFAULT 0,
      vale_refeicao DECIMAL(10,2) DEFAULT 0, outros_beneficios DECIMAL(10,2) DEFAULT 0,
      encargos_percentual DECIMAL(5,2) DEFAULT 28, ativo BOOLEAN DEFAULT TRUE,
      created_at TIMESTAMP DEFAULT NOW()
    );
    CREATE TABLE IF NOT EXISTS custos_fixos (
      id SERIAL PRIMARY KEY, nome VARCHAR(255) NOT NULL,
      valor DECIMAL(10,2) DEFAULT 0, ativo BOOLEAN DEFAULT TRUE,
      created_at TIMESTAMP DEFAULT NOW()
    );
    CREATE TABLE IF NOT EXISTS custos_variaveis (
      id SERIAL PRIMARY KEY, nome VARCHAR(255) NOT NULL,
      valor_estimado DECIMAL(10,2) DEFAULT 0,
      percentual_faturamento DECIMAL(5,2) DEFAULT 0, ativo BOOLEAN DEFAULT TRUE
    );
    CREATE TABLE IF NOT EXISTS metas (
      id SERIAL PRIMARY KEY,
      faturamento_meta DECIMAL(12,2) DEFAULT 0,
      ticket_medio_meta DECIMAL(8,2) DEFAULT 0,
      coberturas_meta_dia INT DEFAULT 0,
      cmv_cozinha DECIMAL(5,2) DEFAULT 32,
      cmv_bar DECIMAL(5,2) DEFAULT 28,
      cmv_delivery DECIMAL(5,2) DEFAULT 35,
      custo_mo_meta DECIMAL(5,2) DEFAULT 32,
      ebitda_meta DECIMAL(5,2) DEFAULT 15,
      avaliacao_meta DECIMAL(3,1) DEFAULT 4.5,
      nps_meta DECIMAL(4,1) DEFAULT 8.0
    );
    CREATE TABLE IF NOT EXISTS integracoes (
      id SERIAL PRIMARY KEY, plataforma VARCHAR(100) UNIQUE NOT NULL,
      tipo VARCHAR(50), ativo BOOLEAN DEFAULT FALSE,
      token_enc TEXT, client_id_enc TEXT, client_secret_enc TEXT,
      merchant_id VARCHAR(255), taxa_comissao DECIMAL(5,2) DEFAULT 0,
      ambiente VARCHAR(20) DEFAULT 'sandbox',
      ultimo_status VARCHAR(50) DEFAULT 'desconectado',
      ultima_sincronizacao TIMESTAMP, created_at TIMESTAMP DEFAULT NOW()
    );
    CREATE TABLE IF NOT EXISTS logs_integracoes (
      id SERIAL PRIMARY KEY, plataforma VARCHAR(100),
      endpoint TEXT, metodo VARCHAR(10), status_code INT,
      tempo_resposta_ms INT, sucesso BOOLEAN DEFAULT FALSE,
      erro_mensagem TEXT, created_at TIMESTAMP DEFAULT NOW()
    );
    CREATE TABLE IF NOT EXISTS webhooks_recebidos (
      id SERIAL PRIMARY KEY, plataforma VARCHAR(100),
      payload JSONB, processado BOOLEAN DEFAULT FALSE,
      erro TEXT, created_at TIMESTAMP DEFAULT NOW()
    );
    CREATE TABLE IF NOT EXISTS entregadores (
      id SERIAL PRIMARY KEY, nome VARCHAR(255) NOT NULL,
      telefone VARCHAR(20), veiculo VARCHAR(100),
      placa VARCHAR(20), tipo_contrato VARCHAR(50) DEFAULT 'autonomo',
      valor_por_entrega DECIMAL(10,2) DEFAULT 0,
      disponivel BOOLEAN DEFAULT TRUE, ativo BOOLEAN DEFAULT TRUE,
      created_at TIMESTAMP DEFAULT NOW()
    );
    CREATE TABLE IF NOT EXISTS zonas_entrega (
      id SERIAL PRIMARY KEY, nome VARCHAR(255) NOT NULL,
      descricao TEXT, taxa DECIMAL(10,2) DEFAULT 0,
      tempo_estimado_min INT DEFAULT 45, ativa BOOLEAN DEFAULT TRUE
    );
    CREATE TABLE IF NOT EXISTS pedidos_delivery (
      id SERIAL PRIMARY KEY,
      canal VARCHAR(50) DEFAULT 'proprio',
      plataforma_externa VARCHAR(100), id_externo VARCHAR(100),
      cliente_nome VARCHAR(255) NOT NULL, cliente_telefone VARCHAR(20),
      cliente_endereco TEXT, zona_id INT REFERENCES zonas_entrega(id),
      entregador_id INT REFERENCES entregadores(id),
      taxa_entrega DECIMAL(10,2) DEFAULT 0, subtotal DECIMAL(10,2) DEFAULT 0,
      desconto DECIMAL(10,2) DEFAULT 0, total DECIMAL(10,2) DEFAULT 0,
      forma_pagamento VARCHAR(50) DEFAULT 'dinheiro', troco DECIMAL(10,2) DEFAULT 0,
      observacoes TEXT, status VARCHAR(50) DEFAULT 'novo',
      aceito_at TIMESTAMP, preparo_at TIMESTAMP, saiu_at TIMESTAMP,
      entregue_at TIMESTAMP, cancelado_at TIMESTAMP,
      created_at TIMESTAMP DEFAULT NOW()
    );
    CREATE TABLE IF NOT EXISTS itens_delivery (
      id SERIAL PRIMARY KEY,
      pedido_id INT REFERENCES pedidos_delivery(id) ON DELETE CASCADE,
      produto_id INT REFERENCES produtos(id),
      quantidade INT DEFAULT 1, preco_unitario DECIMAL(10,2) DEFAULT 0,
      subtotal DECIMAL(10,2) DEFAULT 0, observacoes TEXT,
      status VARCHAR(50) DEFAULT 'pendente',
      pronto_at TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS historico_status_delivery (
      id SERIAL PRIMARY KEY,
      pedido_id INT REFERENCES pedidos_delivery(id) ON DELETE CASCADE,
      status VARCHAR(50), observacao TEXT,
      created_at TIMESTAMP DEFAULT NOW()
    );
    """)

    # Índices
    for idx in [
        "CREATE INDEX IF NOT EXISTS idx_comandas_status ON comandas(status)",
        "CREATE INDEX IF NOT EXISTS idx_itens_comanda ON itens_comanda(comanda_id)",
        "CREATE INDEX IF NOT EXISTS idx_produtos_cat ON produtos(categoria_id)",
        "CREATE INDEX IF NOT EXISTS idx_insumos_min ON insumos(estoque_atual,estoque_minimo)",
    ]:
        cur.execute(idx)

    # Seed: admin
    cur.execute("SELECT COUNT(*) as c FROM usuarios")
    if cur.fetchone()['c'] == 0:
        import bcrypt
        h = bcrypt.hashpw(b'Admin@123', bcrypt.gensalt()).decode()
        cur.execute(
            "INSERT INTO usuarios(nome,email,senha_hash,cargo,perfil) VALUES(%s,%s,%s,%s,%s)",
            ('Administrador', 'admin@sistema.com', h, 'Proprietário', 'proprietario')
        )

    cur.execute("SELECT COUNT(*) as c FROM empresa")
    if cur.fetchone()['c'] == 0:
        cur.execute(
            "INSERT INTO empresa(nome,tipo_estabelecimento,capacidade_mesas,capacidade_lugares) VALUES(%s,%s,%s,%s)",
            ('Meu Restaurante', 'restaurante', 10, 40)
        )

    cur.execute("SELECT COUNT(*) as c FROM categorias")
    if cur.fetchone()['c'] == 0:
        for i, cat in enumerate(['Entradas','Pratos Principais','Sobremesas','Bebidas','Petiscos']):
            cur.execute("INSERT INTO categorias(nome,ordem) VALUES(%s,%s)", (cat, i+1))

    cur.execute("SELECT COUNT(*) as c FROM mesas")
    if cur.fetchone()['c'] == 0:
        for n in range(1, 11):
            cur.execute("INSERT INTO mesas(numero,capacidade,area) VALUES(%s,%s,%s)",
                        (n, 4, 'varanda' if n > 7 else 'salao'))

    cur.execute("SELECT COUNT(*) as c FROM integracoes")
    if cur.fetchone()['c'] == 0:
        for p, t in [
            ('ifood','delivery'),('ubereats','delivery'),('rappi','delivery'),
            ('anotaai','delivery'),('goomer','delivery'),
            ('mercadopago','pagamento'),('stone','pagamento'),('pagseguro','pagamento'),
            ('cielo','pagamento'),('sumup','pagamento'),('infinitepay','pagamento'),
            ('focusnfe','fiscal'),('nfeio','fiscal'),
            ('contaazul','erp'),('omie','erp'),
            ('whatsapp','comunicacao'),('googlemeunegocios','comunicacao'),
        ]:
            cur.execute("INSERT INTO integracoes(plataforma,tipo) VALUES(%s,%s)", (p, t))

    cur.execute("SELECT COUNT(*) as c FROM custos_fixos")
    if cur.fetchone()['c'] == 0:
        for nome, val in [('Aluguel',3500),('Energia Elétrica',800),('Água e Esgoto',200),
                          ('Gás',300),('Internet',150),('Contabilidade',500)]:
            cur.execute("INSERT INTO custos_fixos(nome,valor) VALUES(%s,%s)", (nome, val))

    cur.execute("SELECT COUNT(*) as c FROM metas")
    if cur.fetchone()['c'] == 0:
        cur.execute("INSERT INTO metas DEFAULT VALUES")

    # Tabelas de Delivery
    cur.execute("""
    CREATE TABLE IF NOT EXISTS entregadores (
      id SERIAL PRIMARY KEY, nome VARCHAR(255) NOT NULL,
      telefone VARCHAR(20), cpf VARCHAR(14), veiculo VARCHAR(100),
      placa VARCHAR(10), tipo_veiculo VARCHAR(20) DEFAULT 'moto',
      pix VARCHAR(255), status VARCHAR(30) DEFAULT 'disponivel',
      ativo BOOLEAN DEFAULT TRUE, created_at TIMESTAMP DEFAULT NOW()
    );
    CREATE TABLE IF NOT EXISTS taxas_entrega (
      id SERIAL PRIMARY KEY, bairro VARCHAR(255),
      distancia_ate_km DECIMAL(5,1) DEFAULT 0,
      valor_taxa DECIMAL(8,2) DEFAULT 0,
      tempo_estimado_min INT DEFAULT 45, ativa BOOLEAN DEFAULT TRUE,
      created_at TIMESTAMP DEFAULT NOW()
    );
    CREATE TABLE IF NOT EXISTS pedidos_delivery (
      id SERIAL PRIMARY KEY, canal VARCHAR(50) DEFAULT 'proprio',
      plataforma_id VARCHAR(100), entregador_id INT REFERENCES entregadores(id),
      cliente_nome VARCHAR(255), cliente_telefone VARCHAR(20),
      cliente_endereco TEXT, cliente_bairro VARCHAR(100),
      cliente_cidade VARCHAR(100), cliente_cep VARCHAR(10),
      cliente_complemento VARCHAR(255), distancia_km DECIMAL(5,1) DEFAULT 0,
      subtotal DECIMAL(10,2) DEFAULT 0, taxa_entrega DECIMAL(8,2) DEFAULT 0,
      desconto DECIMAL(8,2) DEFAULT 0, total DECIMAL(10,2) DEFAULT 0,
      forma_pagamento VARCHAR(50) DEFAULT 'dinheiro',
      troco_para DECIMAL(10,2) DEFAULT 0, observacoes TEXT,
      motivo_cancelamento TEXT, status VARCHAR(30) DEFAULT 'novo',
      aceito_at TIMESTAMP, preparo_at TIMESTAMP, saiu_at TIMESTAMP,
      entregue_at TIMESTAMP, cancelado_at TIMESTAMP,
      created_at TIMESTAMP DEFAULT NOW()
    );
    CREATE TABLE IF NOT EXISTS itens_delivery (
      id SERIAL PRIMARY KEY,
      pedido_id INT REFERENCES pedidos_delivery(id) ON DELETE CASCADE,
      produto_id INT REFERENCES produtos(id),
      nome_produto VARCHAR(255) NOT NULL, quantidade INT DEFAULT 1,
      preco_unitario DECIMAL(10,2) DEFAULT 0,
      subtotal DECIMAL(10,2) DEFAULT 0, observacoes TEXT
    );
    """)
    cur.execute("CREATE INDEX IF NOT EXISTS idx_delivery_status ON pedidos_delivery(status);")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_delivery_data ON pedidos_delivery(created_at);")

    # Taxas de exemplo
    cur.execute("SELECT COUNT(*) as c FROM taxas_entrega")
    if cur.fetchone()['c'] == 0:
        for bairro, dist, taxa, tempo in [
            ('Centro', 2.0, 5.00, 30),
            ('Bairro Próximo', 4.0, 7.00, 40),
            ('Bairro Médio', 7.0, 10.00, 50),
            ('Bairro Distante', 12.0, 15.00, 60),
        ]:
            cur.execute(
                "INSERT INTO taxas_entrega(bairro,distancia_ate_km,valor_taxa,tempo_estimado_min) VALUES(%s,%s,%s,%s)",
                (bairro, dist, taxa, tempo)
            )


    cur.execute("""
    CREATE TABLE IF NOT EXISTS fechamentos_caixa (
      id SERIAL PRIMARY KEY,
      data DATE NOT NULL DEFAULT CURRENT_DATE,
      abertura_at TIMESTAMP DEFAULT NOW(),
      fechamento_at TIMESTAMP,
      status VARCHAR(20) DEFAULT 'aberto',
      fundo_troco DECIMAL(10,2) DEFAULT 0,
      total_dinheiro DECIMAL(10,2) DEFAULT 0,
      total_pix DECIMAL(10,2) DEFAULT 0,
      total_credito DECIMAL(10,2) DEFAULT 0,
      total_debito DECIMAL(10,2) DEFAULT 0,
      total_outros DECIMAL(10,2) DEFAULT 0,
      total_bruto DECIMAL(10,2) DEFAULT 0,
      total_descontos DECIMAL(10,2) DEFAULT 0,
      total_liquido DECIMAL(10,2) DEFAULT 0,
      total_delivery DECIMAL(10,2) DEFAULT 0,
      total_salao DECIMAL(10,2) DEFAULT 0,
      sangrias DECIMAL(10,2) DEFAULT 0,
      suprimentos DECIMAL(10,2) DEFAULT 0,
      dinheiro_contado DECIMAL(10,2) DEFAULT 0,
      diferenca DECIMAL(10,2) DEFAULT 0,
      total_comandas INT DEFAULT 0,
      total_covers INT DEFAULT 0,
      ticket_medio DECIMAL(10,2) DEFAULT 0,
      observacoes TEXT,
      operador_id INT REFERENCES usuarios(id)
    );
    CREATE TABLE IF NOT EXISTS movimentos_caixa (
      id SERIAL PRIMARY KEY,
      caixa_id INT REFERENCES fechamentos_caixa(id),
      tipo VARCHAR(20) NOT NULL,
      valor DECIMAL(10,2) NOT NULL,
      descricao TEXT,
      created_at TIMESTAMP DEFAULT NOW(),
      operador_id INT REFERENCES usuarios(id)
    );
    """)


    cur.execute("""
    CREATE TABLE IF NOT EXISTS fichas_tecnicas (
      id SERIAL PRIMARY KEY,
      produto_id INT REFERENCES produtos(id) ON DELETE CASCADE,
      produto_nome VARCHAR(255),
      categoria VARCHAR(100),
      preco_venda DECIMAL(10,2) DEFAULT 0,
      custo_ingredientes DECIMAL(10,4) DEFAULT 0,
      custo_mo_overhead DECIMAL(10,4) DEFAULT 0,
      custo_total DECIMAL(10,4) DEFAULT 0,
      cmv_percentual DECIMAL(6,4) DEFAULT 0,
      margem_valor DECIMAL(10,4) DEFAULT 0,
      ativo BOOLEAN DEFAULT TRUE,
      updated_at TIMESTAMP DEFAULT NOW()
    );
    CREATE TABLE IF NOT EXISTS ficha_ingredientes (
      id SERIAL PRIMARY KEY,
      ficha_id INT REFERENCES fichas_tecnicas(id) ON DELETE CASCADE,
      insumo_id INT REFERENCES insumos(id),
      nome_ingrediente VARCHAR(255) NOT NULL,
      quantidade DECIMAL(10,4) NOT NULL,
      unidade VARCHAR(20),
      custo_unit DECIMAL(10,6) DEFAULT 0,
      custo_total DECIMAL(10,4) DEFAULT 0
    );
    """)
    conn.commit()
