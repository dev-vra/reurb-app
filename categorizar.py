import os
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple

from dotenv import load_dotenv
from utils_correspondencia import clean_text
from pymongo import MongoClient
import certifi

load_dotenv()

def get_db():
    uri = os.getenv("MONGODB_URI") or os.getenv("MONGO_URI") or "mongodb://localhost:27017"
    db_name = os.getenv("MONGO_DB_NAME") or os.getenv("MONGO_DB") or "reurb"
    if uri and uri.startswith("mongodb+srv://"):
        client = MongoClient(uri, tlsCAFile=certifi.where())
    else:
        client = MongoClient(uri)
    return client[db_name]

def first_value(value: Any) -> Any:
    """Retorna o primeiro item se for lista; caso contrário o próprio valor."""
    if isinstance(value, list):
        return value[0] if value else None
    return value

def _norm(v: Any) -> str:
    s = "" if v is None else str(first_value(v))
    s = s.strip()
    # Usa normalização já usada no projeto
    return clean_text(s)

def _is_empty(v: Any) -> bool:
    s = str(first_value(v) or "").strip()
    if s == "":
        return True
    s_lower = s.lower()
    # Trata placeholders comuns como vazios (strings vindas de planilhas/CSV)
    return s_lower in {"nan", "none", "null", "n/a", "na"}

def escolher_categoria(main: Dict[str, Any], shp: Optional[Dict[str, Any]], metrica: Optional[Dict[str, Any]]) -> Tuple[Optional[str], str]:
    """Aplica regras de categorização na ordem definida e retorna (categoria, origem)."""
    # Extrair campos relevantes com normalização consistente
    status = _norm(main.get("Status Processo"))
    nome_benef_empty = _is_empty(main.get("Nome do Beneficiário"))

    dest = _norm(shp.get("destinacao") if shp else None)
    ambiental = _norm(shp.get("ambiental") if shp else None)
    uso = _norm(shp.get("uso") if shp else None)
    registro_empty = _is_empty(shp.get("registro") if shp else None)

    # Listas de status por grupo (normalizados)
    st_benef_crf = {
        _norm("Gerar Título"),
        _norm("Validação Técnica/Deferimento"),
        _norm("Deferido/Parecer Intermat"),
        _norm("Deferido"),
    }
    st_futuro_prop = {
        _norm("Arquivado"), _norm("Bloqueado"), _norm("Bloqueado/Titulado"), _norm("Bloqueado/Matrículas"),
        _norm("Desistência de Processo"), _norm("Indeferido"), _norm("Parecer Social"), _norm("Parecer Social APP"),
        _norm("Peças Técnicas"), _norm("Pendência Documental"), _norm("Pendência de Anuência"), _norm("Visita Social"),
        _norm("Validação Técnica/Indeferimento"), _norm("Visita Improdutiva"), _norm("Upload de Documentos"),
    }
    st_cadastro = { _norm("Cadastro"), _norm("Conclusão Cadastro") }

    # Mapas de valores de destino e uso
    dest_equip_publico = _norm("Equipamento Público")
    dest_particular = _norm("Particular")
    ambiental_app = _norm("APP")
    uso_territorial = _norm("Territorial")

    # Ordem de critérios
    # 1) Área Pública
    if dest == dest_equip_publico and ambiental != ambiental_app:
        return "Área Pública", "regra: Área Pública"

    # 2) Ambiental
    if ambiental == ambiental_app and dest == dest_equip_publico:
        return "Ambiental/Área Pública", "regra: Ambiental/Área Pública"
    if ambiental == ambiental_app and dest == dest_particular and status in {_norm("Gerar Título")}:
        return "Ambiental/Beneficiário CRF", "regra: Ambiental/Beneficiário CRF"
    if ambiental == ambiental_app and dest == dest_particular:
        return "Ambiental", "regra: Ambiental"

    # 3) Beneficiário CRF
    if dest == dest_particular and status in st_benef_crf:
        return "Beneficiário CRF", "regra: Beneficiário CRF"

    # 4) Futuro Proprietário
    if dest == dest_particular and status in st_futuro_prop:
        return "Futuro Proprietário", "regra: Futuro Proprietário (lista)"
    if dest == dest_particular and status in st_cadastro and (not nome_benef_empty):
        return "Futuro Proprietário", "regra: Futuro Proprietário (cadastro com nome)"

    # 5) Desoculpado/Não Comercializado
    if uso == uso_territorial and nome_benef_empty and registro_empty:
        return "Desoculpado/Não Comercializado", "regra: Desoculpado/Não Comercializado"

    # 6) Cadastro/Futuro Proprietário
    if dest == dest_particular and nome_benef_empty and registro_empty:
        return "Cadastro/Futuro Proprietário", "regra: Cadastro/Futuro Proprietário"

    # 7) Particular
    if dest == dest_particular and registro_empty:
        return "Particular", "regra: Particular"

    # Fallback
    return os.getenv("CATEGORIA_DEFAULT") or "Indefinido", "fallback"

def run(overwrite: bool = True, dry_run: bool = False):
    db = get_db()
    imoveis_name = os.getenv("MONGO_COLLECTION_NAME") or os.getenv("MONGO_COLLECTION") or "Imoveis"
    shp_name = os.getenv("SHP_COLLECTION_NAME") or "SHP"
    metrica_name = os.getenv("METRICA_COLLECTION_NAME") or "Metrica"

    imoveis = db[imoveis_name]
    shp = db[shp_name]
    metrica = db[metrica_name]

    total = 0
    updated = 0
    snapshot_iso = datetime.now(timezone.utc).isoformat()

    # Itera sobre todos os imóveis. Para eficiência, usa projeções enxutas.
    # Importante: incluir campos necessários para as regras (Status Processo e Nome do Beneficiário)
    cursor = imoveis.find({}, {
        "_id": 1,
        "categoria": 1,
        "Cidade": 1,
        "Bairro": 1,
        "Quadra": 1,
        "Lote": 1,
        "Status Processo": 1,
        "Nome do Beneficiário": 1,
    })
    require_all = (os.getenv("CATEGORIA_REQUIRE_ALL", "true").lower() in ("1", "true", "yes"))
    for doc in cursor:
        total += 1
        _id = doc["_id"]
        shp_doc = shp.find_one({"_id": _id})
        met_doc = metrica.find_one({"_id": _id})

        # Opcional: processa apenas registros com correspondência em SHP e MET
        if require_all and (shp_doc is None or met_doc is None):
            continue

        nova_cat, origem = escolher_categoria(doc, shp_doc, met_doc)
        atual_cat = doc.get("categoria")

        if not overwrite and (atual_cat is not None and str(atual_cat).strip() != ""):
            continue

        if dry_run:
            updated += 1
            continue

        # Atualiza categoria em Imoveis
        res_main = imoveis.update_one(
            {"_id": _id},
            {"$set": {
                "categoria": nova_cat,
                "Categoria de Imóveis": nova_cat,  # compatibilidade com possível nome original
                "categoria_source": origem,
                "categoria_updated_at": snapshot_iso,
            }}
        )

        # Atualiza categoria também na coleção SHP para aparecer como "categoria (SHP)" na view
        res_shp = shp.update_one(
            {"_id": _id},
            {"$set": {
                "categoria": nova_cat,
                "categoria_source": origem,
                "categoria_updated_at": snapshot_iso,
            }}
        )

        if res_main.modified_count or res_shp.modified_count:
            updated += 1

    print(f"Processados: {total}; Atualizados: {updated}; overwrite={overwrite}; dry_run={dry_run}")

    # Registrar métricas agregadas por categoria
    try:
        agg = list(imoveis.aggregate([
            {"$group": {"_id": "$categoria", "count": {"$sum": 1}}},
            {"$sort": {"count": -1}}
        ]))
        total_docs = sum(int(r.get("count", 0)) for r in agg)
        metrics_coll_name = os.getenv("CATEGORIA_METRICS_COLLECTION") or "CategoriaMetrics"
        metrics_doc = {
            "snapshot_date": snapshot_iso,
            "total": total_docs,
            "counts": [{"categoria": r.get("_id"), "count": int(r.get("count", 0))} for r in agg],
            "overwrite": overwrite,
            "dry_run": dry_run,
        }
        db[metrics_coll_name].insert_one(metrics_doc)
        print(f"Métricas registradas em '{metrics_coll_name}': total={total_docs}, categorias={len(metrics_doc['counts'])}.")
    except Exception as e:
        print(f"Aviso: falha ao registrar métricas: {e}")

if __name__ == "__main__":
    # Flags via env
    overwrite_env = os.getenv("CATEGORIA_OVERWRITE", "true").lower() in ("1", "true", "yes")
    dry_run_env = os.getenv("CATEGORIA_DRY_RUN", "false").lower() in ("1", "true", "yes")
    run(overwrite=overwrite_env, dry_run=dry_run_env)