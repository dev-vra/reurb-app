#!/bin/zsh

# Executa a atualização diária: API -> JSON -> MongoDB
# Ajusta diretórios automaticamente com base na localização do script
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

cd "$PROJECT_DIR" || exit 1

if [ ! -x ".venv/bin/python" ]; then
  echo "Python do venv não encontrado. Crie o venv e instale dependências." >&2
  exit 2
fi

"$PROJECT_DIR/.venv/bin/python" "$PROJECT_DIR/main.py"