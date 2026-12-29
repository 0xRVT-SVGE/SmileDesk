<#
.SYNOPSIS
    Sauvegarde la base PostgreSQL SmileDesk au format personnalisé (pg_dump -Fc).
.DESCRIPTION
    N'enregistre aucun mot de passe dans le script et ne le passe jamais en argument.
    Utilise PGPASSWORD si déjà défini dans la session, pgpass.conf, ou la saisie
    interactive demandée par pg_dump.
.EXAMPLE
    .\scripts\backup.ps1 -Database smiledesk -User smiledesk_user
.EXAMPLE
    .\scripts\backup.ps1 -Database smiledesk -User smiledesk_user -OutputDir backups -PgBinDir "C:\Program Files\PostgreSQL\18\bin"
#>
[CmdletBinding()]
param(
    [string]$Database = $(if ($env:PGDATABASE) { $env:PGDATABASE } else { $env:DB_NAME }),
    [string]$DbHost   = $(if ($env:PGHOST) { $env:PGHOST } elseif ($env:DB_HOST) { $env:DB_HOST } else { "127.0.0.1" }),
    [string]$Port     = $(if ($env:PGPORT) { $env:PGPORT } elseif ($env:DB_PORT) { $env:DB_PORT } else { "5432" }),
    [string]$User     = $(if ($env:PGUSER) { $env:PGUSER } else { $env:DB_USER }),
    [string]$OutputDir,
    [string]$OutputFile,
    [string]$PgBinDir
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Write-Failure {
    param([string]$Message)
    [Console]::Error.WriteLine("ERREUR : $Message")
}

function Resolve-PgTool {
    param(
        [Parameter(Mandatory = $true)][string]$ToolName,
        [string]$BinDir
    )

    $exeName = if ($env:OS -eq "Windows_NT" -and -not $ToolName.EndsWith(".exe")) { "$ToolName.exe" } else { $ToolName }

    if ($BinDir) {
        $candidate = Join-Path -Path $BinDir -ChildPath $exeName
        if (Test-Path -LiteralPath $candidate -PathType Leaf) {
            return (Resolve-Path -LiteralPath $candidate).Path
        }
        throw "Outil '$exeName' introuvable dans -PgBinDir '$BinDir'."
    }

    $cmd = Get-Command -Name $ToolName -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($cmd) {
        return $cmd.Source
    }

    $pgRoot = "C:\Program Files\PostgreSQL"
    if (Test-Path -LiteralPath $pgRoot -PathType Container) {
        $candidates = Get-ChildItem -LiteralPath $pgRoot -Directory -ErrorAction SilentlyContinue |
            Sort-Object {
                $ver = 0
                if ([int]::TryParse($_.Name, [ref]$ver)) { $ver } else { 0 }
            } -Descending |
            ForEach-Object { Join-Path -Path (Join-Path -Path $_.FullName -ChildPath "bin") -ChildPath $exeName } |
            Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } |
            Select-Object -First 1
        if ($candidates) {
            return $candidates
        }
    }

    throw "Outil '$ToolName' introuvable dans le PATH ni dans '$pgRoot\*\bin'. Ajoutez PostgreSQL au PATH ou passez -PgBinDir."
}

$tempFile = $null
try {
    if ([string]::IsNullOrWhiteSpace($Database)) {
        Write-Failure "Nom de base manquant. Passez -Database ou définissez PGDATABASE / DB_NAME."
        exit 1
    }
    if ([string]::IsNullOrWhiteSpace($User)) {
        Write-Failure "Utilisateur PostgreSQL manquant. Passez -User ou définissez PGUSER / DB_USER."
        exit 1
    }
    if ([string]::IsNullOrWhiteSpace($DbHost)) {
        Write-Failure "Hôte PostgreSQL manquant. Passez -DbHost ou définissez PGHOST / DB_HOST."
        exit 1
    }

    $portNumber = 0
    if (-not [int]::TryParse($Port, [ref]$portNumber) -or $portNumber -lt 1 -or $portNumber -gt 65535) {
        Write-Failure "Port PostgreSQL invalide : '$Port' (attendu : 1 à 65535)."
        exit 1
    }

    $pgDump = Resolve-PgTool -ToolName "pg_dump" -BinDir $PgBinDir

    if ([string]::IsNullOrWhiteSpace($OutputFile)) {
        if ([string]::IsNullOrWhiteSpace($OutputDir)) {
            $repoRoot = Split-Path -Parent $PSScriptRoot
            $OutputDir = Join-Path -Path $repoRoot -ChildPath "backups"
        }
        $timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
        $targetPath = Join-Path -Path $OutputDir -ChildPath "smiledesk_$timestamp.dump"
    }
    else {
        $targetPath = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputFile)
    }

    $targetDir = Split-Path -Parent $targetPath
    if (-not [string]::IsNullOrWhiteSpace($targetDir) -and -not (Test-Path -LiteralPath $targetDir -PathType Container)) {
        New-Item -ItemType Directory -Path $targetDir -Force | Out-Null
    }

    if ([System.IO.Path]::GetExtension($targetPath) -ne ".dump") {
        Write-Warning "Le fichier de sortie '$targetPath' n'a pas l'extension '.dump' (ignorée par Git)."
    }

    $tempFile = "$targetPath.tmp"
    if (Test-Path -LiteralPath $tempFile -PathType Leaf) {
        Remove-Item -LiteralPath $tempFile -Force
    }

    Write-Host "Sauvegarde de '$Database' ($DbHost`:$portNumber, utilisateur '$User') vers '$targetPath'..."

    $dumpArgs = @(
        "-Fc",
        "--no-owner",
        "--no-acl",
        "-h", $DbHost,
        "-p", $portNumber.ToString(),
        "-U", $User,
        "-d", $Database,
        "-f", $tempFile
    )

    $prevPref = $ErrorActionPreference
    try {
        $ErrorActionPreference = "Continue"
        & $pgDump @dumpArgs
        $exitCode = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $prevPref
    }

    if ($exitCode -ne 0) {
        if (Test-Path -LiteralPath $tempFile -PathType Leaf) {
            Remove-Item -LiteralPath $tempFile -Force
        }
        Write-Failure "La sauvegarde pg_dump a échoué (code $exitCode). Vérifiez le nom de la base, l'utilisateur, l'hôte, le port, le service PostgreSQL et l'authentification (PGPASSWORD ou pgpass.conf)."
        exit $exitCode
    }

    if (-not (Test-Path -LiteralPath $tempFile -PathType Leaf)) {
        Write-Failure "pg_dump s'est terminé sans créer le fichier de sauvegarde."
        exit 1
    }

    $fileInfo = Get-Item -LiteralPath $tempFile
    if ($fileInfo.Length -le 0) {
        Remove-Item -LiteralPath $tempFile -Force
        Write-Failure "Le fichier de sauvegarde généré est vide et a été supprimé."
        exit 1
    }

    Move-Item -LiteralPath $tempFile -Destination $targetPath -Force
    $tempFile = $null

    $finalInfo = Get-Item -LiteralPath $targetPath
    $sizeKb = [Math]::Round($finalInfo.Length / 1KB, 2)
    Write-Host "Sauvegarde réussie : '$($finalInfo.FullName)' ($sizeKb Ko)."
    exit 0
}
catch {
    if ($tempFile -and (Test-Path -LiteralPath $tempFile -PathType Leaf)) {
        Remove-Item -LiteralPath $tempFile -Force -ErrorAction SilentlyContinue
    }
    Write-Failure $_.Exception.Message
    exit 1
}
