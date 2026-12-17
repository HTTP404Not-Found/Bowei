#Requires -Version 5.1
<#
.SYNOPSIS
    RKE2 Windows agent 開機初始化（任務 2.14；docs/windows/README.md §3、
    docs/windows/2.14-launch-template.md §4）。

.DESCRIPTION
    由 node-broker 经 EC2 user data 执行（templatefile 渲染 @@占位符@@）。职责：
      1. 验证 Containers feature 已启用（预期由 Image Builder 烘焙完成；
         本脚本默认只检查不启用，避免 user-data 重开机后续跑问题——
         见 docs/evaluations/windows-launch-template.md §2 的建议）。
      2. 下载 rke2.exe 到 C:\bin 并校验 SHA256（重试 3 次）。
      3. 写 C:\etc\rancher\rke2\config.yaml（cni: calico、server、taint、token-file）。
      4. 等待 token 文件（由 SSM Send-Command 外部交付；本脚本不含任何 token）。
      5. 注册 rke2 agent 服务并启动（DoD 指定 rke2.exe agent service --add；
         若该子命令不存在，自动改用 New-Service 退路）。
      6. 将全部结果写入 C:\var\log\hwyuan-rke2-userdata.log。

.NOTES
    安全（全域规则）：本脚本与 user-data 模板均不得含 token／密码／金鑰。
    token 交付通道：node-broker 经 SSM Send-Command 写入 $TokenFile【推定】。
    【不確定】RKE2 Windows 是否提供 `agent service --add` 子命令；
    若无，脚本自动改用 New-Service 退路（将 rke2.exe agent 注册为 Windows 服务）。
    【不確定】config.yaml 的 node-taint 格式与 token-file 键名以 RKE2 官方文件为准；
    若 RKE2 不接受 token-file，退路＝agent 启动参数 --token *** SSM 交付后注入。

.PARAMETER 说明（EC2 user-data 模式）
    下方「模板区」的 @@占位符@@ 由 Terraform templatefile() 替换；
    手动测试或 SSM Send-Command 执行时，直接修改模板区这几行的值即可。
    若占位符未被替换（仍含 @@），脚本会报错退出，避免带错误参数注册服务。
#>

# ===== node-broker 模板区（templatefile() 替换 @@TOKEN@@；手动执行时改这几行）=====
$ServerEndpoint   = "@@SERVER_ENDPOINT@@"       # 例：https://10.0.1.10:9345
$Rke2DownloadUrl  = "@@RKE2_DOWNLOAD_URL@@"     # mirror-public 镜像或固定 URL【推定】
$Rke2Sha256       = "@@RKE2_SHA256@@"           # 可留空（不校验）；正式环境建议必填
$TokenFile        = "C:\etc\rancher\rke2\token"
$TokenWaitMinutes = 30
$NodeTaint        = "hwyuan.io/os=windows:NoSchedule"
$Rke2Version      = "@@RKE2_VERSION@@"          # 仅记录用；实际版本由下载 URL 决定
# ===== 模板区结束 =====

$ErrorActionPreference = 'Stop'
$LogFile    = "C:\var\log\hwyuan-rke2-userdata.log"
$Rke2Bin    = "C:\bin\rke2.exe"
$ConfigDir  = "C:\etc\rancher\rke2"
$ConfigFile = Join-Path $ConfigDir "config.yaml"
$ServiceName = "rke2-agent"

function Write-Log {
    param([string]$Message, [string]$Level = "INFO")
    $line = "{0} [{1}] {2}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $Level, $Message
    try {
        $dir = Split-Path $LogFile -Parent
        if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
        Add-Content -Path $LogFile -Value $line
    } catch { }
    Write-Output $line
}

try {
    Write-Log "=== RKE2 Windows agent user-data start ==="
    Write-Log "ServerEndpoint=$ServerEndpoint Rke2Version=$Rke2Version"

    # --- 0) 模板占位符检查 ---
    if ($ServerEndpoint -match '@@' -or $Rke2DownloadUrl -match '@@') {
        throw "模板占位符未替换（ServerEndpoint 或 Rke2DownloadUrl 仍含 @@）；请检查 node-broker templatefile 渲染"
    }

    # --- 1) Containers feature 检查 ---
    $feature = Get-WindowsOptionalFeature -Online -FeatureName Containers -ErrorAction SilentlyContinue
    if ($null -eq $feature) {
        Write-Log "Get-WindowsOptionalFeature Containers 不可用（SKU 不支持？）【不確定】" "WARN"
    } elseif ($feature.State -ne "Enabled") {
        # 默认不在 user-data 启用＋重开：重开机会中断 user-data 且无自动续跑机制【不確定】。
        # 预期路径：Image Builder 烘焙阶段已启用（2.14 交付档 §3）。
        Write-Log "Containers feature 未启用；预期由 Image Builder 烘焙。请检查 AMI 是否为本平台核可版本。" "ERROR"
        throw "Containers feature disabled; expected to be baked into AMI by Image Builder"
    } else {
        Write-Log "Containers feature 已启用"
    }

    # --- 2) 下载 rke2.exe ---
    if (-not (Test-Path $Rke2Bin)) {
        $binDir = Split-Path $Rke2Bin -Parent
        if (-not (Test-Path $binDir)) { New-Item -ItemType Directory -Path $binDir -Force | Out-Null }
        Write-Log "下载 rke2.exe：$Rke2DownloadUrl"
        $tmp = Join-Path $env:TEMP "rke2.exe.download"
        $attempt = 0
        while ($true) {
            $attempt++
            try {
                [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
                Invoke-WebRequest -Uri $Rke2DownloadUrl -OutFile $tmp -UseBasicParsing -TimeoutSec 300
                break
            } catch {
                if ($attempt -ge 3) { throw "rke2.exe 下载失败 3 次：$_" }
                Write-Log "下载失败（第 $attempt 次），$($attempt * 10)s 后重试：$_" "WARN"
                Start-Sleep -Seconds ($attempt * 10)
            }
        }
        if ($Rke2Sha256 -and $Rke2Sha256 -notmatch '@@') {
            $hash = (Get-FileHash -Path $tmp -Algorithm SHA256).Hash.ToLower()
            if ($hash -ne $Rke2Sha256.ToLower()) {
                throw "rke2.exe SHA256 不匹配：expected $Rke2Sha256 got $hash"
            }
            Write-Log "SHA256 校验通过：$hash"
        } else {
            Write-Log "Rke2Sha256 为空或占位符，跳过校验【不確定：正式环境建议必填】" "WARN"
        }
        Move-Item -Path $tmp -Destination $Rke2Bin -Force
        Write-Log "rke2.exe 已就位：$Rke2Bin"
    } else {
        Write-Log "rke2.exe 已存在，跳过下载（冪等）"
    }

    # --- 3) 写 config.yaml ---
    if (-not (Test-Path $ConfigDir)) { New-Item -ItemType Directory -Path $ConfigDir -Force | Out-Null }
    # 【不確定】node-taint 格式（字串 vs 清单）与 token-file 键名以 RKE2 官方文件为准。
    $config = @"
cni: calico
server: $ServerEndpoint
node-taint: "$NodeTaint"
token-file: $TokenFile
"@
    Set-Content -Path $ConfigFile -Value $config -Encoding ascii
    Write-Log "已写 $ConfigFile（不含 token）"

    # --- 4) 等待 token 文件（SSM Send-Command 外部交付）---
    $deadline = (Get-Date).AddMinutes($TokenWaitMinutes)
    Write-Log "等待 token 文件：$TokenFile（上限 $TokenWaitMinutes 分钟）"
    $tokenReady = $false
    while ((Get-Date) -lt $deadline) {
        if (Test-Path $TokenFile) { $tokenReady = $true; break }
        Start-Sleep -Seconds 10
    }
    if ($tokenReady) {
        Write-Log "token 文件已出现"
    } else {
        Write-Log "等待 token 超时；仍注册服务——RKE2 agent 会在 token 出现后自动 join【推定：RKE2 重试机制】" "WARN"
    }

    # --- 5) 注册服务 ---
    $svc = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
    if ($null -eq $svc) {
        # 主路径（DoD 指定）：rke2.exe agent service --add
        # 【不確定】RKE2 Windows 是否提供此子命令；失败则改用 New-Service 退路。
        $installed = $false
        try {
            $out = & $Rke2Bin agent service --add --service-name $ServiceName 2>&1
            $out | ForEach-Object { Write-Log $_.ToString() }
            if (Get-Service -Name $ServiceName -ErrorAction SilentlyContinue) {
                $installed = $true
                Write-Log "rke2.exe agent service --add 完成"
            }
        } catch {
            Write-Log "rke2 service 子命令失败（$_）；改用 New-Service 退路" "WARN"
        }
        if (-not $installed) {
            New-Service -Name $ServiceName -BinaryPathName "`"$Rke2Bin`" agent" -StartupType Automatic | Out-Null
            Write-Log "New-Service 已注册服务 $ServiceName（退路）"
        }
    } else {
        Write-Log "服务 $ServiceName 已存在（冪等）"
    }

    # --- 6) 启动服务 ---
    Start-Service -Name $ServiceName -ErrorAction SilentlyContinue
    $status = (Get-Service -Name $ServiceName).Status
    Write-Log "$ServiceName 服务状态：$status"

    Write-Log "=== user-data 完成；节点 Ready 与 windows-build 标签需经 kubectl 验证（2.14 交付档 §7） ==="
    exit 0
} catch {
    Write-Log "user-data 失败：$_" "ERROR"
    exit 1
}
