[CmdletBinding()]
param(
    [ValidatePattern('^[A-Za-z0-9._-]+$')]
    [string]$VmHost = '192.168.199.128',

    [ValidatePattern('^[A-Za-z0-9._-]+$')]
    [string]$SshUser = 'dev',

    [ValidateRange(1024, 65535)]
    [int]$LocalApiPort = 18000,

    [ValidateRange(1024, 65535)]
    [int]$FrontendPort = 4200,

    [ValidateRange(10, 300)]
    [int]$ApiWaitSeconds = 90
)

$ErrorActionPreference = 'Stop'

if ($LocalApiPort -eq $FrontendPort) {
    throw 'Le port local de l’API doit être différent du port du frontend.'
}

$repoRoot = Split-Path -Parent $PSScriptRoot
$frontendPath = Join-Path $repoRoot 'webapp\frontend'
$sshCommand = Get-Command ssh.exe -ErrorAction Stop
$npmCommand = Get-Command npm.cmd -ErrorAction Stop
$proxyPath = Join-Path $env:TEMP ("projet-dns-proxy-{0}.json" -f $PID)
$sshProcess = $null

if (-not (Test-Path -LiteralPath (Join-Path $frontendPath 'package-lock.json'))) {
    throw "package-lock.json introuvable dans $frontendPath"
}

try {
    if (-not (Test-Path -LiteralPath (Join-Path $frontendPath 'node_modules'))) {
        Write-Host 'Installation des dependances Angular avec npm ci...'
        Push-Location $frontendPath
        try {
            & $npmCommand.Source ci
            if ($LASTEXITCODE -ne 0) {
                throw "npm ci a echoue avec le code $LASTEXITCODE."
            }
        }
        finally {
            Pop-Location
        }
    }

    $proxyConfig = @{}
    $proxyConfig['^/api(?:/|[?]|$)'] = @{
        target = "http://127.0.0.1:$LocalApiPort"
    }
    $proxyJson = ConvertTo-Json -InputObject $proxyConfig -Depth 3 -Compress
    [System.IO.File]::WriteAllText($proxyPath, $proxyJson, [System.Text.Encoding]::ASCII)

    $forward = "127.0.0.1:${LocalApiPort}:127.0.0.1:8000"
    Write-Host "Ouverture du tunnel SSH vers ${SshUser}@${VmHost}."
    Write-Host 'Accepter la cle de l’hote si elle est attendue et saisir le mot de passe SSH dans ce terminal.'
    $sshProcess = Start-Process `
        -FilePath $sshCommand.Source `
        -ArgumentList @('-N', '-L', $forward, "${SshUser}@${VmHost}") `
        -NoNewWindow `
        -PassThru

    $ready = $false
    $lastHealthError = $null
    $deadline = (Get-Date).AddSeconds($ApiWaitSeconds)
    Write-Host "Attente de l’API via http://127.0.0.1:$LocalApiPort/api/health/ready ..."

    while ((Get-Date) -lt $deadline) {
        $sshProcess.Refresh()
        if ($sshProcess.HasExited) {
            throw "Le processus SSH s’est termine (code $($sshProcess.ExitCode)). Verifie l’adresse, le port local et l’acces SSH."
        }

        try {
            $health = Invoke-RestMethod `
                -Uri "http://127.0.0.1:$LocalApiPort/api/health/ready" `
                -TimeoutSec 2
            if ($health.status -eq 'ready') {
                $ready = $true
                break
            }
            $lastHealthError = "La sonde a repondu avec le statut '$($health.status)'."
        }
        catch {
            $lastHealthError = $_.Exception.Message
        }

        Start-Sleep -Seconds 1
    }

    if (-not $ready) {
        throw "L’API n’est pas prete apres $ApiWaitSeconds secondes. Derniere erreur : $lastHealthError. Verifie FastAPI et PostgreSQL sur la VM."
    }

    Write-Host "API prete. Angular sera accessible sur http://localhost:$FrontendPort"
    Push-Location $frontendPath
    try {
        & $npmCommand.Source start -- `
            --configuration integration `
            --proxy-config $proxyPath `
            --host 127.0.0.1 `
            --port $FrontendPort
        if ($LASTEXITCODE -ne 0) {
            throw "Le serveur Angular s’est termine avec le code $LASTEXITCODE."
        }
    }
    finally {
        Pop-Location
    }
}
finally {
    if ($null -ne $sshProcess) {
        $sshProcess.Refresh()
        if (-not $sshProcess.HasExited) {
            Stop-Process -Id $sshProcess.Id -Force
        }
    }

    if (Test-Path -LiteralPath $proxyPath) {
        Remove-Item -LiteralPath $proxyPath -Force
    }
}
