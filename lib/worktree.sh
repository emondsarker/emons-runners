#!/usr/bin/env bash
# Worktree create/cleanup (ported from create-worktree-implementation.md)

#==============================================================================
# Port Offset Calculation
#==============================================================================
worktree_calc_port_offset() {
    local repo_root="$1"
    cd "$repo_root"
    local additional_worktrees
    additional_worktrees=$(($(git worktree list | wc -l) - 1))
    echo $((additional_worktrees + 1))
}

#==============================================================================
# Port Conflict Check
#==============================================================================
_check_port() {
    local port=$1
    if command -v lsof &>/dev/null; then
        if lsof -Pi :"$port" -sTCP:LISTEN -t &>/dev/null; then
            log_warn "Port $port is already in use"
            return 1
        fi
    elif command -v ss &>/dev/null; then
        if ss -tlnp | grep -q ":${port} "; then
            log_warn "Port $port is already in use"
            return 1
        fi
    fi
    return 0
}

#==============================================================================
# Create Worktree
#==============================================================================
worktree_create() {
    local repo_root="$1"
    local branch_name="$2"
    local worktree_suffix="$3"
    local base_branch="${4:-}"

    if [[ -z "$base_branch" ]]; then
        base_branch=$(config_get "git.base_branch")
    fi

    local repo_name repo_parent
    repo_name=$(basename "$repo_root")
    repo_parent=$(dirname "$repo_root")

    local worktree_path="${repo_parent}/${repo_name}-${worktree_suffix}"

    # Check if worktree already exists
    if [[ -d "$worktree_path" ]]; then
        log_warn "Worktree already exists at $worktree_path"
        echo "$worktree_path"
        return 0
    fi

    # Calculate port offset
    local port_offset
    port_offset=$(worktree_calc_port_offset "$repo_root")
    local backend_port=$((3001 + port_offset))
    local frontend_port=$((5173 + port_offset))

    log_step "WORKTREE" "Creating worktree at $worktree_path"

    # Check if branch already exists
    cd "$repo_root"
    if git show-ref --verify --quiet "refs/heads/${branch_name}"; then
        log_info "Branch $branch_name already exists, checking out"
        git worktree add "$worktree_path" "$branch_name" >/dev/null 2>&1 || {
            die "Failed to create worktree for existing branch $branch_name"
        }
    else
        log_info "Creating new branch $branch_name from origin/$base_branch"
        git fetch origin "$base_branch" --quiet 2>/dev/null || true
        git worktree add -b "$branch_name" "$worktree_path" "origin/${base_branch}" >/dev/null 2>&1 || {
            die "Failed to create worktree with new branch $branch_name"
        }
    fi

    # Copy and configure environment files
    _worktree_setup_env "$repo_root" "$worktree_path" "$backend_port" "$frontend_port"

    # Check ports
    _check_port "$backend_port" || true
    _check_port "$frontend_port" || true

    # Create worktree info file
    cat > "${worktree_path}/.worktree-info" << EOF
WORKTREE_SUFFIX=${worktree_suffix}
BRANCH_NAME=${branch_name}
PORT_OFFSET=${port_offset}
BACKEND_PORT=${backend_port}
FRONTEND_PORT=${frontend_port}
CREATED_AT=$(date -u +"%Y-%m-%dT%H:%M:%SZ")
PARENT_REPO=${repo_root}
EOF

    log_success "Worktree created: $worktree_path (ports: backend=$backend_port, frontend=$frontend_port)"
    echo "$worktree_path"
}

#==============================================================================
# Environment Setup
#==============================================================================
_worktree_setup_env() {
    local repo_root="$1"
    local worktree_path="$2"
    local backend_port="$3"
    local frontend_port="$4"

    # Copy backend .env.local
    if [[ -f "${repo_root}/apps/backend/.env.local" ]]; then
        cp "${repo_root}/apps/backend/.env.local" "${worktree_path}/apps/backend/.env.local"
        sed -i "s/PORT=3[0-9]*/PORT=${backend_port}/g" "${worktree_path}/apps/backend/.env.local"
        log_debug "Backend configured on port $backend_port"
    else
        log_warn "No backend .env.local found to copy"
    fi

    # Copy frontend .env.local
    if [[ -f "${repo_root}/apps/user-hub/.env.local" ]]; then
        cp "${repo_root}/apps/user-hub/.env.local" "${worktree_path}/apps/user-hub/.env.local"
        sed -i "s/localhost:3[0-9]*/localhost:${backend_port}/g" "${worktree_path}/apps/user-hub/.env.local"
        log_debug "Frontend configured to use backend on port $backend_port"
    else
        log_warn "No frontend .env.local found to copy"
    fi

    # Create vite port override
    if [[ -f "${worktree_path}/apps/user-hub/vite.config.ts" ]]; then
        cat > "${worktree_path}/apps/user-hub/.env" << EOF
# Auto-generated port configuration for worktree
VITE_PORT=${frontend_port}
EOF
    fi
}

#==============================================================================
# Locked Worktree Creation (for parallel execution)
# Serializes worktree_create to prevent port-offset race conditions
#==============================================================================
worktree_create_locked() {
    local lock_file="${RUNNER_HOME}/.worktree.lock"
    ensure_dir "$RUNNER_HOME"

    if command -v flock &>/dev/null; then
        # flock serializes across processes sharing the same lock file fd
        (
            flock -x 9
            worktree_create "$@"
        ) 9>"$lock_file"
    else
        # Fallback: mkdir-based spinlock (atomic on POSIX filesystems)
        local lock_dir="${RUNNER_HOME}/.worktree.lock.d"
        local waited=0
        while ! mkdir "$lock_dir" 2>/dev/null; do
            sleep 1
            waited=$((waited + 1))
            if (( waited >= 120 )); then
                log_error "Timeout waiting for worktree creation lock"
                return 1
            fi
        done
        local path
        path=$(worktree_create "$@")
        local exit_code=$?
        rmdir "$lock_dir" 2>/dev/null || true
        echo "$path"
        return $exit_code
    fi
}

#==============================================================================
# Install Dependencies
#==============================================================================
worktree_install_deps() {
    local worktree_path="$1"

    log_step "DEPS" "Installing dependencies in worktree..."
    cd "$worktree_path"
    pnpm install --frozen-lockfile 2>&1 | tail -5
    log_success "Dependencies installed"
}

#==============================================================================
# Cleanup
#==============================================================================
worktree_remove() {
    local repo_root="$1"
    local worktree_path="$2"

    if [[ ! -d "$worktree_path" ]]; then
        log_warn "Worktree path does not exist: $worktree_path"
        return 0
    fi

    cd "$repo_root"

    log_step "CLEANUP" "Removing worktree: $worktree_path"
    git worktree remove "$worktree_path" --force 2>/dev/null || {
        log_warn "git worktree remove failed, cleaning up manually"
        rm -rf "$worktree_path"
        git worktree prune
    }
    log_success "Worktree removed"
}

worktree_list_stale() {
    local repo_root="$1"
    cd "$repo_root"

    git worktree list --porcelain | while read -r line; do
        if [[ "$line" == "worktree "* ]]; then
            local path="${line#worktree }"
            if [[ ! -d "$path" ]]; then
                echo "$path (missing)"
            fi
        fi
    done
}

worktree_cleanup_all() {
    local repo_root="$1"
    local state_dir="$2"

    cd "$repo_root"

    # List all worktrees (excluding main)
    local worktrees
    worktrees=$(git worktree list | tail -n +2)

    if [[ -z "$worktrees" ]]; then
        log_info "No additional worktrees found"
        return 0
    fi

    echo -e "${BOLD}Worktrees:${RESET}"
    echo ""

    local -a paths=()
    local idx=1
    while read -r path rest; do
        paths+=("$path")
        printf "  ${CYAN}%2d)${RESET} %s %s\n" "$idx" "$path" "$rest"
        idx=$((idx + 1))
    done <<< "$worktrees"

    echo ""
    read -r -p "$(echo -e "${YELLOW}Remove which? (numbers/all/none): ${RESET}")" selection

    if [[ "$selection" == "none" || -z "$selection" ]]; then
        return 0
    fi

    local to_remove=()
    if [[ "$selection" == "all" ]]; then
        to_remove=("${paths[@]}")
    else
        for num in $selection; do
            if [[ "$num" =~ ^[0-9]+$ ]] && (( num >= 1 && num <= ${#paths[@]} )); then
                to_remove+=("${paths[$((num - 1))]}")
            fi
        done
    fi

    for path in "${to_remove[@]}"; do
        worktree_remove "$repo_root" "$path"
    done

    # Clean up state files for removed worktrees
    if [[ -d "$state_dir" ]]; then
        for state_file in "${state_dir}"/*.json; do
            [[ -f "$state_file" ]] || continue
            local wt_path
            wt_path=$(jq -r '.worktree_path // ""' "$state_file")
            if [[ -n "$wt_path" && ! -d "$wt_path" ]]; then
                log_info "Removing stale state: $(basename "$state_file")"
                rm -f "$state_file"
            fi
        done
    fi

    # Prune git worktree metadata
    git worktree prune
    log_success "Cleanup complete"
}
