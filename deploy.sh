#!/bin/bash
# Deploy gerrit-reviewer-bot on Toolforge.
#
# Run as the tool user (after `become gerrit-reviewer-bot`) from
# /data/project/gerrit-reviewer-bot/src/gerrit-reviewer-bot:
#
#   ./deploy.sh
#
# Steps:
#   1. git pull (fast-forward only)
#   2. install runtime dependencies into the production venv
#   3. reload the job definitions from k8s-jobs.yaml
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"

git pull --ff-only
"$HOME/venv-tf-python313/bin/pip" install -r requirements.txt
toolforge jobs load k8s-jobs.yaml

echo "Deploy done."
