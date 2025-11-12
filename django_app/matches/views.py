import os
from typing import Any, Dict, List, Optional, Tuple
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render, redirect
from urllib.parse import quote
from pymongo import MongoClient
from pymongo.collation import Collation
import certifi
import csv
import io
from datetime import datetime
 

def _get_db():
    uri = os.getenv("MONGODB_URI") or os.getenv("MONGO_URI") or "mongodb://localhost:27017"
    db_name = os.getenv("MONGO_DB_NAME") or os.getenv("MONGO_DB") or "reurb"
    if uri and uri.startswith("mongodb+srv://"):
        client = MongoClient(uri, tlsCAFile=certifi.where())
    else:
        client = MongoClient(uri)
    return client[db_name]

def index(request: HttpRequest) -> HttpResponse:
    db = _get_db()
    main_coll_name = os.getenv("MONGO_COLLECTION_NAME") or os.getenv("MONGO_COLLECTION") or "Imoveis"
    shp_coll_name = os.getenv("SHP_COLLECTION_NAME") or "SHP"
    main = db[main_coll_name]
    metrica_coll_name = os.getenv("METRICA_COLLECTION_NAME") or "Metrica"

    cidade = request.GET.get("cidade")
    bairro = request.GET.get("bairro")
    categoria = request.GET.get("categoria")
    # Novo filtro de contrato: usar "ID do contrato do imóvel" e mapear para nome via contracts.json
    contrato_id_raw = request.GET.get("contrato_id")
    contrato_id: Optional[int] = None
    try:
        contrato_id = int(contrato_id_raw) if contrato_id_raw not in (None, "", "None", "null", "undefined") else None
    except ValueError:
        contrato_id = None
    DEFAULT_LIMIT = int(os.getenv("DEFAULT_PAGE_LIMIT", "100"))
    limit = DEFAULT_LIMIT
    try:
        skip = int(request.GET.get("skip", "0"))
    except ValueError:
        skip = 0
    # Suporte a paginação por "page"
    page_param = request.GET.get("page")
    try:
        page = int(page_param) if page_param is not None else None
    except ValueError:
        page = None
    if page is not None:
        if page < 1:
            page = 1
        skip = (page - 1) * limit
    full = request.GET.get("full") in ("1", "true", "True")

    match_filter: Dict[str, Any] = {}
    if cidade:
        match_filter["Cidade"] = cidade
    if bairro:
        match_filter["Bairro"] = bairro
    # Aplicar filtro por contrato (ID do contrato do imóvel)
    if contrato_id is not None:
        match_filter["ID do contrato do imóvel"] = contrato_id

    # Construir opções de filtros (apenas registros com correspondência SHP)
    def distinct_with_match(field: str, extra_match: Optional[Dict[str, Any]] = None) -> List[str]:
        base_match = extra_match or {}
        pipeline_opts: List[Dict[str, Any]] = []
        if base_match:
            pipeline_opts.append({"$match": base_match})
        pipeline_opts.extend([
            {"$lookup": {"from": shp_coll_name, "localField": "_id", "foreignField": "_id", "as": "shp"}},
            {"$match": {"shp.0": {"$exists": True}}},
            {"$group": {"_id": f"${field}"}},
            {"$sort": {"_id": 1}},
            {"$limit": int(os.getenv("FILTER_OPTIONS_LIMIT", "200"))},
        ])
        vals = []
        for r in main.aggregate(pipeline_opts, collation=Collation(locale="pt", strength=1)):
            v = r.get("_id")
            if v is None:
                continue
            s = str(v).strip()
            if s:
                vals.append(s)
        return vals

    # Opções de cidade: todas com match
    city_options = distinct_with_match("Cidade")
    # Opções de bairro: se cidade selecionada, restringe por cidade
    bairro_options = distinct_with_match("Bairro", {"Cidade": cidade} if cidade else None)
    # Carregar mapeamento de contratos: id -> nome
    contracts_map: Dict[int, str] = {}
    try:
        root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ))
        contracts_path = os.path.join(root_dir, "contracts.json")
        import json
        with open(contracts_path, "r", encoding="utf-8") as f:
            arr = json.load(f)
            for item in arr:
                try:
                    contracts_map[int(item.get("id"))] = str(item.get("id_contrato"))
                except Exception:
                    continue
    except Exception:
        contracts_map = {}

    # Opções de contrato: usar campo "ID do contrato do imóvel" e exibir nome
    contrato_ids = distinct_with_match("ID do contrato do imóvel", {"Cidade": cidade, "Bairro": bairro} if (cidade and bairro) else ({"Cidade": cidade} if cidade else None))
    contrato_options: List[Tuple[int, str]] = []
    for s in contrato_ids:
        try:
            cid = int(s)
            nome = contracts_map.get(cid, s)
            contrato_options.append((cid, nome))
        except ValueError:
            # Não numérico: mantém como string
            contrato_options.append((None, s))

    # Opções de categoria (SHP) com correspondência, respeitando filtros atuais
    category_options: List[str] = []
    try:
        opts_pipeline: List[Dict[str, Any]] = []
        if match_filter:
            opts_pipeline.append({"$match": match_filter})
        opts_pipeline.extend([
            {"$lookup": {"from": shp_coll_name, "localField": "_id", "foreignField": "_id", "as": "shp"}},
            {"$match": {"shp.0": {"$exists": True}}},
            {"$project": {"shp": {"$arrayElemAt": ["$shp", 0]},
                           "cat": {"$cond": [{"$isArray": "$shp.categoria"}, {"$arrayElemAt": ["$shp.categoria", 0]}, "$shp.categoria"]}}},
            {"$group": {"_id": "$cat"}},
            {"$sort": {"_id": 1}},
            {"$limit": int(os.getenv("FILTER_OPTIONS_LIMIT", "200"))},
        ])
        for r in main.aggregate(opts_pipeline, collation=Collation(locale="pt", strength=1)):
            v = r.get("_id")
            if v is None:
                continue
            s = str(v).strip()
            if s:
                category_options.append(s)
    except Exception:
        category_options = []

    pipeline: List[Dict[str, Any]] = []
    if match_filter:
        pipeline.append({"$match": match_filter})
 

    pipeline.extend([
        {
            "$lookup": {
                "from": shp_coll_name,
                "localField": "_id",
                "foreignField": "_id",
                "as": "shp"
            }
        },
        {"$match": {"shp.0": {"$exists": True}}},  # somente com correspondência na SHP
        {
            "$lookup": {
                "from": metrica_coll_name,
                "localField": "_id",
                "foreignField": "_id",
                "as": "metrica"
            }
        },
        {
            "$project": {
                "id": "$_id",
                "chave_correspondencia": 1,
                "Estado": 1,
                "Cidade": 1,
                "Bairro": 1,
                "Quadra": 1,
                "Lote": 1,
                "ReurbE": "$Reurb-E",
                "StatusProcesso": "$Status Processo",
                "NomeBeneficiario": "$Nome do Beneficiário",
                "CPFBeneficiario": "$CPF do Beneficiário",
                "RGBeneficiario": "$RG do Beneficiário",
                "OrgaoExpRGBenef": {"$getField": {"field": "Órg. Exp. RG Benef.", "input": "$$ROOT"}},
                "MaeBenef": "$Mãe do Benef",
                "PaiBenef": "$Pai do Benef",
                "EstadoCivil": "$Estado Civil",
                "EstadoCivilUniaoEstavel": "$Estado Civil (União Estável)",
                "RegimeCadamento": "$Regime de Cadamento",
                "NacionalidadeBeneficiario": "$Nacionalidade do Beneficiário",
                "Profissao": "$Profissão",
                "NomeConjuge": "$Nome do Cônjuge",
                "CPFConjuge": "$CPF do Cônjuge",
                "RGConjuge": "$RG do Cônjuge",
                "OrgaoExpRGConjuge": {"$getField": {"field": "Órg. Exp. RG Conj.", "input": "$$ROOT"}},
                "ProfissaoConjuge": "$Profissão do Cônjuge",
                "EcoletaSnapshot": "$snapshot_date",
                "ContratoID": {"$getField": {"field": "ID do contrato do imóvel", "input": "$$ROOT"}},
                "meta1": 1,
                "meta2": 1,
                "etapa31": 1,
                "etapa32": 1,
                "etapa33": 1,
                "crf": 1,
                "protocolo": 1,
                "main": "$$ROOT",
                "shp": {"$arrayElemAt": ["$shp", 0]},
                "metrica": {"$arrayElemAt": ["$metrica", 0]},
                "SHP_lat": {"$ifNull": [
                    {"$arrayElemAt": ["$shp.latitude", 0]},
                    {"$arrayElemAt": ["$shp.lat", 0]}
                ]},
                "SHP_long": {"$ifNull": [
                    {"$arrayElemAt": ["$shp.longitude", 0]},
                    {"$arrayElemAt": ["$shp.long", 0]}
                ]},
                "SHP_uso": {"$cond": [{"$isArray": "$shp.uso"}, {"$arrayElemAt": ["$shp.uso", 0]}, "$shp.uso"]},
                "SHP_destinacao": {"$cond": [{"$isArray": "$shp.destinacao"}, {"$arrayElemAt": ["$shp.destinacao", 0]}, "$shp.destinacao"]},
                "SHP_ambiental": {"$cond": [{"$isArray": "$shp.ambiental"}, {"$arrayElemAt": ["$shp.ambiental", 0]}, "$shp.ambiental"]},
                "SHP_risco": {"$cond": [{"$isArray": "$shp.risco"}, {"$arrayElemAt": ["$shp.risco", 0]}, "$shp.risco"]},
                "SHP_categoria": {"$cond": [{"$isArray": "$shp.categoria"}, {"$arrayElemAt": ["$shp.categoria", 0]}, "$shp.categoria"]},
                "SHP_registro": {"$cond": [{"$isArray": "$shp.registro"}, {"$arrayElemAt": ["$shp.registro", 0]}, "$shp.registro"]},
                "SHPSnapshot": {"$cond": [{"$isArray": "$shp.snapshot_date"}, {"$arrayElemAt": ["$shp.snapshot_date", 0]}, "$shp.snapshot_date"]},
                "area_lote": {"$cond": [{"$isArray": "$metrica.area_lote"}, {"$arrayElemAt": ["$metrica.area_lote", 0]}, "$metrica.area_lote"]},
                "perimetro_lote": {"$cond": [{"$isArray": "$metrica.perimetro_lote"}, {"$arrayElemAt": ["$metrica.perimetro_lote", 0]}, "$metrica.perimetro_lote"]},
                "METSnapshot": {"$cond": [{"$isArray": "$metrica.snapshot_date"}, {"$arrayElemAt": ["$metrica.snapshot_date", 0]}, "$metrica.snapshot_date"]}
            }
        },
    ])

    # Ordenação estável e filtro por categoria (SHP)
    if categoria:
        pipeline.append({"$match": {"SHP_categoria": categoria}})
    pipeline.append({"$sort": {"_id": 1}})
    # Remover limitação/paginação na listagem: exibir todos os resultados em DIV rolável

    collation = Collation(locale="pt", strength=1)
    cursor = main.aggregate(pipeline, collation=collation)
    raw_items = list(cursor)

    # Total para paginação (somente com correspondência SHP + MET)
    count_pipeline: List[Dict[str, Any]] = []
    if match_filter:
        count_pipeline.append({"$match": match_filter})
    count_pipeline.extend([
        {"$lookup": {"from": shp_coll_name, "localField": "_id", "foreignField": "_id", "as": "shp"}},
        {"$match": {"shp.0": {"$exists": True}}},
        {"$lookup": {"from": metrica_coll_name, "localField": "_id", "foreignField": "_id", "as": "metrica"}},
        {"$match": {"metrica.0": {"$exists": True}}},
        {"$project": {"shp": {"$arrayElemAt": ["$shp", 0]},
                       "SHP_categoria": {"$cond": [{"$isArray": "$shp.categoria"}, {"$arrayElemAt": ["$shp.categoria", 0]}, "$shp.categoria"]}}},
    ])
    if categoria:
        count_pipeline.append({"$match": {"SHP_categoria": categoria}})
    count_pipeline.append({"$count": "count"})
    total_count_rows = list(main.aggregate(count_pipeline, collation=collation))
    total_count = int(total_count_rows[0].get("count", 0)) if total_count_rows else 0
    # Sem paginação na UI; manter total para exibição e numeração de linhas

    # Métricas de categorias (respeitam os filtros atuais e exigem correspondência em SHP e MET)
    metrics_pipeline: List[Dict[str, Any]] = []
    if match_filter:
        metrics_pipeline.append({"$match": match_filter})
    metrics_pipeline.extend([
        {"$lookup": {"from": shp_coll_name, "localField": "_id", "foreignField": "_id", "as": "shp"}},
        {"$match": {"shp.0": {"$exists": True}}},
        {"$lookup": {"from": metrica_coll_name, "localField": "_id", "foreignField": "_id", "as": "metrica"}},
        {"$match": {"metrica.0": {"$exists": True}}},
        {"$project": {"shp": {"$arrayElemAt": ["$shp", 0]}}},
        {"$group": {
            "_id": {"$cond": [{"$isArray": "$shp.categoria"}, {"$arrayElemAt": ["$shp.categoria", 0]}, "$shp.categoria"]},
            "count": {"$sum": 1}
        }},
        {"$sort": {"count": -1}}
    ])
    # Filtrar métricas por categoria selecionada, se houver
    if categoria:
        metrics_pipeline.append({"$match": {"$expr": {"$eq": [
            {"$cond": [{"$isArray": "$shp.categoria"}, {"$arrayElemAt": ["$shp.categoria", 0]}, "$shp.categoria"]},
            categoria
        ]}}})
    metrics_rows = list(main.aggregate(metrics_pipeline, collation=collation))
    category_counts = [{"label": (r.get("_id") or "Indefinido"), "count": int(r.get("count", 0))} for r in metrics_rows]
    category_total = sum(c["count"] for c in category_counts)

    # Preparar pares chave-valor para renderização segura no template (evita acessar nomes inválidos)
    def to_pairs(d: Dict[str, Any]) -> List[Dict[str, Any]]:
        try:
            return [{"k": str(k), "v": d.get(k)} for k in d.keys()]
        except Exception:
            return []

    items = []
    for r in raw_items:
        it = dict(r)
        if "chave_correspondencia" not in it:
            it["chave_correspondencia"] = it.get("id")
        # Nome do contrato a partir do ID
        try:
            cid_val = it.get("ContratoID")
            nome_contrato = None
            if cid_val is not None:
                nome_contrato = contracts_map.get(int(cid_val), str(cid_val))
            it["ContratoNome"] = nome_contrato
        except Exception:
            it["ContratoNome"] = it.get("ContratoID")
        it["main_pairs"] = to_pairs(r.get("main", {}))
        it["shp_pairs"] = to_pairs(r.get("shp", {}))
        it["metrica_pairs"] = to_pairs(r.get("metrica", {}))
        items.append(it)

    return render(request, "matches/list.html", {
        "items": items,
        "full": full,
        "params": {
            "cidade": cidade,
            "bairro": bairro,
            "categoria": categoria,
            "contrato_id": contrato_id,
            "full": full,
            "categorizar": request.GET.get("categorizar"),
            "upload": request.GET.get("upload"),
            "imoveis_update": request.GET.get("imoveis_update"),
        },
        "city_options": city_options,
        "bairro_options": bairro_options,
        "contrato_options": contrato_options,
        "category_options": category_options,
        "total_count": total_count,
        # Filtros e opções
        "category_counts": category_counts,
        "category_total": category_total,
        "contracts_map": contracts_map,
    })

def export_results(request: HttpRequest) -> HttpResponse:
    db = _get_db()
    main_coll_name = os.getenv("MONGO_COLLECTION_NAME") or os.getenv("MONGO_COLLECTION") or "Imoveis"
    shp_coll_name = os.getenv("SHP_COLLECTION_NAME") or "SHP"
    metrica_coll_name = os.getenv("METRICA_COLLECTION_NAME") or "Metrica"

    main = db[main_coll_name]

    cidade = request.GET.get("cidade")
    bairro = request.GET.get("bairro")
    categoria = request.GET.get("categoria")
    contrato_id_raw = request.GET.get("contrato_id")
    try:
        contrato_id = int(contrato_id_raw) if contrato_id_raw not in (None, "", "None", "null", "undefined") else None
    except ValueError:
        contrato_id = None
    fmt = (request.GET.get("format") or "csv").lower()
    # Range de exportação: start/end (1-based)
    start_param = request.GET.get("start")
    end_param = request.GET.get("end")
    try:
        start = int(start_param) if start_param not in (None, "") else None
    except ValueError:
        start = None
    try:
        end = int(end_param) if end_param not in (None, "") else None
    except ValueError:
        end = None
    skip = 0
    limit = None
    if start is not None and start > 0 and end is not None and end >= start:
        skip = start - 1
        limit = end - start + 1

    match_filter: Dict[str, Any] = {}
    if cidade:
        match_filter["Cidade"] = cidade
    if bairro:
        match_filter["Bairro"] = bairro
    if contrato_id is not None:
        match_filter["ID do contrato do imóvel"] = contrato_id

    # Construir pipeline base igual ao da listagem
    pipeline: List[Dict[str, Any]] = []
    if match_filter:
        pipeline.append({"$match": match_filter})

    pipeline.extend([
        {"$lookup": {"from": shp_coll_name, "localField": "_id", "foreignField": "_id", "as": "shp"}},
        {"$match": {"shp.0": {"$exists": True}}},
        {"$lookup": {"from": metrica_coll_name, "localField": "_id", "foreignField": "_id", "as": "metrica"}},
        {"$project": {
            "id": {"$toString": "$_id"},
            "Estado": 1, "Cidade": 1, "Bairro": 1, "Quadra": 1, "Lote": 1,
            "ReurbE": "$Reurb-E",
            "StatusProcesso": "$Status Processo",
            "NomeBeneficiario": "$Nome do Beneficiário",
            "CPFBeneficiario": "$CPF do Beneficiário",
            "RGBeneficiario": "$RG do Beneficiário",
            "OrgaoExpRGBenef": {"$getField": {"field": "Órg. Exp. RG Benef.", "input": "$$ROOT"}},
            "MaeBenef": "$Mãe do Benef",
            "PaiBenef": "$Pai do Benef",
            "EstadoCivil": "$Estado Civil",
            "EstadoCivilUniaoEstavel": "$Estado Civil (União Estável)",
            "RegimeCadamento": "$Regime de Cadamento",
            "NacionalidadeBeneficiario": "$Nacionalidade do Beneficiário",
            "Profissao": "$Profissão",
            "NomeConjuge": "$Nome do Cônjuge",
            "CPFConjuge": "$CPF do Cônjuge",
            "RGConjuge": "$RG do Cônjuge",
            "OrgaoExpRGConjuge": {"$getField": {"field": "Órg. Exp. RG Conj.", "input": "$$ROOT"}},
            "ProfissaoConjuge": "$Profissão do Cônjuge",
            "EcoletaSnapshot": "$snapshot_date",
            "SHP_lat": {"$cond": [
                {"$gt": [{"$size": {"$ifNull": ["$shp.latitude", []]}}, 0]},
                {"$arrayElemAt": ["$shp.latitude", 0]},
                {"$arrayElemAt": ["$shp.lat", 0]}
            ]},
            "SHP_long": {"$cond": [
                {"$gt": [{"$size": {"$ifNull": ["$shp.longitude", []]}}, 0]},
                {"$arrayElemAt": ["$shp.longitude", 0]},
                {"$arrayElemAt": ["$shp.long", 0]}
            ]},
            "SHP_uso": {"$cond": [{"$isArray": "$shp.uso"}, {"$arrayElemAt": ["$shp.uso", 0]}, "$shp.uso"]},
            "SHP_destinacao": {"$cond": [{"$isArray": "$shp.destinacao"}, {"$arrayElemAt": ["$shp.destinacao", 0]}, "$shp.destinacao"]},
            "SHP_ambiental": {"$cond": [{"$isArray": "$shp.ambiental"}, {"$arrayElemAt": ["$shp.ambiental", 0]}, "$shp.ambiental"]},
            "SHP_risco": {"$cond": [{"$isArray": "$shp.risco"}, {"$arrayElemAt": ["$shp.risco", 0]}, "$shp.risco"]},
            "SHP_categoria": {"$cond": [{"$isArray": "$shp.categoria"}, {"$arrayElemAt": ["$shp.categoria", 0]}, "$shp.categoria"]},
            "SHP_registro": {"$cond": [{"$isArray": "$shp.registro"}, {"$arrayElemAt": ["$shp.registro", 0]}, "$shp.registro"]},
            "SHPSnapshot": {"$cond": [{"$isArray": "$shp.snapshot_date"}, {"$arrayElemAt": ["$shp.snapshot_date", 0]}, "$shp.snapshot_date"]},
            "area_lote": {"$cond": [{"$isArray": "$metrica.area_lote"}, {"$arrayElemAt": ["$metrica.area_lote", 0]}, "$metrica.area_lote"]},
            "perimetro_lote": {"$cond": [{"$isArray": "$metrica.perimetro_lote"}, {"$arrayElemAt": ["$metrica.perimetro_lote", 0]}, "$metrica.perimetro_lote"]},
            "METSnapshot": {"$cond": [{"$isArray": "$metrica.snapshot_date"}, {"$arrayElemAt": ["$metrica.snapshot_date", 0]}, "$metrica.snapshot_date"]},
            "meta1": 1, "meta2": 1, "etapa31": 1, "etapa32": 1, "etapa33": 1, "crf": 1, "protocolo": 1,
        }},
    ])

    # Filtro por categoria (SHP) e ordenação estável
    if categoria:
        pipeline.append({"$match": {"SHP_categoria": categoria}})
    pipeline.append({"$sort": {"_id": 1}})

    # Aplicar paginação apenas se houver valores válidos
    if skip and skip > 0:
        pipeline.append({"$skip": skip})
    if isinstance(limit, int) and limit > 0:
        pipeline.append({"$limit": limit})

    collation = Collation(locale="pt", strength=1)
    rows = list(main.aggregate(pipeline, collation=collation))

    # Fallback: se não retornou nada, exportar sem exigir correspondência SHP
    if not rows:
        pipeline_fallback = []
        if match_filter:
            pipeline_fallback.append({"$match": match_filter})
        pipeline_fallback.extend([
            {"$lookup": {"from": shp_coll_name, "localField": "_id", "foreignField": "_id", "as": "shp"}},
            {"$lookup": {"from": metrica_coll_name, "localField": "_id", "foreignField": "_id", "as": "metrica"}},
            {"$project": {
                "id": {"$toString": "$_id"},
                "Estado": 1, "Cidade": 1, "Bairro": 1, "Quadra": 1, "Lote": 1,
                "ReurbE": "$Reurb-E",
                "StatusProcesso": "$Status Processo",
                "NomeBeneficiario": "$Nome do Beneficiário",
                "CPFBeneficiario": "$CPF do Beneficiário",
                "RGBeneficiario": "$RG do Beneficiário",
                "OrgaoExpRGBenef": {"$getField": {"field": "Órg. Exp. RG Benef.", "input": "$$ROOT"}},
                "MaeBenef": "$Mãe do Benef",
                "PaiBenef": "$Pai do Benef",
                "EstadoCivil": "$Estado Civil",
                "EstadoCivilUniaoEstavel": "$Estado Civil (União Estável)",
                "RegimeCadamento": "$Regime de Cadamento",
                "NacionalidadeBeneficiario": "$Nacionalidade do Beneficiário",
                "Profissao": "$Profissão",
                "NomeConjuge": "$Nome do Cônjuge",
                "CPFConjuge": "$CPF do Cônjuge",
                "RGConjuge": "$RG do Cônjuge",
                "OrgaoExpRGConjuge": {"$getField": {"field": "Órg. Exp. RG Conj.", "input": "$$ROOT"}},
                "ProfissaoConjuge": "$Profissão do Cônjuge",
                "EcoletaSnapshot": "$snapshot_date",
                "SHP_lat": {"$cond": [
                    {"$gt": [{"$size": {"$ifNull": ["$shp.latitude", []]}}, 0]},
                    {"$arrayElemAt": ["$shp.latitude", 0]},
                    {"$arrayElemAt": ["$shp.lat", 0]}
                ]},
                "SHP_long": {"$cond": [
                    {"$gt": [{"$size": {"$ifNull": ["$shp.longitude", []]}}, 0]},
                    {"$arrayElemAt": ["$shp.longitude", 0]},
                    {"$arrayElemAt": ["$shp.long", 0]}
                ]},
                "SHP_uso": {"$cond": [{"$isArray": "$shp.uso"}, {"$arrayElemAt": ["$shp.uso", 0]}, "$shp.uso"]},
                "SHP_destinacao": {"$cond": [{"$isArray": "$shp.destinacao"}, {"$arrayElemAt": ["$shp.destinacao", 0]}, "$shp.destinacao"]},
                "SHP_ambiental": {"$cond": [{"$isArray": "$shp.ambiental"}, {"$arrayElemAt": ["$shp.ambiental", 0]}, "$shp.ambiental"]},
                "SHP_risco": {"$cond": [{"$isArray": "$shp.risco"}, {"$arrayElemAt": ["$shp.risco", 0]}, "$shp.risco"]},
                "SHP_categoria": {"$cond": [{"$isArray": "$shp.categoria"}, {"$arrayElemAt": ["$shp.categoria", 0]}, "$shp.categoria"]},
                "SHP_registro": {"$cond": [{"$isArray": "$shp.registro"}, {"$arrayElemAt": ["$shp.registro", 0]}, "$shp.registro"]},
                "SHPSnapshot": {"$cond": [{"$isArray": "$shp.snapshot_date"}, {"$arrayElemAt": ["$shp.snapshot_date", 0]}, "$shp.snapshot_date"]},
                "area_lote": {"$cond": [{"$isArray": "$metrica.area_lote"}, {"$arrayElemAt": ["$metrica.area_lote", 0]}, "$metrica.area_lote"]},
                "perimetro_lote": {"$cond": [{"$isArray": "$metrica.perimetro_lote"}, {"$arrayElemAt": ["$metrica.perimetro_lote", 0]}, "$metrica.perimetro_lote"]},
                "METSnapshot": {"$cond": [{"$isArray": "$metrica.snapshot_date"}, {"$arrayElemAt": ["$metrica.snapshot_date", 0]}, "$metrica.snapshot_date"]},
                "meta1": 1, "meta2": 1, "etapa31": 1, "etapa32": 1, "etapa33": 1, "crf": 1, "protocolo": 1,
            }},
        ])
        rows = list(main.aggregate(pipeline_fallback, collation=collation))

    columns = [
        "Estado","Cidade","Bairro","Quadra","Lote","ReurbE","StatusProcesso",
        "NomeBeneficiario","CPFBeneficiario","RGBeneficiario","OrgaoExpRGBenef","MaeBenef","PaiBenef",
        "EstadoCivil","EstadoCivilUniaoEstavel","RegimeCadamento","NacionalidadeBeneficiario","Profissao",
        "NomeConjuge","CPFConjuge","RGConjuge","OrgaoExpRGConjuge","ProfissaoConjuge",
        "EcoletaSnapshot","SHP_lat","SHP_long","SHP_uso","SHP_destinacao","SHP_ambiental","SHP_risco",
        "SHP_categoria","SHP_registro","SHPSnapshot","area_lote","perimetro_lote","METSnapshot",
        "meta1","meta2","etapa31","etapa32","etapa33","crf","protocolo","id"
    ]

    safe_rows = []
    for r in rows:
        safe_rows.append({k: r.get(k) for k in columns})

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    base_name = f"matches_{quote(cidade or 'ALL')}_{quote(bairro or 'ALL')}_{ts}"

    if fmt == "xlsx":
        import pandas as pd
        from io import BytesIO
        buf = BytesIO()
        df = pd.DataFrame(safe_rows, columns=columns)
        df.to_excel(buf, index=False)
        buf.seek(0)
        resp = HttpResponse(buf.read(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        resp["Content-Disposition"] = f"attachment; filename={base_name}.xlsx"
        return resp
    else:
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f"attachment; filename={base_name}.csv"
        writer = csv.writer(response)
        writer.writerow(columns)
        for row in safe_rows:
            writer.writerow([row.get(col, "") for col in columns])
        return response


def admin_categorize(request: HttpRequest) -> HttpResponse:
    """Endpoint protegido para reexecutar categorização e registrar métricas.
    Proteção: requer token igual a CATEGORIZAR_ADMIN_TOKEN. Aceita POST ou GET.
    """
    token_env = os.getenv("CATEGORIZAR_ADMIN_TOKEN")
    token = request.POST.get("token") or request.GET.get("token")
    if not token_env or token != token_env:
        return HttpResponse(status=403, content="Token inválido ou não configurado.")

    # Flags (opcionais)
    overwrite = (request.POST.get("overwrite") or request.GET.get("overwrite") or "true").lower() in ("1", "true", "yes")
    try:
        # Importa categorizar.py de forma robusta a partir do diretório raiz do projeto
        import importlib.util, sys
        project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        categorizar_path = os.path.join(project_root, "categorizar.py")
        if not os.path.exists(categorizar_path):
            raise FileNotFoundError(f"Arquivo categorizar.py não encontrado em {categorizar_path}")
        # Garante que o diretório raiz do projeto esteja no sys.path
        if project_root not in sys.path:
            sys.path.insert(0, project_root)
        spec = importlib.util.spec_from_file_location("categorizar", categorizar_path)
        mod = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(mod)
        mod.run(overwrite=overwrite, dry_run=False)

        # Registra métricas agregadas por categoria
        db = _get_db()
        imoveis_coll_name = os.getenv("MONGO_COLLECTION_NAME") or os.getenv("MONGO_COLLECTION") or "Imoveis"
        metrics_coll_name = os.getenv("CATEGORIA_METRICS_COLLECTION") or "CategoriaMetrics"
        coll = db[imoveis_coll_name]

        agg = list(coll.aggregate([
            {"$group": {"_id": "$categoria", "count": {"$sum": 1}}},
            {"$sort": {"count": -1}}
        ]))
        total = sum(int(r.get("count", 0)) for r in agg)
        metrics_doc = {
            "snapshot_date": datetime.now().isoformat(),
            "total": total,
            "counts": [{"categoria": r.get("_id"), "count": int(r.get("count", 0))} for r in agg],
        }
        db[metrics_coll_name].insert_one(metrics_doc)

        # Redireciona de volta à listagem com indicador de sucesso
        from django.shortcuts import redirect
        from django.urls import reverse
        return redirect(f"{reverse('index')}?categorizar=ok")
    except Exception as e:
        return HttpResponse(status=500, content=f"Erro ao reexecutar categorização: {e}")


def admin_upload_shp_met(request: HttpRequest) -> HttpResponse:
    """Endpoint protegido para upload e ingestão conjunta de SHP e MET (XLSX/CSV).
    Regras: ambas devem ser fornecidas; cada uma vai para sua coleção; depois reexecuta categorização.
    Proteção por token (CATEGORIZAR_ADMIN_TOKEN). Somente POST.
    """
    if request.method != "POST":
        return HttpResponse(status=405, content="Método não permitido. Use POST.")

    token_env = os.getenv("CATEGORIZAR_ADMIN_TOKEN")
    token = request.POST.get("token")
    if not token_env or token != token_env:
        return HttpResponse(status=403, content="Token inválido ou não configurado.")

    shp_file = request.FILES.get("shp_file")
    met_file = request.FILES.get("met_file")
    if not shp_file or not met_file:
        return HttpResponse(status=400, content="Arquivos obrigatórios: forneça SHP e MET.")

    try:
        import importlib.util, sys, uuid
        project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        uploads_dir = os.path.join(project_root, "uploads")
        os.makedirs(uploads_dir, exist_ok=True)

        # Salva arquivos com nomes únicos
        shp_path = os.path.join(uploads_dir, f"{uuid.uuid4().hex}_SHP_{shp_file.name}")
        met_path = os.path.join(uploads_dir, f"{uuid.uuid4().hex}_MET_{met_file.name}")
        with open(shp_path, "wb") as f:
            for chunk in shp_file.chunks():
                f.write(chunk)
        with open(met_path, "wb") as f:
            for chunk in met_file.chunks():
                f.write(chunk)

        # Define variáveis de ambiente para os módulos de ingestão
        os.environ["SHP_FILE_PATH"] = shp_path
        os.environ["METRICA_FILE_PATH"] = met_path

        # Garante project_root no sys.path
        if project_root not in sys.path:
            sys.path.insert(0, project_root)

        # Carrega e executa ingestão SHP
        shp_ingest_path = os.path.join(project_root, "shp_ingest.py")
        spec_shp = importlib.util.spec_from_file_location("shp_ingest", shp_ingest_path)
        mod_shp = importlib.util.module_from_spec(spec_shp)
        assert spec_shp.loader is not None
        spec_shp.loader.exec_module(mod_shp)
        mod_shp.ingest_shp()

        # Carrega e executa ingestão MET
        metrica_ingest_path = os.path.join(project_root, "metrica_ingest.py")
        spec_met = importlib.util.spec_from_file_location("metrica_ingest", metrica_ingest_path)
        mod_met = importlib.util.module_from_spec(spec_met)
        assert spec_met.loader is not None
        spec_met.loader.exec_module(mod_met)
        mod_met.ingest_metrica()

        # Reexecuta categorização
        categorizar_path = os.path.join(project_root, "categorizar.py")
        spec_cat = importlib.util.spec_from_file_location("categorizar", categorizar_path)
        mod_cat = importlib.util.module_from_spec(spec_cat)
        assert spec_cat.loader is not None
        spec_cat.loader.exec_module(mod_cat)
        mod_cat.run(overwrite=True, dry_run=False)

        from django.urls import reverse
        return redirect(f"{reverse('index')}?upload=ok")
    except Exception as e:
        return HttpResponse(status=500, content=f"Erro no upload/ingestão SHP+MET: {e}")


def admin_update_imoveis(request: HttpRequest) -> HttpResponse:
    """Endpoint protegido para atualizar a coleção Imoveis via API (executa main.py).
    Após atualizar, a categorização já roda dentro do main.run().
    Proteção por token (CATEGORIZAR_ADMIN_TOKEN). Aceita POST.
    """
    if request.method != "POST":
        return HttpResponse(status=405, content="Método não permitido. Use POST.")

    token_env = os.getenv("CATEGORIZAR_ADMIN_TOKEN")
    token = request.POST.get("token")
    if not token_env or token != token_env:
        return HttpResponse(status=403, content="Token inválido ou não configurado.")

    try:
        import importlib.util, sys
        project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        main_path = os.path.join(project_root, "main.py")
        if project_root not in sys.path:
            sys.path.insert(0, project_root)
        spec = importlib.util.spec_from_file_location("main", main_path)
        mod = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(mod)
        mod.run()

        from django.urls import reverse
        return redirect(f"{reverse('index')}?imoveis_update=ok")
    except Exception as e:
        return HttpResponse(status=500, content=f"Erro ao atualizar Imoveis via API: {e}")