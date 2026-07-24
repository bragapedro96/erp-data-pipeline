# ERP → BigQuery ETL Pipeline

Pipeline de ETL automatizado que lê tabelas de um ERP legado (formato Paradox `.db`), converte para CSV e carrega em um data warehouse no Google BigQuery — rodando diariamente e sem intervenção manual em um ambiente Windows.

## Contexto

Sistemas de ERP legados que armazenam dados localmente em formato Paradox (`.db`) são comuns em pequenas e médias empresas, mas dificultam análise de dados moderna: não há API, o formato é proprietário, e os dados vivem isolados em uma máquina local. Este projeto resolve isso construindo um pipeline confiável que extrai esses dados diariamente para um data warehouse na nuvem, sem jamais colocar em risco o sistema de origem.

## Arquitetura

```
ERP (Paradox .db)  →  Cópia segura (robocopy)  →  ETL (Python)  →  CSV  →  BigQuery
        │                                                                     │
        └── nunca escrito/alterado ──────────────────────────  Monitoramento (heartbeat + e-mail)
```

- **Camada de segurança**: os dados originais do ERP nunca são lidos diretamente. Um passo de cópia (`robocopy`, sem `/MIR`/`/PURGE`) cria uma réplica somente-leitura antes de qualquer processamento — garantindo que nenhum bug no pipeline possa alterar ou apagar os dados de produção.
- **Orquestração**: um script PowerShell coordena as três etapas, interrompendo a execução se qualquer uma falhar, evitando que dados parciais/corrompidos cheguem ao BigQuery.
- **Configuração externa**: todos os caminhos, credenciais e parâmetros ficam em `config.json` (nunca versionado), separando código de configuração sensível.
- **Observabilidade**: log detalhado por execução, heartbeat opcional (ex. [healthchecks.io](https://healthchecks.io)) para detectar quando a tarefa nem chega a rodar, e alerta por e-mail em falhas.
- **Automação**: agendado via Task Scheduler do Windows, rodando sem usuário logado.

## Stack

- **Python**: `pandas`, `pypxlib` (leitura de tabelas Paradox), `google-cloud-bigquery`, `pyarrow`
- **PowerShell**: orquestração, logging, alertas
- **Windows Task Scheduler**: agendamento
- **Google BigQuery**: data warehouse de destino

## Estrutura do repositório

```
.
├── etl.py                  # Paradox (.db) -> CSV
├── export_bq.py             # CSV -> BigQuery
├── run_pipeline.ps1         # Orquestrador (chama os dois scripts em sequência)
├── config.example.json      # Template de configuração (copie para config.json)
├── requirements.txt
└── .gitignore
```

## Como rodar

1. Clone o repositório e instale as dependências:
   ```bash
   pip install -r requirements.txt
   ```
2. Copie o template de configuração e preencha com seus caminhos/credenciais:
   ```bash
   cp config.example.json config.json
   ```
3. Crie uma service account no Google Cloud com papéis `BigQuery Data Editor` e `BigQuery Job User`, baixe a chave JSON e aponte `credentials_path` em `config.json` para ela.
4. Rode manualmente para testar:
   ```powershell
   powershell -File run_pipeline.ps1
   ```
5. Agende no Task Scheduler para execução diária (ver seção abaixo).

<details>
<summary>Configuração do Task Scheduler (Windows)</summary>

1. Criar Tarefa → aba Geral: marcar "Executar estando o usuário conectado ou não" e "Executar com privilégios mais altos".
2. Disparadores → novo gatilho diário no horário de menor uso do sistema de origem.
3. Ações → novo: programa `powershell.exe`, argumentos `-NoProfile -ExecutionPolicy Bypass -File "C:\caminho\run_pipeline.ps1"`.
4. Configurações → marcar reinício automático em caso de falha e limite de tempo de execução.

</details>

## Desafios técnicos resolvidos

Alguns problemas reais enfrentados durante o desenvolvimento e como foram resolvidos — documentados aqui porque debugging de integração com sistemas legados raramente aparece em tutoriais:

- **`UnicodeEncodeError` ao redirecionar a saída do Python para arquivo de log**: o Windows usa o codepage `cp1252` por padrão quando a saída não é um console interativo, quebrando ao imprimir caracteres fora desse charset. Resolvido forçando UTF-8 via variáveis de ambiente (`PYTHONUTF8`, `PYTHONIOENCODING`) no orquestrador.
- **`This method requires pyarrow to be installed`**: o método `load_table_from_dataframe` do cliente BigQuery depende do `pyarrow` para serializar DataFrames — uma dependência não-óbvia que falha silenciosamente na falta dela.
- **Falsos "sucessos" no orquestrador**: por padrão, um `except` que apenas loga o erro e segue para o próximo arquivo permite que o script termine com código de saída `0` mesmo com falhas reais em todas as tabelas. Corrigido propagando falhas via `SystemExit(1)`, para que o orquestrador PowerShell detecte e alerte corretamente.
- **Encoding inconsistente em tabelas Paradox**: cada tabela podia usar um encoding diferente (`ascii`, `latin-1`, `cp1252`); resolvido com fallback automático testando os três.

## Segurança dos dados de origem

Ponto de design central do projeto: o sistema de origem (ERP em produção) nunca pode ser alterado ou corrompido pelo pipeline.

- Cópia via `robocopy` sem flags de exclusão, garantindo que o passo de sincronização nunca apague nada.
- Leitura estritamente somente-leitura (`pypxlib` não expõe métodos de escrita).
- Permissão de sistema de arquivos (NTFS) recomendada como camada adicional, restringindo a pasta de origem a leitura para a conta de serviço.

## Licença

MIT — veja [LICENSE](LICENSE).
