#!/usr/bin/env bash
# Bash tab completion for runner (Emon's Runners)

_runner_completions() {
    local cur prev commands config_subcommands sessions_subcommands
    COMPREPLY=()
    cur="${COMP_WORDS[COMP_CWORD]}"
    prev="${COMP_WORDS[COMP_CWORD-1]}"

    commands="scan work work-all status config daemon run-queue cleanup sessions crab version help"
    config_subcommands="init set get list"
    sessions_subcommands="list kill kill-all"

    case "${COMP_WORDS[1]}" in
        scan)
            COMPREPLY=($(compgen -W "--status --assignee --priority --limit --json --auto-work --jql" -- "$cur"))
            ;;
        work)
            case "$prev" in
                --base-branch|--max-turns|--model)
                    COMPREPLY=()
                    ;;
                *)
                    COMPREPLY=($(compgen -W "--skip-verify --skip-pr --skip-cleanup --interactive --base-branch --max-turns --model --resume" -- "$cur"))
                    ;;
            esac
            ;;
        work-all)
            case "$prev" in
                --limit|--jql|--base-branch|--max-turns|--model)
                    COMPREPLY=()
                    ;;
                *)
                    COMPREPLY=($(compgen -W "--limit --jql --yes --skip-verify --skip-pr --skip-cleanup --base-branch --max-turns --model" -- "$cur"))
                    ;;
            esac
            ;;
        config)
            if [[ $COMP_CWORD -eq 2 ]]; then
                COMPREPLY=($(compgen -W "$config_subcommands" -- "$cur"))
            elif [[ "${COMP_WORDS[2]}" == "set" || "${COMP_WORDS[2]}" == "get" ]]; then
                local keys="jira.base_url jira.email jira.api_token jira.project_key jira.default_jql git.base_branch claude.model claude.max_turns pr.base_branch pr.draft daemon.interval daemon.mode verify.lint verify.test"
                COMPREPLY=($(compgen -W "$keys" -- "$cur"))
            fi
            ;;
        daemon)
            COMPREPLY=($(compgen -W "--interval --mode --notify --auto-queue --interactive" -- "$cur"))
            ;;
        run-queue)
            COMPREPLY=($(compgen -W "--parallel" -- "$cur"))
            ;;
        sessions)
            if [[ $COMP_CWORD -eq 2 ]]; then
                COMPREPLY=($(compgen -W "$sessions_subcommands" -- "$cur"))
            fi
            ;;
        *)
            if [[ $COMP_CWORD -eq 1 ]]; then
                COMPREPLY=($(compgen -W "$commands" -- "$cur"))
            fi
            ;;
    esac
}

complete -F _runner_completions runner
