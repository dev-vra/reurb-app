import pandas as pd
import os
from utils_correspondencia import (
    clean_text,
    format_quadra_lote,
    gerar_chave_correspondencia,
    gerar_id_unico,
)

# ==============================================================================
# FUNÇÕES DE TRATAMENTO (sem alterações)
# ==============================================================================

## Funções utilitárias são importadas de utils_correspondencia

# ==============================================================================
# ID ÚNICO A PARTIR DE CIDADE, BAIRRO, QUADRA, LOTE
# ==============================================================================

def gerar_id_unico(cidade: str, bairro: str, quadra: str, lote: str) -> str:
    """Gera um ID único aplicando limpeza em cidade/bairro e formatação em quadra/lote.

    Regras:
    - Cidade/Bairro: `clean_text` (remove acentos, especiais e deixa maiúsculo, sem espaços)
    - Quadra/Lote: `format_quadra_lote` (normaliza separadores, zero-pad em números)
    - Concatena tudo e passa por `gerar_chave_correspondencia` para padronização final
    """
    cidade_clean = clean_text(cidade)
    bairro_clean = clean_text(bairro)
    quadra_fmt = format_quadra_lote(quadra)
    lote_fmt = format_quadra_lote(lote)

    base = f"{cidade_clean} {bairro_clean} {quadra_fmt} {lote_fmt}".strip()
    return gerar_chave_correspondencia(base)

# ==============================================================================
# FUNÇÃO PRINCIPAL DO SCRIPT
# ==============================================================================

def processar_planilhas():
    """
    Função principal que orquestra a leitura, tratamento, cruzamento
    e gravação dos dados das planilhas.
    """
    print("--- Processador de Planilhas SHP e ECOLETA ---")
    caminho_shp = input("Por favor, insira o caminho completo para a planilha SHP: ")
    caminho_ecoleta = input("Por favor, insira o caminho completo para a planilha ECOLETA: ")
    caminho_saida = input("Por favor, insira o caminho de destino e o nome do arquivo final (ex: C:\\Users\\SeuUsuario\\Desktop\\resultado.xlsx): ")

    if not caminho_saida.lower().endswith('.xlsx'):
        caminho_saida += '.xlsx'
        
    try:
        print("\nLendo planilhas...")
        df_shp = pd.read_excel(caminho_shp)
        df_ecoleta = pd.read_excel(caminho_ecoleta)
        print("Leitura concluída com sucesso.")

        # --- NOVO: Limpeza dos nomes das colunas ---
        # Remove espaços em branco do início e do fim dos nomes das colunas
        df_shp.columns = df_shp.columns.str.strip()
        df_ecoleta.columns = df_ecoleta.columns.str.strip()
        
        # --- NOVO: Linha de depuração para verificar as colunas ---
        print("\nColunas encontradas na planilha ECOLETA:")
        print(df_ecoleta.columns.tolist())
        print("-" * 30) # Apenas um separador visual

        colunas_ecoleta_necessarias = [
            'CPF do Beneficiário', 'LOTE', 'Nome do Beneficiário', 'Id', 'QUADRA', 'Reurb-E', 'Status Processo', 'CIDADE', 'BAIRRO'
        ]
        colunas_faltando = [col for col in colunas_ecoleta_necessarias if col not in df_ecoleta.columns]
        
        if colunas_faltando:
            print(f"\nERRO: As seguintes colunas obrigatórias não foram encontradas na planilha ECOLETA: {colunas_faltando}")
            print("Por favor, verifique os nomes das colunas no arquivo Excel e tente novamente.")
            return

        print("\nProcessando e gerando chaves de correspondência...")
        df_shp['chave_correspondencia'] = df_shp.apply(
            lambda r: gerar_id_unico(r.get('CIDADE'), r.get('BAIRRO'), r.get('QUADRA'), r.get('LOTE')),
            axis=1
        )
        df_ecoleta['chave_correspondencia'] = df_ecoleta.apply(
            lambda r: gerar_id_unico(r.get('CIDADE'), r.get('BAIRRO'), r.get('QUADRA'), r.get('LOTE')),
            axis=1
        )

        print("Identificando duplicados na planilha SHP...")
        duplicados_mask = df_shp.duplicated(subset=['chave_correspondencia'], keep=False)
        df_shp_duplicados = df_shp[duplicados_mask].sort_values('chave_correspondencia')
        print(f"Encontradas {len(df_shp_duplicados)} linhas com chave duplicada na planilha SHP.")

        print("Cruzando informações das planilhas...")
        colunas_ecoleta_para_merge = [
            'chave_correspondencia', 'CPF do Beneficiário', 'LOTE', 'Id', 'Nome do Beneficiário', 'QUADRA', 'Reurb-E', 'Status Processo'
        ]
        
        df_ecoleta_subset = df_ecoleta[colunas_ecoleta_para_merge].rename(columns={
            'LOTE': 'LOTE_ECOLETA',
            'QUADRA': 'QUADRA_ECOLETA',
            'Id': 'ID_ECOLETA'
        })
        
        df_consolidado = pd.merge(
            df_shp,
            df_ecoleta_subset.drop_duplicates(subset=['chave_correspondencia']),
            on='chave_correspondencia',
            how='left',
            indicator=True
        )

        df_shp_sem_correspondencia = df_consolidado[df_consolidado['_merge'] == 'left_only']
        df_shp_sem_correspondencia = df_shp_sem_correspondencia[df_shp.columns]
        print(f"Encontradas {len(df_shp_sem_correspondencia)} linhas em SHP sem correspondência em ECOLETA.")

        df_consolidado = df_consolidado.drop(columns=['_merge'])

        print(f"\nSalvando arquivo final em: {caminho_saida}")
        with pd.ExcelWriter(caminho_saida, engine='openpyxl') as writer:
            df_consolidado.to_excel(writer, sheet_name='Dados Consolidados', index=False)
            df_shp_sem_correspondencia.to_excel(writer, sheet_name='SHP Sem Correspondencia', index=False)
            df_shp_duplicados.to_excel(writer, sheet_name='SHP Duplicados', index=False)

        print("\nProcesso finalizado com sucesso!")

    except FileNotFoundError:
        print("\nERRO: Um dos arquivos não foi encontrado. Por favor, verifique os caminhos e tente novamente.")
    except Exception as e:
        print(f"\nOcorreu um erro inesperado: {e}")

if __name__ == "__main__":
    processar_planilhas()