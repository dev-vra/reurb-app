import os
from typing import List, Dict, Any, Optional
from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.collation import Collation
import certifi

load_dotenv()

def _get_collection():
    uri = os.getenv("MONGODB_URI") or os.getenv("MONGO_URI") or "mongodb://localhost:27017"
    db_name = os.getenv("MONGO_DB_NAME") or os.getenv("MONGO_DB") or "reurb"
    coll_name = os.getenv("MONGO_COLLECTION_NAME") or os.getenv("MONGO_COLLECTION") or "Imoveis"
    if uri and uri.startswith("mongodb+srv://"):
        client = MongoClient(uri, tlsCAFile=certifi.where())
    else:
        client = MongoClient(uri)
    return client[db_name][coll_name]

def query_imoveis(
    cidade: Optional[str] = None,
    bairro: Optional[str] = None,
    status_processo: Optional[str] = None,
    limit: int = 100,
    skip: int = 0,
) -> List[Dict[str, Any]]:
    """Consulta documentos por Cidade, Bairro e Status do Processo.

    Usa collation com locale 'pt' e strength=1 para ignorar acentos e case.
    """
    coll = _get_collection()

    filtro: Dict[str, Any] = {}
    if cidade:
        filtro["Cidade"] = cidade
    if bairro:
        filtro["Bairro"] = bairro
    if status_processo:
        # Campo conforme ingestão da API
        filtro["Status Processo"] = status_processo

    projection = {
        "_id": 1,
        "chave_correspondencia": 1,
        "Imóvel ID": 1,
        "Cidade": 1,
        "Bairro": 1,
        "Quadra": 1,
        "Lote": 1,
        "Status Processo": 1,
    }

    collation = Collation(locale="pt", strength=1)
    cursor = coll.find(filtro, projection=projection, collation=collation).skip(skip).limit(limit)
    return list(cursor)