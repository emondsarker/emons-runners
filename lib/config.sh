#!/usr/bin/env bash
# Configuration management for Emon's Runners
# Config: ~/.emons-runners/config
# Secrets: ~/.emons-runners/secrets (mode 0600)
# Precedence: env vars > project .env > secrets > config > defaults

#==============================================================================
# Defaults
#==============================================================================
declare -A CONFIG_DEFAULTS=(
    [jira.base_url]=""
    [jira.email]=""
    [jira.project_key]="PAI"
    [jira.default_jql]=""
    [git.base_branch]="dev"
    [claude.model]="opus"
    [claude.max_turns]="50"
    [pr.base_branch]="dev"
    [pr.draft]="true"
    [daemon.interval]="3600"
    [daemon.mode]="notify"
    [verify.lint]="true"
    [verify.test]="true"
)

# Keys that go into secrets file instead of config
declare -a SECRET_KEYS=("jira.api_token")

#==============================================================================
# File Paths
#==============================================================================
CONFIG_FILE="${RUNNER_HOME}/config"
SECRETS_FILE="${RUNNER_HOME}/secrets"
STATE_DIR="${RUNNER_HOME}/state"
QUEUE_FILE="${RUNNER_HOME}/queue.json"
SEEN_TICKETS_FILE="${RUNNER_HOME}/state/seen-tickets.json"

#==============================================================================
# Config Loading
#==============================================================================
config_init_dirs() {
    # Auto-migrate from old ~/.devops-agent/ if it exists and new dir doesn't
    local old_home="$HOME/.devops-agent"
    if [[ -d "$old_home" ]] && [[ ! -d "$RUNNER_HOME" ]]; then
        log_info "Migrating config from ~/.devops-agent/ to ~/.emons-runners/"
        mkdir -p "$RUNNER_HOME"
        for item in config secrets queue.json; do
            if [[ -f "$old_home/$item" ]]; then
                cp "$old_home/$item" "$RUNNER_HOME/$item"
            fi
        done
        if [[ -d "$old_home/state" ]]; then
            cp -r "$old_home/state" "$RUNNER_HOME/state"
        fi
        if [[ -d "$old_home/plugins" ]]; then
            cp -r "$old_home/plugins" "$RUNNER_HOME/plugins"
        fi
        log_success "Config migrated from ~/.devops-agent/"
    fi

    ensure_dir "$RUNNER_HOME"
    ensure_dir "$STATE_DIR"

    if [[ ! -f "$CONFIG_FILE" ]]; then
        touch "$CONFIG_FILE"
    fi

    if [[ ! -f "$SECRETS_FILE" ]]; then
        touch "$SECRETS_FILE"
        chmod 0600 "$SECRETS_FILE"
    fi

    if [[ ! -f "$QUEUE_FILE" ]]; then
        echo '[]' > "$QUEUE_FILE"
    fi

    if [[ ! -f "$SEEN_TICKETS_FILE" ]]; then
        echo '{}' > "$SEEN_TICKETS_FILE"
    fi
}

_is_secret_key() {
    local key="$1"
    for sk in "${SECRET_KEYS[@]}"; do
        if [[ "$key" == "$sk" ]]; then
            return 0
        fi
    done
    return 1
}

_env_var_name() {
    # jira.base_url -> RUNNER_JIRA_BASE_URL
    local key="$1"
    echo "RUNNER_$(echo "$key" | tr '[:lower:].' '[:upper:]_')"
}

config_get() {
    local key="$1"
    local env_var
    env_var="$(_env_var_name "$key")"

    # 1. Check environment variable
    if [[ -n "${!env_var:-}" ]]; then
        echo "${!env_var}"
        return 0
    fi

    # 2. Check secrets file
    if _is_secret_key "$key" && [[ -f "$SECRETS_FILE" ]]; then
        local val
        val=$(grep "^${key}=" "$SECRETS_FILE" 2>/dev/null | head -1 | cut -d'=' -f2-)
        if [[ -n "$val" ]]; then
            echo "$val"
            return 0
        fi
    fi

    # 3. Check config file
    if [[ -f "$CONFIG_FILE" ]]; then
        local val
        val=$(grep "^${key}=" "$CONFIG_FILE" 2>/dev/null | head -1 | cut -d'=' -f2-)
        if [[ -n "$val" ]]; then
            echo "$val"
            return 0
        fi
    fi

    # 4. Default
    if [[ -n "${CONFIG_DEFAULTS[$key]:-}" ]]; then
        echo "${CONFIG_DEFAULTS[$key]}"
        return 0
    fi

    return 1
}

config_set() {
    local key="$1"
    local value="$2"
    local target_file="$CONFIG_FILE"

    if _is_secret_key "$key"; then
        target_file="$SECRETS_FILE"
    fi

    # Remove existing entry
    if [[ -f "$target_file" ]]; then
        local tmp
        tmp=$(mktemp)
        grep -v "^${key}=" "$target_file" > "$tmp" 2>/dev/null || true
        mv "$tmp" "$target_file"
    fi

    # Append new value
    echo "${key}=${value}" >> "$target_file"

    # Ensure secrets file permissions
    if [[ "$target_file" == "$SECRETS_FILE" ]]; then
        chmod 0600 "$SECRETS_FILE"
    fi

    log_success "Set ${key}"
}

config_list() {
    echo -e "${BOLD}Configuration${RESET}"
    echo ""

    for key in $(echo "${!CONFIG_DEFAULTS[@]}" | tr ' ' '\n' | sort); do
        local value
        value=$(config_get "$key" 2>/dev/null || echo "(not set)")
        if _is_secret_key "$key" && [[ "$value" != "(not set)" ]]; then
            value="****${value: -4}"
        fi
        printf "  ${CYAN}%-25s${RESET} %s\n" "$key" "$value"
    done

    # Show secret keys separately
    echo ""
    echo -e "${BOLD}Secrets${RESET}"
    echo ""
    for key in "${SECRET_KEYS[@]}"; do
        local value
        value=$(config_get "$key" 2>/dev/null || echo "(not set)")
        if [[ "$value" != "(not set)" ]]; then
            value="****${value: -4}"
        fi
        printf "  ${CYAN}%-25s${RESET} %s\n" "$key" "$value"
    done
}

config_interactive_init() {
    log_header "Emon's Runners Configuration"
    echo ""
    echo "This will set up your Jira credentials and preferences."
    echo "Config stored at: $RUNNER_HOME"
    echo ""

    config_init_dirs

    # Jira base URL
    local current
    current=$(config_get "jira.base_url" 2>/dev/null || echo "")
    read -r -p "$(echo -e "${CYAN}Jira base URL${RESET} [${current:-https://your-org.atlassian.net}]: ")" input
    if [[ -n "$input" ]]; then
        config_set "jira.base_url" "$input"
    fi

    # Jira email
    current=$(config_get "jira.email" 2>/dev/null || echo "")
    read -r -p "$(echo -e "${CYAN}Jira email${RESET} [${current:-}]: ")" input
    if [[ -n "$input" ]]; then
        config_set "jira.email" "$input"
    fi

    # Jira API token
    read -r -s -p "$(echo -e "${CYAN}Jira API token${RESET} (input hidden): ")" input
    echo ""
    if [[ -n "$input" ]]; then
        config_set "jira.api_token" "$input"
    fi

    # Project key
    current=$(config_get "jira.project_key" 2>/dev/null || echo "PAI")
    read -r -p "$(echo -e "${CYAN}Jira project key${RESET} [$current]: ")" input
    if [[ -n "$input" ]]; then
        config_set "jira.project_key" "$input"
    fi

    # Base branch
    current=$(config_get "git.base_branch" 2>/dev/null || echo "dev")
    read -r -p "$(echo -e "${CYAN}Git base branch${RESET} [$current]: ")" input
    if [[ -n "$input" ]]; then
        config_set "git.base_branch" "$input"
    fi

    # Claude model
    current=$(config_get "claude.model" 2>/dev/null || echo "opus")
    read -r -p "$(echo -e "${CYAN}Claude model${RESET} [$current]: ")" input
    if [[ -n "$input" ]]; then
        config_set "claude.model" "$input"
    fi

    # Daemon mode
    current=$(config_get "daemon.mode" 2>/dev/null || echo "notify")
    read -r -p "$(echo -e "${CYAN}Daemon mode (notify/auto-queue/interactive)${RESET} [$current]: ")" input
    if [[ -n "$input" ]]; then
        config_set "daemon.mode" "$input"
    fi

    echo ""
    log_success "Configuration saved!"
    echo ""
    config_list
}

#==============================================================================
# Config Validation
#==============================================================================
config_validate() {
    local errors=0

    for key in jira.base_url jira.email jira.api_token; do
        local val
        val=$(config_get "$key" 2>/dev/null || echo "")
        if [[ -z "$val" ]]; then
            log_error "Required config missing: $key"
            errors=$((errors + 1))
        fi
    done

    if (( errors > 0 )); then
        echo ""
        log_error "Run 'runner config init' to configure."
        return 1
    fi

    return 0
}
