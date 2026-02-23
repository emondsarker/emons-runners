#!/usr/bin/env bash
# Claude Code CLI invocation

#==============================================================================
# Prompt Building
#==============================================================================
build_implementation_prompt() {
    local jira_id="$1"
    local ticket_summary="$2"
    local ticket_description="$3"
    local template_file="${RUNNER_DIR}/prompts/implement-ticket.md"

    if [[ ! -f "$template_file" ]]; then
        die "Prompt template not found: $template_file"
    fi

    local prompt
    prompt=$(<"$template_file")

    # Interpolate variables
    prompt="${prompt//\{\{JIRA_ID\}\}/$jira_id}"
    prompt="${prompt//\{\{TICKET_SUMMARY\}\}/$ticket_summary}"
    prompt="${prompt//\{\{TICKET_DESCRIPTION\}\}/$ticket_description}"

    echo "$prompt"
}

#==============================================================================
# Claude Invocation
#==============================================================================
claude_implement() {
    local worktree_path="$1"
    local prompt="$2"
    local model="${3:-}"
    local max_turns="${4:-}"

    if [[ -z "$model" ]]; then
        model=$(config_get "claude.model")
    fi
    if [[ -z "$max_turns" ]]; then
        max_turns=$(config_get "claude.max_turns")
    fi

    log_step "CLAUDE" "Invoking Claude Code (model=$model, max_turns=$max_turns)"
    log_info "Working directory: $worktree_path"

    local log_file="${worktree_path}/.runner-log.json"
    local prompt_file
    prompt_file=$(mktemp)
    echo "$prompt" > "$prompt_file"
    register_cleanup "rm -f '$prompt_file'"

    cd "$worktree_path"

    # Write marker file so crab tracker can identify runner-spawned Claude instances
    echo "$$" > "${worktree_path}/.runner-marker"
    register_cleanup "rm -f '${worktree_path}/.runner-marker'"

    local exit_code=0
    claude -p \
        --model "$model" \
        --max-turns "$max_turns" \
        --dangerously-skip-permissions \
        --output-format json \
        --verbose \
        < "$prompt_file" 2>&1 | tee "$log_file" || exit_code=$?

    rm -f "$prompt_file"

    if (( exit_code != 0 )); then
        log_error "Claude exited with code $exit_code"
        return "$exit_code"
    fi

    log_success "Claude implementation complete"
    return 0
}

#==============================================================================
# Claude with Retry on Verification Failure
#==============================================================================
claude_retry_with_errors() {
    local worktree_path="$1"
    local original_prompt="$2"
    local error_output="$3"
    local model="${4:-}"
    local max_turns="${5:-}"

    if [[ -z "$model" ]]; then
        model=$(config_get "claude.model")
    fi
    if [[ -z "$max_turns" ]]; then
        max_turns=$(config_get "claude.max_turns")
    fi

    # Truncate error output to avoid excessive prompt size
    local truncated_errors
    truncated_errors=$(echo "$error_output" | head -200)

    local prompt_file
    prompt_file=$(mktemp)
    register_cleanup "rm -f '$prompt_file'"

    cat > "$prompt_file" << PROMPT_EOF
The previous implementation attempt has verification errors. Please fix them.

## Errors
\`\`\`
${truncated_errors}
\`\`\`

## Original Task
${original_prompt}

Fix all the errors above. Run the linter and tests after fixing to verify.
PROMPT_EOF

    log_step "CLAUDE" "Retrying with error context (model=$model)"

    cd "$worktree_path"
    local log_file="${worktree_path}/.runner-retry-log.json"

    local exit_code=0
    claude -p \
        --model "$model" \
        --max-turns "$max_turns" \
        --dangerously-skip-permissions \
        --output-format json \
        --verbose \
        < "$prompt_file" 2>&1 | tee "$log_file" || exit_code=$?

    rm -f "$prompt_file"

    return "$exit_code"
}
