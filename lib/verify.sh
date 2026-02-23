#!/usr/bin/env bash
# Lint + test runner for verification

#==============================================================================
# Run Verification
#==============================================================================
verify_implementation() {
    local worktree_path="$1"
    local skip_lint="${2:-false}"
    local skip_test="${3:-false}"

    cd "$worktree_path"
    local errors=""
    local has_errors=false

    # Lint
    if [[ "$skip_lint" != "true" ]] && [[ "$(config_get "verify.lint")" == "true" ]]; then
        log_step "VERIFY" "Running linter..."

        local lint_output=""
        local lint_exit=0

        # Backend lint
        if [[ -d "apps/backend" ]]; then
            lint_output+=$(cd apps/backend && pnpm lint 2>&1) || lint_exit=$?
            lint_output+=$'\n'
        fi

        # Frontend lint
        if [[ -d "apps/user-hub" ]]; then
            lint_output+=$(cd "$worktree_path/apps/user-hub" && pnpm lint 2>&1) || lint_exit=$?
        fi

        if (( lint_exit != 0 )); then
            has_errors=true
            errors+="=== LINT ERRORS ===\n${lint_output}\n\n"
            log_error "Lint failed"
        else
            log_success "Lint passed"
        fi
    fi

    # Tests
    if [[ "$skip_test" != "true" ]] && [[ "$(config_get "verify.test")" == "true" ]]; then
        log_step "VERIFY" "Running tests..."

        local test_output=""
        local test_exit=0

        # Backend tests
        if [[ -d "apps/backend" ]]; then
            test_output+=$(cd "$worktree_path/apps/backend" && pnpm test 2>&1) || test_exit=$?
            test_output+=$'\n'
        fi

        # Frontend tests
        if [[ -d "apps/user-hub" ]]; then
            test_output+=$(cd "$worktree_path/apps/user-hub" && pnpm test 2>&1) || test_exit=$?
        fi

        if (( test_exit != 0 )); then
            has_errors=true
            errors+="=== TEST ERRORS ===\n${test_output}\n\n"
            log_error "Tests failed"
        else
            log_success "Tests passed"
        fi
    fi

    if [[ "$has_errors" == "true" ]]; then
        echo -e "$errors"
        return 1
    fi

    return 0
}
