"""
etl.py
------
Le tabelas Paradox (.db) de uma pasta de staging (copia segura, somente
leitura, do sistema ERP de origem) e converte cada uma em um arquivo CSV.

Configuracao via config.json (ver config.example.json para o formato).
Nunca aponte 'staging_path' para a pasta original do ERP -- o robocopy
do orquestrador (run_pipeline.ps1) e responsavel por criar essa copia
segura antes deste script rodar.
"""

import json
import os
import sys
import pandas as pd
from pypxlib import Table


def carregar_config() -> dict:
    """Le config.json na mesma pasta deste script (ou caminho em CONFIG_PATH)."""
    caminho_config = os.environ.get(
        "CONFIG_PATH",
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json"),
    )
    if not os.path.exists(caminho_config):
        sys.exit(
            f"config.json nao encontrado em '{caminho_config}'. "
            f"Copie config.example.json para config.json e preencha os valores."
        )
    with open(caminho_config, "r", encoding="utf-8") as f:
        return json.load(f)


def safe_get_field(row, field):
    """Tenta ler o campo, retorna None se houver erro."""
    try:
        value = row[field]
        if isinstance(value, bytes):
            return value.decode("latin-1", errors="replace")
        return value
    except Exception:
        return None


def paradox_to_dataframe(caminho_db: str) -> pd.DataFrame:
    """Le um arquivo .db do Paradox e retorna um DataFrame pandas."""
    for px_encoding in ["ascii", "latin-1", "cp1252"]:
        try:
            table = Table(caminho_db, px_encoding=px_encoding)
            list(table.fields)  # forca a leitura dos campos
            break
        except UnicodeDecodeError:
            continue
        except Exception as e:
            raise e
    else:
        raise ValueError("Nao foi possivel ler os campos com nenhum encoding.")

    fields = list(table.fields)
    registros = []

    for i in range(len(table)):
        try:
            row = table[i]
            registro = {field: safe_get_field(row, field) for field in fields}
            registros.append(registro)
        except Exception as e:
            print(f"      Linha {i} ignorada: {e}")
            continue

    return pd.DataFrame(registros)


def exportar_tabelas_para_csv(pasta_origem: str, pasta_destino: str):
    """Le todos os .db e salva cada um como CSV na pasta de destino."""
    os.makedirs(pasta_destino, exist_ok=True)

    arquivos_db = [f for f in os.listdir(pasta_origem) if f.lower().endswith(".db")]
    total = len(arquivos_db)

    print(f"{total} tabelas encontradas. Iniciando exportacao...\n")

    sucesso, falha, vazios = 0, 0, 0

    for idx, arquivo in enumerate(arquivos_db, start=1):
        nome = arquivo.rsplit(".", 1)[0]
        caminho_db = os.path.join(pasta_origem, arquivo)
        caminho_csv = os.path.join(pasta_destino, f"{nome}.csv")

        print(f"[{idx}/{total}] Processando {nome}...", end=" ")

        try:
            df = paradox_to_dataframe(caminho_db)

            if df.empty:
                print("Tabela vazia, ignorada.")
                vazios += 1
                continue

            df.to_csv(caminho_csv, index=False, encoding="utf-8-sig")
            print(f"OK: {df.shape[0]} registros, {df.shape[1]} colunas -> {nome}.csv")
            sucesso += 1

        except Exception as e:
            print(f"ERRO: {e}")
            falha += 1

    print("\nResultado:")
    print(f"   Exportadas com sucesso: {sucesso}")
    print(f"   Ignoradas (vazias):     {vazios}")
    print(f"   Com erro:               {falha}")
    print(f"Arquivos salvos em: {pasta_destino}")

    # Sinaliza falha real para o orquestrador (codigo de saida != 0)
    if falha > 0:
        raise SystemExit(1)


if __name__ == "__main__":
    config = carregar_config()
    exportar_tabelas_para_csv(config["staging_path"], config["csv_output_path"])
