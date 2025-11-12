import os
from typing import Dict, Any, List
from datetime import datetime, timezone

import pandas as pd
from dotenv import load_dotenv
from pymongo import MongoClient
import certifi
from categorizar import run as categorizar_run

from utils_correspondencia import gerar_id_unico

load_dotenv()

def get_collection(uri: str, db_name: str, collection_name: str):
    if uri and uri.startswith("mongodb+srv://"):
        client = MongoClient(uri, tlsCAFile=certifi.where())
    else:
        client = MongoClient(uri)
    db = client[db_name]
    return db[collection_name]

def ensure_indexes(collection):
    collection.create_index("_id")
    collection.create_index("chave_correspondencia")
    collection.create_index([("cidade", 1), ("bairro", 1), ("quadra", 1), ("lote", 1)])

def load_metrica_dataframe(path: str) -> pd.DataFrame:
    ext = os.path.splitext(path)[1].lower()
    if ext in (".xlsx", ".xlsm", ".xls"):
        return pd.read_excel(path)
    elif ext == ".csv":
        return pd.read_csv(path)
    else:
        raise ValueError(f"Formato de arquivo não suportado: {ext}. Use XLSX ou CSV.")

def ingest_metrica():
    mongo_uri = os.getenv("MONGODB_URI") or os.getenv("MONGO_URI")
    mongo_db = os.getenv("MONGO_DB_NAME") or os.getenv("MONGO_DB")
    coll_name = os.getenv("METRICA_COLLECTION_NAME") or "Metrica"
    file_path = os.getenv("METRICA_FILE_PATH") or "MET.xlsx"

    # Mapeamento de colunas (defaults conforme arquivo fornecido)
    estado_field = os.getenv("METRICA_ESTADO_FIELD") or "Estado"
    municipio_field = os.getenv("METRICA_MUNICIPIO_FIELD") or "Município"
    bairro_field = os.getenv("METRICA_BAIRRO_FIELD") or "Bairro"
    quadra_field = os.getenv("METRICA_QUADRA_FIELD") or "Quadra"
    lote_field = os.getenv("METRICA_LOTE_FIELD") or "Lote"
    area_field = os.getenv("METRICA_AREA_FIELD") or "Área do lote"
    perimetro_field = os.getenv("METRICA_PERIMETRO_FIELD") or "Perímetro do lote"

    if not all([mongo_uri, mongo_db, file_path]):
        raise Exception("Variáveis de ambiente faltando: MONGODB_URI/MONGO_URI, MONGO_DB_NAME/MONGO_DB, METRICA_FILE_PATH.")

    df = load_metrica_dataframe(file_path)
    df.columns = df.columns.str.strip()

    docs: List[Dict[str, Any]] = []
    for _, row in df.iterrows():
        estado = str(row.get(estado_field) or "").strip()
        municipio = str(row.get(municipio_field) or "").strip()
        bairro = str(row.get(bairro_field) or "").strip()
        quadra = str(row.get(quadra_field) or "").strip()
        lote = str(row.get(lote_field) or "").strip()
        area_lote = row.get(area_field)
        perimetro_lote = row.get(perimetro_field)

        chave = gerar_id_unico(municipio, bairro, quadra, lote)
        if not chave:
            # se a chave estiver vazia, pule ou gere fallback
            continue

        doc: Dict[str, Any] = {
            "_id": chave,
            "chave_correspondencia": chave,
            "snapshot_date": datetime.now(timezone.utc).isoformat(),
            # Preserva originais
            estado_field: estado,
            municipio_field: municipio,
            bairro_field: bairro,
            quadra_field: quadra,
            lote_field: lote,
            area_field: area_lote,
            perimetro_field: perimetro_lote,
            # Campos canônicos para compatibilidade
            "estado": estado,
            "cidade": municipio,
            "bairro": bairro,
            "quadra": quadra,
            "lote": lote,
            "area_lote": area_lote,
            "perimetro_lote": perimetro_lote,
        }
        docs.append(doc)

    coll = get_collection(mongo_uri, mongo_db, coll_name)
    ensure_indexes(coll)
    for doc in docs:
        coll.replace_one({"_id": doc["_id"]}, doc, upsert=True)

    print(f"Metrica: {len(docs)} documentos ingeridos em '{mongo_db}.{coll_name}'.")

    # Reexecuta categorização após atualização da coleção Metrica
    try:
        categorizar_run(overwrite=True, dry_run=False)
        print("Categorização executada após atualização da Metrica.")
    except Exception as e:
        print(f"Aviso: falha ao executar categorização automática: {e}")

if __name__ == "__main__":
    ingest_metrica()