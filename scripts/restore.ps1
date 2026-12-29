<#
.SYNOPSIS
    Restaure un fichier de sauvegarde PostgreSQL (.dump) dans une base vide.
.DESCRIPTION
    Vérifie d'abord que le fichier existe et que la base cible est vide via psql,
    puis lance pg_restore --no-owner --no-acl --exit-on-error --single-transaction.
    N'enregistre aucun mot de passe dans le script et ne le passe jamais en argument.
.EXAMPLE
    .\scripts\restore.ps1 -DumpFile .\backups\smiledesk_20261229_120000.dump -TargetDatabase smiledesk_restore -User smiledesk_user
.EXAMPLE
    .\scripts\restore.ps1 -DumpFile .\backups\smiledesk.dump -TargetDatabase smiledesk_restore -User smiledesk_user -PgBinDir "C:\Program Files\PostgreSQL\18\bin"
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$DumpFile,
    [Parameter(Mandatory = $true)][string]$TargetDatabase,
    [string]$DbHost   = $(if ($env:PGHOST) { $env:PGHOST } elseif ($env:DB_HOST) { $env:DB_HOST } else { "127.0.0.1" }),
    [string]$Port     = $(if ($env:PGPORT) { $env:PGPORT } elseif ($env:DB_PORT) { $env:DB_PORT } else { "5432" }),
    [string]$User     = $(if ($env:PGUSER) { $env:PGUSER } else { $env:DB_USER }),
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

try {
    if ([string]::IsNullOrWhiteSpace($TargetDatabase)) {
        Write-Failure "Nom de base cible manquant. Passez -TargetDatabase."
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

    if (-not (Test-Path -LiteralPath $DumpFile -PathType Leaf)) {
        Write-Failure "Fichier de sauvegarde introuvable : '$DumpFile'."
        exit 1
    }

    $dumpInfo = Get-Item -LiteralPath $DumpFile
    if ($dumpInfo.Length -le 0) {
        Write-Failure "Le fichier de sauvegarde '$($dumpInfo.FullName)' est vide."
        exit 1
    }

    $psql = Resolve-PgTool -ToolName "psql" -BinDir $PgBinDir
    $pgRestore = Resolve-PgTool -ToolName "pg_restore" -BinDir $PgBinDir

    Write-Host "Vérification que la base cible '$TargetDatabase' ($DbHost`:$portNumber) est vide..."

    $countQuery = "SELECT COUNT(*) FROM pg_tables WHERE schemaname NOT IN ('pg_catalog', 'information_schema');"
    $psqlArgs = @(
        "-h", $DbHost,
        "-p", $portNumber.ToString(),
        "-U", $User,
        "-d", $TargetDatabase,
        "-v", "ON_ERROR_STOP=1",
        "-t",
        "-A",
        "-c", $countQuery
    )

    $prevPref = $ErrorActionPreference
    try {
        $ErrorActionPreference = "Continue"
        $countRaw = & $psql @psqlArgs
        $psqlExit = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $prevPref
    }

    if ($psqlExit -ne 0) {
        Write-Failure "Impossible de vérifier la base cible '$TargetDatabase' (code $psqlExit). Vérifiez qu'elle existe, que le service PostgreSQL est démarré et que l'authentification (PGPASSWORD ou pgpass.conf) est valide."
        exit $psqlExit
    }

    $tableCount = 0
    $countText = ($countRaw | Out-String).Trim()
    if (-not [int]::TryParse($countText, [ref]$tableCount)) {
        Write-Failure "Réponse inattendue de psql lors du contrôle de la base vide : '$countText'."
        exit 1
    }

    if ($tableCount -gt 0) {
        Write-Failure "La base cible '$TargetDatabase' n'est pas vide ($tableCount table(s) détectée(s)). La restauration exige une base vide pour éviter d'écraser des données."
        exit 1
    }

    Write-Host "Restauration de '$($dumpInfo.FullName)' dans '$TargetDatabase'..."

    $restoreArgs = @(
        "--no-owner",
        "--no-acl",
        "--exit-on-error",
        "--single-transaction",
        "-h", $DbHost,
        "-p", $portNumber.ToString(),
        "-U", $User,
        "-d", $TargetDatabase,
        $dumpInfo.FullName
    )

    $prevPref = $ErrorActionPreference
    try {
        $ErrorActionPreference = "Continue"
        & $pgRestore @restoreArgs
        $restoreExit = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $prevPref
    }

    if ($restoreExit -ne 0) {
        Write-Failure "La restauration pg_restore a échoué (code $restoreExit). Vérifiez l'intégrité du fichier .dump, les droits de l'utilisateur sur la base cible (notamment pour les extensions comme btree_gist) et l'authentification (PGPASSWORD ou pgpass.conf). Grâce à --single-transaction, la transaction a été annulée."
        exit $restoreExit
    }

    Write-Host "Restauration réussie : '$($dumpInfo.FullName)' -> base '$TargetDatabase'."
    exit 0
}
catch {
    Write-Failure $_.Exception.Message
    exit 1
}
