"""
export_bq.py
------------
Le arquivos CSV de uma pasta local e carrega cada um como tabela no
BigQuery, sobrescrevendo o conteudo a cada execucao (WRITE_TRUNCATE).

Configuracao via config.json (ver config.example.json para o formato).
Requer: pandas, pyarrow, google-cloud-bigquery
"""

import json
import os
import re
import sys
import pandas as pd
from google.cloud import bigquery


def carregar_config() -> dict:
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


def limpar_nomes_colunas(df: pd.DataFrame) -> pd.DataFrame:
    """Remove caracteres especiais dos nomes das colunas."""
    df.columns = [
        re.sub(r"[^a-zA-Z0-9_]", "_", col).strip("_") for col in df.columns
    ]
    return df


def carregar_para_bigquery(client: bigquery.Client, df: pd.DataFrame, table_id: str):
    job_config = bigquery.LoadJobConfig(write_disposition="WRITE_TRUNCATE")
    job = client.load_table_from_dataframe(df, table_id, job_config=job_config)
    job.result()


def exportar_csvs_para_bigquery(pasta_csv: str, project_id: str, dataset_id: str):
    client = bigquery.Client(project=project_id)

    arquivos_csv = [f for f in os.listdir(pasta_csv) if f.lower().endswith(".csv")]
    total = len(arquivos_csv)

    print(f"{total} arquivos CSV encontrados. Iniciando carga...\n")

    sucesso, falha, vazios = 0, 0, 0

    for idx, arquivo in enumerate(arquivos_csv, start=1):
        nome = arquivo.rsplit(".", 1)[0].upper()
        caminho_csv = os.path.join(pasta_csv, arquivo)
        table_id = f"{project_id}.{dataset_id}.{nome}"

        print(f"[{idx}/{total}] Enviando {nome}...", end=" ")

        if os.path.getsize(caminho_csv) == 0:
            print("Arquivo vazio, ignorado.")
            vazios += 1
            continue

        try:
            df = pd.read_csv(caminho_csv, encoding="utf-8-sig", low_memory=False)

            if df.empty:
                print("Sem registros, ignorado.")
                vazios += 1
                continue

            df = limpar_nomes_colunas(df)
            df = df.astype(str).replace("nan", "").replace("None", "")

            carregar_para_bigquery(client, df, table_id)
            print(f"OK: {df.shape[0]} registros, {df.shape[1]} colunas")
            sucesso += 1

        except Exception as e:
            print(f"ERRO: {e}")
            falha += 1

    print("\nResultado:")
    print(f"   Enviadas com sucesso: {sucesso}")
    print(f"   Ignoradas (vazias):   {vazios}")
    print(f"   Com erro:             {falha}")
    print(f"\nAcesse: https://console.cloud.google.com/bigquery?project={project_id}")

    # Sinaliza falha real para o orquestrador (codigo de saida != 0)
    if falha > 0:
        raise SystemExit(1)


if __name__ == "__main__":
    config = carregar_config()
    if config.get("credentials_path"):
        os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = config["credentials_path"]

    exportar_csvs_para_bigquery(
        config["csv_output_path"], config["gcp_project_id"], config["gcp_dataset_id"]
    )
