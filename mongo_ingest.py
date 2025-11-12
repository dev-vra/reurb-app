import os
import json
import hashlib
from datetime import datetime, timezone
from typing import List, Dict, Any
from dotenv import load_dotenv
from pymongo import MongoClient
import certifi
from utils_correspondencia import gerar_id_unico, format_quadra_lote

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
    """Cria índices úteis para consultas e integridade."""
    # `_id` já é indexado por padrão
    collection.create_index("imovel_id")
    collection.create_index("chave_correspondencia")
    collection.create_index([("Cidade", 1), ("Bairro", 1), ("Quadra", 1), ("Lote", 1)])
    # Índice para filtro por Status Processo
    collection.create_index("Status Processo")

def replace_collection(collection, docs: List[Dict[str, Any]]):
    if not isinstance(docs, list):
        raise ValueError("'docs' deve ser uma lista de dicionários")
    print(f"Substituindo coleção '{collection.name}' com {len(docs)} documentos...")
    collection.delete_many({})
    if docs:
        collection.insert_many(docs, ordered=False)
    print("Coleção atualizada com sucesso.")

FATURAMENTO_FIELDS = ["meta1", "meta2", "etapa31", "etapa32", "etapa33", "crf", "protocolo"]
PROCESSO_FIELDS = ["area_m2", "latitude", "longitude", "uso", "destinacao", "ambiental", "risco", "categoria", "registro"]

def compute_ids(doc: Dict[str, Any]) -> Dict[str, str]:
    """Gera `chave_correspondencia` e define `_id` como a chave para evitar duplicidades de Imóvel ID."""
    cidade = str(doc.get("Cidade") or "")
    bairro = str(doc.get("Bairro") or "")
    quadra = str(doc.get("Quadra") or "")
    lote = str(doc.get("Lote") or "")
    chave_corresp = gerar_id_unico(cidade, bairro, quadra, lote)
    # `_id` será a chave de correspondência (estável para join com SHP)
    if chave_corresp:
        _id = chave_corresp
    else:
        raw = f"{cidade}|{bairro}|{quadra}|{lote}"
        _id = "GEN_" + hashlib.md5(raw.encode("utf-8")).hexdigest()

    return {"_id": _id, "chave_correspondencia": chave_corresp}

def ensure_extra_fields(new_doc: Dict[str, Any], existing_doc: Dict[str, Any] | None) -> None:
    """Garante presença dos campos extras. Se existir valor anterior, preserva-o."""
    for field in FATURAMENTO_FIELDS + PROCESSO_FIELDS:
        if existing_doc is not None and field in existing_doc:
            new_doc[field] = existing_doc.get(field)
        else:
            new_doc[field] = new_doc.get(field) if new_doc.get(field) is not None else None

    # Normaliza e guarda imovel_id como string simples para referência
    imovel_id_raw = new_doc.get("Imóvel ID")
    new_doc["imovel_id"] = str(imovel_id_raw).strip() if imovel_id_raw is not None else None

def merge_lote_history(new_doc: Dict[str, Any], existing_doc: Dict[str, Any] | None, snapshot_iso: str) -> None:
    """Se Quadra/Lote mudaram, registra histórico em `lote_historico` e preserva existente."""
    prev_hist = []
    if existing_doc and isinstance(existing_doc.get("lote_historico"), list):
        prev_hist = existing_doc["lote_historico"]

    prev_quadra = str((existing_doc or {}).get("Quadra") or "")
    prev_lote = str((existing_doc or {}).get("Lote") or "")
    prev_quadra_norm = format_quadra_lote(prev_quadra)
    prev_lote_norm = format_quadra_lote(prev_lote)

    new_quadra = str(new_doc.get("Quadra") or "")
    new_lote = str(new_doc.get("Lote") or "")
    new_quadra_norm = format_quadra_lote(new_quadra)
    new_lote_norm = format_quadra_lote(new_lote)

    changed = (prev_quadra_norm != new_quadra_norm) or (prev_lote_norm != new_lote_norm)
    new_doc["lote_historico"] = prev_hist
    if existing_doc and changed:
        def classificar_movimento(prev_norm: str, new_norm: str) -> str:
            # Heurística simples:
            # - unificacao: novo contém '/'
            # - fracionamento: anterior numérico puro e novo com letra sufixo (ex.: 3 -> 3A)
            # - correcao: mudou mas não se encaixa nas regras acima
            if '/' in new_norm:
                return 'unificacao'
            import re as _re
            if _re.match(r'^\d+$', prev_norm) and _re.match(r'^\d+[A-Z]+$', new_norm):
                return 'fracionamento'
            return 'correcao'

        tipo = classificar_movimento(prev_lote_norm, new_lote_norm)
        entry = {
            "snapshot_date": snapshot_iso,
            "prev": {"Quadra": prev_quadra, "Lote": prev_lote, "QuadraNorm": prev_quadra_norm, "LoteNorm": prev_lote_norm},
            "new": {"Quadra": new_quadra, "Lote": new_lote, "QuadraNorm": new_quadra_norm, "LoteNorm": new_lote_norm},
            "tipo_movimento": tipo,
        }
        new_doc["lote_historico"].append(entry)

def update_relacionados_por_imovel(collection, current_doc: Dict[str, Any], snapshot_iso: str) -> None:
    """Atualiza relacionamentos entre docs que compartilham o mesmo `imovel_id` e registra histórico se houver divergência."""
    imovel_id = current_doc.get("imovel_id")
    if not imovel_id:
        return

    siblings = list(collection.find({"imovel_id": imovel_id}))
    ids_relacionados = [doc["_id"] for doc in siblings]

    for doc in siblings:
        # Atualiza a lista de relacionados
        collection.update_one({"_id": doc["_id"]}, {"$set": {"relacionados_por_imovel_id": ids_relacionados}})

        # Se este doc não é o atual, verificar divergência e registrar histórico no documento antigo
        if doc["_id"] != current_doc["_id"]:
            prev_quadra_norm = format_quadra_lote(str(doc.get("Quadra") or ""))
            prev_lote_norm = format_quadra_lote(str(doc.get("Lote") or ""))
            new_quadra_norm = format_quadra_lote(str(current_doc.get("Quadra") or ""))
            new_lote_norm = format_quadra_lote(str(current_doc.get("Lote") or ""))
            changed = (prev_quadra_norm != new_quadra_norm) or (prev_lote_norm != new_lote_norm)

            if changed:
                def classificar_movimento(prev_norm: str, new_norm: str) -> str:
                    if '/' in new_norm:
                        return 'unificacao'
                    import re as _re
                    if _re.match(r'^\d+$', prev_norm) and _re.match(r'^\d+[A-Z]+$', new_norm):
                        return 'fracionamento'
                    return 'correcao'
                tipo = classificar_movimento(prev_lote_norm, new_lote_norm)
                entry = {
                    "snapshot_date": snapshot_iso,
                    "prev": {"Quadra": doc.get("Quadra"), "Lote": doc.get("Lote"), "QuadraNorm": prev_quadra_norm, "LoteNorm": prev_lote_norm},
                    "new": {"Quadra": current_doc.get("Quadra"), "Lote": current_doc.get("Lote"), "QuadraNorm": new_quadra_norm, "LoteNorm": new_lote_norm},
                    "tipo_movimento": tipo,
                }
                # Push no histórico do documento antigo
                collection.update_one({"_id": doc["_id"]}, {"$push": {"lote_historico": entry}})

def upsert_docs(collection, docs: List[Dict[str, Any]]):
    """Upsert por `_id` com replace_one, adicionando snapshot_date e histórico de lote."""
    if not isinstance(docs, list):
        raise ValueError("'docs' deve ser uma lista de dicionários")
    print(f"Upserting {len(docs)} documentos na coleção '{collection.name}'...")
    inserted = 0
    updated = 0
    for raw in docs:
        ids = compute_ids(raw)
        raw["_id"] = ids["_id"]
        raw["chave_correspondencia"] = ids["chave_correspondencia"]

        snapshot_iso = datetime.now(timezone.utc).isoformat()
        raw["snapshot_date"] = snapshot_iso

        existing = collection.find_one({"_id": raw["_id"]})
        ensure_extra_fields(raw, existing)
        merge_lote_history(raw, existing, snapshot_iso)

        res = collection.replace_one({"_id": raw["_id"]}, raw, upsert=True)
        if res.upserted_id is not None:
            inserted += 1
        elif res.matched_count:
            updated += 1

        # Atualiza relacionamentos por imovel_id e registra histórico em documentos anteriores ligados ao mesmo imovel
        update_relacionados_por_imovel(collection, raw, snapshot_iso)
    print(f"Upsert concluído. Inseridos: {inserted}, Atualizados: {updated}.")

def ingest_docs(uri: str, db_name: str, collection_name: str, docs: List[Dict[str, Any]], mode: str = "upsert"):
    collection = get_collection(uri, db_name, collection_name)
    ensure_indexes(collection)
    if mode == "replace":
        # Em modo replace (snapshot total), ainda adiciona ids e snapshot_date
        prepared = []
        snapshot_iso = datetime.now(timezone.utc).isoformat()
        for raw in docs:
            ids = compute_ids(raw)
            raw["_id"] = ids["_id"]
            raw["chave_correspondencia"] = ids["chave_correspondencia"]
            raw["snapshot_date"] = snapshot_iso
            ensure_extra_fields(raw, None)
            prepared.append(raw)
        replace_collection(collection, prepared)
    else:
        upsert_docs(collection, docs)

def load_json_file(path: str) -> List[Dict[str, Any]]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)