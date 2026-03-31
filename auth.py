import os
import jwt
import bcrypt
from functools import wraps
from flask import request, jsonify
from datetime import datetime, timedelta

SECRET = os.environ.get('JWT_SECRET', 'fnb-secret-2024')

def hash_senha(senha):
    return bcrypt.hashpw(senha.encode(), bcrypt.gensalt()).decode()

def verificar_senha(senha, hash):
    return bcrypt.checkpw(senha.encode(), hash.encode())

def gerar_token(usuario):
    payload = {
        'id': usuario['id'],
        'nome': usuario['nome'],
        'email': usuario['email'],
        'perfil': usuario['perfil'],
        'exp': datetime.utcnow() + timedelta(hours=8)
    }
    return jwt.encode(payload, SECRET, algorithm='HS256')

def requer_auth(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        token = request.headers.get('Authorization', '').replace('Bearer ', '')
        if not token:
            return jsonify({'erro': 'Token não fornecido'}), 401
        try:
            payload = jwt.decode(token, SECRET, algorithms=['HS256'])
            request.usuario = payload
        except jwt.ExpiredSignatureError:
            return jsonify({'erro': 'Token expirado'}), 401
        except:
            return jsonify({'erro': 'Token inválido'}), 401
        return f(*args, **kwargs)
    return decorated
