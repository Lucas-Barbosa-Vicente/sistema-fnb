-- ============================================
-- MÓDULO DELIVERY — Novas tabelas
-- Execute este SQL no Supabase (SQL Editor)
-- ============================================

CREATE TABLE IF NOT EXISTS entregadores (
  id SERIAL PRIMARY KEY,
  nome VARCHAR(255) NOT NULL,
  telefone VARCHAR(20),
  cpf VARCHAR(14),
  veiculo VARCHAR(100),
  placa VARCHAR(10),
  tipo_veiculo VARCHAR(20) DEFAULT 'moto',
  pix VARCHAR(255),
  status VARCHAR(30) DEFAULT 'disponivel',
  ativo BOOLEAN DEFAULT TRUE,
  created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS taxas_entrega (
  id SERIAL PRIMARY KEY,
  bairro VARCHAR(255),
  distancia_ate_km DECIMAL(5,1) DEFAULT 0,
  valor_taxa DECIMAL(8,2) DEFAULT 0,
  tempo_estimado_min INT DEFAULT 45,
  ativa BOOLEAN DEFAULT TRUE,
  created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS pedidos_delivery (
  id SERIAL PRIMARY KEY,
  canal VARCHAR(50) DEFAULT 'proprio',
  plataforma_id VARCHAR(100),
  entregador_id INT REFERENCES entregadores(id),
  cliente_nome VARCHAR(255),
  cliente_telefone VARCHAR(20),
  cliente_endereco TEXT,
  cliente_bairro VARCHAR(100),
  cliente_cidade VARCHAR(100),
  cliente_cep VARCHAR(10),
  cliente_complemento VARCHAR(255),
  distancia_km DECIMAL(5,1) DEFAULT 0,
  subtotal DECIMAL(10,2) DEFAULT 0,
  taxa_entrega DECIMAL(8,2) DEFAULT 0,
  desconto DECIMAL(8,2) DEFAULT 0,
  total DECIMAL(10,2) DEFAULT 0,
  forma_pagamento VARCHAR(50) DEFAULT 'dinheiro',
  troco_para DECIMAL(10,2) DEFAULT 0,
  observacoes TEXT,
  motivo_cancelamento TEXT,
  status VARCHAR(30) DEFAULT 'novo',
  data_entrega_estimada TIMESTAMP,
  aceito_at TIMESTAMP,
  preparo_at TIMESTAMP,
  saiu_at TIMESTAMP,
  entregue_at TIMESTAMP,
  cancelado_at TIMESTAMP,
  created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS itens_delivery (
  id SERIAL PRIMARY KEY,
  pedido_id INT REFERENCES pedidos_delivery(id) ON DELETE CASCADE,
  produto_id INT REFERENCES produtos(id),
  nome_produto VARCHAR(255) NOT NULL,
  quantidade INT DEFAULT 1,
  preco_unitario DECIMAL(10,2) DEFAULT 0,
  subtotal DECIMAL(10,2) DEFAULT 0,
  observacoes TEXT
);

-- Índices
CREATE INDEX IF NOT EXISTS idx_delivery_status ON pedidos_delivery(status);
CREATE INDEX IF NOT EXISTS idx_delivery_data ON pedidos_delivery(created_at);
CREATE INDEX IF NOT EXISTS idx_delivery_entregador ON pedidos_delivery(entregador_id);
CREATE INDEX IF NOT EXISTS idx_entregadores_status ON entregadores(status);

-- Dados iniciais de taxas de entrega (exemplo)
INSERT INTO taxas_entrega(bairro, distancia_ate_km, valor_taxa, tempo_estimado_min) VALUES
  ('Centro', 2.0, 5.00, 30),
  ('Bairro Próximo', 4.0, 7.00, 40),
  ('Bairro Médio', 7.0, 10.00, 50),
  ('Bairro Distante', 12.0, 15.00, 60)
ON CONFLICT DO NOTHING;
