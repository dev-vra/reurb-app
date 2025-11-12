import os
import csv
from datetime import datetime
from typing import Dict, Any

from pymongo import MongoClient
import certifi
from dotenv import load_dotenv

from utils_correspondencia import clean_text, format_quadra_lote


def classificar_movimento(prev_norm: str, new_norm: str) -> str:
    # Heurística simples para sugerir tipo de divergência de Lote
    if '/' in new_norm:
        return 'unificacao'
    import re as _re
    if _re.match(r'^\d+$', prev_norm) and _re.match(r'^\d+[A-Z]+$', new_norm):
        return 'fracionamento'
    return 'correcao'


def main() -> None:
    load_dotenv()

    mongo_uri = os.getenv('MONGODB_URI') or os.getenv('MONGO_URI') or 'mongodb://localhost:27017'
    db_name = os.getenv('MONGO_DB_NAME') or os.getenv('MONGO_DB') or 'reurb'
    main_coll_name = os.getenv('MONGO_COLLECTION_NAME') or os.getenv('MONGO_COLLECTION') or 'Imoveis'
    shp_coll_name = os.getenv('SHP_COLLECTION_NAME') or 'SHP'
    output_csv = os.getenv('JOIN_OUTPUT_CSV') or 'join_nao_conformidades.csv'
    # Filtros opcionais
    filter_city = os.getenv('JOIN_FILTER_CITY')
    filter_bairro = os.getenv('JOIN_FILTER_BAIRRO')
    filter_city_norm = clean_text(filter_city) if filter_city else None
    filter_bairro_norm = clean_text(filter_bairro) if filter_bairro else None

    # Usa CA do certifi para conexões Atlas (mongodb+srv)
    if mongo_uri and mongo_uri.startswith('mongodb+srv://'):
        client = MongoClient(mongo_uri, tlsCAFile=certifi.where())
    else:
        client = MongoClient(mongo_uri)
    db = client[db_name]
    main_coll = db[main_coll_name]
    shp_coll = db[shp_coll_name]

    # Carrega documentos necessários, indexados por _id (chave_correspondencia)
    def pick_main(d: Dict[str, Any]) -> Dict[str, Any]:
        return {
            '_id': d.get('_id'),
            'Cidade': d.get('Cidade'),
            'Bairro': d.get('Bairro'),
            'Quadra': d.get('Quadra'),
            'Lote': d.get('Lote'),
        }

    def pick_shp(d: Dict[str, Any]) -> Dict[str, Any]:
        return {
            '_id': d.get('_id'),
            'cidade': d.get('cidade'),
            'nucleo': d.get('nucleo'),
            'quadra': d.get('quadra'),
            'lote': d.get('lote'),
        }

    main_docs = {doc['_id']: pick_main(doc) for doc in main_coll.find({}, {'_id': 1, 'Cidade': 1, 'Bairro': 1, 'Quadra': 1, 'Lote': 1})}
    shp_docs = {doc['_id']: pick_shp(doc) for doc in shp_coll.find({}, {'_id': 1, 'cidade': 1, 'nucleo': 1, 'quadra': 1, 'lote': 1})}

    # Aplicar filtros por Cidade/Bairro usando normalização (clean_text)
    if filter_city_norm or filter_bairro_norm:
        def match_main(d):
            mc = clean_text(d.get('Cidade'))
            mb = clean_text(d.get('Bairro'))
            if filter_city_norm and mc != filter_city_norm:
                return False
            if filter_bairro_norm and mb != filter_bairro_norm:
                return False
            return True

        def match_shp(d):
            sc = clean_text(d.get('cidade'))
            sb = clean_text(d.get('nucleo'))
            if filter_city_norm and sc != filter_city_norm:
                return False
            if filter_bairro_norm and sb != filter_bairro_norm:
                return False
            return True

        main_docs = {k: v for k, v in main_docs.items() if match_main(v)}
        shp_docs = {k: v for k, v in shp_docs.items() if match_shp(v)}

    rows = []

    # Registros presentes na SHP
    for _id, shp in shp_docs.items():
        main = main_docs.get(_id)
        if not main:
            rows.append({
                '_id': _id,
                'status': 'sem_par_na_main',
                'main.Cidade': None,
                'shp.cidade': shp.get('cidade'),
                'match_cidade': False,
                'main.Bairro': None,
                'shp.nucleo': shp.get('nucleo'),
                'match_bairro': False,
                'main.Quadra': None,
                'shp.quadra': shp.get('quadra'),
                'match_quadra': False,
                'main.Lote': None,
                'shp.lote': shp.get('lote'),
                'match_lote': False,
                'heuristica_movimento': None,
            })
            continue

        # Normalização para comparação
        mc = clean_text(main.get('Cidade'))
        sc = clean_text(shp.get('cidade'))
        mb = clean_text(main.get('Bairro'))
        sb = clean_text(shp.get('nucleo'))
        mq = format_quadra_lote(main.get('Quadra'))
        sq = format_quadra_lote(shp.get('quadra'))
        ml = format_quadra_lote(main.get('Lote'))
        sl = format_quadra_lote(shp.get('lote'))

        match_cidade = (mc == sc)
        match_bairro = (mb == sb)
        match_quadra = (mq == sq)
        match_lote = (ml == sl)

        if not (match_cidade and match_bairro and match_quadra and match_lote):
            rows.append({
                '_id': _id,
                'status': 'divergente',
                'main.Cidade': main.get('Cidade'),
                'shp.cidade': shp.get('cidade'),
                'match_cidade': match_cidade,
                'main.Bairro': main.get('Bairro'),
                'shp.nucleo': shp.get('nucleo'),
                'match_bairro': match_bairro,
                'main.Quadra': main.get('Quadra'),
                'shp.quadra': shp.get('quadra'),
                'match_quadra': match_quadra,
                'main.Lote': main.get('Lote'),
                'shp.lote': shp.get('lote'),
                'match_lote': match_lote,
                'heuristica_movimento': classificar_movimento(ml, sl) if not match_lote else None,
            })

    # Registros presentes na main e ausentes na SHP
    for _id, main in main_docs.items():
        if _id not in shp_docs:
            rows.append({
                '_id': _id,
                'status': 'sem_par_no_SHP',
                'main.Cidade': main.get('Cidade'),
                'shp.cidade': None,
                'match_cidade': False,
                'main.Bairro': main.get('Bairro'),
                'shp.nucleo': None,
                'match_bairro': False,
                'main.Quadra': main.get('Quadra'),
                'shp.quadra': None,
                'match_quadra': False,
                'main.Lote': main.get('Lote'),
                'shp.lote': None,
                'match_lote': False,
                'heuristica_movimento': None,
            })

    # Grava CSV apenas com não conformidades
    fieldnames = [
        '_id', 'status',
        'main.Cidade', 'shp.cidade', 'match_cidade',
        'main.Bairro', 'shp.nucleo', 'match_bairro',
        'main.Quadra', 'shp.quadra', 'match_quadra',
        'main.Lote', 'shp.lote', 'match_lote',
        'heuristica_movimento',
    ]

    ts = datetime.now().strftime('%Y-%m-%dT%H:%M:%S')
    with open(output_csv, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in rows:
            writer.writerow(r)

    print(f"Relatório de não conformidades gerado: {output_csv} ({len(rows)} linhas) em {ts}")


if __name__ == '__main__':
    main()