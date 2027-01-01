param([string]$Python, [switch]$Minimal)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$env:DOTNET_CLI_HOME = Join-Path $PSScriptRoot '.build'
$env:DOTNET_CLI_TELEMETRY_OPTOUT = '1'
$env:DOTNET_GENERATE_ASPNET_CERTIFICATE = 'false'
$env:DOTNET_ADD_GLOBAL_TOOLS_TO_PATH = 'false'
$env:PYTHONUTF8 = '1'
function Invoke-Checked([string]$Program, [string[]]$Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program exited with $LASTEXITCODE" }
}
$repos = @(
    @('mt','hanlele888/weintek-mcp','41297ea765306b82920d85d5bfa3847380ed24db'),
    @('cmt','pcyamzguy12138/weintek-hmi-mcp','322b49d2cc5fb9e9c394af7821270f066e54c3c1')
)
foreach ($repo in $repos) {
    $dir = "vendor/$($repo[0])"
    if (-not (Test-Path -LiteralPath $dir)) {
        Invoke-Checked git @('clone','--no-recurse-submodules',"https://github.com/$($repo[1]).git",$dir)
        Invoke-Checked git @('-C',$dir,'checkout','--detach',$repo[2])
    }
    if ((git -C $dir rev-parse HEAD) -ne $repo[2]) { throw "Unexpected revision: $dir. Existing checkout retained." }
}
$venv = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $venv)) {
    if (-not $Python) {
        $Python = 'python'
    }
    Invoke-Checked $Python @('-m','venv','.venv')
}
Invoke-Checked $venv @('-c','import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)')
$req = if ($Minimal) { 'requirements.txt' } else { 'requirements-vendor.txt' }
$packages = @('-m','pip','install','--disable-pip-version-check','-r',"vendor/cmt/portable_weintek/$req")
if (Test-Path -LiteralPath '.build/optional/complete.txt') {
    $packages += @('--no-index','--find-links','.build/optional')
}
Invoke-Checked $venv $packages
Invoke-Checked $venv @('-m','pip','check')
Invoke-Checked 'dotnet' @('build','mtcodec/MtCodec.csproj','--disable-build-servers','-c','Release','-o','build/mt','--nologo','-p:NuGetAudit=false')
Invoke-Checked $venv @('configure.py')
Invoke-Checked $venv @('-I','-X','utf8','server.py','status')
