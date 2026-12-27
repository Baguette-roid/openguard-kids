# Gỡ OpenGuard Kids Agent một cách hợp pháp: cần email + mật khẩu phụ huynh (xác thực qua server /auth/login),
# ghi sự kiện "uninstall" lên server rồi mới gỡ. Chạy PowerShell "Run as administrator".
param([string] $Python = "$PSScriptRoot\..\.venv\Scripts\python.exe")
$ErrorActionPreference = "Stop"
if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole("Administrators")) {
    throw "Cần chạy PowerShell bằng quyền Administrator."
}
$Repo = (Resolve-Path "$PSScriptRoot\..").Path
$Agent = "$Repo\agent"
$Python = (Resolve-Path $Python).Path
$Svc = "OgkAgent"

# Dùng đúng địa chỉ server + pin mà install.ps1 đã ghi cho service.
$envVars = (Get-ItemProperty "HKLM:\SYSTEM\CurrentControlSet\Services\$Svc" -Name Environment -ErrorAction SilentlyContinue).Environment
foreach ($kv in $envVars) { $k, $v = $kv -split "=", 2; Set-Item "env:$k" $v }
$env:PYTHONPATH = "$Repo;$Agent"

$email = Read-Host "Email phụ huynh"
$secure = Read-Host "Mật khẩu phụ huynh" -AsSecureString
$pw = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
$OutputEncoding = [Text.UTF8Encoding]::new($false)  # mật khẩu có dấu đi qua stdin đúng UTF-8
$pw | & $Python -m ogk_agent uninstall-check $email
if ($LASTEXITCODE) { throw "Không gỡ: mật khẩu phụ huynh không đúng hoặc không kết nối được máy chủ." }

Stop-Service $Svc -ErrorAction SilentlyContinue
& $Python "$Agent\ogk_agent\service.py" remove
Remove-ItemProperty "HKLM:\Software\Microsoft\Windows\CurrentVersion\Run" -Name OpenGuardKidsTray -ErrorAction SilentlyContinue
Get-NetAdapter | Where-Object Status -eq "Up" | Set-DnsClientServerAddress -ResetServerAddresses
$pol = "HKLM:\SOFTWARE\Policies"
foreach ($k in "$pol\Google\Chrome", "$pol\Microsoft\Edge") {
    Remove-ItemProperty $k -Name DnsOverHttpsMode -ErrorAction SilentlyContinue
}
Remove-ItemProperty "$pol\Mozilla\Firefox\DNSOverHTTPS" -Name Enabled, Locked -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" | Where-Object CommandLine -like "*ogk_agent.tray*" |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Remove-Item -Recurse -Force "$env:ProgramData\OpenGuardKids"
Write-Host "Đã gỡ OpenGuard Kids Agent và khôi phục DNS tự động (DHCP)."
