from dotenv import load_dotenv
load_dotenv()

import os
from flask import Flask, send_from_directory
from flask_cors import CORS
from db import init_db

app = Flask(__name__, static_folder='static')
app.config['SECRET_KEY'] = os.environ.get('JWT_SECRET', 'fnb-secret-2024')
CORS(app)

from routes import (
    auth_bp, dashboard_bp, cardapio_bp, comandas_bp, mesas_bp,
    clientes_bp, reservas_bp, financeiro_bp, equipe_bp, estoque_bp,
    integracoes_bp, empresa_bp, relatorios_bp, webhooks_bp, kds_bp,
    historico_bp, caixa_bp, compras_bp, fichas_bp, configuracoes_bp
)
from routes.delivery import delivery_bp
from routes.importacao import importacao_bp

app.register_blueprint(auth_bp,        url_prefix='/api/auth')
app.register_blueprint(dashboard_bp,   url_prefix='/api/dashboard')
app.register_blueprint(cardapio_bp,    url_prefix='/api/cardapio')
app.register_blueprint(comandas_bp,    url_prefix='/api/comandas')
app.register_blueprint(mesas_bp,       url_prefix='/api/mesas')
app.register_blueprint(clientes_bp,    url_prefix='/api/clientes')
app.register_blueprint(reservas_bp,    url_prefix='/api/reservas')
app.register_blueprint(financeiro_bp,  url_prefix='/api/financeiro')
app.register_blueprint(equipe_bp,      url_prefix='/api/equipe')
app.register_blueprint(estoque_bp,     url_prefix='/api/estoque')
app.register_blueprint(integracoes_bp, url_prefix='/api/integracoes')
app.register_blueprint(empresa_bp,     url_prefix='/api/empresa')
app.register_blueprint(relatorios_bp,  url_prefix='/api/relatorios')
app.register_blueprint(webhooks_bp,    url_prefix='/webhook')
app.register_blueprint(delivery_bp,    url_prefix='/api/delivery')
app.register_blueprint(importacao_bp,  url_prefix='/api/importacao')
app.register_blueprint(kds_bp,         url_prefix='/api/kds')
app.register_blueprint(historico_bp,    url_prefix='/api/historico')
app.register_blueprint(caixa_bp,        url_prefix='/api/caixa')
app.register_blueprint(compras_bp,      url_prefix='/api/compras')
app.register_blueprint(fichas_bp,       url_prefix='/api/fichas')
app.register_blueprint(configuracoes_bp, url_prefix='/api/configuracoes')

@app.route('/', defaults={'path': ''})
@app.route('/<path:path>')
def index(path):
    return send_from_directory('static', 'index.html')

if __name__ == '__main__':
    init_db()
    # Garantir colunas necessárias no banco
    try:
        from db import execute
        execute("ALTER TABLE itens_comanda ADD COLUMN IF NOT EXISTS status VARCHAR(50) DEFAULT 'pendente'", ())
        execute("ALTER TABLE itens_comanda ADD COLUMN IF NOT EXISTS created_at TIMESTAMP DEFAULT NOW()", ())
        execute("ALTER TABLE itens_comanda ADD COLUMN IF NOT EXISTS pronto_at TIMESTAMP", ())
        execute("ALTER TABLE itens_delivery ADD COLUMN IF NOT EXISTS status VARCHAR(50) DEFAULT 'pendente'", ())
        execute("ALTER TABLE itens_delivery ADD COLUMN IF NOT EXISTS pronto_at TIMESTAMP", ())
        execute("ALTER TABLE itens_delivery ADD COLUMN IF NOT EXISTS created_at TIMESTAMP DEFAULT NOW()", ())
        execute("UPDATE itens_comanda SET status='pendente' WHERE status IS NULL", ())
        print('  Migrações aplicadas com sucesso!')
    except Exception as e:
        print(f'  Migration info: {e}')
    port = int(os.environ.get('PORT', 3000))
    print(f"\n{'='*50}")
    print(f"  Sistema F&B rodando na porta {port}")
    print(f"  Acesse: http://localhost:{port}")
    print(f"  Login: admin@sistema.com / Admin@123")
    print(f"{'='*50}\n")
    app.run(host='0.0.0.0', port=port, debug=False)
