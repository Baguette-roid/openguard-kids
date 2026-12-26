# Cài OpenGuard Kids Agent (chạy PowerShell "Run as administrator"):
#   .\agent\install.ps1 -ServerUrl https://192.168.1.10:8443 -Pin <pin từ make_certs.py> -Code <mã 8 ký tự>
# Service hiện rõ trong services.msc ("OpenGuard Kids Agent"); gỡ bằng .\agent\uninstall.ps1 (cần mật khẩu phụ huynh).
param(
    [Parameter(Mandatory)] [string] $ServerUrl,
    [string] $Pin = "",
    [string] $Code = "",
    [string] $Python = "$PSScriptRoot\..\.venv\Scripts\python.exe"
)
$ErrorActionPreference = "Stop"
if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole("Administrators")) {
    throw "Cần chạy PowerShell bằng quyền Administrator."
}
$Repo = (Resolve-Path "$PSScriptRoot\..").Path
$Agent = "$Repo\agent"
$Python = (Resolve-Path $Python).Path
$DataDir = "$env:ProgramData\OpenGuardKids"
$Svc = "OgkAgent"
$envVars = @("OGK_SERVER_URL=$ServerUrl", "OGK_PINNED_CERT=$Pin", "PYTHONPATH=$Repo;$Agent")
foreach ($kv in $envVars) { $k, $v = $kv -split "=", 2; Set-Item "env:$k" $v }

# 1. Lưu DNS gốc của máy làm upstream cho DNS proxy, trước khi đổi về 127.0.0.1.
New-Item -ItemType Directory -Force $DataDir | Out-Null
$up = Get-DnsClientServerAddress -AddressFamily IPv4 | ForEach-Object ServerAddresses |
    Where-Object { $_ -and $_ -ne "127.0.0.1" } | Select-Object -First 1
if (-not $up) { $up = "1.1.1.1" }
Set-Content -Encoding ascii "$DataDir\upstream_dns.txt" $up

# 2. Ghép đôi (mã do phụ huynh tạo ở trang Thiết bị).
if ($Code) { & $Python -m ogk_agent enroll $Code; if ($LASTEXITCODE) { throw "Ghép đôi thất bại" } }

# 3. Service + biến môi trường riêng của service + tự khởi động lại khi bị dừng bất thường.
& $Python "$Agent\ogk_agent\service.py" --startup auto install
if ($LASTEXITCODE) { throw "Cài service thất bại" }
New-ItemProperty -Path "HKLM:\SYSTEM\CurrentControlSet\Services\$Svc" -Name Environment -PropertyType MultiString `
    -Value $envVars -Force | Out-Null
sc.exe failure $Svc reset= 86400 actions= restart/5000/restart/5000/restart/60000 | Out-Null
Start-Service $Svc

# 4. DNS của mọi card mạng đang bật -> DNS proxy cục bộ. Đặt cả IPv6, nếu không Windows hỏi DNS IPv6 của nhà mạng.
$nics = Get-NetAdapter | Where-Object Status -eq "Up"
$nics | Set-DnsClientServerAddress -ServerAddresses 127.0.0.1
$nics | Set-DnsClientServerAddress -ServerAddresses ::1 -ErrorAction Continue  # card tắt IPv6 thì bỏ qua
# Tắt DNS-over-HTTPS của trình duyệt, nếu không tên miền không đi qua agent (uninstall.ps1 gỡ lại).
$pol = "HKLM:\SOFTWARE\Policies"
foreach ($k in "$pol\Google\Chrome", "$pol\Microsoft\Edge", "$pol\Mozilla\Firefox\DNSOverHTTPS") {
    if (-not (Test-Path $k)) { New-Item -Path $k -Force | Out-Null }
}
Set-ItemProperty "$pol\Google\Chrome" -Name DnsOverHttpsMode -Value "off"
Set-ItemProperty "$pol\Microsoft\Edge" -Name DnsOverHttpsMode -Value "off"
Set-ItemProperty "$pol\Mozilla\Firefox\DNSOverHTTPS" -Name Enabled -Value 0 -Type DWord
Set-ItemProperty "$pol\Mozilla\Firefox\DNSOverHTTPS" -Name Locked -Value 1 -Type DWord
Clear-DnsClientCache

# 5. Tray chạy khi bất kỳ ai đăng nhập (luôn hiện biểu tượng, NT1; không nội suy đường dẫn vào chuỗi lệnh).
[Environment]::SetEnvironmentVariable("PYTHONPATH", "$Repo;$Agent", "Machine")
$Pyw = Join-Path (Split-Path $Python) "pythonw.exe"
$cmd = "`"$Pyw`" -m ogk_agent tray"
Set-ItemProperty "HKLM:\Software\Microsoft\Windows\CurrentVersion\Run" -Name OpenGuardKidsTray -Value $cmd
Start-Process $Pyw -ArgumentList "-m", "ogk_agent", "tray"

Write-Host "Đã cài OpenGuard Kids Agent. DNS gốc ($up) được dùng làm upstream. Hãy đóng hẳn rồi mở lại trình duyệt."
