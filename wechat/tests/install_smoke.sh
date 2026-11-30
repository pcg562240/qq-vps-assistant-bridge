#!/usr/bin/env bash
# Run only as a regular operator on a fresh, disposable Linux systemd VM.
set -euo pipefail
umask 077
[[ ${1:-} == --disposable-vm && $EUID != 0 && -d /run/systemd/system ]]
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
sandbox=$(mktemp -d)
cleanup() {
    if [[ -s $sandbox/sshd.pid ]]; then
        sudo kill "$(cat "$sandbox/sshd.pid")" || true
    fi
    rm -rf -- "$sandbox"
}
trap cleanup EXIT
ssh-keygen -q -t ed25519 -N '' -f "$sandbox/worker"
mkdir "$sandbox/shim"
export REAL_PYTHON
REAL_PYTHON=$(command -v python3)
cat > "$sandbox/shim/python3" <<'SH'
#!/bin/sh
if [ "$*" = '-m venv /opt/muse-wechat/bridge/venv' ]; then
    echo 'injected failure at final venv' >&2
    exit 73
fi
exec "$REAL_PYTHON" "$@"
SH
chmod +x "$sandbox/shim/python3"

rc=0
sudo env PATH="$sandbox/shim:$PATH" REAL_PYTHON="$REAL_PYTHON" ./wechat/wxvps install "$sandbox/worker.pub" || rc=$?
[[ $rc == 73 ]]
for path in /opt/muse-wechat /etc/muse-wechat /var/lib/muse-wechat /var/lib/muse-wechat-worker /etc/systemd/system/muse-wechat-vps.service; do
    [[ ! -e $path && ! -L $path ]]
done
if getent passwd musewxd || getent passwd musewxprod || getent group musewxprod; then
    echo "Installation left an account or group behind." >&2
    exit 1
fi

sudo ./wechat/wxvps install "$sandbox/worker.pub"
sudo ./wechat/wxvps status | grep -Fx 'ActiveState=inactive'
sudo ./wechat/wxvps status | grep -Fx 'UnitFileState=disabled'
sudo test ! -e /var/lib/muse-wechat/ilink/session.json
sudo test ! -e /var/lib/muse-wechat/ilink/owner.json
sudo test ! -e /etc/muse-wechat/scheduled-not-before
# Pin this isolated listener's known local host key, not a scanned key.
ssh-keygen -q -t ed25519 -N '' -f "$sandbox/host"
{
    printf '[127.0.0.1]:22222 '
    cat "$sandbox/host.pub"
} > "$sandbox/known_hosts"
# sshd's privilege-separation directory (may already exist).
sudo install -d -m 0755 /run/sshd
cat > "$sandbox/sshd_config" <<CFG
Port 22222
ListenAddress 127.0.0.1
HostKey $sandbox/host
PidFile $sandbox/sshd.pid
PubkeyAuthentication yes
PasswordAuthentication no
KbdInteractiveAuthentication no
UsePAM yes
StrictModes yes
AllowUsers musewxprod
AuthorizedKeysFile .ssh/authorized_keys
CFG
sudo /usr/sbin/sshd -t -f "$sandbox/sshd_config"
sudo /usr/sbin/sshd -f "$sandbox/sshd_config" -E "$sandbox/sshd.log"
worker=(ssh -F /dev/null -T -p 22222 -i "$sandbox/worker" -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=5 -o StrictHostKeyChecking=yes -o UserKnownHostsFile="$sandbox/known_hosts" musewxprod@127.0.0.1)
if ! result=$("${worker[@]}" status); then
    sudo cat "$sandbox/sshd.log" >&2
    exit 1
fi
printf '%s\n' "$result" | python3 -c 'import json,sys; assert json.load(sys.stdin) == {"status":"standby","live":False,"provider_connected":False}'
rc=0
result=$("${worker[@]}" id) || rc=$?
[[ $rc == 64 && $result == '{"status":"denied"}' ]]
rc=0
result=$(printf '%s' '{"kind":"server_check","occurrence":1,"text":"fixture only"}' | "${worker[@]}" enqueue_proactive) || rc=$?
[[ $rc == 69 && $result == '{"status":"not_enabled"}' ]]
