param([string] $Instance)

$ErrorActionPreference = 'Stop'
if ($PSVersionTable.PSEdition -eq 'Desktop') {
    $env:PSModulePath = "$PSHOME\Modules"
}
$parts = @('toolkit', 'desktop', 'Aogs.exe')

function Test-Instance([string] $path) {
    (Test-Path -LiteralPath (Join-Path $path 'deploy/installer.py') -PathType Leaf) -and
    (Test-Path -LiteralPath (Join-Path $path 'config') -PathType Container)
}

function Find-Instance([string] $path) {
    if (Test-Instance $path) { return $path }
    $child = Join-Path $path 'Aogs'
    if (Test-Instance $child) { return $child }
}

function Assert-RegularPath([string] $path) {
    $item = Get-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue
    if ($item -and ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "升级不支持链接或挂载目录：$path"
    }
}

function Assert-Stopped([string] $path) {
    $prefix = $path.TrimEnd('\') + '\'
    $filter = "Name='Aogs.exe' OR Name='Alasio.exe' OR Name='python.exe' OR Name='pythonw.exe'"
    foreach ($process in (Get-CimInstance Win32_Process -Filter $filter)) {
        $exe = $process.ExecutablePath
        if (($exe -and $exe.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)) -or
            (-not $exe -and $process.Name -in @('Aogs.exe', 'Alasio.exe'))) {
            throw "请先停止任务并退出 Aogs，再重试。检测到 $($process.Name) PID $($process.ProcessId)。"
        }
    }
}

function Get-ArchiveHash([string] $path) {
    $stream = [IO.File]::OpenRead($path)
    $sha = [Security.Cryptography.SHA256]::Create()
    try { [Convert]::ToBase64String($sha.ComputeHash($stream)) }
    finally { $sha.Dispose(); $stream.Dispose() }
}

function Get-FrameworkVersion([string] $path) {
    $runtime = Join-Path $path 'toolkit/Lib/site-packages/alasio/deploy_data'
    $asar = Join-Path $path 'desktop/resources/app.asar'
    if ((Get-ArchiveHash $asar) -cne (Get-ArchiveHash (Join-Path $runtime 'webapp/app.asar'))) {
        throw '桌面资源和框架包不匹配。请重新解压升级包。'
    }
    if (-not (Test-Path -LiteralPath (Join-Path $runtime 'frontend-manifest.pack') -PathType Leaf)) {
        throw '升级包缺少网页资源。'
    }
    $version = & (Join-Path $path 'toolkit/python.exe') -IB -c 'from importlib.metadata import version; import alasio; assert alasio.__version__ == version(alasio.__name__); print(alasio.__version__)'
    if ($LASTEXITCODE -ne 0 -or $version -notmatch '^\d+\.\d+\.\d+') {
        throw '新框架启动检查失败。'
    }
    return $version
}

function Restore-Pending([string] $root, [string] $pending) {
    Assert-RegularPath $pending
    foreach ($folder in @('old', 'new')) { Assert-RegularPath (Join-Path $pending $folder) }
    foreach ($name in $parts) {
        $saved = Join-Path $pending "old/$name"
        if (-not (Test-Path -LiteralPath $saved)) { continue }
        $installed = Join-Path $root $name
        if (Test-Path -LiteralPath $installed) {
            $staged = Join-Path $pending "new/$name"
            if (Test-Path -LiteralPath $staged) { throw "请手动恢复备份：$saved" }
            Move-Item -LiteralPath $installed -Destination $staged
        }
        Move-Item -LiteralPath $saved -Destination $installed
    }
    Remove-Item -LiteralPath $pending -Recurse -Force
}

$lock = $null
try {
    if (-not $Instance) {
        $parent = Split-Path -Parent $PSScriptRoot
        if (-not $parent) { $parent = $PSScriptRoot }
        $nearby = @(@($PSScriptRoot, $parent) + @(
            Get-ChildItem -LiteralPath $parent -Directory -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName
        ) | ForEach-Object { Find-Instance $_ } | Select-Object -Unique)
        if ($nearby.Count -eq 1) {
            $Instance = Read-Host "找到实例 $($nearby[0])，按 Enter 使用它，或输入另一个目录"
            if (-not $Instance) { $Instance = $nearby[0] }
        } else {
            $Instance = Read-Host '请输入本机 Aogs 实例目录，或包含 Aogs 子目录的解压目录'
        }
    }
    if (-not $Instance) { throw '未指定实例目录。' }
    $root = (Get-Item -LiteralPath ($Instance.Trim().Trim('"')) -Force).FullName
    $drive = [IO.Path]::GetPathRoot($root)
    if ($root.StartsWith('\\') -or ([IO.DriveInfo]::new($drive).DriveType -eq 'Network')) {
        throw '请到运行 Aogs 的那台 Windows 电脑上升级。映射盘无法确认远端进程是否已经退出。'
    }
    $found = Find-Instance $root
    if (-not $found) { throw "找不到便携版 Aogs 实例：$root。请选择包含 Aogs.exe 的实例目录。" }
    $root = (Get-Item -LiteralPath $found -Force).FullName
    for ($folder = Get-Item -LiteralPath $root; $folder; $folder = $folder.Parent) {
        Assert-RegularPath $folder.FullName
    }
    foreach ($name in $parts) { Assert-RegularPath (Join-Path $root $name) }
    Assert-Stopped $root

    $work = Join-Path $root '.aogs-framework-upgrade'
    Assert-RegularPath $work
    New-Item -Path $work -ItemType Directory -Force | Out-Null
    $lockPath = Join-Path $work 'lock'
    Assert-RegularPath $lockPath
    $lock = [IO.File]::Open($lockPath, 'OpenOrCreate', 'ReadWrite', 'None')
    $pending = Join-Path $work 'pending'
    if (Test-Path -LiteralPath $pending) {
        Write-Host '正在恢复上一次中断的升级。'
        Restore-Pending $root $pending
    }
    foreach ($file in @('toolkit/python.exe', 'desktop/Alasio.exe', 'Aogs.exe')) {
        if (-not (Test-Path -LiteralPath (Join-Path $root $file) -PathType Leaf)) {
            throw "这不是完整的便携版实例，缺少 $file。"
        }
    }

    $payload = Join-Path $PSScriptRoot 'payload'
    $version = Get-FrameworkVersion $payload
    $backup = Join-Path $work ('backup-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
    Write-Host "正在为 $root 安装 Alasio $version，请保持 Aogs 关闭。"
    try {
        New-Item -Path (Join-Path $pending 'old'), (Join-Path $pending 'new') -ItemType Directory | Out-Null
        foreach ($name in $parts) {
            Copy-Item -LiteralPath (Join-Path $payload $name) -Destination (Join-Path $pending "new/$name") -Recurse -Force
        }
        Assert-Stopped $root
        # Keep the launcher out of the instance until the new runtime passes verification.
        foreach ($name in @('Aogs.exe', 'toolkit', 'desktop')) {
            Move-Item -LiteralPath (Join-Path $root $name) -Destination (Join-Path $pending "old/$name")
        }
        foreach ($name in @('toolkit', 'desktop')) {
            Move-Item -LiteralPath (Join-Path $pending "new/$name") -Destination (Join-Path $root $name)
        }
        if ((Get-FrameworkVersion $root) -ne $version) { throw '安装后的框架版本与升级包不一致。' }
        Move-Item -LiteralPath (Join-Path $pending 'new/Aogs.exe') -Destination (Join-Path $root 'Aogs.exe')
        Move-Item -LiteralPath $pending -Destination $backup
    } catch {
        $upgradeError = $_
        if (Test-Path -LiteralPath $pending) { Restore-Pending $root $pending }
        throw $upgradeError
    }
    Write-Host "升级完成。请重新打开 Aogs.exe。旧运行文件保存在 $backup\old"
} catch {
    Write-Host "升级未完成：$_" -ForegroundColor Red
    exit 1
} finally {
    if ($lock) { $lock.Dispose() }
}
