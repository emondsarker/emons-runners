#!/usr/bin/env bash
# Git branch, commit, push operations

#==============================================================================
# Commit
#==============================================================================
git_commit_changes() {
    local worktree_path="$1"
    local jira_id="$2"
    local summary="$3"

    cd "$worktree_path"

    # Check if there are changes to commit
    if git diff --cached --quiet && git diff --quiet && [[ -z "$(git ls-files --others --exclude-standard)" ]]; then
        log_warn "No changes to commit"
        return 0
    fi

    # Stage all changes
    git add -A

    # Format commit message
    local commit_type="feat"
    local short_summary
    short_summary=$(echo "$summary" | cut -c1-60 | tr -d '\n')

    local commit_msg="${commit_type}(${jira_id}): ${short_summary}"

    log_step "GIT" "Committing: $commit_msg"

    git commit -m "$(cat <<EOF
${commit_msg}

Automated implementation by Emon's Runners.

Co-Authored-By: Claude Opus 4.6 <noreply@anthropic.com>
EOF
    )"

    log_success "Changes committed"
}

#==============================================================================
# Push
#==============================================================================
git_push_branch() {
    local worktree_path="$1"
    local branch_name="${2:-}"

    cd "$worktree_path"

    if [[ -z "$branch_name" ]]; then
        branch_name=$(git branch --show-current)
    fi

    log_step "GIT" "Pushing branch $branch_name"

    git push -u origin "$branch_name" 2>&1 || {
        log_error "Failed to push branch $branch_name"
        return 1
    }

    log_success "Branch pushed: $branch_name"
}

#==============================================================================
# Branch Helpers
#==============================================================================
git_current_branch() {
    local worktree_path="${1:-.}"
    cd "$worktree_path"
    git branch --show-current
}

git_has_uncommitted_changes() {
    local worktree_path="${1:-.}"
    cd "$worktree_path"
    ! git diff --cached --quiet || ! git diff --quiet || [[ -n "$(git ls-files --others --exclude-standard)" ]]
}
