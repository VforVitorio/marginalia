"""Exercise the installer entry points with local release source and asset fixtures."""

import argparse
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

PROJECT_URL = "https://github.com/VforVitorio/marginalia"
INSTALLERS = Path(__file__).resolve().parent

BASH_STUBS = """
curl() {
  case "$*" in
    *'https://github.com/VforVitorio/marginalia/releases/latest')
      printf '%s' 'https://github.com/VforVitorio/marginalia/releases/tag/v1.4.0' ;;
    '-fsSL https://github.com/VforVitorio/marginalia/releases/download/v1.4.0/frontend-dist.zip -o '*)
      cp -- "$FIXTURE_ASSET" "$4" ;;
    *) return 1 ;;
  esac
}
uv() { printf '%s\\n' "$*" >> "$FIXTURE_CALLS"; }
sleep() { :; }
xdg-open() { :; }
"""

POWERSHELL_STUBS = """
function Invoke-RestMethod([switch]$UseBasicParsing, $Uri) {
  if ($Uri -ne 'https://api.github.com/repos/VforVitorio/marginalia/releases/latest') {
    throw "Unexpected release lookup $Uri"
  }
  @{ tag_name = 'v1.4.0' }
}
function Invoke-WebRequest([switch]$UseBasicParsing, $Uri, $OutFile) {
  if ($Uri -ne 'https://github.com/VforVitorio/marginalia/releases/download/v1.4.0/frontend-dist.zip') {
    throw "Unexpected asset url $Uri"
  }
  Copy-Item -LiteralPath $env:FIXTURE_ASSET -Destination $OutFile
}
function uv {
  Add-Content -LiteralPath $env:FIXTURE_CALLS -Value ($args -join ' ')
  $global:LASTEXITCODE = 0
}
function Start-Job($ScriptBlock) {}
"""


def git(directory, env, *arguments):
    """Run Git against the fixture with isolated configuration."""
    return subprocess.check_output(["git", "-C", directory, *arguments], env=env, text=True).strip()


def make_release_source(source, env):
    """Create two releases and advance main beyond the latest tag."""
    source.mkdir()
    git(source, env, "init", "-b", "main")
    git(source, env, "config", "user.name", "Fixture")
    git(source, env, "config", "user.email", "fixture@example.invalid")
    (source / "pyproject.toml").write_text('[project]\nname = "marginalia"\n', encoding="utf-8")
    (source / "providers.example.toml").write_text('provider = "default"\n', encoding="utf-8")
    (source / ".gitignore").write_text("providers.toml\ndata/\nfrontend/dist/\n", encoding="utf-8")
    for version in ("1.3.0", "1.4.0", "unreleased"):
        (source / "backend-version").write_text(version, encoding="utf-8")
        git(source, env, "add", ".")
        git(source, env, "commit", "-m", version)
        if version != "unreleased":
            git(source, env, "tag", f"v{version}")


def run_installer(command, wrapper, cwd, target, asset, env):
    """Run the selected script with HTTP and app startup replaced by fixture stubs."""
    calls = wrapper.parent / "uv-calls"
    calls.unlink(missing_ok=True)
    installer_env = {
        **env,
        "MARGINALIA_DIR": target.as_posix(),
        "FIXTURE_ASSET": asset.as_posix(),
        "FIXTURE_CALLS": calls.as_posix(),
    }
    result = subprocess.run(
        [*command, wrapper.as_posix()],
        cwd=cwd,
        env=installer_env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    log = result.stdout + result.stderr
    print(log, end="")
    return result.returncode, calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []


def verify_upgrade(workspace, shell, executable):
    """Check failure, upgrade, rerun, clean install and local checkout behavior."""
    source = workspace / "source"
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=str(workspace / "gitconfig"), GIT_CONFIG_NOSYSTEM="1")
    make_release_source(source, env)
    env.update(
        GIT_CONFIG_COUNT="1",
        GIT_CONFIG_KEY_0=f"url.{source.as_uri()}.insteadOf",
        GIT_CONFIG_VALUE_0=f"{PROJECT_URL}.git",
    )

    target = workspace / "managed install"
    git(workspace, env, "clone", "--no-checkout", source.as_uri(), str(target))
    git(target, env, "checkout", "-B", "main", "v1.3.0")
    dist = target / "frontend" / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("old interface", encoding="utf-8")
    stale = dist / "assets" / "v1.3.js"
    stale.write_text("old asset", encoding="utf-8")
    (target / "providers.toml").write_bytes(b'provider = "local-fixture"\n')
    (target / "data").mkdir()
    (target / "data" / "preserved.txt").write_bytes(b"mock runtime data")

    if shell == "bash":
        command = [executable]
        suffix, stubs = "sh", BASH_STUBS
    else:
        command = [executable, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]
        suffix, stubs = "ps1", POWERSHELL_STUBS
    wrapper = workspace / f"fixture-installer.{suffix}"
    installer = INSTALLERS / f"install.{suffix}"
    wrapper.write_bytes((stubs + installer.read_text(encoding="utf-8")).encode("utf-8"))

    invalid = workspace / "invalid.zip"
    with ZipFile(invalid, "w") as archive:
        archive.writestr("dist/index.html", "asset missing")
    corrupt = workspace / "corrupt.zip"
    corrupt.write_bytes(b"not a ZIP archive")
    for asset in (workspace / "missing.zip", corrupt, invalid):
        status, calls = run_installer(command, wrapper, target, target, asset, env)
        assert status != 0 and not calls
        assert git(target, env, "rev-parse", "HEAD") == git(source, env, "rev-parse", "v1.3.0")
        assert (dist / "index.html").read_bytes() == b"old interface"
        assert stale.read_bytes() == b"old asset"

    asset = workspace / "frontend-dist.zip"
    with ZipFile(asset, "w") as archive:
        archive.writestr("dist/index.html", '<script src="/assets/v1.4.js"></script>')
        archive.writestr("dist/assets/v1.4.js", "new interface")
    for cwd in (target, workspace):
        status, calls = run_installer(command, wrapper, cwd, target, asset, env)
        assert status == 0 and calls == ["sync", "run marginalia"]
        assert git(target, env, "rev-parse", "HEAD") == git(source, env, "rev-parse", "v1.4.0")
        assert (target / "backend-version").read_bytes() == b"1.4.0"
        assert (dist / "assets" / "v1.4.js").read_bytes() == b"new interface"
        assert (target / "providers.toml").read_bytes() == b'provider = "local-fixture"\n'
        assert (target / "data" / "preserved.txt").read_bytes() == b"mock runtime data"
        assert not stale.exists()
        assert not list(target.glob(".marginalia-install*"))
        stale.write_bytes(b"old asset")

    clean = workspace / "clean install"
    status, calls = run_installer(command, wrapper, workspace, clean, asset, env)
    assert status == 0 and calls == ["sync", "run marginalia"]
    assert (clean / "backend-version").read_bytes() == b"1.4.0"
    assert (clean / "providers.toml").is_file()
    assert (clean / "frontend" / "dist" / "assets" / "v1.4.js").is_file()

    local_index = source / "frontend" / "dist" / "index.html"
    local_index.parent.mkdir(parents=True)
    local_index.write_bytes(b"local build")
    status, calls = run_installer(command, wrapper, source, target, invalid, env)
    assert status == 0 and calls == ["sync", "run marginalia"]
    assert (source / "backend-version").read_bytes() == b"unreleased"
    assert local_index.read_bytes() == b"local build"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shell", choices=("bash", "powershell"))
    parser.add_argument("executable", help="Path or command name for Bash or PowerShell")
    options = parser.parse_args()
    with TemporaryDirectory(prefix="marginalia-upgrade-") as temporary:
        verify_upgrade(Path(temporary), options.shell, options.executable)
