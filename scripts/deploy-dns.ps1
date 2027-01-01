<#
.SYNOPSIS
    Télécharge VM_Projet.zip depuis Google Drive, extrait l'OVF Projet-DNS-Base,
    vérifie le manifeste .mf, importe/démarre la VM VMware et déploie projet-dns
    en SSH sur l'utilisateur 'dev' avec demande interactive des droits sudo.

.PARAMETER OverwriteVm
    Réimporte la VM. L'ancien dossier VM est déplacé dans une sauvegarde datée ;
    ses données ne sont pas migrées dans la nouvelle VM.

.EXAMPLE
    .\deploy-dns.ps1 -DriveFileId "<ID_DU_FICHIER_DRIVE>" -RepoUrl "https://github.com/hhgame/projet-dns.git"

.EXAMPLE
    .\deploy-dns.ps1 -DriveFileId "<ID_DU_FICHIER_DRIVE>" -RepoUrl "https://github.com/hhgame/projet-dns.git" -ExposeDnsToLan
#>

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$DriveFileId,

    [Parameter(Mandatory = $true)]
    [string]$RepoUrl,

    [string]$SshUser = "dev",
    [string]$SshKeyPath = "",
    [string]$WorkDir = "C:\VMs\ProjetDNS",
    [string]$VmName = "Projet-DNS-Server",
    [string]$RemoteRepoDir = "/opt/projet-dns",
    [int]$IpTimeoutSec = 180,
    [int]$SshTimeoutSec = 120,
    [switch]$ForceRedownload,
    [switch]$OverwriteVm,
    [switch]$SkipRemoteDeploy,
    [switch]$ExposeDnsToLan,
    [switch]$CleanArchiveAfter,
    [switch]$Gui
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

function Write-Step([string]$Message) {
    Write-Host "`n==> $Message" -ForegroundColor Cyan
}

function Find-Executable([string[]]$Candidates, [string]$Name, [switch]$Optional) {
    $cmd = Get-Command $Name -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    foreach ($path in $Candidates) {
        if ($path -and (Test-Path $path)) { return $path }
    }
    if ($Optional) { return $null }
    throw "Outil introuvable : $Name. Vérifie son installation ou ajoute-le au PATH."
}

function Test-ValidZip([string]$Path, [long]$MinBytes = 100MB) {
    if (-not (Test-Path $Path)) { return $false }
    $info = Get-Item $Path
    if ($info.Length -lt $MinBytes) { return $false }
    $fs = [System.IO.File]::OpenRead($Path)
    try {
        $b1 = $fs.ReadByte()
        $b2 = $fs.ReadByte()
        return ($b1 -eq 0x50 -and $b2 -eq 0x4B) # Signature 'PK'
    } finally {
        $fs.Dispose()
    }
}

# --- 1. Vérification des prérequis locaux ---
Write-Step "1/6 Vérification des prérequis locaux..."

$VmrunPath = Find-Executable @(
    "${env:ProgramFiles(x86)}\VMware\VMware Workstation\vmrun.exe",
    "$env:ProgramFiles\VMware\VMware Workstation\vmrun.exe"
) "vmrun.exe"

$OvfToolPath = Find-Executable @(
    "${env:ProgramFiles(x86)}\VMware\VMware Workstation\OVFTool\ovftool.exe",
    "$env:ProgramFiles\VMware\VMware Workstation\OVFTool\ovftool.exe",
    "$env:ProgramFiles\VMware\VMware OVF Tool\ovftool.exe"
) "ovftool.exe"

$CurlPath = Find-Executable @("$env:SystemRoot\System32\curl.exe") "curl.exe"
$SshPath  = Find-Executable @("$env:SystemRoot\System32\OpenSSH\ssh.exe") "ssh.exe"
$TarPath  = Find-Executable @("$env:SystemRoot\System32\tar.exe") "tar.exe" -Optional

$null = New-Item -ItemType Directory -Force -Path $WorkDir
$DriveLetter = (Resolve-Path $WorkDir).Drive.Name
$FreeGB = [math]::Round((Get-PSDrive -Name $DriveLetter).Free / 1GB, 1)
if ($FreeGB -lt 6) {
    Write-Warning "Espace libre faible sur ${DriveLetter}: ($FreeGB Go). Prévois au moins 6 à 8 Go."
}
Write-Host "  [OK] Outils trouvés. Espace libre sur ${DriveLetter}: $FreeGB Go" -ForegroundColor Green

$ZipPath    = Join-Path $WorkDir "VM_Projet.zip"
$ExtractDir = Join-Path $WorkDir "extracted"
$VmDir      = Join-Path $WorkDir "vm"
$VmxPath    = Join-Path $VmDir "$VmName.vmx"

# --- 2. Téléchargement de VM_Projet.zip depuis Google Drive ---
Write-Step "2/6 Récupération de VM_Projet.zip..."

if ($ForceRedownload -and (Test-Path $ZipPath)) {
    Remove-Item -Path $ZipPath -Force
}

if (Test-ValidZip -Path $ZipPath) {
    $SizeMB = [math]::Round((Get-Item $ZipPath).Length / 1MB, 1)
    Write-Host "  [OK] Archive locale déjà valide ($SizeMB Mo), téléchargement ignoré." -ForegroundColor Green
} else {
    if (Test-Path $ZipPath) { Remove-Item -Path $ZipPath -Force }
    $DriveUrl = "https://drive.usercontent.google.com/download?id=$DriveFileId&export=download&confirm=t"
    & $CurlPath -L --fail --retry 3 --progress-bar -o $ZipPath $DriveUrl
    if ($LASTEXITCODE -ne 0 -or -not (Test-ValidZip -Path $ZipPath)) {
        if (Test-Path $ZipPath) { Remove-Item -Path $ZipPath -Force }
        throw @"
Le téléchargement de VM_Projet.zip a échoué ou a retourné une page HTML au lieu d'un .zip.
Vérifie :
  1) Que le fichier Drive est bien partagé en 'Tous les utilisateurs disposant du lien (Lecteur)'.
  2) Que l'ID passé à -DriveFileId est exact.
  3) Sinon, télécharge manuellement VM_Projet.zip (ou via: pip install gdown && gdown $DriveFileId -O "$ZipPath"), place-le dans '$ZipPath' et relance ce script.
"@
    }
    $SizeMB = [math]::Round((Get-Item $ZipPath).Length / 1MB, 1)
    Write-Host "  [OK] Archive ZIP valide téléchargée ($SizeMB Mo)." -ForegroundColor Green
}

# --- 3. Extraction et vérification du manifeste .mf ---
Write-Step "3/6 Extraction et vérification d'intégrité (.mf)..."

if (Test-Path $ExtractDir) {
    Remove-Item -Path $ExtractDir -Recurse -Force
}
$null = New-Item -ItemType Directory -Force -Path $ExtractDir

if ($TarPath) {
    & $TarPath -xf $ZipPath -C $ExtractDir
    if ($LASTEXITCODE -ne 0) {
        throw "Échec de l'extraction via tar.exe (code $LASTEXITCODE)."
    }
} else {
    Expand-Archive -Path $ZipPath -DestinationPath $ExtractDir -Force
}

$OvfFile = Get-ChildItem -Path $ExtractDir -Filter "Projet-DNS-Base.ovf" -Recurse | Select-Object -First 1
if (-not $OvfFile) {
    throw "Projet-DNS-Base.ovf introuvable après extraction dans $ExtractDir."
}

$OvfFolder = $OvfFile.DirectoryName
$VmdkFile  = Join-Path $OvfFolder "Projet-DNS-Base-disk1.vmdk"
$MfFile    = Join-Path $OvfFolder "Projet-DNS-Base.mf"

if (-not (Test-Path $VmdkFile)) {
    throw "Disque virtuel manquant : $VmdkFile"
}
if (-not (Test-Path $MfFile)) {
    Write-Warning "Fichier manifeste Projet-DNS-Base.mf absent : contrôle SHA ignoré."
} else {
    Get-Content -Path $MfFile | ForEach-Object {
        $line = $_.Trim()
        if ($line -match '^(SHA1|SHA256)\((.+?)\)\s*=\s*([0-9a-fA-F]+)$') {
            $algo     = $Matches[1]
            $fileName = $Matches[2]
            $expected = $Matches[3].ToLower()
            $target   = Join-Path $OvfFolder $fileName
            if (-not (Test-Path $target)) {
                throw "Fichier référencé dans le .mf introuvable : $target"
            }
            $actual = (Get-FileHash -Path $target -Algorithm $algo).Hash.ToLower()
            if ($actual -ne $expected) {
                throw "Intégrité invalide pour $fileName ($algo attendu: $expected, obtenu: $actual)"
            }
            Write-Host "  [OK] $fileName ($algo vérifié)" -ForegroundColor Green
        }
    }
}

# --- 4. Import OVF -> VMware (.vmx) ---
Write-Step "4/6 Import de l'OVF dans VMware..."

if ($OverwriteVm -and (Test-Path -LiteralPath $VmDir)) {
    $WorkDirFull = [System.IO.Path]::GetFullPath($WorkDir)
    $VmDirFull = [System.IO.Path]::GetFullPath($VmDir)
    if ([System.IO.Path]::GetFullPath((Split-Path -Parent $VmDirFull)) -ine $WorkDirFull) {
        throw "Refus de déplacer l'ancien dossier VM : '$VmDirFull' n'est pas un sous-dossier direct de '$WorkDirFull'."
    }

    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    $runningList = & $VmrunPath -T ws list 2>$null
    $ErrorActionPreference = $prevEap
    if ($runningList | Where-Object { $_ -ieq $VmxPath }) {
        Write-Warning "Arrêt en douceur de la VM avant sauvegarde. Attends l'arrêt du système invité."
        & $VmrunPath -T ws stop $VmxPath soft
        if ($LASTEXITCODE -ne 0) {
            throw "Impossible d'arrêter la VM proprement ; aucun fichier ne sera déplacé."
        }

        $StopDeadline = (Get-Date).AddSeconds(120)
        do {
            Start-Sleep -Seconds 3
            $ErrorActionPreference = "Continue"
            $runningList = & $VmrunPath -T ws list 2>$null
            $ErrorActionPreference = $prevEap
        } while (($runningList | Where-Object { $_ -ieq $VmxPath }) -and (Get-Date) -lt $StopDeadline)

        if ($runningList | Where-Object { $_ -ieq $VmxPath }) {
            throw "La VM fonctionne encore ; arrête-la dans VMware avant de la réimporter."
        }
    }

    $BackupSuffix = Get-Date -Format "yyyyMMdd-HHmmss"
    $VmBackupDir = Join-Path $WorkDir "vm-backup-$BackupSuffix"
    if (Test-Path -LiteralPath $VmBackupDir) {
        $VmBackupDir = Join-Path $WorkDir ("vm-backup-{0}-{1}" -f $BackupSuffix, [guid]::NewGuid().ToString("N"))
    }
    Move-Item -LiteralPath $VmDirFull -Destination $VmBackupDir
    Write-Warning "Ancienne VM sauvegardée dans '$VmBackupDir'. Ses données ne sont pas copiées dans la nouvelle VM."
}

$null = New-Item -ItemType Directory -Force -Path $VmDir

if ((Test-Path $VmxPath) -and (-not $OverwriteVm)) {
    Write-Host "  [OK] VM déjà importée : $VmxPath (ajoute -OverwriteVm pour réimporter)." -ForegroundColor Yellow
} else {
    $ovfArgs = @(
        "--acceptAllEulas",
        "--lax",
        "--name=$VmName"
    )
    if ($OverwriteVm) {
        $ovfArgs += "--overwrite"
        $ovfArgs += "--powerOffTarget"
    }
    $ovfArgs += $OvfFile.FullName
    $ovfArgs += $VmxPath

    & $OvfToolPath @ovfArgs
    if ($LASTEXITCODE -ne 0) {
        throw "ovftool a échoué (code $LASTEXITCODE)."
    }

    if (-not (Test-Path $VmxPath)) {
        $FoundVmx = Get-ChildItem -Path $VmDir -Filter "*.vmx" -Recurse | Select-Object -First 1
        if (-not $FoundVmx) { throw "Import terminé mais aucun fichier .vmx trouvé dans $VmDir." }
        $VmxPath = $FoundVmx.FullName
    }
    Write-Host "  [OK] VM importée : $VmxPath" -ForegroundColor Green
	
	$vmxText = Get-Content -Path $VmxPath -Raw
    if ($vmxText -match 'virtualHW\.version\s*=\s*"99"') {
        $vmxText = $vmxText -replace 'virtualHW\.version\s*=\s*"99"', 'virtualHW.version = "19"'
        Set-Content -Path $VmxPath -Value $vmxText -Encoding ASCII -NoNewline
        Write-Host "  [INFO] Compatibilité matérielle HW99 corrigée vers virtualHW.version = 19." -ForegroundColor Yellow
    }
}

# --- 5. Démarrage de la VM et attente de l'IP + SSH ---
Write-Step "5/6 Démarrage de la VM et attente du réseau..."

$Mode = if ($Gui) { "gui" } else { "nogui" }
$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
$runningList = & $VmrunPath -T ws list 2>$null
$ErrorActionPreference = $prevEap

$IsRunning = $false
if ($runningList) {
    $IsRunning = [bool]($runningList | Where-Object { $_ -ieq $VmxPath })
}

if (-not $IsRunning) {
    & $VmrunPath -T ws start $VmxPath $Mode
    if ($LASTEXITCODE -ne 0) {
        throw "Impossible de démarrer la VM (code $LASTEXITCODE)."
    }
    Write-Host "  [OK] VM démarrée en mode $Mode." -ForegroundColor Green
} else {
    Write-Host "  [OK] VM déjà en cours d'exécution." -ForegroundColor Green
}

$VmIp = $null
$Deadline = (Get-Date).AddSeconds($IpTimeoutSec)
while ((Get-Date) -lt $Deadline) {
    $ErrorActionPreference = "Continue"
    $rawIp = & $VmrunPath -T ws getGuestIPAddress $VmxPath 2>$null
    $rc = $LASTEXITCODE
    $ErrorActionPreference = $prevEap

    if ($rc -eq 0 -and $rawIp) {
        $candidate = ($rawIp | Select-Object -Last 1).ToString().Trim()
        $parsed = $null
        if ([System.Net.IPAddress]::TryParse($candidate, [ref]$parsed)) {
            if ($parsed.AddressFamily -eq [System.Net.Sockets.AddressFamily]::InterNetwork -and
                $candidate -notlike "127.*" -and
                $candidate -notlike "169.254.*") {
                $VmIp = $candidate
                break
            }
        }
    }
    Start-Sleep -Seconds 3
}

if (-not $VmIp) {
    Write-Warning "VMware Tools n'a pas fourni l'adresse. Vérifie l'IPv4 depuis la console de la VM (ip -4 -o addr show scope global)."
    $ManualVmIp = Read-Host "Saisis l'IPv4 de la VM (Entrée pour annuler)"
    $parsed = $null
    if (-not [System.Net.IPAddress]::TryParse($ManualVmIp, [ref]$parsed) -or
        $parsed.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork -or
        [System.Net.IPAddress]::IsLoopback($parsed) -or
        $ManualVmIp -like "169.254.*") {
        throw "IPv4 manquante ou invalide. Vérifie l'interface réseau de la VM et relance le script."
    }
    $VmIp = $parsed.ToString()
    Write-Host "  [INFO] Adresse IPv4 saisie manuellement : $VmIp" -ForegroundColor Yellow
}
Write-Host "  [OK] IP de la VM : $VmIp" -ForegroundColor Green

$SshReady = $false
$SshDeadline = (Get-Date).AddSeconds($SshTimeoutSec)
while ((Get-Date) -lt $SshDeadline) {
    $tcp = Test-NetConnection -ComputerName $VmIp -Port 22 -InformationLevel Quiet -WarningAction SilentlyContinue
    if ($tcp) {
        $SshReady = $true
        break
    }
    Start-Sleep -Seconds 3
}
if (-not $SshReady) {
    throw "Le port SSH (22) ne répond pas sur $VmIp après ${SshTimeoutSec}s."
}
Write-Host "  [OK] Port SSH (22) ouvert sur $VmIp." -ForegroundColor Green

# --- 6. Déploiement distant de projet-dns ---
if (-not $SkipRemoteDeploy) {
    if (-not $ExposeDnsToLan) {
        $ExposeDnsAnswer = Read-Host "Autoriser les clients du réseau VMware de laboratoire à utiliser le DNS de cette VM ? [o/N]"
        if ($ExposeDnsAnswer -match '^[oOyY]$') {
            $ExposeDnsToLan = $true
        }
    }

    Write-Step "6/6 Clonage et lancement de la stack Docker sur $VmIp (user: $SshUser)..."

    $RepoUrlEsc       = $RepoUrl -replace "'", "'\''"
    $RemoteRepoDirEsc = $RemoteRepoDir -replace "'", "'\''"
    $ExposeDnsToLanValue = if ($ExposeDnsToLan) { "1" } else { "0" }

    $RemoteBash = @"
set -euo pipefail
REPO_URL='$RepoUrlEsc'
APP_DIR='$RemoteRepoDirEsc'
VM_IP='$VmIp'
EXPOSE_DNS_TO_LAN='$ExposeDnsToLanValue'

run_sudo() {
    sudo -- "`$@"
}

if ! command -v sudo >/dev/null 2>&1; then
    echo "[ERREUR] 'sudo' n'est pas installé sur la VM."
    exit 1
fi

if ! run_sudo true; then
    echo "[ERREUR] Authentification sudo refusée pour l'utilisateur `$(id -un)."
    exit 1
fi
echo "[OK] Droits sudo validés pour `$(id -un)."

for bin in git docker; do
    command -v "`$bin" >/dev/null 2>&1 || { echo "[ERREUR] Binaire manquant sur la VM: `$bin"; exit 1; }
done

if docker info >/dev/null 2>&1; then
    USE_SUDO_DOCKER=0
elif run_sudo docker info >/dev/null 2>&1; then
    USE_SUDO_DOCKER=1
else
    echo "[ERREUR] Impossible de contacter le démon Docker (vérifie que le service docker est démarré)."
    exit 1
fi

run_docker() {
    if [ "`$USE_SUDO_DOCKER" -eq 1 ]; then
        run_sudo docker "`$@"
    else
        docker "`$@"
    fi
}

run_docker compose version >/dev/null 2>&1 || { echo "[ERREUR] Plugin 'docker compose' manquant."; exit 1; }

if [ ! -d "`$APP_DIR/.git" ]; then
    run_sudo mkdir -p "`$APP_DIR"
    run_sudo chown "`$(id -u):`$(id -g)" "`$APP_DIR"
    git clone "`$REPO_URL" "`$APP_DIR"
else
    run_sudo chown -R "`$(id -u):`$(id -g)" "`$APP_DIR"
    cd "`$APP_DIR"
    git fetch --all --prune
    git pull --ff-only
fi

cd "`$APP_DIR"

EXISTING_DB_VOLUME="`$(run_docker volume ls --filter label=com.docker.compose.volume=postgres_data --format '{{.Name}}' | head -n 1)"
if [ ! -f ".env" ]; then
    if [ -n "`$EXISTING_DB_VOLUME" ]; then
        echo "[ERREUR] .env est absent mais un volume PostgreSQL existe (`$EXISTING_DB_VOLUME). Restaure le .env sauvegardé pour conserver l'accès aux données."
        exit 1
    fi
    if [ ! -f ".env.example" ]; then
        echo "[ERREUR] .env.example est absent ; aucun fichier de configuration initiale disponible."
        exit 1
    fi
    cp .env.example .env
    echo "[INFO] .env initial créé depuis .env.example."
fi
chmod 600 .env
if [ -n "`$EXISTING_DB_VOLUME" ]; then
    CURRENT_DB_PASSWORD="`$(sed -n 's/^DB_PASSWORD=//p' .env | tail -n 1)"
    case "`$CURRENT_DB_PASSWORD" in
        ""|change-this-*|changeme|replace-me)
            echo "[ERREUR] Le volume PostgreSQL existe mais DB_PASSWORD est absent ou factice. Restaure le vrai .env avant le déploiement."
            exit 1
            ;;
    esac
fi

if ! command -v openssl >/dev/null 2>&1; then
    echo "[ERREUR] openssl est requis pour générer le certificat HTTPS et les secrets."
    exit 1
fi

set_env() {
    key="`$1"
    value="`$2"
    if grep -q "^`$key=" .env; then
        sed -i "s|^`$key=.*|`$key=`$value|" .env
    else
        printf '%s=%s\n' "`$key" "`$value" >> .env
    fi
}

ensure_secret() {
    key="`$1"
    current="`$(sed -n "s/^`$key=//p" .env | tail -n 1)"
    case "`$current" in
        ""|change-this-*|changeme|replace-me)
            set_env "`$key" "`$(openssl rand -hex 32)"
            echo "[OK] Secret `$key généré."
            ;;
    esac
}

set_env PUBLIC_HOST "`$VM_IP"
set_env WEB_BIND_ADDRESS "0.0.0.0"
if [ "`$EXPOSE_DNS_TO_LAN" = "1" ]; then
    set_env DNS_BIND_ADDRESS "`$VM_IP"
    echo "[INFO] DNS publié sur `$VM_IP ; limite l'accès à ton réseau de laboratoire."
else
    set_env DNS_BIND_ADDRESS "127.0.0.1"
    echo "[INFO] DNS limité à la boucle locale de la VM."
fi
for secret in SECRET_KEY DB_PASSWORD DB_PROXY_PASSWORD DB_BACKEND_PASSWORD DB_IMPORTER_PASSWORD DB_ADMIN_CLI_PASSWORD; do
    ensure_secret "`$secret"
done

mkdir -p nginx/certs
run_sudo chown "`$(id -u):`$(id -g)" nginx/certs
chmod 755 nginx/certs
if [ ! -s nginx/certs/privkey.pem ] ||
   [ ! -s nginx/certs/fullchain.pem ] ||
   ! openssl x509 -in nginx/certs/fullchain.pem -checkip "`$VM_IP" -noout >/dev/null 2>&1 ||
   ! openssl x509 -in nginx/certs/fullchain.pem -checkend 0 -noout >/dev/null 2>&1; then
    echo "[INFO] Génération du certificat auto-signé pour `$VM_IP."
    umask 077
    CERT_TMP_DIR=""
    cleanup_cert_tmp() {
        if [ -n "`$CERT_TMP_DIR" ] && [ -d "`$CERT_TMP_DIR" ]; then
            rm -f "`$CERT_TMP_DIR/privkey.pem" "`$CERT_TMP_DIR/fullchain.pem"
            rmdir "`$CERT_TMP_DIR" 2>/dev/null || true
        fi
    }
    trap cleanup_cert_tmp EXIT
    CERT_TMP_DIR="`$(mktemp -d nginx/certs/.cert.XXXXXX)"
    openssl req -x509 -nodes -days 365 -newkey rsa:3072 \
        -keyout "`$CERT_TMP_DIR/privkey.pem" \
        -out "`$CERT_TMP_DIR/fullchain.pem" \
        -subj "/CN=`$VM_IP" \
        -addext "subjectAltName=IP:`$VM_IP"
    run_sudo install -o root -g root -m 600 "`$CERT_TMP_DIR/privkey.pem" nginx/certs/privkey.pem
    run_sudo install -o root -g root -m 644 "`$CERT_TMP_DIR/fullchain.pem" nginx/certs/fullchain.pem
    cleanup_cert_tmp
    trap - EXIT
fi
run_sudo chown root:root nginx/certs/privkey.pem nginx/certs/fullchain.pem
run_sudo chmod 600 nginx/certs/privkey.pem
run_sudo chmod 644 nginx/certs/fullchain.pem

if [ ! -f "docker-compose.yml" ] && [ ! -f "docker-compose.yaml" ] && [ ! -f "compose.yml" ] && [ ! -f "compose.yaml" ]; then
    echo "[ERREUR] Aucun fichier docker-compose/compose trouvé dans `$APP_DIR."
    exit 1
fi

run_docker compose config --quiet
run_docker compose up -d --build
run_docker compose ps

NGINX_ID="`$(run_docker compose ps -q nginx)"
if [ -z "`$NGINX_ID" ]; then
    echo "[ERREUR] Le conteneur Nginx n'a pas été créé."
    exit 1
fi
NGINX_HEALTH="starting"
for attempt in `$(seq 1 40); do
    NGINX_HEALTH="`$(run_docker inspect --format '{{.State.Health.Status}}' "`$NGINX_ID")"
    [ "`$NGINX_HEALTH" = "healthy" ] && break
    [ "`$NGINX_HEALTH" = "unhealthy" ] && break
    sleep 3
done
if [ "`$NGINX_HEALTH" != "healthy" ]; then
    run_docker compose logs --tail=80 nginx
    echo "[ERREUR] Nginx n'est pas healthy (état : `$NGINX_HEALTH)."
    exit 1
fi
HTTP_PUBLISHED="`$(run_docker compose port nginx 80 2>/dev/null || true)"
HTTPS_PUBLISHED="`$(run_docker compose port nginx 443 2>/dev/null || true)"
if [ -z "`$HTTP_PUBLISHED" ] || [ -z "`$HTTPS_PUBLISHED" ]; then
    echo "[ERREUR] Les ports hôte 80/443 ne sont pas publiés par Docker."
    run_docker inspect --format '{{json .NetworkSettings.Ports}}' "`$NGINX_ID"
    exit 1
fi
echo "[OK] Nginx healthy ; frontend HTTPS répond et ports publiés : `$HTTP_PUBLISHED, `$HTTPS_PUBLISHED."

printf '\n'
read -r -p "Identifiant administrateur à créer ou vérifier (3-64 caractères) : " ADMIN_USERNAME
ADMIN_USERNAME="`$(printf '%s' "`$ADMIN_USERNAME" | tr '[:upper:]' '[:lower:]')"
if ! [[ "`$ADMIN_USERNAME" =~ ^[a-z0-9._-]{3,64}$ ]]; then
    echo "[ERREUR] Identifiant invalide ; seuls lettres ASCII, chiffres, point, tiret et underscore sont acceptés."
    exit 1
fi

admin_exists() {
    run_docker compose exec -T database sh -c "PGPASSWORD=\"\`$POSTGRES_PASSWORD\" psql -h 127.0.0.1 -U \"\`$POSTGRES_USER\" -d \"\`$POSTGRES_DB\" -tAc \"SELECT EXISTS (SELECT 1 FROM auth.admin_users WHERE username = '`$ADMIN_USERNAME');\""
}

ADMIN_EXISTS="`$(admin_exists | tr -d '[:space:]')"
case "`$ADMIN_EXISTS" in
    t)
        echo "[OK] L'administrateur `$ADMIN_USERNAME existe déjà ; aucune modification."
        ;;
    f)
        echo "[INFO] Création de `$ADMIN_USERNAME ; le CLI va demander un mot de passe masqué deux fois."
        run_docker compose -f docker-compose.yml -f webapp/backend/compose.dev.yml run --rm --build --no-deps admin-cli --username "`$ADMIN_USERNAME"
        ADMIN_EXISTS="`$(admin_exists | tr -d '[:space:]')"
        if [ "`$ADMIN_EXISTS" != "t" ]; then
            echo "[ERREUR] Le compte administrateur n'a pas été confirmé en base."
            exit 1
        fi
        echo "[OK] Administrateur `$ADMIN_USERNAME créé et vérifié."
        ;;
    *)
        echo "[ERREUR] Vérification de l'administrateur impossible (résultat SQL : `$ADMIN_EXISTS)."
        exit 1
        ;;
esac
"@

    $RemoteBashUnix = $RemoteBash -replace "`r`n", "`n"
    $B64 = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($RemoteBashUnix))
    $RemoteScript = "/tmp/deploy-dns-$([guid]::NewGuid().ToString('N')).sh"
    $RemoteCmd = "printf '%s' '$B64' | base64 -d > $RemoteScript && chmod 700 $RemoteScript && (bash $RemoteScript; RC=`$?; rm -f $RemoteScript; exit `$RC)"

    $sshArgs = @("-tt", "-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=15")
    if ($SshKeyPath) {
        if (-not (Test-Path $SshKeyPath)) { throw "Clé SSH introuvable : $SshKeyPath" }
        $sshArgs += @("-i", $SshKeyPath)
    } else {
        Write-Host "  [INFO] Connexion SSH sur $SshUser@$VmIp ; saisis le mot de passe SSH puis sudo si demandé." -ForegroundColor Yellow
    }
    $sshArgs += "$SshUser@$VmIp"
    $sshArgs += $RemoteCmd

    & $SshPath @sshArgs
    if ($LASTEXITCODE -ne 0) {
        throw "Le déploiement distant via SSH a échoué (code $LASTEXITCODE)."
    }
    Write-Host "  [OK] Stack Docker déployée." -ForegroundColor Green
} else {
    Write-Step "6/6 Déploiement distant ignoré (-SkipRemoteDeploy)."
}

# --- Nettoyage ---
if ($CleanArchiveAfter) {
    Write-Step "Nettoyage des fichiers temporaires..."
    if (Test-Path $ZipPath)    { Remove-Item -Path $ZipPath -Force }
    if (Test-Path $ExtractDir) { Remove-Item -Path $ExtractDir -Recurse -Force }
    Write-Host "  [OK] VM_Projet.zip et dossier extrait supprimés." -ForegroundColor Green
}

Write-Host "`n=========================================" -ForegroundColor Green
Write-Host "Déploiement terminé" -ForegroundColor Green
Write-Host "  VMX : $VmxPath"
Write-Host "  IP  : $VmIp"
Write-Host "  SSH : ssh $SshUser@$VmIp"
Write-Host "  Web : https://$VmIp"
if ($ExposeDnsToLan) {
    Write-Host "  DNS : $VmIp (exposé au réseau de laboratoire)"
} else {
    Write-Host "  DNS : loopback uniquement ; utilise -ExposeDnsToLan pour tester depuis un autre poste"
}
Write-Host "=========================================" -ForegroundColor Green