import requests
import json
import os
from dotenv import load_dotenv

load_dotenv()

# Defaults para consulta
DEFAULT_PARAMS_QUERY = '"Estado" = ?'
DEFAULT_VALUES_LIST = ["Mato Grosso"]

# Funções
def autenticar(email, senha, url_login):
    print(f"Autenticando {email}...")
    payload = {"email": email, "password": senha}

    response = requests.post(url_login, json=payload)
    response.raise_for_status()

    token = response.json().get("token")
    if not token:
        raise Exception("Autenticação OK, mas a chave 'token' não foi encontrada.")

    print("Autenticação OK!")
    return token

def buscar_dados(url_base, token, params, values):
    print(f"\nBuscando dados em: {url_base}")
    headers = {"Authorization": f"Bearer {token}"}
    payload_get = {
        "params": params,
        "values": json.dumps(values)
    }

    response = requests.get(url_base, headers=headers, params=payload_get)
    response.raise_for_status()

    dados = response.json()
    if len(dados) == 0:
        raise Exception("Sem registro encontrados. Verificar parâmetros!")

    print(f"Dados recebidos ({len(dados)} registros).")
    return dados

def main(params_query=None, values_list=None, output_file=None):
    """Executa o fluxo de autenticação e coleta de dados, salvando em JSON."""
    email = os.getenv("API_EMAIL") or os.getenv("EMAIL")
    senha = os.getenv("API_SENHA") or os.getenv("SENHA")
    login_endpoint = os.getenv("API_LOGIN_URL")
    base_url_get = os.getenv("API_BASE_URL_GET")
    
    params_query = params_query or os.getenv("API_PARAMS_QUERY") or DEFAULT_PARAMS_QUERY
    values_list_env = os.getenv("API_VALUES_JSON")
    values_list = values_list or (json.loads(values_list_env) if values_list_env else DEFAULT_VALUES_LIST)
    output_file = output_file or os.getenv("OUTPUT_FILE") or "dados_api.json"

    missing = []
    if not email:
        missing.append("API_EMAIL/EMAIL")
    if not senha:
        missing.append("API_SENHA/SENHA")
    if not login_endpoint:
        missing.append("API_LOGIN_URL")
    if not base_url_get:
        missing.append("API_BASE_URL_GET")
    if missing:
        raise Exception(
            f"Variáveis de ambiente ausentes: {', '.join(missing)}. Verifique o arquivo .env e/ou exportação no shell."
        )

    try:
        token = autenticar(email, senha, login_endpoint)
        dados = buscar_dados(base_url_get, token, params_query, values_list)

        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(dados, f, indent=2, ensure_ascii=False)
        print(f"Resultado salvo em: {output_file}")
        return dados

    except requests.exceptions.HTTPError as err:
        print("\nERRO NA API (HTTP)")
        status_code = err.response.status_code
        response_text = err.response.text.strip()
        print(f"Status Code: {status_code}")
        print(f"Resposta da API: {response_text}")
        raise
    except requests.exceptions.RequestException as e:
        print("\nERRO DE CONEXÃO/REDE")
        print(f"Erro: Não foi possível conectar: {e}")
        raise
    except Exception as e:
        print("\nERRO INESPERADO")
        print(f"Erro: {e}")
        raise


if __name__ == "__main__":
    # Executa somente quando chamado diretamente
    main()