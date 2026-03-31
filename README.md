# 🍽️ Sistema F&B
### Gestão Completa para Bares e Restaurantes

---
🚀 Tecnologias
CamadaTecnologiaBackendPython 3 + FlaskBanco de dadosPostgreSQL (Supabase)FrontendHTML + CSS + JavaScript (SPA)AutenticaçãoJWTDeployLocal / qualquer servidor Python

📦 Funcionalidades
🍽️ Operacional

Comandas digitais — abertura, adição de itens e fechamento com múltiplas formas de pagamento
Gestão de mesas — mapa visual com status em tempo real
KDS (Kitchen Display System) — tela de cozinha com atualização automática
Delivery — pedidos, entregadores, taxas e rastreamento

🧮 Fichas Técnicas & CMV

Importação em massa via Excel (190+ pratos)
Ingredientes editáveis com quantidade e unidade de medida
CMV calculado automaticamente por ingrediente
Ao alterar o preço de um insumo, todas as fichas vinculadas são recalculadas instantaneamente
Alertas de CMV por prato (🟢 saudável / 🟡 atenção / 🔴 crítico)

📦 Estoque

Cadastro de insumos com código, categoria e preço
Importação em massa da planilha de ingredientes
Movimentações de entrada e saída
Lista de compras automática baseada no estoque mínimo
Agrupamento de compras por fornecedor

💰 Financeiro

DRE mensal com receitas, despesas e CMV
Custos fixos e variáveis editáveis
Fluxo de caixa por período
Lançamentos manuais de receitas e despesas

🏧 Caixa

Abertura com fundo de troco
Sangria e suprimento
Fechamento com conferência por forma de pagamento
Histórico completo de movimentos

📋 Gestão

Cardápio com categorias, preços e descrições
Importação do cardápio via Excel
Clientes com histórico de pedidos
Reservas com controle de capacidade
Equipe com cálculo de folha e encargos
Fornecedores com prazo de entrega e contatos

## 🚀 Como Iniciar

### Opção 1 — Atalho na Área de Trabalho (recomendado)
Dê **duplo clique** no atalho `iniciar.bat` na área de trabalho.
O sistema inicia automaticamente e abre no navegador.

### Opção 2 — Pelo VS Code
```bash
python main.py
```
Acesse: **http://localhost:3000**

---

## 🔴 Como Encerrar
Feche a **janela preta do terminal** que abriu.
O sistema para automaticamente — não precisa de Ctrl+C.

---

## 🔑 Acesso
- **URL:** http://localhost:3000
- **E-mail:** admin@sistema.com
- **Senha:** Admin@123

---

## ⚙️ Configuração Inicial

### 1. Instalar dependências
```bash
pip install -r requirements.txt
```

### 2. Criar o arquivo .env
Crie um arquivo chamado `.env` na pasta `fnb-python` com o conteúdo:
```
DATABASE_URL=postgresql://seu-usuario:sua-senha@seu-host:5432/postgres
JWT_SECRET=fnb-sistema-chave-secreta-2024
PORT=3000
```
> O arquivo `.env` não está incluído no ZIP por segurança.
> Você precisa criá-lo manualmente a cada nova instalação.

---

## 🛠️ Tecnologias
- **Python 3 + Flask** — backend e servidor
- **PostgreSQL (Supabase)** — banco de dados na nuvem
- **HTML / CSS / JavaScript** — frontend dark mode
- **JWT + bcrypt** — autenticação segura

---

## 📦 Módulos

| Módulo | Descrição |
|--------|-----------|
| 📊 Dashboard | KPIs e faturamento em tempo real |
| 🧾 Comandas / POS | Pedidos, pagamentos, divisão de conta |
| 🪑 Mesas | Mapa interativo com edição de mesas |
| 📋 Cardápio | Produtos com editar, ativar/desativar, excluir e importar em massa via XLS |
| 📥 Importar XLS | Upload do cardápio em lote — adiciona novos e atualiza existentes |
| 📦 Estoque | Insumos com edição, movimentações e controle de estoque mínimo |
| 🚚 Fornecedores | Cadastro completo com edição |
| 👥 Clientes | CRM com histórico e edição completa |
| 📅 Reservas | Agenda de mesas com edição |
| 💰 Financeiro | DRE, fluxo de caixa e lançamentos |
| 👤 Equipe | Funcionários com edição de salário e contrato |
| 📈 Relatórios | Vendas, CMV e análises |
| 🛵 Delivery | Pedidos, entregadores, zonas e relatórios |
| 🔌 Integrações | iFood, Stone, WhatsApp e mais 14 |
| ⚙️ Configurações | Dados da empresa, custos e metas |

---

## ✏️ Módulos com Edição

| Módulo | Campos editáveis |
|--------|-----------------|
| Cardápio | Nome, descrição, categoria, preço, custo, disponibilidade |
| Categorias | Nome da categoria |
| Clientes | Nome, telefone, e-mail, CPF, nascimento, restrições |
| Funcionários | Nome, cargo, contrato, salário, VT, VR |
| Insumos | Nome, categoria, unidade, preço, estoque, fornecedor |
| Fornecedores | Nome, contato, telefone, e-mail, prazo de entrega |
| Mesas | Número, capacidade, área |
| Reservas | Data, horário, mesa, cliente, número de pessoas |

---

## 📥 Importação em Massa (XLS)

1. Acesse **Cardápio → 📥 Importar XLS**
2. Baixe o modelo clicando em **⬇️ Baixar Modelo XLS**
3. Preencha os produtos no arquivo a partir da linha 5
4. Faça o upload do arquivo preenchido
5. Confira a prévia e clique em **✅ Importar**

| Coluna | Obrigatório | Descrição |
|--------|-------------|-----------|
| Código Interno | Não | Se informado, atualiza o produto existente |
| Nome do Produto | Sim | Nome do item no cardápio |
| Descrição | Não | Descrição exibida no cardápio |
| Categoria | Sim | Deve existir no sistema |
| Preço Venda | Sim | Use ponto como decimal: 42.90 |
| Custo Produção | Não | Custo para produzir o item |
| Disponível Salão | Não | SIM ou NAO |
| Disponível Delivery | Não | SIM ou NAO |

---

## 🛵 Módulo Delivery

| Funcionalidade | Detalhe |
|---|---|
| Dashboard em tempo real | Pedidos ativos e entregadores disponíveis |
| Gestão de pedidos | Canal próprio (WhatsApp/site) e plataformas externas |
| Rastreamento de status | Novo → Aceito → Em preparo → Saiu → Entregue |
| Controle de entregadores | Cadastro, veículo, contrato e valor por entrega |
| Zonas de entrega | Bairros com taxa e tempo estimado configuráveis |
| Relatórios | Faturamento por canal, entregador e zona |

---

## 🔌 Integrações Disponíveis
**Delivery:** iFood, Uber Eats, Rappi, Anota Aí, Goomer
**Pagamento:** Mercado Pago, Stone, PagSeguro, Cielo, SumUp, InfinitePay
**Fiscal:** Focus NFe, NFe.io
**ERP:** Conta Azul, Omie
**Comunicação:** WhatsApp Business, Google Meu Negócio

---

## 📁 Estrutura do Projeto

```
fnb-python/
├── main.py              → servidor principal
├── db.py                → banco de dados (25+ tabelas)
├── auth.py              → autenticação JWT
├── requirements.txt     → dependências Python
├── .env                 → variáveis de ambiente (criar manualmente)
├── iniciar.bat          → atalho para iniciar o sistema
├── routes/
│   ├── __init__.py      → todas as rotas da API
│   ├── delivery.py      → módulo de delivery
│   └── importacao.py    → importação em massa via XLS
└── static/
    └── index.html       → frontend completo
```

---

## ⚡ Comandos Rápidos

```bash
python main.py                   # iniciar pelo VS Code
pip install -r requirements.txt  # instalar dependências
```

> Dica: Use o atalho iniciar.bat na área de trabalho
> para abrir o sistema com um duplo clique.

API REST
O sistema expõe uma API REST completa. Principais endpoints:
GrupoPrefixoAutenticação/api/authCardápio/api/cardapioFichas Técnicas/api/fichasEstoque/api/estoqueFinanceiro/api/financeiroCaixa/api/caixaDelivery/api/deliveryCompras/api/comprasImportação/api/importacao

📊 Importação via Excel
O sistema aceita planilhas Excel para importação em massa:

Cardápio — Nome, categoria, preço, descrição
Insumos — Código, nome, categoria, unidade, preço
Fichas Técnicas — Pratos com ingredientes, quantidades e custos


📄 Licença
MIT License — livre para uso e modificação.

👨‍💻 Autor
Desenvolvido por Lucas 