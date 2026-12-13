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

install_release() (
  tag=$(latest_release_tag)
  mkdir -p -- "$DIR"
  cd -- "$DIR"
  lock="$PWD/.marginalia-install.lock"
  (set -o noclobber; : > "$lock") 2>/dev/null || fail "An installer lock exists at $lock."
  dist="$PWD/frontend/dist"
  stage=""
  backup=""
  installed=false
  trap 'if [[ "$installed" == false && ( -e "$backup" || -L "$backup" ) ]]; then
          printf "The previous frontend is at %s.\n" "$backup" >&2
        else
          if [[ -n "$stage" ]]; then rm -rf -- "$stage"; fi
          rm -f -- "$lock"
        fi' EXIT
  stage=$(mktemp -d "$PWD/.marginalia-install.XXXXXX")
  stage_frontend "$tag" "$stage"

  if [[ ! -e .git ]]; then
    git init
    git remote add origin "$PROJECT_URL.git"
  fi
  status=$(git status --porcelain --untracked-files=no)
  [[ -z "$status" ]] || fail "The install has tracked local changes. Save them before updating."
  say "Installing source for $tag"
  git fetch --no-tags --depth 1 "$PROJECT_URL.git" "refs/tags/$tag"
  commit=$(git rev-parse --verify 'FETCH_HEAD^{commit}')

  mkdir -p frontend
  backup="$stage/previous-dist"
  if [[ -e "$dist" || -L "$dist" ]]; then
    mv -- "$dist" "$backup"
  fi
  if mv -- "$stage/bundle/dist" "$dist"; then
    if git checkout --detach --no-overwrite-ignore "$commit"; then
      installed=true
      exit 0
    fi
    mv -- "$dist" "$stage/bundle/dist"
  fi
  if [[ -e "$backup" || -L "$backup" ]]; then
    mv -- "$backup" "$dist"
  fi
  fail "Could not install Marginalia $tag."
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
