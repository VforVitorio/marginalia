#!/usr/bin/env bash
# marginalia installer (macOS / Linux).
# Installs everything needed and starts the app. No Node required for releases.
#   curl -fsSL https://raw.githubusercontent.com/VforVitorio/marginalia/main/scripts/install.sh | bash
#
set -euo pipefail

PROJECT_URL="https://github.com/VforVitorio/marginalia"
DIR="${MARGINALIA_DIR:-$HOME/marginalia}"

say() { printf "\033[1;38;5;173m==>\033[0m %s\n" "$1"; }
fail() { printf '%s\n' "$1" >&2; exit 1; }

latest_release_tag() {
  local release_url tag
  release_url=$(curl -fsSLI -o /dev/null -w '%{url_effective}' "$PROJECT_URL/releases/latest") ||
    fail "Could not find the latest Marginalia release."
  tag=${release_url#"$PROJECT_URL/releases/tag/"}
  [[ "$tag" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "Could not read the latest Marginalia release tag."
  printf '%s\n' "$tag"
}

stage_frontend() {
  local tag=$1 stage=$2 script
  local archive="$stage/frontend-dist.zip"
  say "Downloading the prebuilt frontend for $tag"
  curl -fsSL "$PROJECT_URL/releases/download/$tag/frontend-dist.zip" -o "$archive" ||
    fail "Could not download the frontend for $tag. Try the installer again when the release asset is available."
  unzip -q "$archive" -d "$stage/bundle" || fail "Could not extract the frontend archive for $tag."
  if [[ -s "$stage/bundle/dist/index.html" ]]; then
    for script in "$stage"/bundle/dist/assets/*.js; do
      [[ -f "$script" && -s "$script" ]] && return
    done
  fi
  fail "The frontend archive for $tag is missing the app files."
}

require_clean_source() {
  local status tracked_data
  status=$(git status --porcelain --untracked-files=no)
  [[ -z "$status" ]] || fail "The install has tracked local changes. Save them before updating."
  tracked_data=$(git ls-files -- providers.toml data/)
  [[ -z "$tracked_data" ]] || fail "The install tracks local provider configuration or data. Save it before updating."
}

apply_release() {
  local stage=$1 commit previous staged_dist dist backup
  IFS= read -r commit < "$stage/commit"
  [[ "$commit" =~ ^[0-9a-f]{40,64}$ ]] || fail "The pending release has an invalid commit."
  staged_dist="$stage/bundle/dist"
  dist="$PWD/frontend/dist"
  backup="$stage/previous-dist"
  previous=$(git rev-parse --verify HEAD 2>/dev/null || true)
  require_clean_source
  if [[ ! -d "$staged_dist" ]]; then
    [[ "$previous" == "$commit" && -f "$dist/index.html" ]] || fail "The pending release is missing its frontend."
    return
  fi
  # A server started during recovery must never see a mismatched bundle.
  if [[ -e "$dist" || -L "$dist" ]]; then
    [[ ! -e "$backup" && ! -L "$backup" ]] || fail "The pending release has two frontend copies."
    mv -- "$dist" "$backup"
  fi
  if ! git checkout --detach --no-overwrite-ignore "$commit"; then
    if [[ -e "$backup" || -L "$backup" ]]; then
      if [[ "$(git rev-parse --verify HEAD 2>/dev/null || true)" == "$previous" ]]; then
        require_clean_source
        mv -- "$backup" "$dist"
      fi
    fi
    fail "Could not check out the pending release."
  fi
  mv -- "$staged_dist" "$dist"
}

install_locked_release() {
  local stage="$PWD/.marginalia-install" tag commit
  [[ ! -L "$stage" ]] || fail "The installation staging directory is a symbolic link."
  if [[ -f "$stage/commit" ]]; then
    say "Recovering the interrupted installation"
    apply_release "$stage"
    rm -rf -- "$stage"
    return
  fi
  rm -rf -- "$stage"
  trap 'if [[ ! -f "$PWD/.marginalia-install/commit" ]]; then rm -rf -- "$PWD/.marginalia-install"; fi' EXIT
  tag=$(latest_release_tag)
  require_clean_source
  mkdir -- "$stage"
  stage_frontend "$tag" "$stage"
  say "Installing source for $tag"
  git fetch --no-tags --depth 1 "$PROJECT_URL.git" "refs/tags/$tag"
  commit=$(git rev-parse --verify 'FETCH_HEAD^{commit}')
  mkdir -p frontend
  printf '%s\n' "$commit" > "$stage/commit.new"
  mv -- "$stage/commit.new" "$stage/commit"
  apply_release "$stage"
  rm -rf -- "$stage"
}

install_release() (
  local command
  export PROJECT_URL
  command=$'set -euo pipefail\n'$(declare -f say fail latest_release_tag stage_frontend require_clean_source apply_release install_locked_release)$'\ninstall_locked_release'
  # Check the app port and hold a process-owned lock during replacement.
  uv run --no-project -- python -c '
import os
import socket
import subprocess
import sys

try:
    with socket.create_connection(("127.0.0.1", 8000), timeout=0.5):
        sys.exit("Stop the app on http://localhost:8000 before updating.")
except OSError:
    pass

target, bash, command = sys.argv[1:]
os.makedirs(target, exist_ok=True)
if not os.path.lexists(os.path.join(target, ".git")):
    subprocess.check_call(["git", "init"], cwd=target)
    origin = os.environ["PROJECT_URL"] + ".git"
    subprocess.check_call(["git", "remote", "add", "origin", origin], cwd=target)
git_dir = subprocess.check_output(["git", "rev-parse", "--absolute-git-dir"], cwd=target, text=True).strip()
lock_path = os.path.join(git_dir, "marginalia-install")

def open_install_lock(path):
    if os.name != "nt":
        return open(path, "a+b")

    from ctypes import WinDLL, WinError, get_last_error, wintypes
    from msvcrt import open_osfhandle

    create_file = WinDLL("kernel32", use_last_error=True).CreateFileW
    create_file.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                            wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create_file.restype = wintypes.HANDLE
    generic_read_write = 0xC0000000
    no_sharing = 0
    open_always = 4
    normal_file = 0x80
    handle = create_file(path, generic_read_write, no_sharing, None, open_always, normal_file, None)
    if handle == wintypes.HANDLE(-1).value:
        raise WinError(get_last_error())
    return os.fdopen(open_osfhandle(handle, os.O_RDWR | os.O_BINARY), "r+b")

try:
    with open_install_lock(lock_path) as lock:
        if os.name != "nt":
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        # The child and its commands keep the lock open even if Python is killed.
        status = subprocess.call([bash, "-c", command], cwd=target, stdin=lock)
except OSError:
    sys.exit("Could not acquire the installation lock or start the installer. Another installer may be running.")
sys.exit(int(status != 0))
' "$DIR" "$BASH" "$command"
  [[ ! -e "$DIR/.marginalia-install/commit" ]] || fail "Rerun the installer to recover the interrupted release."
)

# 1. uv (also brings a managed Python via `uv sync`)
if ! command -v uv >/dev/null 2>&1; then
  say "Installing uv"
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

# 2. Reuse a developer checkout or install a published release.
if [[ ! "$PWD" -ef "$DIR" && -f pyproject.toml ]] && grep -q 'name = "marginalia"' pyproject.toml; then
  DIR="$PWD"
  [[ -f frontend/dist/index.html ]] || fail "Build the frontend in this checkout with scripts/run.sh."
else
  install_release
fi
cd -- "$DIR"

# 3. Create the config on first install.
[ -f providers.toml ] || cp providers.example.toml providers.toml

# 4. Python deps + launch (opens the browser shortly after the server is up)
say "Installing dependencies (uv manages Python)"
uv sync
say "Starting marginalia on http://localhost:8000"
( sleep 3 && { xdg-open http://localhost:8000 || open http://localhost:8000; } >/dev/null 2>&1 & )
uv run marginalia
