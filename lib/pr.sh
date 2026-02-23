#!/usr/bin/env bash
# PR creation via gh CLI

#==============================================================================
# Create PR
#==============================================================================
pr_create() {
    local worktree_path="$1"
    local jira_id="$2"
    local summary="$3"
    local description="${4:-}"
    local base_branch="${5:-}"

    if [[ -z "$base_branch" ]]; then
        base_branch=$(config_get "pr.base_branch")
    fi

    local draft_flag=""
    if [[ "$(config_get "pr.draft")" == "true" ]]; then
        draft_flag="--draft"
    fi

    cd "$worktree_path"

    local pr_title="${jira_id}: ${summary}"
    # Truncate title to 70 chars
    if (( ${#pr_title} > 70 )); then
        pr_title="${pr_title:0:67}..."
    fi

    local pr_body
    pr_body="$(cat <<EOF
## Summary

Automated implementation for [${jira_id}].

${summary}

## Changes

${description:-See commits for details.}

## Test plan

- [ ] Lint passes
- [ ] Tests pass
- [ ] Manual review of implementation

---
Automated by \`runner\` (Emon's Runners) | Claude Code
EOF
    )"

    log_step "PR" "Creating pull request: $pr_title"

    local gh_output
    gh_output=$(gh pr create \
        --title "$pr_title" \
        --body "$pr_body" \
        --base "$base_branch" \
        $draft_flag 2>&1) || {
        log_error "Failed to create PR"
        log_error "gh output: $gh_output"
        return 1
    }

    # Extract PR URL (last line of output)
    local pr_url
    pr_url=$(echo "$gh_output" | grep -o 'https://[^ ]*' | tail -1)

    log_success "PR created: $pr_url"
    echo "$pr_url"
}
