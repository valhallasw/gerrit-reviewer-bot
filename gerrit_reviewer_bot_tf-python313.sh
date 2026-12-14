#!/bin/bash
set -euo pipefail

echo
echo "$(date): Running as task $HOSTNAME"
cd "$( dirname "${BASH_SOURCE[0]}" )"

KNOWN_HOSTS_URL="https://config-master.wikimedia.org/known_hosts"
# Refresh known_hosts, but tolerate a failed fetch: fall back to the existing
# file so a transient outage does not break the run. A failure is only worth
# alerting on (stderr) once the existing file has not been refreshed for
# KNOWN_HOSTS_GRACE_MINUTES, so that a short outage, e.g. during maintenance of
# config-master.wikimedia.org, does not trigger an alert. Within the grace
# period the failure is logged to stdout only.
KNOWN_HOSTS_GRACE_MINUTES=1440
if curl_err=$(curl -sSf "$KNOWN_HOSTS_URL" -o known_hosts.new 2>&1); then
    mv known_hosts.new known_hosts
else
    rm -f known_hosts.new
    ts="$(date -u '+%Y-%m-%d %H:%M:%SZ')"
    if [ -f known_hosts ] && [ -n "$(find known_hosts -mmin "-$KNOWN_HOSTS_GRACE_MINUTES")" ]; then
        echo "$ts INFO: failed to refresh known_hosts from $KNOWN_HOSTS_URL ($curl_err); existing file is less than $KNOWN_HOSTS_GRACE_MINUTES minutes old, using it"
    else
        echo "$ts WARNING: failed to refresh known_hosts from $KNOWN_HOSTS_URL ($curl_err); using existing file, which is stale or missing" >&2
    fi
fi

export PYTHONIOENCODING=utf-8
timeout 1h "$HOME/venv-tf-python313/bin/python" gerrit_reviewer_bot.py

echo Done.
