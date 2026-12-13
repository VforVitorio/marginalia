"""Exercise the installer entry points with local release source and asset fixtures."""

import argparse
import os
import socket
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from zipfile import ZipFile

PROJECT_URL = "https://github.com/VforVitorio/marginalia"
INSTALLERS = Path(__file__).resolve().parent

BASH_STUBS = """
curl() {
  case "$*" in
    *'https://github.com/VforVitorio/marginalia/releases/latest')
      printf '%s' 'https://github.com/VforVitorio/marginalia/releases/tag/v1.4.0' ;;
    '-fsSL https://github.com/VforVitorio/marginalia/releases/download/v1.4.0/frontend-dist.zip -o '*)
      printf '%s\\n' "$2" >> "$FIXTURE_DOWNLOADS"
      cp -- "$FIXTURE_ASSET" "$4" ;;
    *) return 1 ;;
  esac
}
uv() {
  if [[ "${1:-} ${2:-}" == 'run --no-project' ]]; then
    shift 4
    "$FIXTURE_PYTHON" "$@"
  else
    printf '%s\\n' "$*" >> "$FIXTURE_CALLS"
  fi
}
git() {
  if [[ "$FIXTURE_ABORT" == before-checkout && "$1" == checkout ]]; then kill -KILL "$$"; fi
  command git "$@"
}
mv() {
  command mv "$@" || return
  if [[ "$FIXTURE_ABORT" == after-publish && "$2" == */bundle/dist ]]; then kill -KILL "$$"; fi
}
export -f curl git mv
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
  Add-Content -LiteralPath $env:FIXTURE_DOWNLOADS -Value $Uri
  Copy-Item -LiteralPath $env:FIXTURE_ASSET -Destination $OutFile
}
function git {
  if ($env:FIXTURE_ABORT -eq 'before-checkout' -and $args -contains 'checkout') {
    Stop-Process -Id $PID -Force
  }
  git.exe @args
}
function Move-Item($LiteralPath, $Destination) {
  Microsoft.PowerShell.Management\\Move-Item -LiteralPath $LiteralPath -Destination $Destination
  if ($env:FIXTURE_ABORT -eq 'after-publish' -and $LiteralPath -like '*\\bundle\\dist') {
    Stop-Process -Id $PID -Force
  }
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


def run_installer(command, wrapper, cwd, target, asset, env, abort=""):
    """Run the selected script with HTTP and app startup replaced by fixture stubs."""
    calls = wrapper.parent / "uv-calls"
    calls.unlink(missing_ok=True)
    downloads = wrapper.parent / "asset-downloads"
    downloads.unlink(missing_ok=True)
    installer_env = {
        **env,
        "MARGINALIA_DIR": target.as_posix(),
        "FIXTURE_ASSET": asset.as_posix(),
        "FIXTURE_CALLS": calls.as_posix(),
        "FIXTURE_DOWNLOADS": downloads.as_posix(),
        "FIXTURE_ABORT": abort,
        "FIXTURE_PYTHON": Path(sys.executable).as_posix(),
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


def verify_busy_port(command, wrapper, target, asset, env):
    """Ensure a silent TCP listener blocks checkout and app startup."""
    completed = Event()
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener, ThreadPoolExecutor(1) as executor:
        if os.name == "nt":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        listener.bind(("127.0.0.1", 8000))
        listener.listen()
        listener.settimeout(5)

        def hold_connection():
            connection, _ = listener.accept()
            with connection:
                completed.wait(35)
                connection.settimeout(1)
                return connection.recv(1)

        probe = executor.submit(hold_connection)
        try:
            status, calls = run_installer(command, wrapper, target, target, asset, env)
        finally:
            completed.set()
        assert probe.result() == b""
    assert status != 0 and not calls
    assert not (wrapper.parent / "asset-downloads").exists()
    assert git(target, env, "rev-parse", "HEAD") == git(target, env, "rev-parse", "v1.3.0")
    assert (target / "backend-version").read_bytes() == b"1.3.0"
    assert (target / "frontend/dist/index.html").read_bytes() == b"old interface"
    assert (target / "frontend/dist/assets/v1.3.js").read_bytes() == b"old asset"
    assert (target / "providers.toml").read_bytes() == b'provider = "local-fixture"\n'
    assert (target / "data/preserved.txt").read_bytes() == b"mock runtime data"
    assert not list(target.glob(".marginalia-install*"))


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

    asset = workspace / "frontend-dist.zip"
    with ZipFile(asset, "w") as archive:
        archive.writestr("dist/index.html", '<script src="/assets/v1.4.js"></script>')
        archive.writestr("dist/assets/v1.4.js", "new interface")
    verify_busy_port(command, wrapper, target, asset, env)

    invalid = workspace / "invalid.zip"
    with ZipFile(invalid, "w") as archive:
        archive.writestr("dist/index.html", "asset missing")
    corrupt = workspace / "corrupt.zip"
    corrupt.write_bytes(b"not a ZIP archive")
    for bad_asset in (workspace / "missing.zip", corrupt, invalid):
        status, calls = run_installer(command, wrapper, target, target, bad_asset, env)
        assert status != 0 and not calls
        assert git(target, env, "rev-parse", "HEAD") == git(source, env, "rev-parse", "v1.3.0")
        assert (dist / "index.html").read_bytes() == b"old interface"
        assert stale.read_bytes() == b"old asset"

    for interruption in ("before-checkout", "after-publish"):
        status, calls = run_installer(command, wrapper, target, target, asset, env, interruption)
        assert status != 0 and not calls
        assert (target / ".marginalia-install" / "commit").is_file()
        if interruption == "before-checkout":
            backend = target / "backend-version"
            assert backend.read_bytes() == b"1.3.0"
            assert not dist.exists()
            backend.write_bytes(b"local tracked edit")
            status, calls = run_installer(command, wrapper, target, target, invalid, env)
            assert status != 0 and not calls
            assert backend.read_bytes() == b"local tracked edit"
            assert not dist.exists()
            backend.write_bytes(b"1.3.0")
        else:
            assert (target / "backend-version").read_bytes() == b"1.4.0"
            assert (dist / "assets" / "v1.4.js").read_bytes() == b"new interface"
        status, calls = run_installer(command, wrapper, target, target, invalid, env)
        assert status == 0 and calls == ["sync", "run marginalia"]
        assert (target / "backend-version").read_bytes() == b"1.4.0"
        assert (dist / "assets" / "v1.4.js").read_bytes() == b"new interface"
        assert (target / "providers.toml").read_bytes() == b'provider = "local-fixture"\n'
        assert (target / "data" / "preserved.txt").read_bytes() == b"mock runtime data"
        assert not stale.exists()
        assert not list(target.glob(".marginalia-install*"))
        git(target, env, "checkout", "-B", "main", "v1.3.0")
        (dist / "assets" / "v1.4.js").unlink()
        stale.write_bytes(b"old asset")
        (dist / "index.html").write_bytes(b"old interface")

    if shell == "powershell" and os.name == "nt":
        junction = workspace / "managed alias"
        subprocess.run(
            [
                executable,
                "-NoProfile",
                "-Command",
                "New-Item -ItemType Junction -Path $env:FIXTURE_ALIAS -Target $env:FIXTURE_TARGET | Out-Null",
            ],
            env={**env, "FIXTURE_ALIAS": str(junction), "FIXTURE_TARGET": str(target)},
            check=True,
        )
        status, calls = run_installer(command, wrapper, target, junction, asset, env)
        assert status == 0 and calls == ["sync", "run marginalia"]
        assert (target / "backend-version").read_bytes() == b"1.4.0"
        assert not stale.exists()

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
