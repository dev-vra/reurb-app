import os
from typing import Dict, Any, List
from datetime import datetime, timezone

import pandas as pd
from dotenv import load_dotenv
from pymongo import MongoClient
import certifi

from utils_correspondencia import gerar_id_unico
from categorizar import run as categorizar_run

load_dotenv()

def get_collection(uri: str, db_name: str, collection_name: str):
    # Usa CA do certifi para conexões Atlas (mongodb+srv)
    if uri and uri.startswith("mongodb+srv://"):
        client = MongoClient(uri, tlsCAFile=certifi.where())
    else:
        client = MongoClient(uri)
    db = client[db_name]
    return db[collection_name]

def ensure_indexes(collection):
    collection.create_index("_id")  # redundante, mas inofensivo
    collection.create_index("chave_correspondencia")
    collection.create_index([("Cidade", 1), ("Bairro", 1), ("Quadra", 1), ("Lote", 1)])

def load_shp_dataframe(path: str) -> pd.DataFrame:
    ext = os.path.splitext(path)[1].lower()
    if ext in (".xlsx", ".xlsm", ".xls"):
        return pd.read_excel(path)
    elif ext == ".csv":
        return pd.read_csv(path)
    else:
        raise ValueError(f"Formato de arquivo não suportado: {ext}. Use XLSX ou CSV.")

def ingest_shp():
    # Configs
    mongo_uri = os.getenv("MONGODB_URI") or os.getenv("MONGO_URI")
    mongo_db = os.getenv("MONGO_DB_NAME") or os.getenv("MONGO_DB")
    shp_collection_name = os.getenv("SHP_COLLECTION_NAME") or "SHP"
    shp_file_path = os.getenv("SHP_FILE_PATH")

    # Mapeamento de colunas (permite customização via .env)
    # Defaults alinhados aos nomes informados: cidade, nucleo, quadra, lote
    city_field = os.getenv("SHP_CITY_FIELD") or "cidade"
    bairro_field = os.getenv("SHP_BAIRRO_FIELD") or "nucleo"
    quadra_field = os.getenv("SHP_QUADRA_FIELD") or "quadra"
    lote_field = os.getenv("SHP_LOTE_FIELD") or "lote"

    if not all([mongo_uri, mongo_db, shp_file_path]):
        raise Exception("Variáveis de ambiente faltando: MONGODB_URI/MONGO_URI, MONGO_DB_NAME/MONGO_DB, SHP_FILE_PATH.")

    df = load_shp_dataframe(shp_file_path)
    # Limpa nomes de colunas
    df.columns = df.columns.str.strip()

    # Geração de chave
    def make_key(row):
        cidade = str(row.get(city_field) or "")
        bairro = str(row.get(bairro_field) or "")
        quadra = str(row.get(quadra_field) or "")
        lote = str(row.get(lote_field) or "")
        return gerar_id_unico(cidade, bairro, quadra, lote)

    df["chave_correspondencia"] = df.apply(make_key, axis=1)
    df["_id"] = df["chave_correspondencia"].apply(lambda x: x if x else None)
    snapshot_iso = datetime.now(timezone.utc).isoformat()

    docs: List[Dict[str, Any]] = df.to_dict(orient="records")
    for d in docs:
        d["snapshot_date"] = snapshot_iso
        d["source_filename"] = os.path.basename(shp_file_path)

    collection = get_collection(mongo_uri, mongo_db, shp_collection_name)
    ensure_indexes(collection)

    # Upsert por `_id` (chave). Linhas sem chave são ignoradas.
    inserted = 0
    updated = 0
    for d in docs:
        _id = d.get("_id")
        if not _id:
            continue
        res = collection.replace_one({"_id": _id}, d, upsert=True)
        if res.upserted_id is not None:
            inserted += 1
        elif res.matched_count:
            updated += 1

    print(f"SHP upsert concluído. Inseridos: {inserted}, Atualizados: {updated}.")

    # Reexecuta categorização após atualizar a coleção SHP
    try:
        categorizar_run(overwrite=True, dry_run=False)
        print("Categorização executada após atualização da SHP.")
    except Exception as e:
        print(f"Aviso: falha ao executar categorização automática: {e}")

if __name__ == "__main__":
    ingest_shp()