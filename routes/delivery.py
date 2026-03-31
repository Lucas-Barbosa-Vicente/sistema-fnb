from flask import Blueprint, jsonify, request
from datetime import date
from db import query_all, query_one, execute
from auth import requer_auth

delivery_bp = Blueprint('delivery', __name__)

# ===== PEDIDOS =====

@delivery_bp.route('/')
@requer_auth
def get_pedidos():
    sql = """SELECT d.*, e.nome as entregador_nome, z.nome as zona_nome, z.taxa as taxa_zona
        FROM pedidos_delivery d
        LEFT JOIN entregadores e ON e.id=d.entregador_id
        LEFT JOIN zonas_entrega z ON z.id=d.zona_id WHERE 1=1"""
    params = []
    for f,col in [('status','d.status'),('canal','d.canal')]:
        if request.args.get(f):
            sql += f" AND {col}=%s"; params.append(request.args[f])
    if request.args.get('data'):
        sql += " AND DATE(d.created_at)=%s"; params.append(request.args['data'])
    rows = query_all(sql + " ORDER BY d.created_at DESC", params)
    for r in rows:
        for k in ('created_at','aceito_at','preparo_at','saiu_at','entregue_at','cancelado_at'):
            if r.get(k): r[k] = str(r[k])
    return jsonify(rows)

@delivery_bp.route('/<int:id>')
@requer_auth
def get_pedido(id):
    r = query_one("""SELECT d.*, e.nome as entregador_nome, e.telefone as entregador_tel, z.nome as zona_nome
        FROM pedidos_delivery d
        LEFT JOIN entregadores e ON e.id=d.entregador_id
        LEFT JOIN zonas_entrega z ON z.id=d.zona_id WHERE d.id=%s""", (id,))
    if not r: return jsonify({'erro': 'Não encontrado'}), 404
    itens = query_all("SELECT i.*, p.nome as produto_nome FROM itens_delivery i JOIN produtos p ON p.id=i.produto_id WHERE i.pedido_id=%s", (id,))
    hist = query_all("SELECT * FROM historico_status_delivery WHERE pedido_id=%s ORDER BY created_at", (id,))
    for k in ('created_at','aceito_at','preparo_at','saiu_at','entregue_at','cancelado_at'):
        if r.get(k): r[k] = str(r[k])
    for h in hist:
        if h.get('created_at'): h['created_at'] = str(h['created_at'])
    r['itens'] = itens; r['historico'] = hist
    return jsonify(r)

@delivery_bp.route('/', methods=['POST'])
@requer_auth
def post_pedido():
    d = request.json or {}
    taxa = 0.0
    if d.get('zona_id'):
        z = query_one("SELECT taxa FROM zonas_entrega WHERE id=%s", (d['zona_id'],))
        if z: taxa = float(z['taxa'])
    subtotal = float(d.get('subtotal', 0))
    total = subtotal + taxa - float(d.get('desconto', 0))
    r = execute("""INSERT INTO pedidos_delivery(canal,plataforma_externa,id_externo,
        cliente_nome,cliente_telefone,cliente_endereco,zona_id,taxa_entrega,
        subtotal,desconto,total,forma_pagamento,troco,observacoes,status)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'novo') RETURNING *""",
        (d.get('canal','proprio'), d.get('plataforma_externa'), d.get('id_externo'),
         d['cliente_nome'], d.get('cliente_telefone'), d.get('cliente_endereco'),
         d.get('zona_id'), taxa, subtotal, d.get('desconto',0), total,
         d.get('forma_pagamento','dinheiro'), d.get('troco',0), d.get('observacoes')))
    if r:
        for item in (d.get('itens') or []):
            prod = query_one("SELECT preco_venda FROM produtos WHERE id=%s", (item['produto_id'],))
            preco = float(prod['preco_venda']) if prod else 0
            execute("INSERT INTO itens_delivery(pedido_id,produto_id,quantidade,preco_unitario,subtotal,observacoes) VALUES(%s,%s,%s,%s,%s,%s)",
                    (r['id'], item['produto_id'], item['quantidade'], preco, preco*item['quantidade'], item.get('observacoes')))
        execute("INSERT INTO historico_status_delivery(pedido_id,status,observacao) VALUES(%s,'novo','Pedido recebido')", (r['id'],))
        if r.get('created_at'): r['created_at'] = str(r['created_at'])
    return jsonify(r), 201

@delivery_bp.route('/<int:id>/status', methods=['PUT'])
@requer_auth
def update_status(id):
    d = request.json or {}
    novo = d.get('status')
    campos = {'aceito':'aceito_at','em_preparo':'preparo_at','saiu':'saiu_at','entregue':'entregue_at','cancelado':'cancelado_at'}
    campo = campos.get(novo)
    if campo:
        r = execute(f"UPDATE pedidos_delivery SET status=%s,{campo}=NOW() WHERE id=%s RETURNING *", (novo, id))
    else:
        r = execute("UPDATE pedidos_delivery SET status=%s WHERE id=%s RETURNING *", (novo, id))
    execute("INSERT INTO historico_status_delivery(pedido_id,status,observacao) VALUES(%s,%s,%s)",
            (id, novo, d.get('observacao','')))
    if r:
        for k in ('created_at','aceito_at','preparo_at','saiu_at','entregue_at','cancelado_at'):
            if r.get(k): r[k] = str(r[k])
    return jsonify(r)

@delivery_bp.route('/<int:id>/entregador', methods=['PUT'])
@requer_auth
def atribuir_entregador(id):
    d = request.json or {}
    r = execute("UPDATE pedidos_delivery SET entregador_id=%s WHERE id=%s RETURNING *", (d['entregador_id'], id))
    execute("INSERT INTO historico_status_delivery(pedido_id,status,observacao) VALUES(%s,'entregador_atribuido','Entregador atribuído')", (id,))
    return jsonify(r)

@delivery_bp.route('/<int:id>', methods=['DELETE'])
@requer_auth
def cancelar(id):
    d = request.json or {}
    execute("UPDATE pedidos_delivery SET status='cancelado',cancelado_at=NOW() WHERE id=%s", (id,))
    execute("INSERT INTO historico_status_delivery(pedido_id,status,observacao) VALUES(%s,'cancelado',%s)",
            (id, d.get('motivo','Cancelado pelo operador')))
    return jsonify({'mensagem': 'Cancelado'})

# ===== ENTREGADORES =====

@delivery_bp.route('/entregadores')
@requer_auth
def get_entregadores():
    return jsonify(query_all("""SELECT e.*,
        (SELECT COUNT(*) FROM pedidos_delivery p WHERE p.entregador_id=e.id AND DATE(p.created_at)=CURRENT_DATE) as entregas_hoje,
        (SELECT COUNT(*) FROM pedidos_delivery p WHERE p.entregador_id=e.id AND p.status='saiu') as em_rota
        FROM entregadores e WHERE e.ativo=true ORDER BY e.nome"""))

@delivery_bp.route('/entregadores', methods=['POST'])
@requer_auth
def post_entregador():
    d = request.json or {}
    r = execute("""INSERT INTO entregadores(nome,telefone,veiculo,placa,tipo_contrato,valor_por_entrega,disponivel,ativo)
        VALUES(%s,%s,%s,%s,%s,%s,true,true) RETURNING *""",
        (d['nome'], d.get('telefone'), d.get('veiculo'), d.get('placa'),
         d.get('tipo_contrato','autonomo'), d.get('valor_por_entrega',0)))
    return jsonify(r), 201

@delivery_bp.route('/entregadores/<int:id>', methods=['PUT'])
@requer_auth
def put_entregador(id):
    d = request.json or {}
    r = execute("""UPDATE entregadores SET nome=%s,telefone=%s,veiculo=%s,placa=%s,
        tipo_contrato=%s,valor_por_entrega=%s,disponivel=%s,ativo=%s WHERE id=%s RETURNING *""",
        (d['nome'],d.get('telefone'),d.get('veiculo'),d.get('placa'),
         d.get('tipo_contrato'),d.get('valor_por_entrega',0),
         d.get('disponivel',True),d.get('ativo',True),id))
    return jsonify(r)

@delivery_bp.route('/entregadores/<int:id>', methods=['DELETE'])
@requer_auth
def del_entregador(id):
    execute("UPDATE entregadores SET ativo=false WHERE id=%s", (id,))
    return jsonify({'mensagem': 'Desativado'})

# ===== ZONAS DE ENTREGA =====

@delivery_bp.route('/zonas')
@requer_auth
def get_zonas():
    return jsonify(query_all("SELECT * FROM zonas_entrega WHERE ativa=true ORDER BY nome"))

@delivery_bp.route('/zonas', methods=['POST'])
@requer_auth
def post_zona():
    d = request.json or {}
    r = execute("INSERT INTO zonas_entrega(nome,descricao,taxa,tempo_estimado_min,ativa) VALUES(%s,%s,%s,%s,true) RETURNING *",
                (d['nome'], d.get('descricao'), d.get('taxa',0), d.get('tempo_estimado_min',45)))
    return jsonify(r), 201

@delivery_bp.route('/zonas/<int:id>', methods=['PUT'])
@requer_auth
def put_zona(id):
    d = request.json or {}
    r = execute("UPDATE zonas_entrega SET nome=%s,descricao=%s,taxa=%s,tempo_estimado_min=%s,ativa=%s WHERE id=%s RETURNING *",
                (d['nome'],d.get('descricao'),d.get('taxa',0),d.get('tempo_estimado_min',45),d.get('ativa',True),id))
    return jsonify(r)

@delivery_bp.route('/zonas/<int:id>', methods=['DELETE'])
@requer_auth
def del_zona(id):
    execute("UPDATE zonas_entrega SET ativa=false WHERE id=%s", (id,))
    return jsonify({'mensagem': 'Desativada'})

# ===== DASHBOARD DELIVERY =====

@delivery_bp.route('/dashboard')
@requer_auth
def dashboard_delivery():
    hoje = date.today().isoformat()
    ativos = query_all("""SELECT d.*, e.nome as entregador_nome, z.nome as zona_nome
        FROM pedidos_delivery d
        LEFT JOIN entregadores e ON e.id=d.entregador_id
        LEFT JOIN zonas_entrega z ON z.id=d.zona_id
        WHERE d.status NOT IN ('entregue','cancelado')
        ORDER BY d.created_at ASC""")
    for r in ativos:
        for k in ('created_at','aceito_at','preparo_at','saiu_at'):
            if r.get(k): r[k] = str(r[k])
    stats = query_one("""SELECT
        COUNT(CASE WHEN status NOT IN ('entregue','cancelado') THEN 1 END) as em_andamento,
        COUNT(CASE WHEN status='entregue' AND DATE(entregue_at)=%s THEN 1 END) as entregues_hoje,
        COUNT(CASE WHEN status='cancelado' AND DATE(cancelado_at)=%s THEN 1 END) as cancelados_hoje,
        COALESCE(SUM(CASE WHEN status='entregue' AND DATE(entregue_at)=%s THEN total ELSE 0 END),0) as faturamento_hoje
        FROM pedidos_delivery""", (hoje, hoje, hoje))
    entregadores = query_all("""SELECT e.id,e.nome,e.telefone,e.veiculo,e.disponivel,
        (SELECT COUNT(*) FROM pedidos_delivery p WHERE p.entregador_id=e.id AND p.status='saiu') as em_rota
        FROM entregadores e WHERE e.ativo=true ORDER BY e.nome""")
    return jsonify({'pedidos_ativos': ativos, 'stats': stats, 'entregadores': entregadores})

# ===== RELATÓRIOS =====

@delivery_bp.route('/relatorios')
@requer_auth
def relatorios():
    ini = request.args.get('inicio', date.today().isoformat())
    fim = request.args.get('fim', date.today().isoformat())
    resumo = query_one("""SELECT
        COUNT(*) as total_pedidos,
        COUNT(CASE WHEN status='entregue' THEN 1 END) as entregues,
        COUNT(CASE WHEN status='cancelado' THEN 1 END) as cancelados,
        COUNT(CASE WHEN status NOT IN ('entregue','cancelado') THEN 1 END) as em_andamento,
        COALESCE(SUM(CASE WHEN status='entregue' THEN total ELSE 0 END),0) as faturamento,
        COALESCE(AVG(CASE WHEN status='entregue' THEN total ELSE NULL END),0) as ticket_medio,
        COALESCE(SUM(CASE WHEN status='entregue' THEN taxa_entrega ELSE 0 END),0) as total_taxas
        FROM pedidos_delivery WHERE DATE(created_at) BETWEEN %s AND %s""", (ini, fim))
    por_canal = query_all("""SELECT canal, COUNT(*) as pedidos,
        COALESCE(SUM(CASE WHEN status='entregue' THEN total ELSE 0 END),0) as faturamento,
        COUNT(CASE WHEN status='cancelado' THEN 1 END) as cancelados
        FROM pedidos_delivery WHERE DATE(created_at) BETWEEN %s AND %s
        GROUP BY canal ORDER BY faturamento DESC""", (ini, fim))
    por_entregador = query_all("""SELECT e.nome,
        COUNT(d.id) as entregas,
        COALESCE(SUM(d.total),0) as valor_entregue,
        COUNT(d.id) * e.valor_por_entrega as custo_entregas
        FROM pedidos_delivery d JOIN entregadores e ON e.id=d.entregador_id
        WHERE DATE(d.created_at) BETWEEN %s AND %s AND d.status='entregue'
        GROUP BY e.nome,e.valor_por_entrega ORDER BY entregas DESC""", (ini, fim))
    por_zona = query_all("""SELECT z.nome, COUNT(d.id) as pedidos,
        COALESCE(SUM(d.total),0) as faturamento,
        COALESCE(AVG(d.total),0) as ticket_medio
        FROM pedidos_delivery d JOIN zonas_entrega z ON z.id=d.zona_id
        WHERE DATE(d.created_at) BETWEEN %s AND %s AND d.status='entregue'
        GROUP BY z.nome ORDER BY pedidos DESC""", (ini, fim))
    por_dia = query_all("""SELECT DATE(created_at) as data, COUNT(*) as pedidos,
        COALESCE(SUM(CASE WHEN status='entregue' THEN total ELSE 0 END),0) as faturamento
        FROM pedidos_delivery WHERE DATE(created_at) BETWEEN %s AND %s
        GROUP BY DATE(created_at) ORDER BY data""", (ini, fim))
    for r in por_dia:
        if r.get('data'): r['data'] = str(r['data'])
    return jsonify({'resumo': resumo, 'por_canal': por_canal,
                    'por_entregador': por_entregador, 'por_zona': por_zona, 'por_dia': por_dia})
