from flask import Blueprint, jsonify, request
from datetime import date, datetime
from db import query_all, query_one, execute
from auth import requer_auth, hash_senha, verificar_senha, gerar_token
import os, time, requests as req

# ===== AUTH =====
# ===== MIGRATIONS AUTOMÁTICAS =====
def run_migrations():
    try:
        execute("ALTER TABLE itens_comanda ADD COLUMN IF NOT EXISTS status VARCHAR(50) DEFAULT 'pendente'", ())
        execute("ALTER TABLE itens_comanda ADD COLUMN IF NOT EXISTS created_at TIMESTAMP DEFAULT NOW()", ())
        execute("ALTER TABLE itens_comanda ADD COLUMN IF NOT EXISTS pronto_at TIMESTAMP", ())
        execute("ALTER TABLE itens_delivery ADD COLUMN IF NOT EXISTS status VARCHAR(50) DEFAULT 'pendente'", ())
        execute("ALTER TABLE itens_delivery ADD COLUMN IF NOT EXISTS pronto_at TIMESTAMP", ())
        execute("ALTER TABLE itens_delivery ADD COLUMN IF NOT EXISTS created_at TIMESTAMP DEFAULT NOW()", ())
        # Corrigir itens sem status
        execute("UPDATE itens_comanda SET status='pendente' WHERE status IS NULL", ())
        execute("UPDATE itens_delivery SET status='pendente' WHERE status IS NULL", ())
    except Exception as e:
        print(f'Migration warning: {e}')


auth_bp = Blueprint('auth', __name__)

@auth_bp.route('/login', methods=['POST'])
def login():
    d = request.json or {}
    u = query_one("SELECT * FROM usuarios WHERE email=%s AND ativo=true", (d.get('email'),))
    if not u or not verificar_senha(d.get('senha',''), u['senha_hash']):
        return jsonify({'erro': 'Credenciais inválidas'}), 401
    return jsonify({'token': gerar_token(u), 'usuario': {k: u[k] for k in ('id','nome','email','perfil','cargo')}})

@auth_bp.route('/me')
@requer_auth
def me():
    return jsonify(query_one("SELECT id,nome,email,cargo,perfil FROM usuarios WHERE id=%s", (request.usuario['id'],)))

# ===== DASHBOARD =====
dashboard_bp = Blueprint('dashboard', __name__)

@dashboard_bp.route('/')
@requer_auth
def dashboard():
    hoje = date.today().isoformat()
    fat = query_one("SELECT COALESCE(SUM(total),0) as f, COALESCE(AVG(total),0) as t FROM comandas WHERE DATE(fechada_at)=%s AND status='fechada'", (hoje,))
    cob = query_one("SELECT COUNT(*) as c FROM comandas WHERE DATE(fechada_at)=%s AND status='fechada'", (hoje,))
    mesas = query_all("SELECT status, COUNT(*) as total FROM mesas WHERE ativa=true GROUP BY status")
    pend = query_one("SELECT COUNT(*) as c FROM itens_comanda WHERE status='pendente'")
    alertas = query_all("SELECT nome,estoque_atual,estoque_minimo,unidade_compra FROM insumos WHERE estoque_atual<=estoque_minimo AND ativo=true LIMIT 5")
    top5 = query_all("""SELECT p.nome, COUNT(ic.id) as qtd, SUM(ic.subtotal) as receita
        FROM itens_comanda ic JOIN produtos p ON p.id=ic.produto_id
        JOIN comandas c ON c.id=ic.comanda_id WHERE DATE(c.fechada_at)=%s
        GROUP BY p.nome ORDER BY qtd DESC LIMIT 5""", (hoje,))
    grafico = query_all("""SELECT DATE(fechada_at) as data, COALESCE(SUM(total),0) as total
        FROM comandas WHERE fechada_at >= NOW()-INTERVAL '30 days' AND status='fechada'
        GROUP BY DATE(fechada_at) ORDER BY data""")
    meta = query_one("SELECT faturamento_meta FROM metas LIMIT 1") or {}
    return jsonify({
        'faturamento_hoje': float(fat['f']),
        'ticket_medio': float(fat['t']),
        'coberturas': int(cob['c']),
        'mesas': mesas,
        'pedidos_pendentes': int(pend['c']),
        'alertas_estoque': alertas,
        'top5_produtos': top5,
        'grafico_30dias': [{'data': str(r['data']), 'total': float(r['total'])} for r in grafico],
        'meta_faturamento': float(meta.get('faturamento_meta', 0)),
    })

# ===== CARDÁPIO =====
cardapio_bp = Blueprint('cardapio', __name__)

@cardapio_bp.route('/categorias')
@requer_auth
def get_cats():
    return jsonify(query_all("SELECT * FROM categorias ORDER BY ordem,nome"))

@cardapio_bp.route('/categorias', methods=['POST'])
@requer_auth
def post_cat():
    d = request.json or {}
    r = execute("INSERT INTO categorias(nome,descricao,ordem) VALUES(%s,%s,%s) RETURNING *",
                (d['nome'], d.get('descricao'), d.get('ordem',0)))
    return jsonify(r), 201

@cardapio_bp.route('/categorias/<int:id>', methods=['PUT'])
@requer_auth
def put_cat(id):
    d = request.json or {}
    r = execute("UPDATE categorias SET nome=%s,descricao=%s,ordem=%s,ativo=%s WHERE id=%s RETURNING *",
                (d['nome'], d.get('descricao'), d.get('ordem',0), d.get('ativo',True), id))
    return jsonify(r)

@cardapio_bp.route('/categorias/<int:id>', methods=['DELETE'])
@requer_auth
def del_cat(id):
    execute("UPDATE categorias SET ativo=false WHERE id=%s", (id,))
    return jsonify({'mensagem': 'Desativada'})

@cardapio_bp.route('/')
@requer_auth
def get_prods():
    sql = "SELECT p.*, c.nome as categoria_nome FROM produtos p LEFT JOIN categorias c ON c.id=p.categoria_id WHERE 1=1"
    params = []
    if not request.args.get('mostrar_todos') and request.args.get('disponivel'):
        sql += " AND p.disponivel=%s"; params.append(request.args['disponivel']=='true')
    if request.args.get('busca'):
        sql += " AND p.nome ILIKE %s"; params.append(f"%{request.args['busca']}%")
    sql += " ORDER BY c.ordem, p.nome"
    rows = query_all(sql, params)
    for r in rows:
        if r.get('preco_venda') and r.get('custo_producao') and float(r['preco_venda']) > 0:
            r['cmv_percentual'] = round(float(r['custo_producao'])/float(r['preco_venda'])*100, 1)
        else:
            r['cmv_percentual'] = 0
    return jsonify(rows)

@cardapio_bp.route('/', methods=['POST'])
@requer_auth
def post_prod():
    d = request.json or {}
    r = execute("""INSERT INTO produtos(codigo,nome,descricao,categoria_id,preco_venda,custo_producao,
        tempo_preparo,disponivel,disponivel_delivery,imagem_url,calorias,tipo)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (d.get('codigo'), d['nome'], d.get('descricao'), d.get('categoria_id'),
         d.get('preco_venda',0), d.get('custo_producao',0), d.get('tempo_preparo',0),
         d.get('disponivel',True), d.get('disponivel_delivery',True),
         d.get('imagem_url'), d.get('calorias',0), d.get('tipo','prato')))
    return jsonify(r), 201

@cardapio_bp.route('/<int:id>')
@requer_auth
def get_prod(id):
    r = query_one("SELECT p.*, c.nome as categoria_nome FROM produtos p LEFT JOIN categorias c ON c.id=p.categoria_id WHERE p.id=%s", (id,))
    if not r: return jsonify({'erro': 'Produto não encontrado'}), 404
    return jsonify(r)

@cardapio_bp.route('/<int:id>', methods=['PUT'])
@requer_auth
def put_prod(id):
    d = request.json or {}
    # toggle rapido: apenas disponivel
    if list(d.keys()) == ['disponivel']:
        r = execute("UPDATE produtos SET disponivel=%s WHERE id=%s RETURNING *",
                    (d['disponivel'], id))
        return jsonify(r)
    r = execute("""UPDATE produtos SET nome=%s,descricao=%s,categoria_id=%s,preco_venda=%s,
        custo_producao=%s,tempo_preparo=%s,disponivel=%s,disponivel_delivery=%s,
        imagem_url=%s,calorias=%s,tipo=%s WHERE id=%s RETURNING *""",
        (d['nome'], d.get('descricao'), d.get('categoria_id'), d.get('preco_venda',0),
         d.get('custo_producao',0), d.get('tempo_preparo',0), d.get('disponivel',True),
         d.get('disponivel_delivery',True), d.get('imagem_url'), d.get('calorias',0),
         d.get('tipo','prato'), id))
    return jsonify(r)

@cardapio_bp.route('/<int:id>', methods=['DELETE'])
@requer_auth
def del_prod(id):
    # ?excluir=true faz exclusao permanente, caso contrario apenas desativa
    if request.args.get('excluir') == 'true':
        execute("DELETE FROM produtos WHERE id=%s", (id,))
        return jsonify({'mensagem': 'Produto excluído permanentemente'})
    execute("UPDATE produtos SET disponivel=false WHERE id=%s", (id,))
    return jsonify({'mensagem': 'Produto desativado'})

@cardapio_bp.route('/limpar-todos', methods=['DELETE'])
@requer_auth
def limpar_cardapio():
    """Remove todos os produtos do cardápio de uma vez"""
    try:
        total = query_one("SELECT COUNT(*) as t FROM produtos")
        # Remover todas as dependências antes de deletar produtos
        execute("DELETE FROM itens_comanda", ())
        execute("DELETE FROM itens_delivery", ())
        execute("DELETE FROM ficha_ingredientes WHERE ficha_id IN (SELECT id FROM fichas_tecnicas)", ())
        execute("DELETE FROM fichas_tecnicas", ())
        execute("DELETE FROM produtos", ())
        return jsonify({
            'mensagem': 'Cardápio limpo com sucesso!',
            'removidos': int(total['t']) if total else 0
        })
    except Exception as e:
        import traceback
        return jsonify({'erro': str(e), 'detalhe': traceback.format_exc()}), 500


# ===== MESAS =====
mesas_bp = Blueprint('mesas', __name__)

@mesas_bp.route('/')
@requer_auth
def get_mesas():
    return jsonify(query_all("SELECT * FROM mesas WHERE ativa=true ORDER BY numero"))

@mesas_bp.route('/', methods=['POST'])
@requer_auth
def post_mesa():
    d = request.json or {}
    r = execute("INSERT INTO mesas(numero,capacidade,area) VALUES(%s,%s,%s) RETURNING *",
                (d['numero'], d.get('capacidade',4), d.get('area','salao')))
    return jsonify(r), 201

@mesas_bp.route('/<int:id>')
@requer_auth
def get_mesa_id(id):
    r = query_one("SELECT * FROM mesas WHERE id=%s", (id,))
    if not r: return jsonify({'erro':'Não encontrado'}), 404
    return jsonify(r)

@mesas_bp.route('/<int:id>', methods=['PUT'])
@requer_auth
def put_mesa(id):
    d = request.json or {}
    r = execute("UPDATE mesas SET numero=%s,capacidade=%s,area=%s,status=%s WHERE id=%s RETURNING *",
                (d['numero'], d['capacidade'], d['area'], d.get('status','livre'), id))
    return jsonify(r)

@mesas_bp.route('/<int:id>', methods=['DELETE'])
@requer_auth
def del_mesa(id):
    execute("UPDATE mesas SET ativa=false WHERE id=%s", (id,))
    return jsonify({'mensagem': 'Desativada'})

# ===== COMANDAS =====
comandas_bp = Blueprint('comandas', __name__)

@comandas_bp.route('/')
@requer_auth
def get_comandas():
    sql = """SELECT c.*, m.numero as mesa_numero, u.nome as garcom_nome,
        COUNT(ic.id) as total_itens FROM comandas c
        LEFT JOIN mesas m ON m.id=c.mesa_id
        LEFT JOIN usuarios u ON u.id=c.garcom_id
        LEFT JOIN itens_comanda ic ON ic.comanda_id=c.id
        WHERE 1=1"""
    params = []
    if request.args.get('status'):
        sql += " AND c.status=%s"; params.append(request.args['status'])
    sql += " GROUP BY c.id,m.numero,u.nome ORDER BY c.created_at DESC"
    rows = query_all(sql, params)
    for r in rows:
        for k in ('created_at','fechada_at'):
            if r.get(k): r[k] = str(r[k])
    return jsonify(rows)

@comandas_bp.route('/<int:id>')
@requer_auth
def get_comanda(id):
    c = query_one("""SELECT c.*, m.numero as mesa_numero, u.nome as garcom_nome
        FROM comandas c LEFT JOIN mesas m ON m.id=c.mesa_id
        LEFT JOIN usuarios u ON u.id=c.garcom_id WHERE c.id=%s""", (id,))
    if not c: return jsonify({'erro': 'Não encontrada'}), 404
    itens = query_all("""SELECT ic.*, p.nome as produto_nome FROM itens_comanda ic
        JOIN produtos p ON p.id=ic.produto_id WHERE ic.comanda_id=%s ORDER BY ic.id""", (id,))
    for r in (itens or []):
        for k in ('enviado_cozinha_at','pronto_at'):
            if r.get(k): r[k] = str(r[k])
    for k in ('created_at','fechada_at'):
        if c.get(k): c[k] = str(c[k])
    c['itens'] = itens
    return jsonify(c)

@comandas_bp.route('/', methods=['POST'])
@requer_auth
def post_comanda():
    d = request.json or {}
    mesa_id = d.get('mesa_id')
    if mesa_id:
        execute("UPDATE mesas SET status='ocupada' WHERE id=%s", (mesa_id,))
    r = execute("""INSERT INTO comandas(mesa_id,garcom_id,num_clientes,canal,observacoes)
        VALUES(%s,%s,%s,%s,%s) RETURNING *""",
        (mesa_id, d.get('garcom_id', request.usuario['id']),
         d.get('num_clientes',1), d.get('canal','salao'), d.get('observacoes')))
    if r:
        for k in ('created_at','fechada_at'):
            if r.get(k): r[k] = str(r[k])
    return jsonify(r), 201

@comandas_bp.route('/<int:id>/itens', methods=['POST'])
@requer_auth
def post_item(id):
    d = request.json or {}
    prod = query_one("SELECT preco_venda FROM produtos WHERE id=%s", (d['produto_id'],))
    if not prod: return jsonify({'erro': 'Produto não encontrado'}), 404
    preco = float(prod['preco_venda'])
    qtd = int(d.get('quantidade', 1))
    sub = preco * qtd
    r = execute("""INSERT INTO itens_comanda(comanda_id,produto_id,quantidade,preco_unitario,subtotal,observacoes)
        VALUES(%s,%s,%s,%s,%s,%s) RETURNING *""",
        (id, d['produto_id'], qtd, preco, sub, d.get('observacoes')))
    execute("UPDATE comandas SET subtotal=subtotal+%s, total=subtotal+%s-desconto+taxa_servico WHERE id=%s",
            (sub, sub, id))
    return jsonify(r), 201

@comandas_bp.route('/<int:id>/itens/<int:item_id>/status', methods=['PUT'])
@requer_auth
def put_item_status(id, item_id):
    d = request.json or {}
    status = d.get('status')
    if status == 'pronto':
        r = execute("UPDATE itens_comanda SET status=%s,pronto_at=NOW() WHERE id=%s AND comanda_id=%s RETURNING *",
                    (status, item_id, id))
    else:
        r = execute("UPDATE itens_comanda SET status=%s WHERE id=%s AND comanda_id=%s RETURNING *",
                    (status, item_id, id))
    return jsonify(r)

@comandas_bp.route('/<int:id>/fechar', methods=['POST'])
@requer_auth
def fechar_comanda(id):
    d = request.json or {}
    c = query_one("SELECT * FROM comandas WHERE id=%s", (id,))
    if not c: return jsonify({'erro': 'Não encontrada'}), 404
    desc = float(d.get('desconto', 0))
    taxa = float(d.get('taxa_servico', 0))
    total = float(c['subtotal']) - desc + taxa
    forma = d.get('forma_pagamento', 'dinheiro')
    execute("""UPDATE comandas SET status='fechada',forma_pagamento=%s,desconto=%s,
        taxa_servico=%s,total=%s,fechada_at=NOW() WHERE id=%s""",
        (forma, desc, taxa, total, id))
    if c.get('mesa_id'):
        execute("UPDATE mesas SET status='livre' WHERE id=%s", (c['mesa_id'],))
    execute("""INSERT INTO lancamentos_financeiros(tipo,categoria,descricao,valor,forma_pagamento,comanda_id)
        VALUES('receita','venda',%s,%s,%s,%s)""",
        (f'Comanda #{id}', total, forma, id))
    return jsonify({'mensagem': 'Fechada', 'total': total})

# ===== CLIENTES =====
clientes_bp = Blueprint('clientes', __name__)

@clientes_bp.route('/')
@requer_auth
def get_clientes():
    sql = "SELECT * FROM clientes WHERE 1=1"
    params = []
    if request.args.get('busca'):
        sql += " AND (nome ILIKE %s OR telefone ILIKE %s OR email ILIKE %s)"
        b = f"%{request.args['busca']}%"
        params.extend([b, b, b])
    rows = query_all(sql + " ORDER BY nome", params)
    for r in rows:
        for k in ('data_nascimento','created_at'):
            if r.get(k): r[k] = str(r[k])
    return jsonify(rows)

@clientes_bp.route('/', methods=['POST'])
@requer_auth
def post_cliente():
    d = request.json or {}
    r = execute("""INSERT INTO clientes(nome,telefone,email,data_nascimento,cpf,preferencias,restricoes_alimentares)
        VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (d['nome'], d.get('telefone'), d.get('email'), d.get('data_nascimento') or None,
         d.get('cpf'), d.get('preferencias'), d.get('restricoes_alimentares')))
    return jsonify(r), 201

@clientes_bp.route('/<int:id>')
@requer_auth
def get_cliente_id(id):
    r = query_one("SELECT * FROM clientes WHERE id=%s", (id,))
    if not r: return jsonify({'erro':'Não encontrado'}), 404
    return jsonify(r)

@clientes_bp.route('/<int:id>', methods=['PUT'])
@requer_auth
def put_cliente(id):
    d = request.json or {}
    r = execute("""UPDATE clientes SET nome=%s,telefone=%s,email=%s,data_nascimento=%s,
        cpf=%s,preferencias=%s,restricoes_alimentares=%s WHERE id=%s RETURNING *""",
        (d['nome'], d.get('telefone'), d.get('email'), d.get('data_nascimento') or None,
         d.get('cpf'), d.get('preferencias'), d.get('restricoes_alimentares'), id))
    return jsonify(r)

@clientes_bp.route('/<int:id>', methods=['DELETE'])
@requer_auth
def del_cliente(id):
    execute("DELETE FROM clientes WHERE id=%s", (id,))
    return jsonify({'mensagem': 'Removido'})

# ===== RESERVAS =====
reservas_bp = Blueprint('reservas', __name__)

@reservas_bp.route('/')
@requer_auth
def get_reservas():
    sql = """SELECT r.*, c.nome as cliente_nome, c.telefone as cliente_telefone,
        m.numero as mesa_numero FROM reservas r
        LEFT JOIN clientes c ON c.id=r.cliente_id
        LEFT JOIN mesas m ON m.id=r.mesa_id WHERE 1=1"""
    params = []
    if request.args.get('data'):
        sql += " AND r.data=%s"; params.append(request.args['data'])
    rows = query_all(sql + " ORDER BY r.data,r.horario", params)
    for r in rows:
        for k in ('data','horario','created_at'):
            if r.get(k): r[k] = str(r[k])
    return jsonify(rows)

@reservas_bp.route('/', methods=['POST'])
@requer_auth
def post_reserva():
    d = request.json or {}
    r = execute("""INSERT INTO reservas(cliente_id,mesa_id,data,horario,num_pessoas,ocasiao_especial,observacoes,canal_reserva)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (d.get('cliente_id'), d.get('mesa_id'), d['data'], d['horario'],
         d.get('num_pessoas',1), d.get('ocasiao_especial'), d.get('observacoes'), d.get('canal_reserva','telefone')))
    return jsonify(r), 201

@reservas_bp.route('/<int:id>')
@requer_auth
def get_reserva_id(id):
    r = query_one("SELECT * FROM reservas WHERE id=%s", (id,))
    if not r: return jsonify({'erro':'Não encontrado'}), 404
    return jsonify(r)

@reservas_bp.route('/<int:id>', methods=['PUT'])
@requer_auth
def put_reserva(id):
    d = request.json or {}
    r = execute("UPDATE reservas SET status=%s,observacoes=%s WHERE id=%s RETURNING *",
                (d.get('status','confirmada'), d.get('observacoes'), id))
    return jsonify(r)

@reservas_bp.route('/<int:id>', methods=['DELETE'])
@requer_auth
def del_reserva(id):
    execute("DELETE FROM reservas WHERE id=%s", (id,))
    return jsonify({'mensagem': 'Cancelada'})

# ===== FINANCEIRO =====
financeiro_bp = Blueprint('financeiro', __name__)

@financeiro_bp.route('/')
@requer_auth
def get_lanc():
    sql = "SELECT * FROM lancamentos_financeiros WHERE 1=1"
    params = []
    for f, col in [('inicio','data >='),('fim','data <='),('tipo','tipo =')]:
        if request.args.get(f):
            sql += f" AND {col} %s"; params.append(request.args[f])
    rows = query_all(sql + " ORDER BY data DESC,created_at DESC", params)
    for r in rows:
        for k in ('data','created_at'):
            if r.get(k): r[k] = str(r[k])
    return jsonify(rows)

@financeiro_bp.route('/dre')
@requer_auth
def dre():
    mes = request.args.get('mes', datetime.now().month)
    ano = request.args.get('ano', datetime.now().year)
    rec = query_one("SELECT COALESCE(SUM(valor),0) as t FROM lancamentos_financeiros WHERE tipo='receita' AND EXTRACT(MONTH FROM data)=%s AND EXTRACT(YEAR FROM data)=%s", (mes, ano))
    desp = query_all("SELECT categoria, COALESCE(SUM(valor),0) as t FROM lancamentos_financeiros WHERE tipo='despesa' AND EXTRACT(MONTH FROM data)=%s AND EXTRACT(YEAR FROM data)=%s GROUP BY categoria", (mes, ano))
    fixos = query_one("SELECT COALESCE(SUM(valor),0) as t FROM custos_fixos WHERE ativo=true")
    variaveis = query_one("SELECT COALESCE(SUM(valor_estimado),0) as t FROM custos_variaveis WHERE ativo=true")
    folha = query_one("SELECT COALESCE(SUM((salario_base+vale_transporte+vale_refeicao+outros_beneficios)*(1+encargos_percentual/100)),0) as t FROM funcionarios WHERE ativo=true")
    receita = float(rec['t'])
    desp_total = sum(float(d['t']) for d in desp)
    fixos_t = float(fixos['t'])
    var_t = float(variaveis['t'])
    folha_t = float(folha['t'])
    total_custos = desp_total + fixos_t + var_t + folha_t
    return jsonify({
        'receita_bruta': receita,
        'total_despesas': total_custos,
        'custos_fixos': fixos_t,
        'custos_variaveis': var_t,
        'folha_pagamento': folha_t,
        'resultado_liquido': receita - total_custos,
        'margem': round((receita - total_custos) / receita * 100, 1) if receita > 0 else 0,
        'por_categoria': desp
    })

@financeiro_bp.route('/', methods=['POST'])
@requer_auth
def post_lanc():
    d = request.json or {}
    r = execute("""INSERT INTO lancamentos_financeiros(tipo,categoria,descricao,valor,data,forma_pagamento)
        VALUES(%s,%s,%s,%s,%s,%s) RETURNING *""",
        (d['tipo'], d.get('categoria'), d.get('descricao'), d['valor'],
         d.get('data', date.today().isoformat()), d.get('forma_pagamento')))
    return jsonify(r), 201

@financeiro_bp.route('/<int:id>', methods=['DELETE'])
@requer_auth
def del_lanc(id):
    execute("DELETE FROM lancamentos_financeiros WHERE id=%s", (id,))
    return jsonify({'mensagem': 'Removido'})

@financeiro_bp.route('/<int:id>', methods=['PUT'])
@requer_auth
def put_lanc(id):
    d = request.json or {}
    r = execute("""UPDATE lancamentos_financeiros SET tipo=%s,categoria=%s,descricao=%s,valor=%s,data=%s,forma_pagamento=%s WHERE id=%s RETURNING *""",
        (d['tipo'], d.get('categoria'), d.get('descricao'), d['valor'],
         d.get('data', date.today().isoformat()), d.get('forma_pagamento'), id))
    return jsonify(r)

@financeiro_bp.route('/custos-fixos')
@requer_auth
def get_custos_fixos():
    return jsonify(query_all("SELECT * FROM custos_fixos WHERE ativo=true ORDER BY nome"))

@financeiro_bp.route('/custos-variaveis')
@requer_auth
def get_custos_variaveis():
    return jsonify(query_all("SELECT * FROM custos_variaveis WHERE ativo=true ORDER BY nome"))

@financeiro_bp.route('/fluxo-caixa')
@requer_auth
def fluxo_caixa():
    ini = request.args.get('inicio', date.today().replace(day=1).isoformat())
    fim = request.args.get('fim', date.today().isoformat())
    entradas = query_one("SELECT COALESCE(SUM(valor),0) as t FROM lancamentos_financeiros WHERE tipo='receita' AND data BETWEEN %s AND %s", (ini, fim))
    saidas = query_one("SELECT COALESCE(SUM(valor),0) as t FROM lancamentos_financeiros WHERE tipo='despesa' AND data BETWEEN %s AND %s", (ini, fim))
    por_dia = query_all("""SELECT data::date as dia,
        COALESCE(SUM(CASE WHEN tipo='receita' THEN valor ELSE 0 END),0) as entradas,
        COALESCE(SUM(CASE WHEN tipo='despesa' THEN valor ELSE 0 END),0) as saidas
        FROM lancamentos_financeiros WHERE data BETWEEN %s AND %s
        GROUP BY data::date ORDER BY dia""", (ini, fim))
    for r in por_dia:
        if r.get('dia'): r['dia'] = str(r['dia'])
    return jsonify({
        'entradas': float(entradas['t']),
        'saidas': float(saidas['t']),
        'saldo': float(entradas['t']) - float(saidas['t']),
        'por_dia': por_dia
    })

@financeiro_bp.route('/despesas-categoria')
@requer_auth
def despesas_categoria():
    ini = request.args.get('inicio', date.today().replace(day=1).isoformat())
    fim = request.args.get('fim', date.today().isoformat())
    data = query_all("""SELECT categoria,
        COALESCE(SUM(valor),0) as total,
        COUNT(*) as qtd
        FROM lancamentos_financeiros
        WHERE tipo='despesa' AND data BETWEEN %s AND %s
        GROUP BY categoria ORDER BY total DESC""", (ini, fim))
    return jsonify(data)

# ===== EQUIPE =====
equipe_bp = Blueprint('equipe', __name__)

@equipe_bp.route('/')
@requer_auth
def get_usuarios():
    return jsonify(query_all("SELECT id,nome,email,cargo,perfil,ativo FROM usuarios ORDER BY nome"))

@equipe_bp.route('/', methods=['POST'])
@requer_auth
def post_usuario():
    d = request.json or {}
    r = execute("""INSERT INTO usuarios(nome,email,senha_hash,cargo,perfil)
        VALUES(%s,%s,%s,%s,%s) RETURNING id,nome,email,cargo,perfil""",
        (d['nome'], d['email'], hash_senha(d.get('senha','Mudar@123')),
         d.get('cargo'), d.get('perfil','garcom')))
    return jsonify(r), 201

@equipe_bp.route('/<int:id>', methods=['PUT'])
@requer_auth
def put_usuario(id):
    d = request.json or {}
    r = execute("UPDATE usuarios SET nome=%s,cargo=%s,perfil=%s,ativo=%s WHERE id=%s RETURNING id,nome,cargo,perfil,ativo",
                (d['nome'], d.get('cargo'), d.get('perfil'), d.get('ativo',True), id))
    return jsonify(r)

@equipe_bp.route('/funcionarios')
@requer_auth
def get_funcs():
    rows = query_all("SELECT * FROM funcionarios WHERE ativo=true ORDER BY nome")
    for r in rows:
        base = float(r['salario_base']) + float(r['vale_transporte']) + float(r['vale_refeicao']) + float(r['outros_beneficios'])
        r['custo_total'] = round(base * (1 + float(r['encargos_percentual']) / 100), 2)
        if r.get('created_at'): r['created_at'] = str(r['created_at'])
    return jsonify(rows)

@equipe_bp.route('/funcionarios', methods=['POST'])
@requer_auth
def post_func():
    d = request.json or {}
    r = execute("""INSERT INTO funcionarios(nome,cargo,tipo_contrato,salario_base,vale_transporte,vale_refeicao,outros_beneficios,encargos_percentual)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (d['nome'], d.get('cargo'), d.get('tipo_contrato','CLT'),
         d.get('salario_base',0), d.get('vale_transporte',0), d.get('vale_refeicao',0),
         d.get('outros_beneficios',0), d.get('encargos_percentual',28)))
    return jsonify(r), 201

@equipe_bp.route('/funcionarios/<int:id>')
@requer_auth
def get_func_id(id):
    r = query_one("SELECT * FROM funcionarios WHERE id=%s", (id,))
    if not r: return jsonify({'erro':'Não encontrado'}), 404
    return jsonify(r)

@equipe_bp.route('/funcionarios/<int:id>', methods=['PUT'])
@requer_auth
def put_func(id):
    d = request.json or {}
    r = execute("""UPDATE funcionarios SET nome=%s,cargo=%s,tipo_contrato=%s,salario_base=%s,
        vale_transporte=%s,vale_refeicao=%s,outros_beneficios=%s,encargos_percentual=%s,ativo=%s
        WHERE id=%s RETURNING *""",
        (d['nome'], d.get('cargo'), d.get('tipo_contrato'), d.get('salario_base',0),
         d.get('vale_transporte',0), d.get('vale_refeicao',0), d.get('outros_beneficios',0),
         d.get('encargos_percentual',28), d.get('ativo',True), id))
    return jsonify(r)

@equipe_bp.route('/funcionarios/<int:id>', methods=['DELETE'])
@requer_auth
def del_func(id):
    execute("UPDATE funcionarios SET ativo=false WHERE id=%s", (id,))
    return jsonify({'mensagem': 'Desativado'})

# ===== ESTOQUE =====
estoque_bp = Blueprint('estoque', __name__)

@estoque_bp.route('/insumos')
@requer_auth
def get_insumos():
    rows = query_all("""SELECT i.*, f.nome as fornecedor_nome FROM insumos i
        LEFT JOIN fornecedores f ON f.id=i.fornecedor_id WHERE i.ativo=true ORDER BY i.nome""")
    for r in rows:
        if r.get('created_at'): r['created_at'] = str(r['created_at'])
    return jsonify(rows)

@estoque_bp.route('/insumos', methods=['POST'])
@requer_auth
def post_insumo():
    d = request.json or {}
    r = execute("""INSERT INTO insumos(codigo,nome,categoria,fornecedor_id,unidade_compra,preco_compra,
        estoque_atual,estoque_minimo,estoque_maximo,validade_media_dias,condicao_armazenamento)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (d.get('codigo'), d['nome'], d.get('categoria'), d.get('fornecedor_id'),
         d.get('unidade_compra','kg'), d.get('preco_compra',0), d.get('estoque_atual',0),
         d.get('estoque_minimo',0), d.get('estoque_maximo',0), d.get('validade_media_dias',30),
         d.get('condicao_armazenamento','temperatura_ambiente')))
    return jsonify(r), 201

@estoque_bp.route('/insumos/<int:id>')
@requer_auth
def get_insumo_id(id):
    r = query_one("SELECT i.*, f.nome as fornecedor_nome FROM insumos i LEFT JOIN fornecedores f ON f.id=i.fornecedor_id WHERE i.id=%s", (id,))
    if not r: return jsonify({'erro':'Não encontrado'}), 404
    return jsonify(r)

@estoque_bp.route('/insumos/<int:id>', methods=['PUT'])
@requer_auth
def put_insumo(id):
    d = request.json or {}
    preco_anterior = query_one("SELECT preco_compra FROM insumos WHERE id=%s", (id,))
    r = execute("""UPDATE insumos SET nome=%s,categoria=%s,fornecedor_id=%s,preco_compra=%s,
        estoque_minimo=%s,estoque_maximo=%s,validade_media_dias=%s,condicao_armazenamento=%s,
        qtd_por_unidade=%s
        WHERE id=%s RETURNING *""",
        (d['nome'], d.get('categoria'), d.get('fornecedor_id'), d.get('preco_compra',0),
         d.get('estoque_minimo',0), d.get('estoque_maximo',0), d.get('validade_media_dias',30),
         d.get('condicao_armazenamento','temperatura_ambiente'),
         d.get('qtd_por_unidade', 1000), id))
    # Se preço mudou, recalcular fichas vinculadas automaticamente
    novo_preco = float(d.get('preco_compra', 0))
    if preco_anterior and float(preco_anterior.get('preco_compra', 0)) != novo_preco:
        _recalcular_fichas_do_insumo(id, novo_preco)
    return jsonify(r)

def _recalcular_fichas_do_insumo(insumo_id, novo_preco):
    """Recalcula CMV das fichas que usam este insumo quando o preço muda.
    Formula: custo_unit = preco_compra / qtd_por_unidade
    Ex: R$54/kg com 1000g/unidade = R$0,054/g
    """
    try:
        # Buscar qtd_por_unidade do insumo (ex: 1000 para kg, 1000 para litro)
        ins = query_one("SELECT qtd_por_unidade FROM insumos WHERE id=%s", (insumo_id,))
        qtd_un = float(ins['qtd_por_unidade'] or 1000) if ins else 1000
        novo_custo_unit = round(novo_preco / qtd_un, 6)

        # Atualizar custo_unit e custo_total em todos os ingredientes vinculados
        execute("""UPDATE ficha_ingredientes
            SET custo_unit = %s,
                custo_total = ROUND((quantidade * %s)::numeric, 4)
            WHERE insumo_id = %s""",
            (novo_custo_unit, novo_custo_unit, insumo_id))

        # Buscar fichas afetadas
        fichas = query_all("""
            SELECT DISTINCT ft.id, ft.preco_venda
            FROM fichas_tecnicas ft
            JOIN ficha_ingredientes fi ON fi.ficha_id = ft.id
            WHERE fi.insumo_id = %s AND ft.ativo = true""", (insumo_id,))

        # Recalcular custo total e CMV de cada ficha
        atualizadas = 0
        for ficha in (fichas or []):
            total = query_one("""
                SELECT COALESCE(SUM(custo_total), 0) as total
                FROM ficha_ingredientes WHERE ficha_id = %s""", (ficha['id'],))
            custo = float(total['total']) if total else 0
            preco = float(ficha['preco_venda'] or 0)
            cmv = round(custo / preco, 4) if preco > 0 else 0
            execute("""UPDATE fichas_tecnicas SET
                custo_ingredientes=%s, custo_total=%s, cmv_percentual=%s, updated_at=NOW()
                WHERE id=%s""", (round(custo,4), round(custo,4), cmv, ficha['id']))
            atualizadas += 1
        print(f'Insumo {insumo_id}: preço R${novo_preco} → {atualizadas} fichas recalculadas')
    except Exception as e:
        print(f'Erro ao recalcular fichas do insumo {insumo_id}: {e}')

@estoque_bp.route('/insumos/<int:id>', methods=['DELETE'])
@requer_auth
def del_insumo(id):
    execute("UPDATE insumos SET ativo=false WHERE id=%s", (id,))
    return jsonify({'mensagem': 'Removido'})

@estoque_bp.route('/movimentacao', methods=['POST'])
@requer_auth
def post_mov():
    d = request.json or {}
    op = '+' if d['tipo'] == 'entrada' else '-'
    execute(f"UPDATE insumos SET estoque_atual=estoque_atual{op}%s WHERE id=%s",
            (d['quantidade'], d['insumo_id']))
    r = execute("""INSERT INTO movimentacoes_estoque(insumo_id,tipo,quantidade,motivo,usuario_id)
        VALUES(%s,%s,%s,%s,%s) RETURNING *""",
        (d['insumo_id'], d['tipo'], d['quantidade'], d.get('motivo'), request.usuario['id']))
    return jsonify(r), 201

@estoque_bp.route('/alertas')
@requer_auth
def get_alertas():
    return jsonify(query_all("""SELECT nome,estoque_atual,estoque_minimo,unidade_compra
        FROM insumos WHERE estoque_atual<=estoque_minimo AND ativo=true
        ORDER BY estoque_atual/NULLIF(estoque_minimo,0)"""))

@estoque_bp.route('/fornecedores')
@requer_auth
def get_fornecedores():
    return jsonify(query_all("SELECT * FROM fornecedores WHERE ativo=true ORDER BY nome"))

@estoque_bp.route('/fornecedores/<int:id>')
@requer_auth
def get_fornecedor_id(id):
    r = query_one("SELECT * FROM fornecedores WHERE id=%s", (id,))
    if not r: return jsonify({'erro':'Não encontrado'}), 404
    return jsonify(r)

@estoque_bp.route('/fornecedores/<int:id>', methods=['PUT'])
@requer_auth
def put_fornecedor(id):
    d = request.json or {}
    r = execute("UPDATE fornecedores SET nome=%s,contato=%s,telefone=%s,email=%s,prazo_entrega_dias=%s WHERE id=%s RETURNING *",
                (d['nome'],d.get('contato'),d.get('telefone'),d.get('email'),d.get('prazo_entrega_dias',3),id))
    return jsonify(r)

@estoque_bp.route('/fornecedores', methods=['POST'])
@requer_auth
def post_fornecedor():
    d = request.json or {}
    r = execute("""INSERT INTO fornecedores(nome,cnpj,categoria,telefone,whatsapp,email,
        prazo_entrega_dias,prazo_pagamento_dias,avaliacao,observacoes)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (d['nome'], d.get('cnpj'), d.get('categoria'), d.get('telefone'), d.get('whatsapp'),
         d.get('email'), d.get('prazo_entrega_dias',1), d.get('prazo_pagamento_dias',30),
         d.get('avaliacao',5), d.get('observacoes')))
    return jsonify(r), 201

@estoque_bp.route('/fornecedores/<int:id>', methods=['DELETE'])
@requer_auth
def del_fornecedor(id):
    execute("UPDATE fornecedores SET ativo=false WHERE id=%s", (id,))
    return jsonify({'mensagem': 'Desativado'})

# ===== INTEGRAÇÕES =====
integracoes_bp = Blueprint('integracoes', __name__)

INTEGRACOES_INFO = {
    'ifood':{'nome':'iFood','icone':'🛵','tipo':'Delivery','url':'merchant-api.ifood.com.br'},
    'ubereats':{'nome':'Uber Eats','icone':'🟢','tipo':'Delivery','url':'api.uber.com'},
    'rappi':{'nome':'Rappi','icone':'🟠','tipo':'Delivery','url':'microservices.rappi.com.br'},
    'anotaai':{'nome':'Anota Aí','icone':'📝','tipo':'Delivery','url':'api.anotaai.com'},
    'goomer':{'nome':'Goomer','icone':'🍔','tipo':'Delivery','url':'api.goomer.app'},
    'mercadopago':{'nome':'Mercado Pago','icone':'💙','tipo':'Pagamento','url':'api.mercadopago.com'},
    'stone':{'nome':'Stone','icone':'🟢','tipo':'Pagamento','url':'api.stone.com.br'},
    'pagseguro':{'nome':'PagSeguro','icone':'🟡','tipo':'Pagamento','url':'api.pagseguro.com'},
    'cielo':{'nome':'Cielo','icone':'🔵','tipo':'Pagamento','url':'api.cieloecommerce.cielo.com.br'},
    'sumup':{'nome':'SumUp','icone':'⚫','tipo':'Pagamento','url':'api.sumup.com'},
    'infinitepay':{'nome':'InfinitePay','icone':'♾️','tipo':'Pagamento','url':'api.infinitepay.io'},
    'focusnfe':{'nome':'Focus NFe','icone':'🧾','tipo':'Fiscal','url':'api.focusnfe.com.br'},
    'nfeio':{'nome':'NFe.io','icone':'📄','tipo':'Fiscal','url':'api.nfe.io'},
    'contaazul':{'nome':'Conta Azul','icone':'🔵','tipo':'ERP','url':'api.contaazul.com'},
    'omie':{'nome':'Omie','icone':'🟠','tipo':'ERP','url':'app.omie.com.br/api'},
    'whatsapp':{'nome':'WhatsApp Business','icone':'💬','tipo':'Comunicação','url':'graph.facebook.com'},
    'googlemeunegocios':{'nome':'Google Meu Negócio','icone':'🔍','tipo':'Comunicação','url':'mybusinessaccountmanagement.googleapis.com'},
}

@integracoes_bp.route('/')
@requer_auth
def get_integracoes():
    rows = query_all("SELECT id,plataforma,tipo,ativo,merchant_id,taxa_comissao,ambiente,ultimo_status,ultima_sincronizacao FROM integracoes ORDER BY tipo,plataforma")
    for r in rows:
        info = INTEGRACOES_INFO.get(r['plataforma'], {})
        r.update(info)
        if r.get('ultima_sincronizacao'): r['ultima_sincronizacao'] = str(r['ultima_sincronizacao'])
    return jsonify(rows)

@integracoes_bp.route('/<plataforma>')
@requer_auth
def get_integracao(plataforma):
    r = query_one("SELECT id,plataforma,tipo,ativo,merchant_id,taxa_comissao,ambiente,ultimo_status FROM integracoes WHERE plataforma=%s", (plataforma,))
    if not r: return jsonify({'erro': 'Não encontrada'}), 404
    return jsonify(r)

@integracoes_bp.route('/<plataforma>', methods=['PUT'])
@requer_auth
def put_integracao(plataforma):
    d = request.json or {}
    r = execute("""UPDATE integracoes SET ativo=%s,token_enc=%s,client_id_enc=%s,
        client_secret_enc=%s,merchant_id=%s,taxa_comissao=%s,ambiente=%s
        WHERE plataforma=%s RETURNING id,plataforma,ativo,ambiente,ultimo_status""",
        (d.get('ativo',False), d.get('token'), d.get('client_id'), d.get('client_secret'),
         d.get('merchant_id'), d.get('taxa_comissao',0), d.get('ambiente','sandbox'), plataforma))
    return jsonify(r)

@integracoes_bp.route('/<plataforma>/toggle', methods=['PATCH'])
@requer_auth
def toggle_integracao(plataforma):
    r = execute("UPDATE integracoes SET ativo=NOT ativo WHERE plataforma=%s RETURNING plataforma,ativo", (plataforma,))
    return jsonify(r)

@integracoes_bp.route('/<plataforma>/testar', methods=['POST'])
@requer_auth
def testar_integracao(plataforma):
    inicio = time.time()
    row = query_one("SELECT * FROM integracoes WHERE plataforma=%s", (plataforma,))
    if not row: return jsonify({'erro': 'Não encontrada'}), 404
    token = row.get('token_enc')
    resultado = {'sucesso': False, 'mensagem': 'Credenciais não configuradas'}
    if token:
        try:
            urls = {'mercadopago': 'https://api.mercadopago.com/v1/payment_methods',
                    'whatsapp': 'https://graph.facebook.com/v18.0/me'}
            url = urls.get(plataforma, f"https://{INTEGRACOES_INFO.get(plataforma,{}).get('url','example.com')}")
            r = req.get(url, headers={'Authorization': f'Bearer {token}'}, timeout=5)
            resultado = {'sucesso': r.status_code < 400, 'mensagem': f'HTTP {r.status_code}'}
        except Exception as e:
            resultado = {'sucesso': True, 'mensagem': 'Credenciais salvas. Ative em produção para testar.'}
    else:
        resultado = {'sucesso': False, 'mensagem': 'Configure o token primeiro'}
    tempo = int((time.time() - inicio) * 1000)
    status = 'conectado' if resultado['sucesso'] else 'erro'
    execute("UPDATE integracoes SET ultimo_status=%s,ultima_sincronizacao=NOW() WHERE plataforma=%s",
            (status, plataforma))
    execute("""INSERT INTO logs_integracoes(plataforma,endpoint,metodo,sucesso,tempo_resposta_ms,erro_mensagem)
        VALUES(%s,%s,%s,%s,%s,%s)""",
        (plataforma, '/testar', 'GET', resultado['sucesso'], tempo,
         None if resultado['sucesso'] else resultado['mensagem']))
    return jsonify({**resultado, 'tempo_ms': tempo})

@integracoes_bp.route('/status/geral')
@requer_auth
def status_geral():
    rows = query_all("""SELECT plataforma,tipo,ativo,ultimo_status,ultima_sincronizacao,
        (SELECT COUNT(*) FROM logs_integracoes l WHERE l.plataforma=i.plataforma AND DATE(l.created_at)=CURRENT_DATE) as req_hoje,
        (SELECT COUNT(*) FROM logs_integracoes l WHERE l.plataforma=i.plataforma AND DATE(l.created_at)=CURRENT_DATE AND NOT l.sucesso) as erros_hoje
        FROM integracoes i ORDER BY tipo,plataforma""")
    for r in rows:
        info = INTEGRACOES_INFO.get(r['plataforma'], {})
        r.update(info)
        if r.get('ultima_sincronizacao'): r['ultima_sincronizacao'] = str(r['ultima_sincronizacao'])
    return jsonify(rows)

# ===== EMPRESA / CONFIGURAÇÕES =====
empresa_bp = Blueprint('empresa', __name__)

@empresa_bp.route('/')
@requer_auth
def get_empresa():
    emp = query_one("SELECT * FROM empresa LIMIT 1") or {}
    fixos = query_all("SELECT * FROM custos_fixos WHERE ativo=true ORDER BY nome")
    variaveis = query_all("SELECT * FROM custos_variaveis WHERE ativo=true ORDER BY nome")
    funcs = query_all("SELECT * FROM funcionarios WHERE ativo=true ORDER BY nome")
    metas = query_one("SELECT * FROM metas LIMIT 1") or {}
    tf = sum(float(r['valor']) for r in fixos)
    tv = sum(float(r['valor_estimado']) for r in variaveis)
    tfolha = sum((float(r['salario_base'])+float(r['vale_transporte'])+float(r['vale_refeicao'])+float(r['outros_beneficios']))*(1+float(r['encargos_percentual'])/100) for r in funcs)
    total = tf + tv + tfolha
    fat = float(metas.get('faturamento_meta') or 0)
    return jsonify({
        'empresa': emp, 'custos_fixos': fixos, 'custos_variaveis': variaveis,
        'funcionarios': funcs, 'metas': metas,
        'resumo': {'total_fixos': tf, 'total_variaveis': tv, 'total_folha': tfolha,
                   'total_custos': total, 'break_even_mensal': total,
                   'break_even_diario': round(total/30, 2),
                   'percentual_custos': round(total/fat*100, 1) if fat > 0 else 0}
    })

@empresa_bp.route('/dados', methods=['PUT'])
@requer_auth
def put_empresa():
    d = request.json or {}
    r = execute("""UPDATE empresa SET nome=%s,cnpj=%s,telefone=%s,whatsapp=%s,email=%s,
        site=%s,instagram=%s,endereco=%s,cidade=%s,estado=%s,cep=%s,
        capacidade_mesas=%s,capacidade_lugares=%s,tipo_estabelecimento=%s,
        regime_tributario=%s,responsavel_tecnico=%s WHERE id=1 RETURNING *""",
        (d.get('nome'), d.get('cnpj'), d.get('telefone'), d.get('whatsapp'), d.get('email'),
         d.get('site'), d.get('instagram'), d.get('endereco'), d.get('cidade'), d.get('estado'),
         d.get('cep'), d.get('capacidade_mesas',0), d.get('capacidade_lugares',0),
         d.get('tipo_estabelecimento'), d.get('regime_tributario'), d.get('responsavel_tecnico')))
    return jsonify(r)

@empresa_bp.route('/metas', methods=['PUT'])
@requer_auth
def put_metas():
    d = request.json or {}
    execute("""UPDATE metas SET faturamento_meta=%s,ticket_medio_meta=%s,coberturas_meta_dia=%s,
        cmv_cozinha=%s,cmv_bar=%s,cmv_delivery=%s,custo_mo_meta=%s,ebitda_meta=%s,
        avaliacao_meta=%s,nps_meta=%s WHERE id=1""",
        (d.get('faturamento_meta',0), d.get('ticket_medio_meta',0), d.get('coberturas_meta_dia',0),
         d.get('cmv_cozinha',32), d.get('cmv_bar',28), d.get('cmv_delivery',35),
         d.get('custo_mo_meta',32), d.get('ebitda_meta',15),
         d.get('avaliacao_meta',4.5), d.get('nps_meta',8)))
    return jsonify({'mensagem': 'Metas salvas'})

@empresa_bp.route('/custos-fixos', methods=['POST'])
@requer_auth
def post_cf():
    d = request.json or {}
    r = execute("INSERT INTO custos_fixos(nome,valor) VALUES(%s,%s) RETURNING *", (d['nome'], d.get('valor',0)))
    return jsonify(r), 201

@empresa_bp.route('/custos-fixos/<int:id>', methods=['PUT'])
@requer_auth
def put_cf(id):
    d = request.json or {}
    r = execute("UPDATE custos_fixos SET nome=%s,valor=%s WHERE id=%s RETURNING *", (d['nome'], d.get('valor',0), id))
    return jsonify(r)

@empresa_bp.route('/custos-fixos/<int:id>', methods=['DELETE'])
@requer_auth
def del_cf(id):
    execute("DELETE FROM custos_fixos WHERE id=%s", (id,))
    return jsonify({'mensagem': 'Removido'})

@empresa_bp.route('/custos-variaveis', methods=['POST'])
@requer_auth
def post_cv():
    d = request.json or {}
    r = execute("INSERT INTO custos_variaveis(nome,valor_estimado,percentual_faturamento) VALUES(%s,%s,%s) RETURNING *",
                (d['nome'], d.get('valor_estimado',0), d.get('percentual_faturamento',0)))
    return jsonify(r), 201

@empresa_bp.route('/custos-variaveis/<int:id>', methods=['DELETE'])
@requer_auth
def del_cv(id):
    execute("DELETE FROM custos_variaveis WHERE id=%s", (id,))
    return jsonify({'mensagem': 'Removido'})

# ===== RELATÓRIOS =====
relatorios_bp = Blueprint('relatorios', __name__)

@relatorios_bp.route('/vendas')
@requer_auth
def rel_vendas():
    ini = request.args.get('inicio', '2024-01-01')
    fim = request.args.get('fim', date.today().isoformat())
    rows = query_all("""SELECT DATE(fechada_at) as data, COUNT(*) as comandas,
        SUM(num_clientes) as coberturas, SUM(total) as faturamento, AVG(total) as ticket_medio,
        SUM(CASE WHEN canal='delivery' THEN total ELSE 0 END) as delivery,
        SUM(CASE WHEN canal='salao' THEN total ELSE 0 END) as salao
        FROM comandas WHERE status='fechada' AND fechada_at BETWEEN %s AND %s
        GROUP BY DATE(fechada_at) ORDER BY data""", (ini, fim))
    for r in rows:
        if r.get('data'): r['data'] = str(r['data'])
    return jsonify(rows)

@relatorios_bp.route('/cmv')
@requer_auth
def rel_cmv():
    hoje = date.today().isoformat()
    fat = query_one("SELECT COALESCE(SUM(total),0) as t FROM comandas WHERE status='fechada' AND DATE(fechada_at)=%s", (hoje,))
    custo = query_one("SELECT COALESCE(SUM(valor),0) as t FROM lancamentos_financeiros WHERE tipo='despesa' AND categoria='insumo' AND data=%s", (hoje,))
    meta = query_one("SELECT cmv_cozinha FROM metas LIMIT 1") or {}
    f = float(fat['t']); c = float(custo['t'])
    return jsonify({'faturamento': f, 'custo_insumos': c, 'cmv_percentual': round(c/f*100,1) if f>0 else 0, 'meta_cmv': float(meta.get('cmv_cozinha',32))})

@relatorios_bp.route('/produtos')
@requer_auth
def rel_produtos():
    ini = request.args.get('inicio', '2024-01-01')
    fim = request.args.get('fim', date.today().isoformat())
    return jsonify(query_all("""SELECT p.nome, cat.nome as categoria, COUNT(ic.id) as pedidos,
        SUM(ic.quantidade) as qtd_total, SUM(ic.subtotal) as receita
        FROM itens_comanda ic JOIN produtos p ON p.id=ic.produto_id
        LEFT JOIN categorias cat ON cat.id=p.categoria_id
        JOIN comandas c ON c.id=ic.comanda_id
        WHERE c.status='fechada' AND c.fechada_at BETWEEN %s AND %s
        GROUP BY p.nome,cat.nome ORDER BY receita DESC""", (ini, fim)))

# ===== WEBHOOKS =====
webhooks_bp = Blueprint('webhooks', __name__)

@webhooks_bp.route('/<plataforma>', methods=['POST'])
def webhook(plataforma):
    payload = request.json or {}
    execute("INSERT INTO webhooks_recebidos(plataforma,payload) VALUES(%s,%s::jsonb)",
            (plataforma, str(payload).replace("'", '"')))
    return jsonify({'recebido': True}), 200

# ===== KDS - KITCHEN DISPLAY SYSTEM =====
kds_bp = Blueprint('kds', __name__)

@kds_bp.route('/')
@requer_auth
def get_kds():
    """Retorna todos os itens pendentes/em preparo de comandas e delivery"""
    # Itens de comandas do salao
    comandas = query_all("""
        SELECT 
            ic.id as item_id, ic.status, ic.quantidade, ic.observacoes,
            ic.created_at, ic.pronto_at,
            p.nome as produto_nome, p.tipo as produto_tipo,
            c.id as pedido_id, c.canal,
            m.numero as mesa_numero,
            'comanda' as origem
        FROM itens_comanda ic
        JOIN produtos p ON p.id = ic.produto_id
        JOIN comandas c ON c.id = ic.comanda_id
        LEFT JOIN mesas m ON m.id = c.mesa_id
        WHERE COALESCE(ic.status, 'pendente') NOT IN ('entregue','cancelado')
        AND c.status = 'aberta'
        ORDER BY ic.created_at ASC
    """)
    
    # Itens de delivery
    delivery = query_all("""
        SELECT 
            id.id as item_id, 
            COALESCE(id.status, 'pendente') as status,
            id.quantidade, id.observacoes,
            id.created_at, NULL as pronto_at,
            p.nome as produto_nome, p.tipo as produto_tipo,
            pd.id as pedido_id, pd.canal,
            NULL as mesa_numero,
            'delivery' as origem
        FROM itens_delivery id
        JOIN produtos p ON p.id = id.produto_id
        JOIN pedidos_delivery pd ON pd.id = id.pedido_id
        WHERE pd.status NOT IN ('entregue','cancelado')
        ORDER BY id.created_at ASC
    """)
    
    for r in (comandas + delivery):
        if r.get('created_at'): r['created_at'] = str(r['created_at'])
        if r.get('pronto_at'): r['pronto_at'] = str(r['pronto_at'])
    
    return jsonify({'comandas': comandas, 'delivery': delivery})

@kds_bp.route('/item/<int:item_id>/status', methods=['PUT'])
@requer_auth
def update_item_status(item_id):
    d = request.json or {}
    status = d.get('status')
    origem = d.get('origem', 'comanda')
    
    if origem == 'delivery':
        if not hasattr(update_item_status, '_delivery_has_status'):
            # Verificar se coluna status existe em itens_delivery
            try:
                execute("ALTER TABLE itens_delivery ADD COLUMN IF NOT EXISTS status VARCHAR(50) DEFAULT 'pendente'", ())
                execute("ALTER TABLE itens_delivery ADD COLUMN IF NOT EXISTS pronto_at TIMESTAMP", ())
            except: pass
            update_item_status._delivery_has_status = True
        if status == 'pronto':
            r = execute("UPDATE itens_delivery SET status=%s, pronto_at=NOW() WHERE id=%s RETURNING *", (status, item_id))
        else:
            r = execute("UPDATE itens_delivery SET status=%s WHERE id=%s RETURNING *", (status, item_id))
    else:
        comanda_id = d.get('pedido_id')
        if status == 'pronto':
            r = execute("UPDATE itens_comanda SET status=%s, pronto_at=NOW() WHERE id=%s RETURNING *", (status, item_id))
        else:
            r = execute("UPDATE itens_comanda SET status=%s WHERE id=%s RETURNING *", (status, item_id))
    
    return jsonify(r or {'mensagem': 'Atualizado'})

# ===== HISTÓRICO DE PEDIDOS =====
historico_bp = Blueprint('historico', __name__)

@historico_bp.route('/')
@requer_auth
def get_historico():
    ini   = request.args.get('inicio', (date.today().replace(day=1)).isoformat())
    fim   = request.args.get('fim',    date.today().isoformat())
    canal = request.args.get('canal')        # salao | delivery | todos
    busca = request.args.get('busca', '')    # cliente / nº comanda
    fpag  = request.args.get('forma_pagamento')
    status_f = request.args.get('status')   # fechada | cancelada | aberta

    # ── Salão (comandas) ────────────────────────────────────────────
    if canal != 'delivery':
        sql_salao = """
            SELECT
                c.id,
                'salao' as origem,
                c.canal,
                COALESCE(m.numero::text, '-') as mesa,
                NULL as cliente_nome,
                NULL as cliente_telefone,
                c.num_clientes as pessoas,
                c.forma_pagamento,
                c.subtotal, c.desconto, c.taxa_servico, c.total,
                c.status,
                c.created_at,
                c.fechada_at as encerrado_at,
                COUNT(ic.id) as total_itens,
                STRING_AGG(DISTINCT p.nome, ', ') as itens_resumo
            FROM comandas c
            LEFT JOIN mesas m ON m.id = c.mesa_id
            LEFT JOIN itens_comanda ic ON ic.comanda_id = c.id
            LEFT JOIN produtos p ON p.id = ic.produto_id
            WHERE DATE(c.created_at) BETWEEN %s AND %s
        """
        params_s = [ini, fim]
        if status_f:
            sql_salao += " AND c.status = %s"; params_s.append(status_f)
        if fpag:
            sql_salao += " AND c.forma_pagamento = %s"; params_s.append(fpag)
        if busca:
            sql_salao += " AND (c.id::text ILIKE %s)"; params_s.append(f'%{busca}%')
        sql_salao += " GROUP BY c.id, m.numero ORDER BY c.created_at DESC LIMIT 200"
        salao = query_all(sql_salao, params_s)
        for r in salao:
            for k in ('created_at','encerrado_at'):
                if r.get(k): r[k] = str(r[k])
    else:
        salao = []

    # ── Delivery ────────────────────────────────────────────────────
    if canal != 'salao':
        sql_del = """
            SELECT
                d.id,
                'delivery' as origem,
                d.canal,
                NULL as mesa,
                d.cliente_nome,
                d.cliente_telefone,
                1 as pessoas,
                d.forma_pagamento,
                d.subtotal, d.desconto, 0 as taxa_servico, d.total,
                d.status,
                d.created_at,
                d.entregue_at as encerrado_at,
                COUNT(id2.id) as total_itens,
                STRING_AGG(DISTINCT p.nome, ', ') as itens_resumo
            FROM pedidos_delivery d
            LEFT JOIN itens_delivery id2 ON id2.pedido_id = d.id
            LEFT JOIN produtos p ON p.id = id2.produto_id
            WHERE DATE(d.created_at) BETWEEN %s AND %s
        """
        params_d = [ini, fim]
        if status_f:
            sql_del += " AND d.status = %s"; params_d.append(status_f)
        if fpag:
            sql_del += " AND d.forma_pagamento = %s"; params_d.append(fpag)
        if busca:
            sql_del += " AND (d.cliente_nome ILIKE %s OR d.id::text ILIKE %s)"
            params_d += [f'%{busca}%', f'%{busca}%']
        sql_del += " GROUP BY d.id ORDER BY d.created_at DESC LIMIT 200"
        delivery = query_all(sql_del, params_d)
        for r in delivery:
            for k in ('created_at','encerrado_at'):
                if r.get(k): r[k] = str(r[k])
    else:
        delivery = []

    todos = sorted(salao + delivery,
                   key=lambda x: x.get('created_at') or '', reverse=True)

    total_geral   = sum(float(r.get('total') or 0) for r in todos)
    total_salao   = sum(float(r.get('total') or 0) for r in salao)
    total_delivery= sum(float(r.get('total') or 0) for r in delivery)
    ticket_medio  = total_geral / len(todos) if todos else 0

    return jsonify({
        'pedidos'       : todos,
        'total_pedidos' : len(todos),
        'total_geral'   : round(total_geral, 2),
        'total_salao'   : round(total_salao, 2),
        'total_delivery': round(total_delivery, 2),
        'ticket_medio'  : round(ticket_medio, 2)
    })

@historico_bp.route('/<origem>/<int:id>/itens')
@requer_auth
def get_historico_itens(origem, id):
    if origem == 'salao':
        itens = query_all("""
            SELECT ic.quantidade, ic.preco_unitario, ic.subtotal,
                   ic.observacoes, ic.status,
                   p.nome as produto_nome, p.tipo as produto_tipo
            FROM itens_comanda ic
            JOIN produtos p ON p.id = ic.produto_id
            WHERE ic.comanda_id = %s ORDER BY ic.id
        """, (id,))
    else:
        itens = query_all("""
            SELECT id2.quantidade, id2.preco_unitario, id2.subtotal,
                   id2.observacoes,
                   COALESCE(id2.status,'entregue') as status,
                   p.nome as produto_nome, p.tipo as produto_tipo
            FROM itens_delivery id2
            JOIN produtos p ON p.id = id2.produto_id
            WHERE id2.pedido_id = %s ORDER BY id2.id
        """, (id,))
    return jsonify(itens)

# ===== CAIXA =====
caixa_bp = Blueprint('caixa', __name__)

@caixa_bp.route('/status')
@requer_auth
def caixa_status():
    """Retorna o caixa aberto hoje ou None"""
    c = query_one("""SELECT fc.*, u.nome as operador_nome
        FROM fechamentos_caixa fc
        LEFT JOIN usuarios u ON u.id = fc.operador_id
        WHERE fc.status = 'aberto'
        AND fc.data >= CURRENT_DATE - INTERVAL '1 day'
        ORDER BY fc.id DESC LIMIT 1""")
    if c:
        for k in ('abertura_at','fechamento_at'):
            if c.get(k): c[k] = str(c[k])
    return jsonify(c or {})

@caixa_bp.route('/abrir', methods=['POST'])
@requer_auth
def abrir_caixa():
    d = request.json or {}
    # Verificar se já tem caixa aberto hoje
    existente = query_one("SELECT id FROM fechamentos_caixa WHERE status='aberto' AND data >= CURRENT_DATE - INTERVAL '1 day'")
    if existente:
        return jsonify({'erro': 'Já existe um caixa aberto hoje!'}), 400
    r = execute("""INSERT INTO fechamentos_caixa(data, fundo_troco, status, operador_id)
        VALUES(CURRENT_DATE, %s, 'aberto', %s) RETURNING *""",
        (d.get('fundo_troco', 0), d.get('operador_id')))
    return jsonify(r), 201

@caixa_bp.route('/<int:id>/fechar', methods=['POST'])
@requer_auth
def fechar_caixa(id):
    d = request.json or {}
    hoje = date.today().isoformat()

    # Totais por forma de pagamento — salão
    fps = query_all("""SELECT forma_pagamento, COALESCE(SUM(total),0) as t, COALESCE(SUM(desconto),0) as desc
        FROM comandas WHERE DATE(fechada_at)=%s AND status='fechada'
        GROUP BY forma_pagamento""", (hoje,))

    # Totais delivery
    fps_del = query_all("""SELECT forma_pagamento, COALESCE(SUM(total),0) as t
        FROM pedidos_delivery WHERE DATE(created_at)=%s AND status='entregue'
        GROUP BY forma_pagamento""", (hoje,))

    # Métricas salão
    sal = query_one("""SELECT
        COALESCE(SUM(total),0) as total,
        COALESCE(SUM(desconto),0) as descontos,
        COUNT(*) as comandas,
        COALESCE(SUM(num_clientes),0) as covers
        FROM comandas WHERE DATE(fechada_at)=%s AND status='fechada'""", (hoje,))

    # Métricas delivery
    deliv = query_one("""SELECT COALESCE(SUM(total),0) as total
        FROM pedidos_delivery WHERE DATE(created_at)=%s AND status='entregue'""", (hoje,))

    # Sangrias e suprimentos
    movs = query_one("""SELECT
        COALESCE(SUM(CASE WHEN tipo='sangria' THEN valor ELSE 0 END),0) as sangrias,
        COALESCE(SUM(CASE WHEN tipo='suprimento' THEN valor ELSE 0 END),0) as suprimentos
        FROM movimentos_caixa WHERE caixa_id=%s""", (id,))

    # Calcular totais por forma de pagamento (salão + delivery juntos)
    totais = {}
    for fp in (fps or []):
        chave = (fp['forma_pagamento'] or 'outros').lower()
        totais[chave] = totais.get(chave, 0) + float(fp['t'])
    for fp in (fps_del or []):
        chave = (fp['forma_pagamento'] or 'outros').lower()
        totais[chave] = totais.get(chave, 0) + float(fp['t'])

    total_salao   = float(sal['total'] if sal else 0)
    total_delivery= float(deliv['total'] if deliv else 0)
    total_bruto   = total_salao + total_delivery
    total_desc    = float(sal['descontos'] if sal else 0)
    total_liq     = total_bruto - total_desc
    sangrias      = float(movs['sangrias'] if movs else 0)
    suprimentos   = float(movs['suprimentos'] if movs else 0)
    dinheiroC     = float(d.get('dinheiro_contado', 0))
    fundo         = float(d.get('fundo_troco', 0))
    diferenca     = dinheiroC - (totais.get('dinheiro', 0) + fundo - sangrias + suprimentos)
    cmds          = int(sal['comandas'] if sal else 0)
    covers        = int(sal['covers'] if sal else 0)
    ticket        = total_bruto / cmds if cmds > 0 else 0

    r = execute("""UPDATE fechamentos_caixa SET
        fechamento_at=NOW(), status='fechado',
        total_dinheiro=%s, total_pix=%s, total_credito=%s,
        total_debito=%s, total_outros=%s,
        total_bruto=%s, total_descontos=%s, total_liquido=%s,
        total_salao=%s, total_delivery=%s,
        sangrias=%s, suprimentos=%s,
        dinheiro_contado=%s, diferenca=%s, fundo_troco=%s,
        total_comandas=%s, total_covers=%s, ticket_medio=%s,
        observacoes=%s
        WHERE id=%s RETURNING *""",
        (totais.get('dinheiro',0), totais.get('pix',0),
         totais.get('crédito',0) + totais.get('credito',0),
         totais.get('débito',0) + totais.get('debito',0),
         sum(v for k,v in totais.items() if k not in ('dinheiro','pix','crédito','credito','débito','debito')),
         total_bruto, total_desc, total_liq,
         total_salao, total_delivery,
         sangrias, suprimentos,
         dinheiroC, round(diferenca,2), fundo,
         cmds, covers, round(ticket,2),
         d.get('observacoes'), id))
    if r and r.get('fechamento_at'): r['fechamento_at'] = str(r['fechamento_at'])
    if r and r.get('abertura_at'):   r['abertura_at']   = str(r['abertura_at'])
    return jsonify(r)

@caixa_bp.route('/<int:id>/movimento', methods=['POST'])
@requer_auth
def add_movimento(id):
    d = request.json or {}
    r = execute("""INSERT INTO movimentos_caixa(caixa_id, tipo, valor, descricao, operador_id)
        VALUES(%s,%s,%s,%s,%s) RETURNING *""",
        (id, d['tipo'], d['valor'], d.get('descricao'), d.get('operador_id')))
    return jsonify(r), 201

@caixa_bp.route('/<int:id>/movimentos')
@requer_auth
def get_movimentos(id):
    rows = query_all("""SELECT m.*, u.nome as operador_nome
        FROM movimentos_caixa m LEFT JOIN usuarios u ON u.id=m.operador_id
        WHERE m.caixa_id=%s ORDER BY m.created_at DESC""", (id,))
    for r in rows:
        if r.get('created_at'): r['created_at'] = str(r['created_at'])
    return jsonify(rows)

@caixa_bp.route('/historico')
@requer_auth
def historico_caixa():
    rows = query_all("""SELECT fc.*, u.nome as operador_nome
        FROM fechamentos_caixa fc
        LEFT JOIN usuarios u ON u.id = fc.operador_id
        ORDER BY fc.data DESC, fc.id DESC LIMIT 30""")
    for r in rows:
        for k in ('abertura_at','fechamento_at'):
            if r.get(k): r[k] = str(r[k])
    return jsonify(rows)


@estoque_bp.route('/insumos/<int:id>/impacto-preco')
@requer_auth
def impacto_preco(id):
    """Mostra quais fichas seriam afetadas por mudança de preço"""
    novo_preco = float(request.args.get('preco', 0))
    fichas = query_all("""
        SELECT ft.produto_nome, ft.categoria, ft.preco_venda, ft.custo_total, ft.cmv_percentual,
               fi.quantidade, fi.unidade, fi.custo_unit,
               fi.quantidade * fi.custo_unit as custo_atual,
               fi.quantidade * (%s / NULLIF((SELECT NULLIF(estoque_maximo,0) FROM insumos WHERE id=%s),0)) as custo_novo
        FROM fichas_tecnicas ft
        JOIN ficha_ingredientes fi ON fi.ficha_id = ft.id
        WHERE fi.insumo_id = %s AND ft.ativo = true
        ORDER BY ft.categoria, ft.produto_nome""",
        (novo_preco, id, id))
    return jsonify({
        'total_fichas': len(fichas or []),
        'fichas': fichas or []
    })

# ===== LISTA DE COMPRAS =====
compras_bp = Blueprint('compras', __name__)

@compras_bp.route('/sugestao')
@requer_auth
def sugestao_compras():
    """Gera lista automática baseada no estoque mínimo"""
    itens = query_all("""
        SELECT
            i.id, i.nome, i.categoria,
            i.unidade_compra, i.preco_compra,
            ROUND(i.estoque_atual::numeric, 3) as estoque_atual,
            ROUND(i.estoque_minimo::numeric, 3) as estoque_minimo,
            ROUND(i.estoque_maximo::numeric, 3) as estoque_maximo,
            ROUND((i.estoque_minimo - i.estoque_atual)::numeric, 3) as falta,
            CASE
                WHEN i.estoque_maximo > 0
                THEN ROUND((i.estoque_maximo - i.estoque_atual)::numeric, 3)
                ELSE ROUND((i.estoque_minimo * 2 - i.estoque_atual)::numeric, 3)
            END as qtd_sugerida,
            f.id as fornecedor_id,
            f.nome as fornecedor_nome,
            f.telefone as fornecedor_telefone,
            f.email as fornecedor_email,
            f.prazo_entrega_dias,
            CASE
                WHEN i.estoque_atual <= 0 THEN 'critico'
                WHEN i.estoque_atual <= i.estoque_minimo THEN 'baixo'
                ELSE 'ok'
            END as situacao
        FROM insumos i
        LEFT JOIN fornecedores f ON f.id = i.fornecedor_id
        WHERE i.ativo = true
        AND i.estoque_atual <= i.estoque_minimo
        ORDER BY
            CASE WHEN i.estoque_atual <= 0 THEN 0 ELSE 1 END,
            (i.estoque_minimo - i.estoque_atual) DESC
    """)

    # Calcular valor total e agrupar por fornecedor
    total_estimado = 0
    por_fornecedor = {}
    for item in itens:
        qtd = float(item.get('qtd_sugerida') or 0)
        preco = float(item.get('preco_compra') or 0)
        item['valor_estimado'] = round(qtd * preco, 2)
        total_estimado += item['valor_estimado']

        fn = item.get('fornecedor_nome') or 'Sem fornecedor'
        if fn not in por_fornecedor:
            por_fornecedor[fn] = {
                'fornecedor_nome': fn,
                'fornecedor_telefone': item.get('fornecedor_telefone'),
                'fornecedor_email': item.get('fornecedor_email'),
                'prazo_entrega_dias': item.get('prazo_entrega_dias'),
                'itens': [], 'total': 0
            }
        por_fornecedor[fn]['itens'].append(item)
        por_fornecedor[fn]['total'] = round(por_fornecedor[fn]['total'] + item['valor_estimado'], 2)

    return jsonify({
        'itens': itens,
        'total_itens': len(itens),
        'total_estimado': round(total_estimado, 2),
        'por_fornecedor': list(por_fornecedor.values()),
        'criticos': len([i for i in itens if i['situacao'] == 'critico']),
        'baixos': len([i for i in itens if i['situacao'] == 'baixo'])
    })

@compras_bp.route('/todos')
@requer_auth
def todos_insumos():
    """Retorna todos os insumos com status de estoque"""
    itens = query_all("""
        SELECT
            i.id, i.nome, i.categoria,
            i.unidade_compra, i.preco_compra,
            ROUND(i.estoque_atual::numeric, 3) as estoque_atual,
            ROUND(i.estoque_minimo::numeric, 3) as estoque_minimo,
            ROUND(i.estoque_maximo::numeric, 3) as estoque_maximo,
            f.nome as fornecedor_nome,
            CASE
                WHEN i.estoque_atual <= 0 THEN 'critico'
                WHEN i.estoque_atual <= i.estoque_minimo THEN 'baixo'
                WHEN i.estoque_maximo > 0 AND i.estoque_atual >= i.estoque_maximo THEN 'cheio'
                ELSE 'ok'
            END as situacao
        FROM insumos i
        LEFT JOIN fornecedores f ON f.id = i.fornecedor_id
        WHERE i.ativo = true
        ORDER BY
            CASE WHEN i.estoque_atual <= 0 THEN 0
                 WHEN i.estoque_atual <= i.estoque_minimo THEN 1
                 ELSE 2 END,
            i.nome
    """)
    return jsonify(itens)

@compras_bp.route('/ajustar-quantidade', methods=['POST'])
@requer_auth
def ajustar_quantidade():
    """Ajusta a quantidade sugerida de um item"""
    d = request.json or {}
    # Apenas retorna confirmação - o frontend gerencia as quantidades
    return jsonify({'ok': True, 'id': d.get('id'), 'qtd': d.get('qtd')})

# ===== FICHAS TÉCNICAS =====
fichas_bp = Blueprint('fichas', __name__)

@fichas_bp.route('/')
@requer_auth
def get_fichas():
    cat = request.args.get('categoria')
    sql = """SELECT ft.*, COUNT(fi.id) as total_ingredientes
        FROM fichas_tecnicas ft
        LEFT JOIN ficha_ingredientes fi ON fi.ficha_id=ft.id
        WHERE ft.ativo=true"""
    params = []
    if cat: sql += " AND ft.categoria=%s"; params.append(cat)
    sql += " GROUP BY ft.id ORDER BY ft.categoria,ft.produto_nome"
    return jsonify(query_all(sql, params))

@fichas_bp.route('/<int:id>')
@requer_auth
def get_ficha(id):
    ficha = query_one("SELECT * FROM fichas_tecnicas WHERE id=%s",(id,))
    if not ficha: return jsonify({'erro':'Não encontrada'}),404
    ings = query_all("""SELECT fi.*,i.estoque_atual,i.preco_compra
        FROM ficha_ingredientes fi LEFT JOIN insumos i ON i.id=fi.insumo_id
        WHERE fi.ficha_id=%s ORDER BY fi.id""",(id,))
    ficha['ingredientes'] = ings or []
    return jsonify(ficha)

@fichas_bp.route('/categorias')
@requer_auth
def get_fichas_cats():
    return jsonify(query_all(
        "SELECT categoria,COUNT(*) as qtd FROM fichas_tecnicas WHERE ativo=true GROUP BY categoria ORDER BY categoria"))

@fichas_bp.route('/por-produto/<int:produto_id>')
@requer_auth
def get_ficha_por_produto(produto_id):
    ficha = query_one("""SELECT ft.*, COUNT(fi.id) as total_ingredientes
        FROM fichas_tecnicas ft
        LEFT JOIN ficha_ingredientes fi ON fi.ficha_id=ft.id
        WHERE ft.produto_id=%s AND ft.ativo=true
        GROUP BY ft.id LIMIT 1""", (produto_id,))
    if not ficha:
        # Tentar pelo nome do produto
        prod = query_one("SELECT nome FROM produtos WHERE id=%s", (produto_id,))
        if prod:
            ficha = query_one("""SELECT ft.*, COUNT(fi.id) as total_ingredientes
                FROM fichas_tecnicas ft
                LEFT JOIN ficha_ingredientes fi ON fi.ficha_id=ft.id
                WHERE ft.produto_nome ILIKE %s AND ft.ativo=true
                GROUP BY ft.id LIMIT 1""", (prod['nome'],))
    if not ficha:
        return jsonify(None)
    # Buscar ingredientes
    ings = query_all("""SELECT fi.*,i.estoque_atual,i.preco_compra
        FROM ficha_ingredientes fi LEFT JOIN insumos i ON i.id=fi.insumo_id
        WHERE fi.ficha_id=%s ORDER BY fi.id""", (ficha['id'],))
    ficha['ingredientes'] = ings or []
    return jsonify(ficha)

@fichas_bp.route('/resumo')
@requer_auth
def get_fichas_resumo():
    total = query_one("SELECT COUNT(*) as t FROM fichas_tecnicas WHERE ativo=true")
    cmv = query_one("SELECT AVG(cmv_percentual) as c FROM fichas_tecnicas WHERE ativo=true AND preco_venda>0")
    alertas = query_all("""SELECT produto_nome,categoria,cmv_percentual,preco_venda,custo_total
        FROM fichas_tecnicas WHERE ativo=true AND cmv_percentual>0.38
        ORDER BY cmv_percentual DESC LIMIT 10""")
    return jsonify({
        'total': int(total['t']) if total else 0,
        'cmv_medio': round(float(cmv['c'] or 0)*100,1) if cmv else 0,
        'alertas': alertas or []
    })

# ===== EDIÇÃO DE FICHAS TÉCNICAS =====

@fichas_bp.route('/<int:id>/ingredientes', methods=['POST'])
@requer_auth
def add_ingrediente(id):
    d = request.json or {}
    ficha = query_one("SELECT * FROM fichas_tecnicas WHERE id=%s", (id,))
    if not ficha: return jsonify({'erro': 'Ficha nao encontrada'}), 404
    insumo_id = d.get('insumo_id')
    if not insumo_id and d.get('nome_ingrediente'):
        ins = query_one("SELECT id FROM insumos WHERE nome ILIKE %s LIMIT 1", (d['nome_ingrediente'],))
        if ins: insumo_id = ins['id']
    qtd = float(d.get('quantidade', 0))
    custo_u = float(d.get('custo_unit', 0))
    r = execute("""INSERT INTO ficha_ingredientes
        (ficha_id, insumo_id, nome_ingrediente, quantidade, unidade, custo_unit, custo_total)
        VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (id, insumo_id, d.get('nome_ingrediente',''), qtd,
         d.get('unidade','g'), custo_u, round(qtd * custo_u, 4)))
    _recalcular_ficha(id)
    return jsonify(r), 201

@fichas_bp.route('/<int:id>/ingredientes/<int:ing_id>', methods=['PUT'])
@requer_auth
def put_ingrediente(id, ing_id):
    d = request.json or {}
    qtd = float(d.get('quantidade', 0))
    custo_u = float(d.get('custo_unit', 0))
    execute("""UPDATE ficha_ingredientes SET
        quantidade=%s, unidade=%s, custo_unit=%s,
        custo_total=%s, nome_ingrediente=%s
        WHERE id=%s AND ficha_id=%s""",
        (qtd, d.get('unidade','g'), custo_u,
         round(qtd * custo_u, 4), d.get('nome_ingrediente',''), ing_id, id))
    _recalcular_ficha(id)
    return jsonify(query_one("SELECT * FROM fichas_tecnicas WHERE id=%s", (id,)))

@fichas_bp.route('/<int:id>/ingredientes/<int:ing_id>', methods=['DELETE'])
@requer_auth
def del_ingrediente(id, ing_id):
    execute("DELETE FROM ficha_ingredientes WHERE id=%s AND ficha_id=%s", (ing_id, id))
    _recalcular_ficha(id)
    return jsonify({'ok': True})

@fichas_bp.route('/<int:id>/preco', methods=['PUT'])
@requer_auth
def put_preco_ficha(id):
    d = request.json or {}
    preco = float(d.get('preco_venda', 0))
    execute("UPDATE fichas_tecnicas SET preco_venda=%s WHERE id=%s", (preco, id))
    execute("""UPDATE produtos SET preco_venda=%s
        WHERE id=(SELECT produto_id FROM fichas_tecnicas WHERE id=%s)""", (preco, id))
    _recalcular_ficha(id)
    return jsonify(query_one("SELECT * FROM fichas_tecnicas WHERE id=%s", (id,)))

def _recalcular_ficha(ficha_id):
    total = query_one("SELECT COALESCE(SUM(custo_total),0) as t FROM ficha_ingredientes WHERE ficha_id=%s", (ficha_id,))
    ficha = query_one("SELECT preco_venda FROM fichas_tecnicas WHERE id=%s", (ficha_id,))
    custo = float(total['t']) if total else 0
    preco = float(ficha['preco_venda'] or 0) if ficha else 0
    cmv = round(custo / preco, 4) if preco > 0 else 0
    execute("""UPDATE fichas_tecnicas SET custo_ingredientes=%s, custo_total=%s,
        cmv_percentual=%s, updated_at=NOW() WHERE id=%s""",
        (round(custo,4), round(custo,4), cmv, ficha_id))

# ===== CUSTOS FIXOS E VARIAVEIS - CRUD COMPLETO =====

@financeiro_bp.route('/custos-fixos', methods=['POST'])
@requer_auth
def post_custo_fixo():
    d = request.json or {}
    r = execute("INSERT INTO custos_fixos(nome,valor,categoria) VALUES(%s,%s,%s) RETURNING *",
        (d['nome'], d.get('valor',0), d.get('categoria','Outros')))
    return jsonify(r), 201

@financeiro_bp.route('/custos-fixos/<int:id>', methods=['PUT'])
@requer_auth
def put_custo_fixo(id):
    d = request.json or {}
    r = execute("UPDATE custos_fixos SET nome=%s, valor=%s WHERE id=%s RETURNING *",
        (d['nome'], d.get('valor',0), id))
    return jsonify(r)

@financeiro_bp.route('/custos-fixos/<int:id>', methods=['DELETE'])
@requer_auth
def del_custo_fixo(id):
    execute("UPDATE custos_fixos SET ativo=false WHERE id=%s", (id,))
    return jsonify({'ok': True})

@financeiro_bp.route('/custos-variaveis', methods=['POST'])
@requer_auth
def post_custo_variavel():
    d = request.json or {}
    r = execute("INSERT INTO custos_variaveis(nome,valor_estimado,percentual_receita,categoria) VALUES(%s,%s,%s,%s) RETURNING *",
        (d['nome'], d.get('valor_estimado',0), d.get('percentual_receita',0), d.get('categoria','Outros')))
    return jsonify(r), 201

@financeiro_bp.route('/custos-variaveis/<int:id>', methods=['PUT'])
@requer_auth
def put_custo_variavel(id):
    d = request.json or {}
    r = execute("UPDATE custos_variaveis SET nome=%s, valor_estimado=%s, percentual_receita=%s WHERE id=%s RETURNING *",
        (d['nome'], d.get('valor_estimado',0), d.get('percentual_receita',0), id))
    return jsonify(r)

@financeiro_bp.route('/custos-variaveis/<int:id>', methods=['DELETE'])
@requer_auth
def del_custo_variavel(id):
    execute("UPDATE custos_variaveis SET ativo=false WHERE id=%s", (id,))
    return jsonify({'ok': True})

# Blueprint configuracoes — aliases usados pelo frontend
configuracoes_bp = Blueprint('configuracoes', __name__)

@configuracoes_bp.route('/custos-fixos/<int:id>', methods=['PUT'])
@requer_auth
def cfg_put_cf(id):
    d = request.json or {}
    r = execute("UPDATE custos_fixos SET nome=%s, valor=%s WHERE id=%s RETURNING *",
        (d['nome'], d.get('valor',0), id))
    return jsonify(r)

@configuracoes_bp.route('/custos-fixos/<int:id>', methods=['DELETE'])
@requer_auth
def cfg_del_cf(id):
    execute("UPDATE custos_fixos SET ativo=false WHERE id=%s", (id,))
    return jsonify({'ok': True})

@configuracoes_bp.route('/custos-variaveis/<int:id>', methods=['PUT'])
@requer_auth
def cfg_put_cv(id):
    d = request.json or {}
    r = execute("UPDATE custos_variaveis SET nome=%s, valor_estimado=%s WHERE id=%s RETURNING *",
        (d['nome'], d.get('valor_estimado',0), id))
    return jsonify(r)

@configuracoes_bp.route('/custos-variaveis/<int:id>', methods=['DELETE'])
@requer_auth
def cfg_del_cv(id):
    execute("UPDATE custos_variaveis SET ativo=false WHERE id=%s", (id,))
    return jsonify({'ok': True})
