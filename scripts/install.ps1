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

function Assert-CleanSource($targetDir) {
  $status = Invoke-CheckedNative git @("-C", $targetDir, "status", "--porcelain", "--untracked-files=no")
  if ($status) { throw "The install has tracked local changes. Save them before updating." }
  $trackedData = Invoke-CheckedNative git @("-C", $targetDir, "ls-files", "--", "providers.toml", "data/")
  if ($trackedData) { throw "The install tracks local provider configuration or data. Save it before updating." }
}

function Apply-Release($targetDir, $stage) {
  $commit = [IO.File]::ReadAllText((Join-Path $stage "commit")).Trim()
  if ($commit -cnotmatch '^[0-9a-f]{40,64}$') { throw "The pending release has an invalid commit." }
  $dist = Join-Path $targetDir "frontend\dist"
  $stagedDist = Join-Path $stage "bundle\dist"
  $backup = Join-Path $stage "previous-dist"
  $previous = git -C $targetDir rev-parse --verify --quiet HEAD
  Assert-CleanSource $targetDir
  if (-not (Test-Path -LiteralPath $stagedDist -PathType Container)) {
    if ($previous -ne $commit -or -not (Test-Path -LiteralPath "$dist\index.html" -PathType Leaf)) {
      throw "The pending release is missing its frontend."
    }
    return
  }
  # A server started during recovery must never see a mismatched bundle.
  if (Test-Path -LiteralPath $dist) {
    if (Test-Path -LiteralPath $backup) { throw "The pending release has two frontend copies." }
    if ((Get-Item -LiteralPath $dist -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) {
      throw "The installed frontend is a symbolic link or junction."
    }
    Move-Item -LiteralPath $dist -Destination $backup
  }
  try {
    Invoke-CheckedNative git @("-C", $targetDir, "checkout", "--detach", "--no-overwrite-ignore", $commit)
  } catch {
    if ((Test-Path -LiteralPath $backup) -and (git -C $targetDir rev-parse --verify --quiet HEAD) -eq $previous) {
      Assert-CleanSource $targetDir
      Move-Item -LiteralPath $backup -Destination $dist
    }
    throw
  }
  Move-Item -LiteralPath $stagedDist -Destination $dist
}

function Test-AppPort {
  $socket = [Net.Sockets.TcpClient]::new()
  try {
    $connection = $socket.BeginConnect([Net.IPAddress]::Loopback, 8000, $null, $null)
    if (-not $connection.AsyncWaitHandle.WaitOne(500)) { return $false }
    $socket.EndConnect($connection)
    return $true
  } catch [Net.Sockets.SocketException] {
    return $false
  } finally {
    $socket.Dispose()
  }
}

function Install-Release($targetDir) {
  if (Test-AppPort) { throw "Stop the app on http://localhost:8000 before updating." }
  New-Item -ItemType Directory -Force -Path $targetDir | Out-Null
  if (-not (Test-Path -LiteralPath "$targetDir\.git")) {
    Invoke-CheckedNative git @("init", $targetDir)
    Invoke-CheckedNative git @("-C", $targetDir, "remote", "add", "origin", "$projectUrl.git")
  }
  $gitDir = Invoke-CheckedNative git @("-C", $targetDir, "rev-parse", "--absolute-git-dir")
  $lock = Join-Path $gitDir "marginalia-install"
  try {
    # Share no access, but keep the lock alive in Git if PowerShell is terminated.
    $lockFile = [IO.File]::Open($lock, [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::Inheritable)
  } catch {
    throw "Another installer holds the installation lock."
  }
  $stage = Join-Path $targetDir ".marginalia-install"
  $journal = Join-Path $stage "commit"
  $stageIsLink = $false
  try {
    $stagingDirectory = Get-Item -LiteralPath $stage -Force -ErrorAction SilentlyContinue
    $stageIsLink = $null -ne $stagingDirectory -and ($stagingDirectory.Attributes -band [IO.FileAttributes]::ReparsePoint)
    if ($stageIsLink) {
      throw "The installation staging directory is a symbolic link or junction."
    }
    if (Test-Path -LiteralPath $journal -PathType Leaf) {
      Say "Recovering the interrupted installation"
      Apply-Release $targetDir $stage
      Remove-Item -LiteralPath $stage -Recurse -Force
      return
    }
    if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force }
    $tag = Get-LatestReleaseTag
    Assert-CleanSource $targetDir
    New-Item -ItemType Directory -Path $stage | Out-Null
    Save-ReleaseFrontend $tag $stage
    Say "Installing source for $tag"
    Invoke-CheckedNative git @(
      "-C", $targetDir, "fetch", "--no-tags", "--depth", "1", "$projectUrl.git", "refs/tags/$tag"
    )
    $commit = Invoke-CheckedNative git @("-C", $targetDir, "rev-parse", "--verify", "FETCH_HEAD^{commit}")
    New-Item -ItemType Directory -Force -Path "$targetDir\frontend" | Out-Null
    $newJournal = Join-Path $stage "commit.new"
    [IO.File]::WriteAllText($newJournal, $commit + "`n")
    Move-Item -LiteralPath $newJournal -Destination $journal
    Apply-Release $targetDir $stage
    Remove-Item -LiteralPath $stage -Recurse -Force
  } finally {
    try {
      if (-not $stageIsLink -and (Test-Path -LiteralPath $stage) -and -not (Test-Path -LiteralPath $journal)) {
        Remove-Item -LiteralPath $stage -Recurse -Force
      }
    } finally {
      $lockFile.Dispose()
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
if (-not $isManagedDir -and (Test-Path -LiteralPath .git) -and (Test-Path -LiteralPath "$dir\.git")) {
  $localGitDir = Invoke-CheckedNative git @("rev-parse", "--absolute-git-dir")
  $managedGitDir = Invoke-CheckedNative git @("-C", $dir, "rev-parse", "--absolute-git-dir")
  $isManagedDir = $localGitDir -eq $managedGitDir
}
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
