#!/usr/bin/env bash
# Tmux session management for Emon's Runners
# Each runner work session gets its own tmux session for isolation and observability.

#==============================================================================
# Session Naming
#==============================================================================
TMUX_SESSION_PREFIX="runner"

tmux_session_name() {
    local jira_id="$1"
    echo "${TMUX_SESSION_PREFIX}-${jira_id}"
}

#==============================================================================
# Session Management
#==============================================================================

# Create a new detached tmux session running the given command
tmux_create_session() {
    local session_name="$1"
    local cmd="$2"

    if ! command -v tmux &>/dev/null; then
        log_warn "tmux not installed — running inline instead"
        eval "$cmd"
        return $?
    fi

    # Kill existing session with the same name if it exists
    if tmux has-session -t "$session_name" 2>/dev/null; then
        log_warn "Session '$session_name' already exists, killing it first"
        tmux kill-session -t "$session_name" 2>/dev/null || true
    fi

    tmux new-session -d -s "$session_name" "$cmd"
    log_debug "Created tmux session: $session_name"
}

# Kill a tmux session by name
tmux_kill_session() {
    local session_name="$1"

    if ! command -v tmux &>/dev/null; then
        log_error "tmux not installed"
        return 1
    fi

    if tmux has-session -t "$session_name" 2>/dev/null; then
        tmux kill-session -t "$session_name"
        log_success "Killed session: $session_name"
    else
        log_warn "Session not found: $session_name"
    fi
}

# List all runner tmux sessions
tmux_list_sessions() {
    if ! command -v tmux &>/dev/null; then
        return 0
    fi

    tmux list-sessions -F '#{session_name}: #{session_windows} windows (created #{session_created_string})' 2>/dev/null \
        | grep "^${TMUX_SESSION_PREFIX}-" || true
}

# Send a command to a running tmux session
tmux_send_command() {
    local session_name="$1"
    local cmd="$2"

    if ! command -v tmux &>/dev/null; then
        log_error "tmux not installed"
        return 1
    fi

    if tmux has-session -t "$session_name" 2>/dev/null; then
        tmux send-keys -t "$session_name" "$cmd" Enter
    else
        log_error "Session not found: $session_name"
        return 1
    fi
}
