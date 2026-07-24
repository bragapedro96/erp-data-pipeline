<#
    run_pipeline.ps1
    ---------------------------------------------------------------
    Orquestra a rotina diaria de ETL:
      1) Copia segura (somente leitura) da pasta do ERP para staging
      2) etl.py       -> converte tabelas Paradox (.db) em CSV
      3) export_bq.py -> carrega os CSVs no BigQuery
    So avanca para a proxima etapa se a anterior tiver sucesso.
    Gera log com timestamp, heartbeat de monitoramento (opcional) e
    alerta por e-mail em caso de falha (opcional).
    ---------------------------------------------------------------
    Configuracao lida de config.json (ver config.example.json).
    Copie config.example.json para config.json e preencha os valores
    antes de rodar. config.json NUNCA deve ser commitado (ver .gitignore).
#>

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ConfigPath = Join-Path $ScriptDir "config.json"

if (-not (Test-Path $ConfigPath)) {
    Write-Error "config.json nao encontrado. Copie config.example.json para config.json e preencha os valores."
    exit 1
}

$Config = Get-Content $ConfigPath -Raw | ConvertFrom-Json

$OrigemERP    = $Config.erp_source_path
$PastaStaging = $Config.staging_path
$PastaCsv     = $Config.csv_output_path
$PastaLogs    = $Config.logs_path
$PythonExe    = $Config.python_exe
$HeartbeatUrl = $Config.heartbeat_url

# ================= PREPARACAO =================
New-Item -ItemType Directory -Force -Path $PastaStaging | Out-Null
New-Item -ItemType Directory -Force -Path $PastaLogs    | Out-Null
New-Item -ItemType Directory -Force -Path $PastaCsv     | Out-Null

# Forca o Python a tratar stdin/stdout/stderr como UTF-8, independente do
# codepage padrao do Windows -- evita UnicodeEncodeError ao redirecionar
# a saida para o arquivo de log.
$env:PYTHONUTF8       = "1"
$env:PYTHONIOENCODING = "utf-8"
$env:CONFIG_PATH       = $ConfigPath

$DataHoje = Get-Date -Format "yyyy-MM-dd_HHmmss"
$LogFile  = Join-Path $PastaLogs "pipeline_$DataHoje.log"

function Log {
    param([string]$Mensagem)
    $linha = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $Mensagem
    Write-Output $linha
    Add-Content -Path $LogFile -Value $linha
}

function Enviar-Heartbeat {
    param([string]$Sufixo = "")   # "" = sucesso, "/fail" = falha, "/start" = inicio
    if ([string]::IsNullOrWhiteSpace($HeartbeatUrl)) { return }
    try {
        Invoke-WebRequest -Uri "$HeartbeatUrl$Sufixo" -UseBasicParsing -TimeoutSec 10 | Out-Null
    } catch {
        Log "Aviso: falha ao enviar heartbeat ($Sufixo): $_"
    }
}

function Enviar-AlertaEmail {
    param([string]$Assunto, [string]$Corpo)
    $smtp = $Config.smtp
    if (-not $smtp -or [string]::IsNullOrWhiteSpace($smtp.to)) { return }
    try {
        $senha = ConvertTo-SecureString $smtp.password -AsPlainText -Force
        $cred  = New-Object System.Management.Automation.PSCredential ($smtp.user, $senha)
        Send-MailMessage -SmtpServer $smtp.server -Port $smtp.port -UseSsl `
            -From $smtp.from -To $smtp.to `
            -Subject $Assunto -Body $Corpo -Credential $cred
    } catch {
        Log "Aviso: falha ao enviar e-mail de alerta: $_"
    }
}

function Sair-ComErro {
    param([string]$Mensagem)
    Log "ERRO FATAL: $Mensagem"
    Log "Pipeline interrompido."
    Enviar-Heartbeat "/fail"
    Enviar-AlertaEmail -Assunto "[ETL] Falha no pipeline ERP -> BigQuery" `
        -Corpo "O pipeline falhou em $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss').`n`nMotivo: $Mensagem`n`nVeja o log completo em: $LogFile"
    exit 1
}

Enviar-Heartbeat "/start"

# ================= ETAPA 1: COPIA SEGURA (ROBOCOPY) =================
# /COPY:DAT  -> copia dados, atributos e timestamps (sem permissoes/ACLs)
# /R:2 /W:5  -> tenta 2 vezes, espera 5s entre tentativas (arquivo pode estar em uso pelo ERP)
# SEM /MIR e SEM /PURGE: nunca apaga nada, nem na origem nem no destino
Log "Iniciando copia segura de staging (robocopy) de $OrigemERP..."
robocopy $OrigemERP $PastaStaging *.db /COPY:DAT /R:2 /W:5 /NFL /NDL /NP | Out-Null
$robocopyExitCode = $LASTEXITCODE

if ($robocopyExitCode -ge 8) {
    Sair-ComErro "Robocopy falhou com codigo $robocopyExitCode. Verifique se '$OrigemERP' existe e esta acessivel."
}
Log "Copia de staging concluida (codigo robocopy: $robocopyExitCode)."

# ================= ETAPA 2: ETL (PARADOX -> CSV) =================
Log "Iniciando etl.py..."
& $PythonExe (Join-Path $ScriptDir "etl.py") *>> $LogFile
if ($LASTEXITCODE -ne 0) {
    Sair-ComErro "etl.py terminou com codigo $LASTEXITCODE. export_bq.py NAO sera executado."
}
Log "etl.py concluido com sucesso."

# ================= ETAPA 3: CARGA NO BIGQUERY =================
Log "Iniciando export_bq.py..."
& $PythonExe (Join-Path $ScriptDir "export_bq.py") *>> $LogFile
if ($LASTEXITCODE -ne 0) {
    Sair-ComErro "export_bq.py terminou com codigo $LASTEXITCODE."
}
Log "export_bq.py concluido com sucesso."

Log "Pipeline concluido com sucesso de ponta a ponta."
Enviar-Heartbeat ""
exit 0
