import os
import json
from dotenv import load_dotenv

from api import autenticar, buscar_dados, DEFAULT_PARAMS_QUERY, DEFAULT_VALUES_LIST
from mongo_ingest import ingest_docs
from categorizar import run as categorizar_run

load_dotenv()

def run():
    # API configs
    email = os.getenv("API_EMAIL") or os.getenv("EMAIL")
    senha = os.getenv("API_SENHA") or os.getenv("SENHA")
    login_endpoint = os.getenv("API_LOGIN_URL")
    base_url_get = os.getenv("API_BASE_URL_GET")

    params_query = os.getenv("API_PARAMS_QUERY") or DEFAULT_PARAMS_QUERY
    values_json = os.getenv("API_VALUES_JSON")
    values_list = json.loads(values_json) if values_json else DEFAULT_VALUES_LIST

    output_file = os.getenv("OUTPUT_FILE") or "dados_api.json"

    # Mongo configs
    mongo_uri = os.getenv("MONGODB_URI") or os.getenv("MONGO_URI")
    mongo_db = os.getenv("MONGO_DB_NAME") or os.getenv("MONGO_DB")
    mongo_collection = os.getenv("MONGO_COLLECTION_NAME") or os.getenv("MONGO_COLLECTION")

    missing = []
    for key, val in {
        "API_EMAIL/EMAIL": email,
        "API_SENHA/SENHA": senha,
        "API_LOGIN_URL": login_endpoint,
        "API_BASE_URL_GET": base_url_get,
        "MONGODB_URI/MONGO_URI": mongo_uri,
        "MONGO_DB_NAME/MONGO_DB": mongo_db,
        "MONGO_COLLECTION_NAME/MONGO_COLLECTION": mongo_collection,
    }.items():
        if not val:
            missing.append(key)
    if missing:
        raise Exception(
            f"Variáveis de ambiente ausentes: {', '.join(missing)}. Verifique o arquivo .env."
        )

    # Fluxo: autentica, busca, salva JSON e carrega no Mongo
    token = autenticar(email, senha, login_endpoint)
    dados = buscar_dados(base_url_get, token, params_query, values_list)

    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(dados, f, indent=2, ensure_ascii=False)
    print(f"Resultado salvo em: {output_file}")

    ingest_mode = os.getenv("MONGO_INGEST_MODE") or "upsert"  # "upsert" ou "replace"
    ingest_docs(mongo_uri, mongo_db, mongo_collection, dados, mode= ingest_mode)
    print(
        f"Carga realizada no MongoDB: db='{mongo_db}', collection='{mongo_collection}'."
    )

    # Reexecuta categorização após atualizar a coleção principal
    try:
        categorizar_run(overwrite=True, dry_run=False)
        print("Categorização executada após atualização dos Imoveis.")
    except Exception as e:
        print(f"Aviso: falha ao executar categorização automática: {e}")

if __name__ == "__main__":
    run()