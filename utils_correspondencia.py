import unicodedata
import re

def clean_text(text: str) -> str:
    """Remove acentos, caracteres especiais e converte para maiúsculas."""
    if not isinstance(text, str) or not text.strip():
        return ""
    text = unicodedata.normalize('NFKD', text).encode('ASCII', 'ignore').decode('ASCII')
    text = text.upper()
    text = re.sub(r'[^A-Z0-9]', '', text)
    return text

def format_quadra_lote(text: str) -> str:
    """Padroniza o texto de quadra/lote, tratando como texto puro."""
    if not isinstance(text, str) or not text.strip():
        return ""
    text = text.upper().strip()
    text = unicodedata.normalize('NFKD', text)
    text = ''.join(c for c in text if c.isalnum() or c in ' /-')
    text = re.sub(r'\s+', ' ', text)
    text = text.replace('-', '/')
    parts = []
    for part in text.split():
        if re.match(r'^\d+$', part) or re.match(r'^\d+/\d+$', part):
            if '/' in part:
                num, denom = part.split('/')
                part = f"{num.zfill(2)}/{denom.zfill(2)}"
            else:
                part = part.zfill(2)
        parts.append(part)
    return ' '.join(parts)

def gerar_chave_correspondencia(texto: str) -> str:
    """Gera uma chave de correspondência padronizada para quadra/lote."""
    if not isinstance(texto, str) or not texto.strip():
        return ""
    texto = unicodedata.normalize('NFKD', texto.upper().strip())
    texto = ''.join(c for c in texto if c.isalnum() or c in ' /-')
    partes = []
    for parte in texto.split():
        if any(c.isdigit() for c in parte):
            componentes = re.split(r'([0-9]+)', parte)
            resultado = []
            for comp in componentes:
                if not comp:
                    continue
                if comp.isdigit():
                    resultado.append(comp.zfill(3))
                elif comp in '/-':
                    continue
                else:
                    resultado.append(comp)
            partes.append(''.join(resultado))
        else:
            partes.append(parte)
    chave = ''.join(partes)
    chave = unicodedata.normalize('NFKD', chave)
    chave = ''.join(c for c in chave if c.isalnum())
    return chave

def gerar_id_unico(cidade: str, bairro: str, quadra: str, lote: str) -> str:
    """Gera um ID único aplicando limpeza em cidade/bairro e formatação em quadra/lote."""
    cidade_clean = clean_text(cidade)
    bairro_clean = clean_text(bairro)
    quadra_fmt = format_quadra_lote(quadra)
    lote_fmt = format_quadra_lote(lote)
    base = f"{cidade_clean} {bairro_clean} {quadra_fmt} {lote_fmt}".strip()
    return gerar_chave_correspondencia(base)