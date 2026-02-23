#!/usr/bin/env bash
# Install Emon's Runners CLI tool
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_DIR="${HOME}/.local/bin"
RUNNER_NAME="runner"

echo "Installing Emon's Runners..."
echo ""

# 1. Make executable
chmod +x "${SCRIPT_DIR}/${RUNNER_NAME}"
echo "  [OK] Made executable"

# 2. Create install directory
mkdir -p "$INSTALL_DIR"

# 3. Symlink to ~/.local/bin
if [[ -L "${INSTALL_DIR}/${RUNNER_NAME}" ]]; then
    rm "${INSTALL_DIR}/${RUNNER_NAME}"
fi

ln -sf "${SCRIPT_DIR}/${RUNNER_NAME}" "${INSTALL_DIR}/${RUNNER_NAME}"
echo "  [OK] Symlinked to ${INSTALL_DIR}/${RUNNER_NAME}"

# 4. Check if ~/.local/bin is in PATH
if [[ ":${PATH}:" != *":${INSTALL_DIR}:"* ]]; then
    echo ""
    echo "  [WARN] ${INSTALL_DIR} is not in your PATH"
    echo "  Add this to your shell profile (~/.bashrc or ~/.zshrc):"
    echo ""
    echo "    export PATH=\"\$HOME/.local/bin:\$PATH\""
    echo ""
fi

# 5. Install shell completions
BASH_COMPLETIONS_DIR="${HOME}/.local/share/bash-completion/completions"
ZSH_COMPLETIONS_DIR="${HOME}/.local/share/zsh/site-functions"

if [[ -d "$(dirname "$BASH_COMPLETIONS_DIR")" ]] || mkdir -p "$BASH_COMPLETIONS_DIR" 2>/dev/null; then
    cp "${SCRIPT_DIR}/completions/runner.bash" "${BASH_COMPLETIONS_DIR}/runner"
    echo "  [OK] Bash completions installed"
fi

if [[ -d "$(dirname "$ZSH_COMPLETIONS_DIR")" ]] || mkdir -p "$ZSH_COMPLETIONS_DIR" 2>/dev/null; then
    cp "${SCRIPT_DIR}/completions/runner.zsh" "${ZSH_COMPLETIONS_DIR}/_runner"
    echo "  [OK] Zsh completions installed"
fi

# 6. Run config init
echo ""
echo "Setting up configuration..."
echo ""

"${SCRIPT_DIR}/${RUNNER_NAME}" config init

# 7. Optionally set up daemon
echo ""
read -r -p "Set up periodic scanning (cron/systemd timer)? [y/N] " setup_daemon

if [[ "$setup_daemon" =~ ^[Yy] ]]; then
    echo ""
    echo "Choose daemon setup method:"
    echo "  1) crontab (simple, works everywhere)"
    echo "  2) systemd user timer (modern, better logging)"
    echo ""
    read -r -p "Selection [1]: " daemon_method
    daemon_method="${daemon_method:-1}"

    case "$daemon_method" in
        1)
            # Crontab
            local_interval=$(${SCRIPT_DIR}/${RUNNER_NAME} config get daemon.interval 2>/dev/null || echo "3600")
            local_minutes=$((local_interval / 60))
            if (( local_minutes < 1 )); then local_minutes=1; fi

            local cron_line="*/${local_minutes} * * * * ${INSTALL_DIR}/${RUNNER_NAME} daemon --interval ${local_interval} 2>&1 | tee -a ${HOME}/.emons-runners/daemon.log"

            # Check if already installed
            if crontab -l 2>/dev/null | grep -q "runner daemon"; then
                echo "  [WARN] Cron entry already exists, replacing..."
                (crontab -l 2>/dev/null | grep -v "runner daemon"; echo "$cron_line") | crontab -
            else
                (crontab -l 2>/dev/null; echo "$cron_line") | crontab -
            fi
            echo "  [OK] Cron job installed (every ${local_minutes} minutes)"
            ;;
        2)
            # Systemd user timer
            local systemd_dir="${HOME}/.config/systemd/user"
            mkdir -p "$systemd_dir"

            cat > "${systemd_dir}/emons-runners.service" << EOSVC
[Unit]
Description=Emon's Runners Ticket Scanner
After=network.target

[Service]
Type=oneshot
ExecStart=${INSTALL_DIR}/${RUNNER_NAME} daemon --interval 0
StandardOutput=journal
StandardError=journal
EOSVC

            cat > "${systemd_dir}/emons-runners.timer" << EOTMR
[Unit]
Description=Emon's Runners Periodic Scan

[Timer]
OnBootSec=5min
OnUnitActiveSec=1h
Persistent=true

[Install]
WantedBy=timers.target
EOTMR

            systemctl --user daemon-reload
            systemctl --user enable emons-runners.timer
            systemctl --user start emons-runners.timer
            echo "  [OK] Systemd timer installed and started"
            echo "  View logs: journalctl --user -u emons-runners"
            ;;
    esac
fi

echo ""
echo "Installation complete!"
echo ""
echo "Get started:"
echo "  runner scan          # Browse Jira tickets"
echo "  runner work PAI-123  # Implement a ticket"
echo "  runner crab          # Watch your crabs"
echo "  runner --help        # Full usage"
echo ""
