# REURB – Ingestão de dados da API para MongoDB

Este projeto autentica em uma API, busca dados com parâmetros configuráveis, salva o resultado em `dados_api.json` e carrega os documentos em uma coleção MongoDB. Também inclui modelos de agendamento diário por `cron` e `launchd` (macOS).

## Pré-requisitos
- Python 3.10+ (ideal usar `python3` do sistema)
- MongoDB (local ou Atlas) e um `URI` de conexão
- Acesso e credenciais da API

## Instalação
```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Variáveis de ambiente (.env)
Defina no arquivo `.env` (já presente no repositório) as chaves abaixo:

API:
- `API_EMAIL` ou `EMAIL`
- `API_SENHA` ou `SENHA`
- `API_LOGIN_URL`
- `API_BASE_URL_GET`
- `API_PARAMS_QUERY` (opcional; padrão: `"Estado" = ?`)
- `API_VALUES_JSON` (opcional; exemplo: `["Mato Grosso"]`)
- `OUTPUT_FILE` (opcional; padrão: `dados_api.json`)

MongoDB:
- `MONGODB_URI` ou `MONGO_URI` (ex.: `mongodb://localhost:27017` ou `mongodb+srv://...`)
- `MONGO_DB_NAME` ou `MONGO_DB`
- `MONGO_COLLECTION_NAME` ou `MONGO_COLLECTION`
 - `MONGO_INGEST_MODE` (opcional; `upsert` padrão, ou `replace` para snapshot)

## Uso
Para executar o fluxo completo (API -> JSON -> MongoDB):
```
.venv/bin/python main.py
```

Para executar apenas a coleta e salvar JSON (modo CLI do `api.py`):
```
.venv/bin/python api.py
```

Para importar a planilha externa para a coleção `SHP` (XLSX/CSV):
1. Defina no `.env` os caminhos e campos (exemplos). Os nomes padrão esperados são `cidade`, `nucleo`, `quadra`, `lote` conforme informado:
```
SHP_FILE_PATH=/absolute/path/to/REURB/data/shp.xlsx
SHP_COLLECTION_NAME=SHP
SHP_CITY_FIELD=cidade
SHP_BAIRRO_FIELD=nucleo
SHP_QUADRA_FIELD=quadra
SHP_LOTE_FIELD=lote
```
2. Rode:
```
.venv/bin/python shp_ingest.py
```
Isso criará/atualizará documentos em `SHP` usando `_id` = `chave_correspondencia`.

Campos importados da planilha `SHP` (preservados como estão):
- `estado`, `cidade`, `logradouro`, `nucleo`, `quadra`, `lote`, `lat`, `long`, `area`, `uso`, `destinacao`, `ambiental`, `risco`, `categoria`, `registro`, `matricula`, `cartorio`, `livro`, `nome_mat`, `cpf_cnpj`, `obs_mat`

## Agendamento diário

### Opção 1 – Cron (simples)
Crie um script de execução e agende com cron.

1) Torne o script executável:
```
chmod +x scripts/run_daily_update.sh
```

2) Edite o crontab:
```
crontab -e
```

3) Adicione a linha para rodar todos os dias às 02h:
```
0 2 * * * /absolute/path/to/REURB/scripts/run_daily_update.sh >> /absolute/path/to/REURB/daily_update.log 2>&1
```

### Opção 2 – launchd (macOS)
Use o template `launchd/com.reurb.dailyupdate.plist`.

1) Copie e edite caminhos absolutos no arquivo `.plist`.
2) Copie para `~/Library/LaunchAgents/`:
```
cp launchd/com.reurb.dailyupdate.plist ~/Library/LaunchAgents/
```
3) Carregue o serviço:
```
launchctl load ~/Library/LaunchAgents/com.reurb.dailyupdate.plist
launchctl start com.reurb.dailyupdate
```

Para verificar logs, redirecione saída no `.plist` ou no script.

## Estrutura
- `api.py`: funções de autenticação e busca da API; CLI opcional
- `main.py`: orquestra busca e ingestão no MongoDB
- `mongo_ingest.py`: utilitários para conexão; gera `_id` único e faz upsert/replace
- `shp_ingest.py`: importa planilha externa (XLSX/CSV) para a coleção `SHP` com a mesma chave
- `scripts/run_daily_update.sh`: script para execução pelo cron/launchd
- `launchd/com.reurb.dailyupdate.plist`: template de agendamento diário no macOS
- `requirements.txt`: dependências

## Observações
- Por padrão, a carga usa upsert por `_id`, tornando a atualização diária idempotente.
- O `_id` é gerado a partir de `Cidade + Bairro + Quadra + Lote` com limpeza/normalização.
- Se preferir substituir toda a coleção (snapshot), defina `MONGO_INGEST_MODE=replace`.
- Se precisar de histórico, podemos adaptar para versionamento por `snapshot_date` além do upsert.

## Modelo de dados (coleção principal)
Campos principais (da API):
- `_id`: `chave_correspondencia` gerada de `Cidade + Bairro + Quadra + Lote` (ou fallback MD5 quando vazio)
- `chave_correspondencia`: gerada a partir de `Cidade + Bairro + Quadra + Lote`
- `snapshot_date`: ISO datetime de quando o doc foi ingerido
- `Imóvel ID`, `Estado`, `Cidade`, `Bairro`, `Quadra`, `Lote`, demais campos presentes na view da API
- `imovel_id`: string normalizada de "Imóvel ID" para relação entre documentos

Campos de faturamento/processo (acompanhamento interno):
- `meta1`, `meta2`, `etapa31`, `etapa32`, `etapa33`, `crf`, `protocolo`

Campos provenientes de planilha externa (processo da empresa):
- `area_m2`, `latitude`, `longitude`, `uso`, `destinacao`, `ambiental`, `risco`, `categoria`, `registro`

Histórico de alterações de Quadra/Lote:
- `lote_historico`: array de objetos `{ snapshot_date, prev: {Quadra, Lote, QuadraNorm, LoteNorm}, new: {Quadra, Lote, QuadraNorm, LoteNorm}, tipo_movimento }` onde `tipo_movimento` é uma heurística (`fracionamento`, `unificacao`, `correcao`).

Relacionamentos:
- `relacionados_por_imovel_id`: lista de `_id` (chaves) que compartilham o mesmo `imovel_id`

Notas:
- No modo upsert com `replace_one`, o histórico é preservado e atualizado quando Quadra/Lote mudam.
- Os campos extras são preservados entre atualizações; valores anteriores são mantidos se existirem.

## Índices
Criados automaticamente:
- `imovel_id`
- `chave_correspondencia`
- Composto em `(Cidade, Bairro, Quadra, Lote)`

## Join e Relatório de Não Conformidades
Gere um CSV com divergências entre a coleção principal e `SHP` (join por `_id`/`chave_correspondencia`):

1. Garanta no `.env`:
```
MONGODB_URI=mongodb://localhost:27017
MONGO_DB_NAME=reurb
MONGO_COLLECTION_NAME=Imoveis
SHP_COLLECTION_NAME=SHP
# opcional:
JOIN_OUTPUT_CSV=join_nao_conformidades.csv
```
2. Rode:
```
.venv/bin/python join_report.py
```
Isso gera `join_nao_conformidades.csv` contendo registros sem par em uma das coleções e divergências de `Cidade`, `Bairro(nucleo)`, `Quadra`, `Lote`. Para divergências de `Lote`, inclui uma sugestão de `heuristica_movimento` (`fracionamento`, `unificacao`, `correcao`).