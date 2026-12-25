# Chạy máy chủ OpenGuard Kids bằng một lệnh (từ thư mục gốc): .\server\start.ps1
# Lần đầu: tạo .venv, khóa dữ liệu, chứng chỉ, CSDL và tài khoản demo. Các lần sau: giữ nguyên, chỉ khởi động.
# Chạy bằng quyền Administrator thì mở luôn cổng tường lửa cho mạng nội bộ.
param([int] $Port = 8443)
$ErrorActionPreference = "Stop"
$Repo = (Resolve-Path "$PSScriptRoot\..").Path
$Py = "$Repo\.venv\Scripts\python.exe"
$KeyFile = "$Repo\certs\data.key"
function Assert-Ok([string] $what) { if ($LASTEXITCODE) { throw "$what thất bại" } }

Push-Location $Repo
try {
    # 1. Python và thư viện
    if (-not (Test-Path $Py)) {
        if (-not (Get-Command python -ErrorAction SilentlyContinue)) { throw "Chưa có Python. Cài Python 3.11 trở lên từ python.org rồi chạy lại." }
        python -m venv .venv; Assert-Ok "Tạo .venv"
    }
    & $Py -c "import sys; from importlib.util import find_spec; sys.exit(any(not find_spec(m) for m in 'fastapi uvicorn sqlalchemy alembic passlib argon2 cryptography jinja2 multipart'.split()))"
    if ($LASTEXITCODE) { & $Py -m pip install -q -r server\requirements.txt; Assert-Ok "Cài thư viện" }

    # 2. Khóa mã hóa: mất khóa là mất dữ liệu, nên không bao giờ tự tạo khóa mới khi đã có CSDL
    New-Item -ItemType Directory -Force certs | Out-Null
    if (-not $env:OGK_DATA_KEY) {
        if (-not (Test-Path $KeyFile)) {
            if ((Test-Path ogk.db) -and -not $env:OGK_DB_URL) { throw "Đã có ogk.db nhưng thiếu khóa. Đặt `$env:OGK_DATA_KEY bằng khóa cũ rồi chạy lại." }
            & $Py -c "import os,base64;print(base64.b64encode(os.urandom(32)).decode())" | Set-Content -Encoding ascii $KeyFile
            Assert-Ok "Tạo khóa"
            Write-Host "Đã tạo khóa dữ liệu: $KeyFile. Hãy sao lưu tệp này."
        }
        $env:OGK_DATA_KEY = (Get-Content $KeyFile -Raw).Trim()
    }

    # 3. Địa chỉ mạng nội bộ và chứng chỉ
    $ip = (Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq "Up" } |
        Select-Object -First 1).IPv4Address.IPAddress | Select-Object -First 1
    if (-not $ip) { $ip = "127.0.0.1"; Write-Warning "Máy chưa nối mạng: chỉ dùng được trên chính máy này." }
    $renew = -not (Test-Path certs\server.pem)
    if (-not $renew) { & $Py server\make_certs.py --check $ip; $renew = [bool]$LASTEXITCODE }
    if ($renew) {
        & $Py server\make_certs.py $ip; Assert-Ok "Tạo chứng chỉ"
        Write-Host "Chứng chỉ mới cho $ip. Máy trẻ đã ghép không cần làm gì; trình duyệt cần nhập lại certs\ca.pem."
    }
    $pin = & $Py server\make_certs.py --pin; Assert-Ok "Đọc pin"

    # 4. CSDL
    $env:PYTHONPATH = "$Repo;$Repo\server"
    if (-not $env:OGK_DB_URL) { $env:OGK_DB_URL = "sqlite:///" + ("$Repo\ogk.db" -replace "\\", "/") }
    Push-Location server
    try { & $Py -m alembic upgrade head; Assert-Ok "Tạo CSDL" } finally { Pop-Location }
    & $Py server\seed.py; Assert-Ok "Tạo dữ liệu demo"

    # 5. Tường lửa: chỉ cho máy cùng mạng con
    $rule = "OpenGuard Kids Server $Port"
    $fw = "New-NetFirewallRule -DisplayName '$rule' -Direction Inbound -Protocol TCP -LocalPort $Port -RemoteAddress LocalSubnet -Action Allow"
    if (-not (Get-NetFirewallRule -DisplayName $rule -ErrorAction SilentlyContinue)) {
        $admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole("Administrators")
        if ($admin) { New-NetFirewallRule -DisplayName $rule -Direction Inbound -Protocol TCP -LocalPort $Port -RemoteAddress LocalSubnet -Action Allow | Out-Null }
        else { Write-Warning "Máy khác có thể chưa vào được. Mở PowerShell bằng quyền Administrator và chạy một lần:`n$fw" }
    }

    Write-Host "`nPhụ huynh mở:      https://${ip}:$Port"
    Write-Host "Cài trên máy trẻ:  .\agent\install.ps1 -ServerUrl https://${ip}:$Port -Pin `"$pin`" -Code <mã ở trang Thiết bị>"
    Write-Host "Dừng máy chủ: Ctrl+C`n"
    & $Py -m uvicorn app.main:app --host 0.0.0.0 --port $Port --ssl-keyfile certs\server.key --ssl-certfile certs\server.pem
} finally { Pop-Location }
