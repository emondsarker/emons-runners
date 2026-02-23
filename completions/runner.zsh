#compdef runner
# Zsh tab completion for runner (Emon's Runners)

_runner() {
    local -a commands config_subcommands config_keys sessions_subcommands

    commands=(
        'scan:Fetch and select Jira tickets interactively'
        'work:Full lifecycle - ticket to PR'
        'work-all:Fetch all TODO tickets and work on them in parallel'
        'status:Show all in-progress work'
        'config:Manage configuration'
        'daemon:Run scheduled ticket scanning'
        'run-queue:Process queued tickets'
        'cleanup:Remove stale worktrees and state'
        'sessions:List/kill tmux runner sessions'
        'crab:Launch the crab tracker'
        'version:Show version information'
        'help:Show usage help'
    )

    config_subcommands=(
        'init:Interactive configuration setup'
        'set:Set a config value'
        'get:Get a config value'
        'list:List all config values'
    )

    sessions_subcommands=(
        'list:List active runner sessions'
        'kill:Kill a specific runner session'
        'kill-all:Kill all runner sessions'
    )

    config_keys=(
        'jira.base_url' 'jira.email' 'jira.api_token' 'jira.project_key' 'jira.default_jql'
        'git.base_branch'
        'claude.model' 'claude.max_turns'
        'pr.base_branch' 'pr.draft'
        'daemon.interval' 'daemon.mode'
        'verify.lint' 'verify.test'
    )

    case "$words[2]" in
        scan)
            _arguments \
                '--status[Filter by status]:status:' \
                '--assignee[Filter by assignee]:assignee:' \
                '--priority[Filter by priority]:priority:(Highest High Medium Low Lowest)' \
                '--limit[Max results]:limit:' \
                '--json[Output as JSON]' \
                '--auto-work[Immediately process selected tickets]' \
                '--jql[Custom JQL query]:jql:'
            ;;
        work)
            _arguments \
                '1:jira-id:' \
                '--skip-verify[Skip lint and test verification]' \
                '--skip-pr[Skip PR creation]' \
                '--skip-cleanup[Keep worktree after completion]' \
                '--interactive[Confirm before implementing]' \
                '--base-branch[Base branch for worktree]:branch:' \
                '--max-turns[Max Claude turns]:turns:' \
                '--model[Claude model to use]:model:' \
                '--resume[Resume from last checkpoint]'
            ;;
        work-all)
            _arguments \
                '--limit[Max tickets to fetch]:count:' \
                '--jql[Custom JQL query]:jql:' \
                '--yes[Skip confirmation prompt]' \
                '--skip-verify[Skip lint and test verification]' \
                '--skip-pr[Skip PR creation]' \
                '--skip-cleanup[Keep worktrees after completion]' \
                '--base-branch[Base branch for worktrees]:branch:' \
                '--max-turns[Max Claude turns]:turns:' \
                '--model[Claude model to use]:model:'
            ;;
        config)
            case "$words[3]" in
                set|get)
                    _arguments "1:key:($config_keys)"
                    ;;
                *)
                    _describe 'config subcommands' config_subcommands
                    ;;
            esac
            ;;
        daemon)
            _arguments \
                '--interval[Scan interval in seconds]:seconds:' \
                '--mode[Notification mode]:mode:(notify auto-queue interactive)' \
                '--notify[Desktop notification mode]' \
                '--auto-queue[Auto-queue new tickets]' \
                '--interactive[Open interactive selection for new tickets]'
            ;;
        run-queue)
            _arguments \
                '--parallel[Number of concurrent workers]:count:'
            ;;
        sessions)
            case "$words[3]" in
                kill)
                    _arguments '1:session-name:'
                    ;;
                *)
                    _describe 'sessions subcommands' sessions_subcommands
                    ;;
            esac
            ;;
        *)
            _describe 'commands' commands
            ;;
    esac
}

_runner "$@"
