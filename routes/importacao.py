from flask import Blueprint, jsonify, request, send_file
from db import query_all, query_one, execute, get_conn
from auth import requer_auth
import io, psycopg2, psycopg2.extras

importacao_bp = Blueprint('importacao', __name__)

def get_worksheet(arquivo):
    import openpyxl
    wb = openpyxl.load_workbook(arquivo, data_only=True)
    ws = None
    for name in wb.sheetnames:
        if 'card' in name.lower() or 'produto' in name.lower():
            ws = wb[name]; break
    if not ws: ws = wb.active
    start_row = 2
    for idx, row in enumerate(ws.iter_rows(min_row=1, max_row=30, values_only=True), 1):
        if not row or not any(row): continue
        v2 = str(row[1]).strip() if len(row) > 1 and row[1] else ''
        if any(h in v2.lower() for h in ['nome do produto','nome','descri','obrigat','campo']): continue
        if sum(1 for v in row if v is not None) <= 2 and v2 == '': continue
        start_row = idx; break
    return ws, start_row

def is_cat_row(row):
    if not row or not any(row): return True
    v1 = str(row[0]).strip() if row[0] else ''
    v2 = str(row[1]).strip() if len(row) > 1 and row[1] else ''
    if sum(1 for v in row if v is not None) <= 2 and v2 == '' and v1.isupper(): return True
    if any(h in v2.lower() for h in ['nome do produto','obrigat','campo']): return True
    return False

def parse_row(row):
    def s(i, d=''):
        try: v = row[i]; return str(v).strip() if v is not None else d
        except: return d
    return {
        'codigo': s(0), 'nome': s(1), 'descricao': s(2), 'categoria': s(3),
        'preco': s(4), 'custo': s(5), 'tempo': s(6),
        'salao': s(7,'SIM').upper(), 'delivery': s(8,'SIM').upper(),
        'tipo': s(10,'prato').lower(),
    }

def to_f(v):
    try: return float(str(v).replace(',','.')) if v and str(v) not in ('None','') else 0.0
    except: return 0.0

def to_i(v):
    try: return int(float(str(v))) if v and str(v) not in ('None','') else 0
    except: return 0

# ===== MODELO =====
@importacao_bp.route('/modelo')
@requer_auth
def download_modelo():
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from openpyxl.utils import get_column_letter
        from openpyxl.worksheet.datavalidation import DataValidation
        wb = Workbook(); ws = wb.active; ws.title = 'Cardapio'
        thin = Side(style='thin', color='CCCCCC')
        borda = Border(left=thin, right=thin, top=thin, bottom=thin)
        headers = [
            ('codigo','Codigo Interno',12,'Opcional.'),
            ('nome','Nome do Produto *',30,'OBRIGATORIO.'),
            ('descricao','Descricao',40,'Descricao'),
            ('categoria','Categoria *',20,'OBRIGATORIO.'),
            ('preco','Preco Venda (R$) *',16,'Ex: 42.90'),
            ('custo','Custo Producao (R$)',16,'Ex: 12.50'),
            ('tempo','Tempo Preparo (min)',16,'Ex: 20'),
            ('salao','Disponivel Salao',14,'SIM ou NAO'),
            ('delivery','Disponivel Delivery',16,'SIM ou NAO'),
            ('alerg','Alergenos',28,'Ex: gluten'),
            ('tipo','Tipo',14,'prato,bebida,sobremesa,entrada'),
        ]
        ws.merge_cells('A1:K1'); ws['A1'] = 'SISTEMA F&B - Modelo de Importacao'
        ws['A1'].font = Font(name='Arial',bold=True,size=14,color='FFFFFF')
        ws['A1'].fill = PatternFill('solid',fgColor='1B4F8A')
        ws['A1'].alignment = Alignment(horizontal='center',vertical='center')
        ws.row_dimensions[1].height = 28
        for col, (f,l,w,t) in enumerate(headers, 1):
            c = ws.cell(row=3, column=col, value=l)
            c.font = Font(name='Arial',bold=True,size=10,color='FFFFFF')
            c.fill = PatternFill('solid',fgColor='1B4F8A')
            c.alignment = Alignment(horizontal='center',vertical='center',wrap_text=True)
            c.border = borda
            ws.column_dimensions[get_column_letter(col)].width = w
            c2 = ws.cell(row=4, column=col, value=t)
            c2.font = Font(name='Arial',size=8,italic=True,color='555555')
            c2.fill = PatternFill('solid',fgColor='EAF1FB')
            c2.alignment = Alignment(horizontal='left',vertical='center',wrap_text=True)
            c2.border = borda
        ws.row_dimensions[3].height = 28; ws.row_dimensions[4].height = 32
        exemplos = [
            ('PIZZA01','Pizza Margherita','Molho tomate e mussarela','Pizzas',52.90,18.50,25,'SIM','SIM','gluten','prato'),
            ('','Coca-Cola Lata','Refrigerante 350ml','Bebidas',7.00,2.50,0,'SIM','SIM','','bebida'),
        ]
        for ri, ex in enumerate(exemplos, 5):
            for ci, v in enumerate(ex, 1):
                c = ws.cell(row=ri, column=ci, value=v)
                c.font = Font(name='Arial',size=10)
                c.border = borda
        dv = DataValidation(type='list',formula1='"SIM,NAO"',allow_blank=False)
        ws.add_data_validation(dv)
        for r in range(5,1001): dv.add(ws.cell(row=r,column=8)); dv.add(ws.cell(row=r,column=9))
        ws.freeze_panes = 'A5'
        buf = io.BytesIO(); wb.save(buf); buf.seek(0)
        return send_file(buf, as_attachment=True, download_name='modelo_cardapio_fnb.xlsx',
                         mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    except Exception as e:
        return jsonify({'erro': str(e)}), 500

# ===== PRÉVIA =====
@importacao_bp.route('/preview', methods=['POST'])
@requer_auth
def preview_importacao():
    if 'arquivo' not in request.files:
        return jsonify({'erro': 'Arquivo não enviado'}), 400
    try:
        ws, start_row = get_worksheet(request.files['arquivo'])
        cats = query_all("SELECT id, nome FROM categorias WHERE ativo=true")
        cat_map = {c['nome'].strip().lower(): c['id'] for c in cats}
        todas = [r for r in ws.iter_rows(min_row=start_row, values_only=True)
                 if r and any(r) and not is_cat_row(r)]
        codigos = [parse_row(r)['codigo'] for r in todas if parse_row(r)['codigo']]
        existentes = {}
        if codigos:
            rows_ex = query_all("SELECT id, codigo, nome FROM produtos WHERE codigo = ANY(%s)", (codigos,))
            existentes = {r['codigo']: r for r in (rows_ex or [])}
        linhas = []; ok = av = er = 0
        for idx, row in enumerate(todas):
            d = parse_row(row)
            if not d['nome'] and not d['codigo']: continue
            errs, warns = [], []
            if not d['nome']: errs.append('Nome obrigatório')
            if not d['categoria']: errs.append('Categoria obrigatória')
            elif d['categoria'].lower() not in cat_map: errs.append(f'Categoria "{d["categoria"]}" não existe')
            if not d['preco'] or d['preco']=='None': warns.append('Preço não informado')
            acao = 'atualizar' if (d['codigo'] and d['codigo'] in existentes) else 'criar'
            st = 'erro' if errs else ('aviso' if warns else 'ok')
            if st=='erro': er+=1
            elif st=='aviso': av+=1
            else: ok+=1
            linhas.append({'linha': start_row+idx, 'codigo': d['codigo'], 'nome': d['nome'],
                           'categoria': d['categoria'], 'preco': d['preco'], 'acao': acao,
                           'produto_atual': existentes[d['codigo']]['nome'] if acao=='atualizar' else None,
                           'status': st, 'erros': errs, 'avisos': warns})
        return jsonify({'total':len(linhas),'ok':ok,'avisos':av,'erros':er,'linhas':linhas})
    except Exception as e:
        return jsonify({'erro': f'Erro: {str(e)}'}), 500

# ===== CONFIRMAR =====
@importacao_bp.route('/confirmar', methods=['POST'])
@requer_auth
def confirmar_importacao():
    if 'arquivo' not in request.files:
        return jsonify({'erro': 'Arquivo não enviado'}), 400
    try:
        ws, start_row = get_worksheet(request.files['arquivo'])

        # UMA conexão para todo o processo
        conn = psycopg2.connect(
            __import__('os').environ.get('DATABASE_URL'),
            cursor_factory=psycopg2.extras.RealDictCursor
        )
        cur = conn.cursor()

        try:
            # 1. Buscar categorias
            cur.execute("SELECT id, nome FROM categorias WHERE ativo=true")
            cat_map = {r['nome'].strip().lower(): r['id'] for r in cur.fetchall()}

            # 2. Ler todas as linhas
            todas = [r for r in ws.iter_rows(min_row=start_row, values_only=True)
                     if r and any(r) and not is_cat_row(r)]

            # 3. Buscar códigos existentes — UMA query
            codigos = [parse_row(r)['codigo'] for r in todas if parse_row(r)['codigo']]
            existentes = {}
            if codigos:
                cur.execute("SELECT id, codigo FROM produtos WHERE codigo = ANY(%s)", (codigos,))
                existentes = {r['codigo']: r['id'] for r in cur.fetchall()}

            # 4. Processar e separar
            para_inserir = []
            para_atualizar = []
            erros = 0; detalhes = []

            for row_idx, row in enumerate(todas, start_row):
                d = parse_row(row)
                if not d['nome'] and not d['codigo']: continue
                if not d['nome']:
                    erros += 1; detalhes.append({'linha':row_idx,'status':'erro','msg':'Nome obrigatório'}); continue

                cat_key = d['categoria'].lower() if d['categoria'] else ''
                cat_id = cat_map.get(cat_key)
                if not cat_id and d['categoria']:
                    cur.execute("INSERT INTO categorias(nome,ordem) VALUES(%s,99) RETURNING id", (d['categoria'],))
                    nova = cur.fetchone()
                    if nova: cat_id = nova['id']; cat_map[cat_key] = cat_id

                preco = to_f(d['preco']); custo = to_f(d['custo']); tempo = to_i(d['tempo'])
                salao    = d['salao'] in ('SIM','S','1','TRUE')
                delivery = d['delivery'] in ('SIM','S','1','TRUE')
                tipo     = d['tipo'] if d['tipo'] in ('prato','bebida','sobremesa','entrada') else 'prato'
                codigo   = d['codigo'] or None

                if codigo and codigo in existentes:
                    para_atualizar.append((d['nome'],d['descricao'],cat_id,preco,custo,tempo,salao,delivery,tipo,codigo,row_idx))
                else:
                    para_inserir.append((codigo,d['nome'],d['descricao'],cat_id,preco,custo,tempo,salao,delivery,tipo,row_idx))

            # 5. INSERT em lote — UMA query
            if para_inserir:
                vals = [r[:10] for r in para_inserir]
                psycopg2.extras.execute_values(cur,
                    """INSERT INTO produtos(codigo,nome,descricao,categoria_id,preco_venda,
                       custo_producao,tempo_preparo,disponivel,disponivel_delivery,tipo)
                       VALUES %s ON CONFLICT DO NOTHING""", vals)
                for r in para_inserir:
                    detalhes.append({'linha':r[10],'status':'criado','nome':r[1]})

            # 6. UPDATE em lote — UMA transação
            if para_atualizar:
                for r in para_atualizar:
                    cur.execute("""UPDATE produtos SET nome=%s,descricao=%s,categoria_id=%s,
                        preco_venda=%s,custo_producao=%s,tempo_preparo=%s,
                        disponivel=%s,disponivel_delivery=%s,tipo=%s WHERE codigo=%s""", r[:10])
                    detalhes.append({'linha':r[10],'status':'atualizado','nome':r[0]})

            conn.commit()
            return jsonify({'criados': len(para_inserir), 'atualizados': len(para_atualizar),
                            'erros': erros, 'total': len(para_inserir)+len(para_atualizar)+erros,
                            'detalhes': detalhes})
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            conn.close()

    except Exception as e:
        import traceback
        return jsonify({'erro': f'Erro: {str(e)}', 'detalhe': traceback.format_exc()}), 500

# ===== IMPORTAÇÃO DE INSUMOS =====

CAT_PREFIXOS = {
    'P': 'Proteínas', 'C': 'Queijos e Laticínios', 'V': 'FLV',
    'L': 'Legumes', 'K': 'Temperos e Condimentos', 'M': 'Massas e Grãos',
    'F': 'Farinhas e Panificação', 'B': 'Bebidas', 'O': 'Outros', 'E': 'Embutidos',
}

def parse_insumos_xls(arquivo):
    """
    Lê XLS de insumos. Suporta dois formatos:
    1. Aba '📦 Ingredientes' (planilha fichas técnicas) - cabeçalho L5, dados L6+
    2. Qualquer aba com cabeçalho detectado automaticamente
    Colunas esperadas: Código, Ingrediente/Nome, Categoria, Unidade, Preço, Qtd/Unidade, Estoque Mín.
    """
    import openpyxl
    wb = openpyxl.load_workbook(arquivo, data_only=True)

    # 1. Tentar aba dedicada de ingredientes primeiro
    ws = None
    for name in wb.sheetnames:
        low = name.lower()
        if any(k in low for k in ['ingrediente', 'insumo', 'preço', 'preco', 'base']):
            ws = wb[name]
            break
    if not ws:
        ws = wb.active

    # 2. Detectar linha de cabeçalho
    header_idx = None
    col_codigo = 0; col_nome = 1; col_categoria = 2
    col_unidade = 3; col_preco = 4; col_qtd_unidade = 5; col_estoque_min = 7

    for i, row in enumerate(ws.iter_rows(values_only=True)):
        if not row: continue
        vals = [str(v or '').strip().lower() for v in row]
        row_text = ' '.join(vals)
        # Linha de cabeçalho tem 'ingrediente' ou 'insumo' E 'código' ou 'unidade'
        if ('ingrediente' in row_text or 'insumo' in row_text or 'nome' in row_text):
            if 'unidade' in row_text or 'preço' in row_text or 'preco' in row_text or 'código' in row_text:
                header_idx = i
                # Mapear colunas pelo conteúdo
                for j, v in enumerate(vals):
                    if any(k in v for k in ['código','codigo','cod']): col_codigo = j
                    elif any(k in v for k in ['ingrediente','insumo','nome']): col_nome = j
                    elif 'categoria' in v: col_categoria = j
                    elif 'unid' in v and 'compra' in v: col_unidade = j
                    elif 'unid' in v and col_unidade == 3: col_unidade = j
                    elif any(k in v for k in ['preço compra','preco compra','preço','preco']) and 'custo' not in v: col_preco = j
                    elif any(k in v for k in ['qtd','quantidade']) and 'unid' in v: col_qtd_unidade = j
                    elif any(k in v for k in ['estoque','mín','min','sugestão']): col_estoque_min = j
                break

    if header_idx is None:
        header_idx = 4  # padrão: linha 5 (índice 4) para o formato da planilha FINAL

    # Mapeamento de categorias pelo prefixo do código
    CAT_MAP = {
        'P': 'Proteínas', 'C': 'Queijos e Laticínios', 'V': 'FLV',
        'L': 'Legumes', 'K': 'Temperos e Condimentos', 'M': 'Massas e Grãos',
        'F': 'Farinhas e Panificação', 'B': 'Bebidas', 'O': 'Outros', 'E': 'Embutidos',
    }

    itens = []
    for i, row in enumerate(ws.iter_rows(values_only=True)):
        if i <= header_idx: continue
        if not row or not any(row): continue

        def g(idx, d=''):
            try: v = row[idx]; return str(v).strip() if v is not None else d
            except: return d

        def n(idx, d=0.0):
            try:
                v = row[idx]
                if v is None: return d
                return float(str(v).replace(',','.'))
            except: return d

        codigo   = g(col_codigo)
        nome     = g(col_nome)
        unidade  = g(col_unidade, 'kg') or 'kg'
        preco    = n(col_preco)
        qtd_un   = n(col_qtd_unidade, 1000)  # Qtd na unidade (ex: 1000g num kg)
        est_min  = g(col_estoque_min)

        # Categoria: usar coluna se disponível, senão inferir pelo código
        cat_coluna = g(col_categoria) if col_categoria < len(row) else ''
        if cat_coluna and cat_coluna not in ('—', '-', 'None', ''):
            categoria = cat_coluna
        else:
            prefixo = ''.join(c for c in codigo if not c.isdigit())
            categoria = CAT_MAP.get(prefixo.upper(), 'Outros')

        if not nome or nome in ('None', 'nan', ''): continue
        if any(k in nome.lower() for k in ['ingrediente','insumo','altere','coluna','código','codigo']): continue

        # Estoque mínimo sugerido
        try: estoque_min = float(est_min) if est_min not in ('—','-','None','') else 0
        except: estoque_min = 0

        itens.append({
            'codigo': codigo,
            'nome': nome,
            'categoria': categoria,
            'unidade': unidade,
            'preco_compra': round(preco, 4),
            'qtd_por_unidade': qtd_un,
            'estoque_minimo': estoque_min,
        })

    return itens


@importacao_bp.route('/insumos/preview', methods=['POST'])
@requer_auth
def preview_insumos():
    if 'arquivo' not in request.files:
        return jsonify({'erro': 'Arquivo não enviado'}), 400
    try:
        itens = parse_insumos_xls(request.files['arquivo'])
        # Verificar existentes
        codigos = [i['codigo'] for i in itens if i['codigo']]
        existentes = {}
        if codigos:
            rows_ex = query_all("SELECT id, codigo, nome FROM insumos WHERE codigo = ANY(%s)", (codigos,))
            existentes = {r['codigo']: r for r in (rows_ex or [])}

        linhas = []
        ok = av = er = 0
        for idx, item in enumerate(itens):
            erros, avisos = [], []
            if not item['nome']: erros.append('Nome obrigatório')
            if item['preco_compra'] == 0: avisos.append('Preço zerado')
            acao = 'atualizar' if item['codigo'] in existentes else 'criar'
            st = 'erro' if erros else ('aviso' if avisos else 'ok')
            if st == 'erro': er += 1
            elif st == 'aviso': av += 1
            else: ok += 1
            linhas.append({
                'linha': idx + 4,
                'codigo': item['codigo'],
                'nome': item['nome'],
                'categoria': item['categoria'],
                'unidade': item['unidade'],
                'preco': item['preco_compra'],
                'acao': acao,
                'status': st, 'erros': erros, 'avisos': avisos
            })
        return jsonify({'total': len(linhas), 'ok': ok, 'avisos': av, 'erros': er, 'linhas': linhas})
    except Exception as e:
        import traceback
        return jsonify({'erro': str(e), 'detalhe': traceback.format_exc()}), 500


@importacao_bp.route('/insumos/confirmar', methods=['POST'])
@requer_auth
def confirmar_insumos():
    if 'arquivo' not in request.files:
        return jsonify({'erro': 'Arquivo não enviado'}), 400
    try:
        itens = parse_insumos_xls(request.files['arquivo'])
        import psycopg2, psycopg2.extras, os
        conn = psycopg2.connect(os.environ.get('DATABASE_URL'),
                                cursor_factory=psycopg2.extras.RealDictCursor)
        cur = conn.cursor()
        try:
            # Garantir coluna codigo existe (migration segura)
            cur.execute("ALTER TABLE insumos ADD COLUMN IF NOT EXISTS codigo VARCHAR(50)")
            conn.commit()

            codigos = [i['codigo'] for i in itens if i['codigo']]
            existentes = {}
            if codigos:
                cur.execute("SELECT id, codigo FROM insumos WHERE codigo = ANY(%s)", (codigos,))
                existentes = {r['codigo']: r['id'] for r in cur.fetchall()}

            para_inserir = []
            para_atualizar = []
            for item in itens:
                if not item['nome']: continue
                if item['codigo'] and item['codigo'] in existentes:
                    para_atualizar.append((
                        item['nome'], item['categoria'], item['unidade'],
                        item['preco_compra'],
                        item['codigo']
                    ))
                else:
                    para_inserir.append((
                        item['codigo'] or None, item['nome'], item['categoria'],
                        item['unidade'], item['preco_compra'],
                        0.0, 0.0  # estoque_atual e estoque_minimo
                    ))

            if para_inserir:
                psycopg2.extras.execute_values(cur,
                    """INSERT INTO insumos(codigo, nome, categoria, unidade_compra,
                       preco_compra, estoque_atual, estoque_minimo)
                       VALUES %s ON CONFLICT DO NOTHING""",
                    para_inserir)

            for r in para_atualizar:
                cur.execute("""UPDATE insumos SET nome=%s, categoria=%s, unidade_compra=%s,
                    preco_compra=%s WHERE codigo=%s""", r)
            
            # Atualizar estoque_minimo se informado
            cur.execute("SELECT id, codigo FROM insumos WHERE codigo = ANY(%s)",
                ([i['codigo'] for i in itens if i.get('estoque_minimo',0) > 0],))
            ids_min = {r['codigo']: r['id'] for r in cur.fetchall()}
            for item in itens:
                if item.get('estoque_minimo',0) > 0 and item['codigo'] in ids_min:
                    cur.execute("UPDATE insumos SET estoque_minimo=%s WHERE id=%s",
                        (item['estoque_minimo'], ids_min[item['codigo']]))

            conn.commit()
            return jsonify({
                'criados': len(para_inserir),
                'atualizados': len(para_atualizar),
                'erros': 0
            })
        except Exception as e:
            conn.rollback(); raise e
        finally:
            conn.close()
    except Exception as e:
        import traceback
        return jsonify({'erro': str(e), 'detalhe': traceback.format_exc()}), 500


@importacao_bp.route('/insumos/modelo')
@requer_auth
def modelo_insumos():
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from openpyxl.utils import get_column_letter
        wb = Workbook(); ws = wb.active; ws.title = 'Insumos'
        thin = Side(style='thin', color='CCCCCC')
        borda = Border(left=thin, right=thin, top=thin, bottom=thin)
        headers = [
            ('Código', 12), ('Ingrediente / Insumo *', 32), ('Unidade de Compra', 16),
            ('Preço Compra (R$) *', 18), ('Rendimento (%)', 14),
        ]
        ws.merge_cells('A1:E1')
        ws['A1'] = 'SISTEMA F&B — Modelo de Importação de Insumos'
        ws['A1'].font = Font(bold=True, size=13, color='FFFFFF')
        ws['A1'].fill = PatternFill('solid', fgColor='1B4F8A')
        ws['A1'].alignment = Alignment(horizontal='center', vertical='center')
        ws.row_dimensions[1].height = 28
        ws.merge_cells('A2:E2')
        ws['A2'] = 'Preencha a partir da linha 4. Código e Unidade são opcionais. Rendimento: 1 = 100%, 0.9 = 90%'
        ws['A2'].font = Font(italic=True, size=10, color='555555')
        ws['A2'].fill = PatternFill('solid', fgColor='EAF1FB')
        ws['A2'].alignment = Alignment(horizontal='left', vertical='center')
        for col, (h, w) in enumerate(headers, 1):
            c = ws.cell(row=3, column=col, value=h)
            c.font = Font(bold=True, size=10, color='FFFFFF')
            c.fill = PatternFill('solid', fgColor='1B4F8A')
            c.alignment = Alignment(horizontal='center', vertical='center')
            c.border = borda
            ws.column_dimensions[get_column_letter(col)].width = w
        exemplos = [
            ('P001', 'Filé mignon', 'kg', 54.0, 0.9),
            ('P002', 'Frango (filé)', 'kg', 18.0, 0.9),
            ('V001', 'Tomate', 'kg', 6.0, 0.85),
            ('K001', 'Sal refinado', 'kg', 4.5, 1.0),
            ('B001', 'Água mineral', 'litro', 3.0, 1.0),
        ]
        for ri, ex in enumerate(exemplos, 4):
            for ci, v in enumerate(ex, 1):
                c = ws.cell(row=ri, column=ci, value=v)
                c.font = Font(size=10)
                c.border = borda
        ws.freeze_panes = 'A4'
        buf = io.BytesIO(); wb.save(buf); buf.seek(0)
        return send_file(buf, as_attachment=True, download_name='modelo_insumos_fnb.xlsx',
                         mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    except Exception as e:
        return jsonify({'erro': str(e)}), 500

# ===== FICHAS TÉCNICAS =====
CATEGORIAS_FICHAS = {
    '🥗 Entradas': 'Entradas', '🥬 Saladas': 'Saladas',
    '🌿 Palmitos Recheados': 'Palmitos Recheados', '👶 Kids': 'Kids',
    '🍗 Aves': 'Aves', '🍝 Massas': 'Massas', '🍚 Risotos': 'Risotos',
    '🥩 Carnes Vermelhas': 'Carnes Vermelhas',
    '🐟 Peixes e Frutos do Mar': 'Peixes e Frutos do Mar',
    '🍕 Pizzas Salgadas': 'Pizzas Salgadas', '🍫 Pizzas Doces': 'Pizzas Doces',
    '🥖 Fornerias e Rótulas': 'Fornerias e Rótulas',
}

def parse_fichas_xls(arquivo):
    import openpyxl
    wb = openpyxl.load_workbook(arquivo, data_only=True)
    todos = []
    for aba, cat_nome in CATEGORIAS_FICHAS.items():
        if aba not in wb.sheetnames: continue
        ws = wb[aba]
        prato = None
        for row in ws.iter_rows(values_only=True):
            a = str(row[0] or '').strip()
            raw = str(row[0] or '')
            if '▶' in a and 'TOTAIS' not in a:
                if prato: todos.append(prato)
                try: preco = float(row[8]) if row[8] else 0
                except: preco = 0
                prato = {'nome': a.replace('▶','').strip(), 'categoria': cat_nome,
                         'preco_venda': round(preco,2), 'ingredientes': [],
                         'custo_total': 0, 'cmv': 0}
            elif prato and 'TOTAIS' in a:
                try: prato['custo_total'] = round(float(row[7] or 0), 4)
                except: pass
                try: prato['cmv'] = round(float(row[9] or 0), 4)
                except: pass
            elif prato and raw.startswith('    ') and row[1] is not None:
                try: qtd = float(row[1])
                except: qtd = 0
                try: cu = float(row[3]) if row[3] else 0
                except: cu = 0
                if a and qtd > 0:
                    prato['ingredientes'].append({
                        'nome': a, 'quantidade': qtd,
                        'unidade': str(row[2] or '').strip(),
                        'custo_unit': round(cu, 6)
                    })
        if prato: todos.append(prato)
    return todos

@importacao_bp.route('/fichas/preview', methods=['POST'])
@requer_auth
def preview_fichas():
    if 'arquivo' not in request.files: return jsonify({'erro':'Arquivo não enviado'}),400
    try:
        pratos = parse_fichas_xls(request.files['arquivo'])
        fichas_ex = {r['produto_nome'] for r in (query_all("SELECT produto_nome FROM fichas_tecnicas") or [])}
        linhas = []
        for p in pratos:
            cmv_v = p['cmv'] if p['cmv'] <= 1 else p['cmv']/100
            linhas.append({
                'nome': p['nome'], 'categoria': p['categoria'],
                'preco_venda': p['preco_venda'], 'custo_total': p['custo_total'],
                'cmv': round(cmv_v*100, 1), 'ingredientes': len(p['ingredientes']),
                'acao': 'atualizar' if p['nome'] in fichas_ex else 'criar',
                'status': 'ok' if p['ingredientes'] else 'aviso',
                'avisos': [] if p['ingredientes'] else ['Sem ingredientes']
            })
        ok = sum(1 for l in linhas if l['status']=='ok')
        av = sum(1 for l in linhas if l['status']=='aviso')
        return jsonify({'total':len(linhas),'ok':ok,'avisos':av,'erros':0,'linhas':linhas})
    except Exception as e:
        import traceback; return jsonify({'erro':str(e),'detalhe':traceback.format_exc()}),500

@importacao_bp.route('/fichas/confirmar', methods=['POST'])
@requer_auth
def confirmar_fichas():
    if 'arquivo' not in request.files: return jsonify({'erro':'Arquivo não enviado'}),400
    try:
        pratos = parse_fichas_xls(request.files['arquivo'])
        import psycopg2, psycopg2.extras, os
        conn = psycopg2.connect(os.environ.get('DATABASE_URL'),
                                cursor_factory=psycopg2.extras.RealDictCursor)
        cur = conn.cursor()
        criados = atualizados = 0
        try:
            cur.execute("SELECT id, nome FROM produtos")
            prod_map = {r['nome']: r['id'] for r in cur.fetchall()}
            cur.execute("SELECT id, LOWER(nome) as nome FROM insumos")
            ins_map = {r['nome']: r['id'] for r in cur.fetchall()}
            for prato in pratos:
                prod_id = prod_map.get(prato['nome'])
                if not prod_id:
                    cur.execute("""INSERT INTO produtos(nome,categoria_id,preco_venda,
                        custo_producao,disponivel,disponivel_delivery,tipo)
                        VALUES(%s,(SELECT id FROM categorias WHERE nome ILIKE %s LIMIT 1),
                        %s,%s,true,true,'prato') RETURNING id""",
                        (prato['nome'],prato['categoria'],prato['preco_venda'],prato['custo_total']))
                    r = cur.fetchone(); prod_id = r['id'] if r else None
                cmv_v = prato['cmv'] if prato['cmv']<=1 else prato['cmv']/100
                cur.execute("SELECT id FROM fichas_tecnicas WHERE produto_nome=%s",(prato['nome'],))
                ex = cur.fetchone()
                if ex:
                    cur.execute("""UPDATE fichas_tecnicas SET produto_id=%s,categoria=%s,
                        preco_venda=%s,custo_ingredientes=%s,custo_total=%s,
                        cmv_percentual=%s,updated_at=NOW() WHERE id=%s""",
                        (prod_id,prato['categoria'],prato['preco_venda'],
                         prato['custo_total'],prato['custo_total'],cmv_v,ex['id']))
                    cur.execute("DELETE FROM ficha_ingredientes WHERE ficha_id=%s",(ex['id'],))
                    ficha_id = ex['id']; atualizados += 1
                else:
                    cur.execute("""INSERT INTO fichas_tecnicas(produto_id,produto_nome,
                        categoria,preco_venda,custo_ingredientes,custo_total,cmv_percentual)
                        VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                        (prod_id,prato['nome'],prato['categoria'],prato['preco_venda'],
                         prato['custo_total'],prato['custo_total'],cmv_v))
                    ficha_id = cur.fetchone()['id']; criados += 1
                for ing in prato['ingredientes']:
                    ins_id = ins_map.get(ing['nome'].lower())
                    cur.execute("""INSERT INTO ficha_ingredientes(ficha_id,insumo_id,
                        nome_ingrediente,quantidade,unidade,custo_unit,custo_total)
                        VALUES(%s,%s,%s,%s,%s,%s,%s)""",
                        (ficha_id,ins_id,ing['nome'],ing['quantidade'],
                         ing['unidade'],ing['custo_unit'],
                         round(ing['quantidade']*ing['custo_unit'],4)))
            conn.commit()
            return jsonify({'criados':criados,'atualizados':atualizados,'erros':0})
        except Exception as e:
            conn.rollback(); raise e
        finally: conn.close()
    except Exception as e:
        import traceback; return jsonify({'erro':str(e),'detalhe':traceback.format_exc()}),500

@importacao_bp.route('/fichas/recalcular', methods=['POST'])
@requer_auth
def recalcular_fichas():
    """Recalcula CMV de todas as fichas com base nos preços atuais dos insumos"""
    try:
        fichas = query_all("SELECT id, produto_nome, preco_venda FROM fichas_tecnicas WHERE ativo=true")
        atualizados = 0
        for ficha in (fichas or []):
            ings = query_all("""
                SELECT fi.quantidade, fi.custo_unit, fi.insumo_id,
                       i.preco_compra, i.estoque_maximo
                FROM ficha_ingredientes fi
                LEFT JOIN insumos i ON i.id = fi.insumo_id
                WHERE fi.ficha_id = %s""", (ficha['id'],))
            custo = sum(
                float(ing['quantidade']) * float(ing.get('custo_unit') or 0)
                for ing in (ings or [])
            )
            preco = float(ficha['preco_venda'] or 0)
            cmv = round(custo / preco, 4) if preco > 0 else 0
            execute("""UPDATE fichas_tecnicas SET custo_total=%s,
                custo_ingredientes=%s, cmv_percentual=%s,
                updated_at=NOW() WHERE id=%s""",
                (round(custo,4), round(custo,4), cmv, ficha['id']))
            atualizados += 1
        return jsonify({'atualizados': atualizados})
    except Exception as e:
        return jsonify({'erro': str(e)}), 500
