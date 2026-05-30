#!/usr/bin/env bash
# Double-click target for macOS Launchpad / Dock / Spotlight.
# Opens Terminal, runs preflight + both servers, opens the UI in your browser,
# and stays open after Ctrl-C so you can see any final output.
set -u

# Resolve the repo regardless of how this file is invoked. macOS double-click
# launches it through `open`, which sets cwd to the user's home — so we have
# to discover the script's own directory.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

clear
echo "Flexi-Agent · launching from: $SCRIPT_DIR"
echo "(Press Ctrl-C to stop both servers.)"
echo

bash "$SCRIPT_DIR/scripts/start.sh" --open
status=$?

echo
echo "----------------------------------------"
if [ "$status" -eq 0 ]; then
  echo "Flexi-Agent stopped cleanly."
else
  echo "Flexi-Agent exited with status $status."
fi
echo "Press any key to close this window."
# -n 1 reads one keystroke, -s suppresses echo. The || true keeps the script
# from exiting with the read's exit code if the user closes the window mid-read.
read -n 1 -s -r -p "" || true
echo
