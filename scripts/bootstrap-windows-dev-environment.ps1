[CmdletBinding()]
param(
    [ValidateSet('Check', 'Install')]
    [string]$Mode = 'Check',
    [string]$EnvironmentRoot = $(
        if ($env:DEV_ENV_ROOT) { $env:DEV_ENV_ROOT } else { 'D:\Environment' }
    )
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$registeredPath = @(
    [Environment]::GetEnvironmentVariable('Path', 'User'),
    [Environment]::GetEnvironmentVariable('Path', 'Machine')
) | Where-Object { $_ }
if ($registeredPath) {
    $env:Path = $registeredPath -join ';'
}

$ToolVersions = [ordered]@{
    bun = '1.3.14'
    jq = '1.8.2'
    just = '1.57.0'
    python = '3.12.10'
    codex = '0.147.0'
}

function Get-NormalizedPathEntry {
    param([Parameter(Mandatory)][string]$Path)
    return [System.IO.Path]::GetFullPath($Path).TrimEnd('\')
}

function Add-UserPathEntry {
    param([Parameter(Mandatory)][string]$Path)

    $normalized = Get-NormalizedPathEntry $Path
    $entries = @([Environment]::GetEnvironmentVariable('Path', 'User') -split ';' |
        Where-Object { $_ } |
        ForEach-Object { Get-NormalizedPathEntry $_ })
    if ($entries -notcontains $normalized) {
        $entries = @($normalized) + $entries
        [Environment]::SetEnvironmentVariable('Path', ($entries -join ';'), 'User')
    }

    $processEntries = @($env:Path -split ';' | Where-Object { $_ })
    if (@($processEntries | ForEach-Object { Get-NormalizedPathEntry $_ }) -notcontains $normalized) {
        $env:Path = "$normalized;$env:Path"
    }
}

function Remove-UserPathEntry {
    param([Parameter(Mandatory)][string]$Path)

    $normalized = Get-NormalizedPathEntry $Path
    $entries = @([Environment]::GetEnvironmentVariable('Path', 'User') -split ';' |
        Where-Object { $_ } |
        Where-Object { (Get-NormalizedPathEntry $_) -ne $normalized })
    [Environment]::SetEnvironmentVariable('Path', ($entries -join ';'), 'User')
    $env:Path = (@($env:Path -split ';' |
        Where-Object { $_ } |
        Where-Object { (Get-NormalizedPathEntry $_) -ne $normalized }) -join ';')
}

function Set-UserEnvironmentValue {
    param(
        [Parameter(Mandatory)][string]$Name,
        [Parameter(Mandatory)][string]$Value
    )
    if ([Environment]::GetEnvironmentVariable($Name, 'User') -ne $Value) {
        [Environment]::SetEnvironmentVariable($Name, $Value, 'User')
    }
    Set-Item -Path "Env:$Name" -Value $Value
}

function Get-VerifiedDownload {
    param(
        [Parameter(Mandatory)][string]$Uri,
        [Parameter(Mandatory)][string]$Destination,
        [Parameter(Mandatory)][string]$ExpectedHash,
        [ValidateSet('SHA256', 'MD5')][string]$Algorithm = 'SHA256'
    )

    if (-not (Test-Path -LiteralPath $Destination -PathType Leaf)) {
        Invoke-WebRequest -UseBasicParsing -Uri $Uri -OutFile $Destination
    }
    $actual = (Get-FileHash -LiteralPath $Destination -Algorithm $Algorithm).Hash
    if ($actual -ne $ExpectedHash) {
        throw "Checksum mismatch for $Destination ($actual != $ExpectedHash)."
    }
}

function Set-CurrentJunction {
    param(
        [Parameter(Mandatory)][string]$CurrentPath,
        [Parameter(Mandatory)][string]$TargetPath
    )

    if (Test-Path -LiteralPath $CurrentPath) {
        $item = Get-Item -LiteralPath $CurrentPath -Force
        $resolvedTarget = @($item.Target)[0]
        if ($item.LinkType -eq 'Junction' -and
            (Get-NormalizedPathEntry $resolvedTarget) -eq (Get-NormalizedPathEntry $TargetPath)) {
            return
        }
        if ($item.LinkType -ne 'Junction') {
            throw "Refusing to replace non-junction path $CurrentPath."
        }
        Remove-Item -LiteralPath $CurrentPath -Force
    }
    New-Item -ItemType Junction -Path $CurrentPath -Target $TargetPath | Out-Null
}

function Write-ToolManifest {
    param(
        [Parameter(Mandatory)][string]$Name,
        [Parameter(Mandatory)][string]$Version,
        [Parameter(Mandatory)][string]$SourceUri,
        [Parameter(Mandatory)][string]$Hash,
        [Parameter(Mandatory)][string]$InstallPath
    )

    $manifest = [ordered]@{
        name = $Name
        version = $Version
        sourceUri = $SourceUri
        sha256 = $Hash
        installPath = $InstallPath
        installedAtUtc = [DateTime]::UtcNow.ToString('o')
    }
    $manifestPath = Join-Path $EnvironmentRoot "manifests\$Name.json"
    $manifest | ConvertTo-Json | Set-Content -LiteralPath $manifestPath -Encoding utf8
}

function Install-ZipTool {
    param(
        [Parameter(Mandatory)][string]$Name,
        [Parameter(Mandatory)][string]$Version,
        [Parameter(Mandatory)][string]$Uri,
        [Parameter(Mandatory)][string]$Sha256,
        [Parameter(Mandatory)][string]$ExecutableRelativePath
    )

    $archive = Join-Path $EnvironmentRoot "downloads\$Name-$Version.zip"
    $versionRoot = Join-Path $EnvironmentRoot "$Name\versions\$Version"
    $current = Join-Path $EnvironmentRoot "$Name\current"
    if (-not (Test-Path -LiteralPath (Join-Path $versionRoot $ExecutableRelativePath) -PathType Leaf)) {
        Get-VerifiedDownload -Uri $Uri -Destination $archive -ExpectedHash $Sha256
        New-Item -ItemType Directory -Force -Path $versionRoot | Out-Null
        Expand-Archive -LiteralPath $archive -DestinationPath $versionRoot -Force
    }
    Set-CurrentJunction -CurrentPath $current -TargetPath $versionRoot
    $executableDirectory = Split-Path -Parent (Join-Path $current $ExecutableRelativePath)
    Add-UserPathEntry $executableDirectory
    Write-ToolManifest -Name $Name -Version $Version -SourceUri $Uri -Hash $Sha256 -InstallPath $versionRoot
}

function Install-Jq {
    $version = $ToolVersions.jq
    $uri = "https://github.com/jqlang/jq/releases/download/jq-$version/jq-windows-amd64.exe"
    $sha256 = 'a6fc67fedaf9128a3309a1e2ebb8b986aeccf70122ee46d2cb4849e423f0c627'
    $versionRoot = Join-Path $EnvironmentRoot "jq\versions\$version"
    $destination = Join-Path $versionRoot 'jq.exe'
    New-Item -ItemType Directory -Force -Path $versionRoot | Out-Null
    Get-VerifiedDownload -Uri $uri -Destination $destination -ExpectedHash $sha256
    Set-CurrentJunction -CurrentPath (Join-Path $EnvironmentRoot 'jq\current') -TargetPath $versionRoot
    Add-UserPathEntry (Join-Path $EnvironmentRoot 'jq\current')
    Write-ToolManifest -Name 'jq' -Version $version -SourceUri $uri -Hash $sha256 -InstallPath $versionRoot
}

function Install-Python {
    $version = $ToolVersions.python
    $uri = "https://www.python.org/ftp/python/$version/python-$version-amd64.exe"
    $expectedMd5 = '5eddb0b6f12c852725de071ae681dde4'
    $installer = Join-Path $EnvironmentRoot "downloads\python-$version-amd64.exe"
    $versionRoot = Join-Path $EnvironmentRoot "python\versions\$version"
    $python = Join-Path $versionRoot 'python.exe'
    if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
        Get-VerifiedDownload -Uri $uri -Destination $installer -ExpectedHash $expectedMd5 -Algorithm MD5
        $process = Start-Process -FilePath $installer -ArgumentList @(
            '/quiet', 'InstallAllUsers=0', 'Include_launcher=0', 'Include_pip=1',
            'Include_test=0', 'PrependPath=0', "TargetDir=$versionRoot"
        ) -Wait -PassThru
        if ($process.ExitCode -ne 0) {
            throw "Python installer failed with exit code $($process.ExitCode)."
        }
    }
    Set-CurrentJunction -CurrentPath (Join-Path $EnvironmentRoot 'python\current') -TargetPath $versionRoot
    Add-UserPathEntry (Join-Path $EnvironmentRoot 'python\current')
    Add-UserPathEntry (Join-Path $EnvironmentRoot 'python\current\Scripts')
    $sha256 = (Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash
    Write-ToolManifest -Name 'python' -Version $version -SourceUri $uri -Hash $sha256 -InstallPath $versionRoot
}

function Install-CodexCli {
    $version = $ToolVersions.codex
    $prefix = Join-Path $EnvironmentRoot 'node\global'
    $npm = Join-Path $EnvironmentRoot 'node\current\npm.cmd'
    $codex = Join-Path $prefix 'codex.cmd'
    if (-not (Test-Path -LiteralPath $npm -PathType Leaf)) {
        throw "Managed Node npm entrypoint is missing: $npm"
    }
    $installedVersion = if (Test-Path -LiteralPath $codex -PathType Leaf) {
        (& $codex --version 2>$null | Select-Object -First 1) -replace '^codex-cli\s+', ''
    }
    else {
        $null
    }
    if ($installedVersion -ne $version) {
        & $npm install --global "@openai/codex@$version" --prefix $prefix --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) {
            throw "Codex CLI npm install failed with exit code $LASTEXITCODE."
        }
    }
    Add-UserPathEntry $prefix
    Set-UserEnvironmentValue -Name 'NPM_CONFIG_PREFIX' -Value $prefix
    $packageRoot = Join-Path $prefix 'node_modules\@openai\codex'
    $nativeBinary = Get-ChildItem -LiteralPath $packageRoot -Filter 'codex.exe' -File -Recurse |
        Select-Object -First 1
    if (-not $nativeBinary) {
        throw "Installed Codex CLI native binary was not found under $packageRoot."
    }
    $sha256 = (Get-FileHash -LiteralPath $nativeBinary.FullName -Algorithm SHA256).Hash
    Write-ToolManifest -Name 'codex' -Version $version `
        -SourceUri 'https://registry.npmjs.org/@openai/codex' `
        -Hash $sha256 -InstallPath $packageRoot
}

function Install-RequiredTools {
    Write-Output "environment-root`t$EnvironmentRoot"
    New-Item -ItemType Directory -Force -Path $EnvironmentRoot | Out-Null
    foreach ($directory in 'downloads', 'manifests') {
        New-Item -ItemType Directory -Force -Path (Join-Path $EnvironmentRoot $directory) | Out-Null
    }

    Set-UserEnvironmentValue -Name 'DEV_ENV_ROOT' -Value $EnvironmentRoot
    Add-UserPathEntry (Join-Path $EnvironmentRoot 'bin')
    Add-UserPathEntry (Join-Path $EnvironmentRoot 'node\current')

    $persistentVariables = [ordered]@{
        GOROOT = (Join-Path $EnvironmentRoot 'go\current')
        GOPATH = (Join-Path $EnvironmentRoot 'go\workspace')
        DART_SDK = (Join-Path $EnvironmentRoot 'dart\current')
        PUB_CACHE = (Join-Path $EnvironmentRoot 'dart\pub-cache')
        FLUTTER_ROOT = (Join-Path $EnvironmentRoot 'flutter\current')
        FVM_CACHE_PATH = (Join-Path $EnvironmentRoot 'flutter')
        CARGO_HOME = (Join-Path $EnvironmentRoot 'rust\cargo')
        RUSTUP_HOME = (Join-Path $EnvironmentRoot 'rust\rustup')
        POWERSHELL_HOME = (Join-Path $EnvironmentRoot 'powershell\current')
    }
    foreach ($entry in $persistentVariables.GetEnumerator()) {
        Set-UserEnvironmentValue -Name $entry.Key -Value $entry.Value
    }

    Write-Output 'installing`tBun'
    Install-ZipTool -Name 'bun' -Version $ToolVersions.bun `
        -Uri 'https://github.com/oven-sh/bun/releases/download/bun-v1.3.14/bun-windows-x64.zip' `
        -Sha256 '0a0620930b6675d7ba440e81f4e0e00d3cfbe096c4b140d3fff02205e9e18922' `
        -ExecutableRelativePath 'bun-windows-x64\bun.exe'
    $bunInstall = Join-Path $EnvironmentRoot 'bun\current\bun-windows-x64'
    Set-UserEnvironmentValue -Name 'BUN_INSTALL' -Value $bunInstall

    Write-Output 'installing`tJust'
    Install-ZipTool -Name 'just' -Version $ToolVersions.just `
        -Uri 'https://github.com/casey/just/releases/download/1.57.0/just-1.57.0-x86_64-pc-windows-msvc.zip' `
        -Sha256 '4c7391d17cb1d17b758b52004ee6411372b8a13ff37c3c9b9031625cb6026e09' `
        -ExecutableRelativePath 'just.exe'

    Write-Output 'installing`tjq'
    Install-Jq
    Write-Output 'installing`tPython'
    Install-Python
    Write-Output 'installing`tCodex CLI'
    Install-CodexCli
    Write-Output 'installing`tcomplete'
}

function Test-RequiredTools {
    $checks = [ordered]@{
        bun = @('--version')
        jq = @('--version')
        just = @('--version')
        python = @('--version')
        pwsh = @('--version')
        go = @('version')
        node = @('--version')
        git = @('--version')
        docker = @('--version')
        code = @('--version')
        dlv = @('version')
        codex = @('--version')
        rg = @('--version')
    }
    $missing = @()
    foreach ($name in $checks.Keys) {
        $command = Get-Command $name -ErrorAction SilentlyContinue | Select-Object -First 1
        if (-not $command) {
            Write-Output "$name`tMISSING"
            $missing += $name
            continue
        }
        $global:LASTEXITCODE = 0
        $allOutput = @(& $command.Source @($checks[$name]) 2>&1)
        $exitCode = $LASTEXITCODE
        $output = $allOutput | Select-Object -First 1
        if ($exitCode -ne 0) {
            Write-Output "$name`tBROKEN`t$($command.Source)"
            $missing += $name
            continue
        }
        Write-Output "$name`tOK`t$output"
    }
    if ($missing.Count -gt 0) {
        throw "Missing or broken Windows development tools: $($missing -join ', ')."
    }
    docker compose version | Select-Object -First 1
    if ($LASTEXITCODE -ne 0) {
        throw 'Docker Compose is missing or broken on Windows.'
    }
}

if ($Mode -eq 'Install') {
    Install-RequiredTools
}
Test-RequiredTools
