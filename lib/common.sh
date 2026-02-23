#!/usr/bin/env bash
# Common functions, colors, logging, dependency checks, cleanup traps

#==============================================================================
# Strict Mode
#==============================================================================
set -euo pipefail

#==============================================================================
# Colors and Formatting
#==============================================================================
if [[ -t 1 ]]; then
    RED='\033[0;31m'
    GREEN='\033[0;32m'
    YELLOW='\033[0;33m'
    BLUE='\033[0;34m'
    MAGENTA='\033[0;35m'
    CYAN='\033[0;36m'
    WHITE='\033[1;37m'
    GRAY='\033[0;90m'
    BOLD='\033[1m'
    DIM='\033[2m'
    RESET='\033[0m'
else
    RED='' GREEN='' YELLOW='' BLUE='' MAGENTA='' CYAN='' WHITE='' GRAY='' BOLD='' DIM='' RESET=''
fi

#==============================================================================
# Global State
#==============================================================================
RUNNER_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUNNER_HOME="${RUNNER_HOME:-$HOME/.emons-runners}"
RUNNER_VERSION="0.2.0"

# Cleanup tracking
declare -a _CLEANUP_TASKS=()

#==============================================================================
# Logging
#==============================================================================
log_info() {
    echo -e "${BLUE}[INFO]${RESET} $*" >&2
}

log_success() {
    echo -e "${GREEN}[OK]${RESET} $*" >&2
}

log_warn() {
    echo -e "${YELLOW}[WARN]${RESET} $*" >&2
}

log_error() {
    echo -e "${RED}[ERROR]${RESET} $*" >&2
}

log_debug() {
    if [[ "${RUNNER_DEBUG:-0}" == "1" ]]; then
        echo -e "${GRAY}[DEBUG]${RESET} $*" >&2
    fi
}

log_step() {
    local step="$1"
    shift
    echo -e "${CYAN}[${step}]${RESET} $*" >&2
}

log_header() {
    echo -e "\n${BOLD}${WHITE}$*${RESET}" >&2
    echo -e "${DIM}$(printf '%.0s─' $(seq 1 ${#1}))${RESET}" >&2
}

#==============================================================================
# Error Handling and Cleanup
#==============================================================================
register_cleanup() {
    _CLEANUP_TASKS+=("$1")
}

_run_cleanup() {
    local exit_code=$?
    set +e
    for task in "${_CLEANUP_TASKS[@]:-}"; do
        if [[ -n "$task" ]]; then
            log_debug "Running cleanup: $task"
            eval "$task" 2>/dev/null || true
        fi
    done
    exit "$exit_code"
}

trap _run_cleanup EXIT INT TERM

die() {
    log_error "$@"
    exit 1
}

#==============================================================================
# Dependency Checking
#==============================================================================
check_dependency() {
    local cmd="$1"
    local install_hint="${2:-}"
    if ! command -v "$cmd" &>/dev/null; then
        if [[ -n "$install_hint" ]]; then
            die "'$cmd' is required but not installed. Install with: $install_hint"
        else
            die "'$cmd' is required but not installed."
        fi
    fi
}

check_dependencies() {
    local missing=()
    local hints=()

    # Required
    check_dependency "bash" "pre-installed on most systems"
    check_dependency "curl" "sudo apt install curl"
    check_dependency "jq" "sudo apt install jq"
    check_dependency "git" "sudo apt install git"
    check_dependency "gh" "https://cli.github.com/"
    check_dependency "claude" "npm install -g @anthropic-ai/claude-code"

    # Optional (warn only)
    if ! command -v fzf &>/dev/null; then
        log_warn "'fzf' not found - interactive selection will use basic fallback. Install: sudo apt install fzf"
    fi

    if ! command -v tmux &>/dev/null; then
        log_warn "'tmux' not found - session management disabled. Install: sudo apt install tmux"
    fi

    if ! command -v notify-send &>/dev/null; then
        log_debug "'notify-send' not found - desktop notifications disabled"
    fi
}

#==============================================================================
# Repo Detection
#==============================================================================
get_repo_root() {
    if git rev-parse --show-toplevel &>/dev/null; then
        git rev-parse --show-toplevel
    else
        die "Not inside a git repository"
    fi
}

ensure_repo_root() {
    local root
    root="$(get_repo_root)"
    if [[ ! -f "$root/package.json" ]]; then
        die "Repository root does not contain package.json: $root"
    fi
    echo "$root"
}

#==============================================================================
# HTTP Helpers (with retry + backoff)
#==============================================================================
http_request() {
    local method="$1"
    local url="$2"
    local data="${3:-}"
    local auth_header="${4:-}"
    local max_retries="${5:-3}"
    local retry=0
    local wait_time=1
    local response

    while (( retry < max_retries )); do
        local curl_args=(
            -s -w "\n%{http_code}"
            -X "$method"
            -H "Content-Type: application/json"
            -H "Accept: application/json"
        )

        if [[ -n "$auth_header" ]]; then
            curl_args+=(-H "Authorization: $auth_header")
        fi

        if [[ -n "$data" ]]; then
            curl_args+=(-d "$data")
        fi

        response=$(curl "${curl_args[@]}" "$url" 2>/dev/null) || true
        local http_code
        http_code=$(echo "$response" | tail -1)
        local body
        body=$(echo "$response" | sed '$d')

        if [[ "$http_code" =~ ^2 ]]; then
            echo "$body"
            return 0
        elif [[ "$http_code" == "429" ]] || [[ "$http_code" =~ ^5 ]]; then
            retry=$((retry + 1))
            if (( retry < max_retries )); then
                log_warn "HTTP $http_code - retrying in ${wait_time}s (attempt $((retry + 1))/$max_retries)"
                sleep "$wait_time"
                wait_time=$((wait_time * 2))
            fi
        else
            log_error "HTTP $http_code from $method $url"
            log_debug "Response: $body"
            return 1
        fi
    done

    log_error "Max retries ($max_retries) exceeded for $method $url"
    return 1
}

#==============================================================================
# Utility Functions
#==============================================================================
slugify() {
    echo "$1" | tr '[:upper:]' '[:lower:]' | sed 's/[^a-z0-9]/-/g' | sed 's/--*/-/g' | sed 's/^-//;s/-$//' | cut -c1-40
}

timestamp() {
    date -u +"%Y-%m-%dT%H:%M:%SZ"
}

ensure_dir() {
    local dir="$1"
    if [[ ! -d "$dir" ]]; then
        mkdir -p "$dir"
        log_debug "Created directory: $dir"
    fi
}

confirm() {
    local prompt="${1:-Continue?}"
    local default="${2:-n}"
    local answer

    if [[ "$default" == "y" ]]; then
        read -r -p "$(echo -e "${YELLOW}${prompt} [Y/n]${RESET} ")" answer
        answer="${answer:-y}"
    else
        read -r -p "$(echo -e "${YELLOW}${prompt} [y/N]${RESET} ")" answer
        answer="${answer:-n}"
    fi

    [[ "$answer" =~ ^[Yy] ]]
}

is_kitty_terminal() {
    [[ -n "${KITTY_PID:-}" ]]
}
