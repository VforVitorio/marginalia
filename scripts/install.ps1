# marginalia installer (Windows, PowerShell).
# Installs everything needed and starts the app. No Node required for releases.
#   irm https://raw.githubusercontent.com/VforVitorio/marginalia/main/scripts/install.ps1 | iex
#
$ErrorActionPreference = "Stop"

$projectUrl = "https://github.com/VforVitorio/marginalia"
$releaseApi = "https://api.github.com/repos/VforVitorio/marginalia/releases/latest"
$dir = if ($env:MARGINALIA_DIR) { $env:MARGINALIA_DIR } else { "$HOME\marginalia" }
$dir = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($dir)
function Say($m) { Write-Host "==> $m" -ForegroundColor DarkYellow }

function Invoke-CheckedNative($program, $arguments) {
  & $program @arguments
  if ($LASTEXITCODE -ne 0) { throw "$program exited with code $LASTEXITCODE." }
}

function Get-LatestReleaseTag {
  $release = Invoke-RestMethod -UseBasicParsing -Uri $releaseApi
  if ($release.tag_name -cnotmatch '^v[0-9]+\.[0-9]+\.[0-9]+$') {
    throw "Could not read the latest Marginalia release tag."
  }
  $release.tag_name
}

function Save-ReleaseFrontend($tag, $stage) {
  $archive = Join-Path $stage "frontend-dist.zip"
  $bundle = Join-Path $stage "bundle"
  Say "Downloading the prebuilt frontend for $tag"
  try {
    Invoke-WebRequest -UseBasicParsing -Uri "$projectUrl/releases/download/$tag/frontend-dist.zip" -OutFile $archive
  } catch {
    throw "Could not download the frontend for $tag. Try the installer again when the release asset is available."
  }
  if (-not ("System.IO.Compression.ZipFile" -as [type])) {
    Add-Type -AssemblyName System.IO.Compression.FileSystem
  }
  New-Item -ItemType Directory -Path $bundle | Out-Null
  try {
    [System.IO.Compression.ZipFile]::ExtractToDirectory($archive, $bundle)
  } catch {
    throw "Could not extract the frontend archive for $tag."
  }
  $index = Get-Item -LiteralPath "$bundle\dist\index.html" -ErrorAction SilentlyContinue
  $script = Get-ChildItem -LiteralPath "$bundle\dist\assets" -Filter '*.js' -File -ErrorAction SilentlyContinue |
    Where-Object Length -gt 0 | Select-Object -First 1
  if ($index -isnot [IO.FileInfo] -or -not $index.Length -or -not $script) {
    throw "The frontend archive for $tag is missing the app files."
  }
}

function Install-Release($targetDir) {
  $tag = Get-LatestReleaseTag
  New-Item -ItemType Directory -Force -Path $targetDir | Out-Null
  $lock = Join-Path $targetDir ".marginalia-install.lock"
  $lockFile = [IO.File]::Open($lock, [IO.FileMode]::CreateNew)
  $lockFile.Dispose()
  $stage = Join-Path $targetDir (".marginalia-install." + [guid]::NewGuid())
  $backup = Join-Path $stage "previous-dist"
  $installed = $false
  try {
    New-Item -ItemType Directory -Path $stage | Out-Null
    Save-ReleaseFrontend $tag $stage

    if (-not (Test-Path -LiteralPath "$targetDir\.git")) {
      Invoke-CheckedNative git @("init", $targetDir)
      Invoke-CheckedNative git @("-C", $targetDir, "remote", "add", "origin", "$projectUrl.git")
    }
    $status = Invoke-CheckedNative git @("-C", $targetDir, "status", "--porcelain", "--untracked-files=no")
    if ($status) { throw "The install has tracked local changes. Save them before updating." }
    Say "Installing source for $tag"
    Invoke-CheckedNative git @(
      "-C", $targetDir, "fetch", "--no-tags", "--depth", "1", "$projectUrl.git", "refs/tags/$tag"
    )
    $commit = Invoke-CheckedNative git @("-C", $targetDir, "rev-parse", "--verify", "FETCH_HEAD^{commit}")

    New-Item -ItemType Directory -Force -Path "$targetDir\frontend" | Out-Null
    $dist = Join-Path $targetDir "frontend\dist"
    if (Test-Path -LiteralPath $dist) { Move-Item -LiteralPath $dist -Destination $backup }
    $stagedDist = Join-Path $stage "bundle\dist"
    $published = $false
    try {
      Move-Item -LiteralPath $stagedDist -Destination $dist
      $published = $true
      Invoke-CheckedNative git @("-C", $targetDir, "checkout", "--detach", "--no-overwrite-ignore", $commit)
      $installed = $true
    } catch {
      if ($published) { Move-Item -LiteralPath $dist -Destination $stagedDist }
      if (Test-Path -LiteralPath $backup) { Move-Item -LiteralPath $backup -Destination $dist }
      throw
    }
  } finally {
    if (-not $installed -and (Test-Path -LiteralPath $backup)) {
      Write-Warning "The previous frontend is at $backup."
    } else {
      if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force }
      Remove-Item -LiteralPath $lock
    }
  }
}

# 1. uv (also brings a managed Python via `uv sync`)
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
  Say "Installing uv"
  Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression
  $env:Path = "$HOME\.local\bin;$env:Path"
}

# 2. Reuse a developer checkout or install a published release.
$currentDir = (Get-Location).Path
$isManagedDir = $currentDir.TrimEnd([char[]]'\/') -eq $dir.TrimEnd([char[]]'\/')
if (-not $isManagedDir -and (Test-Path pyproject.toml) -and
    (Select-String -Quiet -Path pyproject.toml -Pattern 'name = "marginalia"')) {
  $dir = $currentDir
  if (-not (Test-Path frontend\dist\index.html -PathType Leaf)) {
    throw "Build the frontend in this checkout with scripts/run.ps1."
  }
} else {
  Install-Release $dir
}
Set-Location -LiteralPath $dir

# 3. Create the config on first install.
if (-not (Test-Path providers.toml)) { Copy-Item providers.example.toml providers.toml }

# 4. Python deps + launch (opens the browser shortly after the server is up)
Say "Installing dependencies (uv manages Python)"
Invoke-CheckedNative uv @("sync")
Say "Starting marginalia on http://localhost:8000"
Start-Job { Start-Sleep 3; Start-Process "http://localhost:8000" } | Out-Null
Invoke-CheckedNative uv @("run", "marginalia")
