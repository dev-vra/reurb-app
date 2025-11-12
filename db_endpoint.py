import os
from typing import Optional
from dotenv import load_dotenv
from flask import Flask, request, jsonify
from pymongo.collation import Collation
from pymongo import MongoClient
import certifi

load_dotenv()

def get_collection():
    uri = os.getenv("MONGODB_URI") or os.getenv("MONGO_URI") or "mongodb://localhost:27017"
    db_name = os.getenv("MONGO_DB_NAME") or os.getenv("MONGO_DB") or "reurb"
    coll_name = os.getenv("MONGO_COLLECTION_NAME") or os.getenv("MONGO_COLLECTION") or "Imoveis"
    if uri and uri.startswith("mongodb+srv://"):
        client = MongoClient(uri, tlsCAFile=certifi.where())
    else:
        client = MongoClient(uri)
    return client[db_name][coll_name]

app = Flask(__name__)

@app.get("/")
def root():
    return {
        "service": "imoveis-api",
        "message": "Use /imoveis com parametros cidade, bairro, status_processo",
        "endpoints": [
            {
                "path": "/imoveis",
                "params": {
                    "cidade": "string",
                    "bairro": "string",
                    "status_processo": "string",
                    "limit": "int (opcional)",
                    "skip": "int (opcional)"
                }
            }
        ]
    }

@app.get("/imoveis")
def listar_imoveis():
    cidade: Optional[str] = request.args.get("cidade")
    bairro: Optional[str] = request.args.get("bairro")
    status: Optional[str] = request.args.get("status_processo")
    try:
        limit = int(request.args.get("limit", "100"))
    except ValueError:
        limit = 100
    try:
        skip = int(request.args.get("skip", "0"))
    except ValueError:
        skip = 0

    coll = get_collection()
    filtro = {}
    if cidade:
        filtro["Cidade"] = cidade
    if bairro:
        filtro["Bairro"] = bairro
    if status:
        filtro["Status Processo"] = status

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
    docs = list(coll.find(filtro, projection=projection, collation=collation).skip(skip).limit(limit))

    return jsonify({
        "count": len(docs),
        "results": docs,
        "filters": {"cidade": cidade, "bairro": bairro, "status_processo": status},
    })

if __name__ == "__main__":
    port = int(os.getenv("API_SERVER_PORT", "5000"))
    app.run(host="0.0.0.0", port=port)