#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(CDPATH='' cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(PYTHONPATH="$SCRIPT_DIR" python3 -c 'from project import resolve_project; import os; print(resolve_project(os.environ.get("GEWUYOU_PROJECT_ROOT")))')"
OUTPUT_PATH="${SCRIPT_DIR}/../.local/environment/tools.raw.yaml"
MODE="${1:---check}"

usage() {
    printf '%s\n' \
        'Usage:' \
        '  bash scripts/collect-dev-environment.sh --check' \
        '  bash scripts/collect-dev-environment.sh --write'
}

command_probe() {
    local tool="$1"
    command -v "${tool}" >/dev/null 2>&1 || return 1

    case "${tool}" in
        atlas) atlas version >/dev/null 2>&1 ;;
        go) go version >/dev/null 2>&1 ;;
        dlv) dlv version >/dev/null 2>&1 ;;
        python3) python3 --version >/dev/null 2>&1 ;;
        *) "${tool}" --version >/dev/null 2>&1 ;;
    esac
}

command_installed() {
    if command_probe "$1"; then printf 'true'; else printf 'false'; fi
}

tea_cli_installed() {
    command -v tea >/dev/null 2>&1 || return 1
    timeout 5s tea actions --help 2>/dev/null | grep -q 'Manage repository actions'
}

tea_cli_version() {
    if tea_cli_installed; then
        tea --version 2>/dev/null | first_line
    else
        printf 'not-installed'
    fi
}

first_line() {
    tr -d '\r' | sed -n '1p'
}

command_version() {
    local tool="$1"
    if ! command_probe "${tool}"; then
        printf 'not-installed'
        return
    fi

    case "${tool}" in
        atlas) atlas version 2>/dev/null | first_line ;;
        go) go version 2>/dev/null | first_line ;;
        python3) python3 --version 2>/dev/null | first_line ;;
        rg) rg --version 2>/dev/null | first_line ;;
        bash) bash --version 2>/dev/null | first_line ;;
        dlv)
            dlv version 2>/dev/null | awk '/^Version:/ { print "dlv " $2; found=1; exit } END { if (!found) print "unknown" }'
            ;;
        *) "${tool}" --version 2>/dev/null | first_line ;;
    esac
}

compose_installed() {
    if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
        printf 'true'
    else
        printf 'false'
    fi
}

compose_version() {
    if [[ "$(compose_installed)" == 'true' ]]; then
        docker compose version 2>/dev/null | first_line
    else
        printf 'not-installed'
    fi
}

gh_authenticated() {
    if command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1; then
        printf 'true'
    else
        printf 'false'
    fi
}

read_os_release() {
    local key="$1"
    local path="${2:-/etc/os-release}"
    python3 - "${key}" "${path}" <<'PY'
from pathlib import Path
import sys

values = {}
try:
    lines = Path(sys.argv[2]).read_text(encoding="utf-8").splitlines()
except OSError:
    print("unknown")
    raise SystemExit

for line in lines:
    if "=" in line:
        key, value = line.split("=", 1)
        values[key] = value.strip().strip('"')
print(values.get(sys.argv[1], "unknown"))
PY
}

yaml_string() {
    python3 - "$1" <<'PY'
import json
import sys

print(json.dumps(sys.argv[1], ensure_ascii=False))
PY
}

repo_file_present() {
    if [[ -f "${ROOT_DIR}/$1" ]]; then printf 'true'; else printf 'false'; fi
}

project_ai_python_present() {
    if [[ -x "${ROOT_DIR}/.ai/venv/bin/python" ]]; then printf 'true'; else printf 'false'; fi
}

pyyaml_required_version() {
    local requirements="${ROOT_DIR}/.ai/requirements.txt"
    if [[ ! -f "${requirements}" ]]; then
        printf 'not-configured'
        return
    fi
    local version
    version="$(sed -n 's/^PyYAML==//p' "${requirements}" | sed -n '1p')"
    if [[ -n "${version}" ]]; then printf '%s' "${version}"; else printf 'not-configured'; fi
}

pyyaml_installed() {
    local project_python="${ROOT_DIR}/.ai/venv/bin/python"
    if [[ -x "${project_python}" ]] && "${project_python}" -c 'import yaml' >/dev/null 2>&1; then
        printf 'true'
    else
        printf 'false'
    fi
}

pyyaml_installed_version() {
    local project_python="${ROOT_DIR}/.ai/venv/bin/python"
    if [[ "$(pyyaml_installed)" == 'true' ]]; then
        "${project_python}" -c 'import yaml; print(yaml.__version__)' 2>/dev/null | first_line
    else
        printf 'not-installed'
    fi
}

tool_entry() {
    local name="$1"
    local purpose="$2"
    printf '  %s:\n' "${name}"
    printf '    installed: %s\n' "$(command_installed "${name}")"
    printf '    version: %s\n' "$(yaml_string "$(command_version "${name}")")"
    printf '    purpose: %s\n' "$(yaml_string "${purpose}")"
}

collect_inventory() {
    local is_wsl='false'
    local wsl_version='unknown'
    if grep -qi microsoft /proc/version 2>/dev/null; then is_wsl='true'; fi
    if command -v wslinfo >/dev/null 2>&1; then
        wsl_version="$(wslinfo --wsl-version 2>/dev/null | first_line || printf 'unknown')"
    fi

    printf 'schema_version: 1\n'
    printf 'generated_at_utc: %s\n' "$(yaml_string "$(date -u +'%Y-%m-%dT%H:%M:%SZ')")"
    printf 'generator: "scripts/collect-dev-environment.sh"\n\n'
    printf 'platform:\n'
    printf '  os: %s\n' "$(yaml_string "$(uname -s)")"
    printf '  distro: %s\n' "$(yaml_string "$(read_os_release PRETTY_NAME)")"
    printf '  wsl: %s\n' "${is_wsl}"
    printf '  wsl_version: %s\n' "$(yaml_string "${wsl_version}")"
    printf '  shell: "bash"\n\n'
    printf 'repository:\n'
    printf '  backend_go_mod:\n    present: %s\n    path: "backend/go.mod"\n' "$(repo_file_present backend/go.mod)"
    printf '  frontend_package_json:\n    present: %s\n    path: "frontend/package.json"\n' "$(repo_file_present frontend/package.json)"
    printf '  frontend_bun_lock:\n    present: %s\n    path: "bun.lock"\n' "$(repo_file_present bun.lock)"
    printf '  root_justfile:\n    present: %s\n    path: "Justfile"\n' "$(repo_file_present Justfile)"
    printf '  ai_tools_requirements:\n    present: %s\n    path: ".ai/requirements.txt"\n' "$(repo_file_present .ai/requirements.txt)"
    printf '  project_ai_venv:\n    present: %s\n    path: ".ai/venv"\n\n' "$(project_ai_python_present)"
    printf 'runtimes:\n'
    tool_entry go 'Builds and tests the backend.'
    tool_entry bun 'Installs, develops, and builds the frontend; it is the only supported frontend package manager.'
    tool_entry node 'Provides the JavaScript runtime used by the frontend toolchain.'
    tool_entry python3 'Runs repository automation and environment generation.'
    printf '\ntools:\n'
    tool_entry git 'Provides source control and worktree operations.'
    printf '  gh:\n    installed: %s\n    authenticated: %s\n    version: %s\n    purpose: "Optional GitHub CLI discovery; not required for project development."\n' \
        "$(command_installed gh)" "$(gh_authenticated)" "$(yaml_string "$(command_version gh)")"
    tool_entry bash 'Runs repository shell automation.'
    tool_entry atlas 'Executes explicit forward PostgreSQL migrations with pinned Atlas Community v1.3.0.'
    tool_entry just 'Runs the repository shortcuts declared in the root Justfile.'
    printf '  tea:\n    installed: %s\n    version: %s\n    purpose: "Queries the configured Gitea instance through the official Tea CLI."\n' \
        "$(if tea_cli_installed; then printf 'true'; else printf 'false'; fi)" "$(yaml_string "$(tea_cli_version)")"
    tool_entry rg 'Performs fast repository text search.'
    tool_entry jq 'Inspects JSON command output.'
    tool_entry docker 'Runs local container workflows.'
    printf '  compose:\n    installed: %s\n    version: %s\n    purpose: "Validates and runs Docker Compose definitions."\n' \
        "$(compose_installed)" "$(yaml_string "$(compose_version)")"
    tool_entry code 'Opens the repository in Visual Studio Code.'
    tool_entry dlv 'Provides the Go debugger used by VS Code.'
    tool_entry codex 'Provides the Codex CLI for repository agent workflows.'
    tool_entry pwsh 'Provides PowerShell for cross-host development and Windows environment automation.'
    printf '\npython_packages:\n'
    printf '  pyyaml:\n'
    printf '    configured: %s\n' "$(if [[ "$(pyyaml_required_version)" != 'not-configured' ]]; then printf 'true'; else printf 'false'; fi)"
    printf '    required_version: %s\n' "$(yaml_string "$(pyyaml_required_version)")"
    printf '    installed: %s\n' "$(pyyaml_installed)"
    printf '    installed_version: %s\n' "$(yaml_string "$(pyyaml_installed_version)")"
    printf '    interpreter: ".ai/venv/bin/python"\n'
}

main() {
    case "${MODE}" in
        --check) collect_inventory ;;
        --write)
            mkdir -p "$(dirname "${OUTPUT_PATH}")"
            collect_inventory > "${OUTPUT_PATH}"
            printf 'Wrote %s\n' "${OUTPUT_PATH}"
            ;;
        *) usage; exit 1 ;;
    esac
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    main
fi
