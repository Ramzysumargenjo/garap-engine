#!/usr/bin/env bash
set -x
exec > /tmp/hermes-setup.log 2>&1
export TMPDIR="$HOME/tmp"; mkdir -p "$TMPDIR"
curl -fsSL https://hermesagent.com/install.sh -o /tmp/hermes-install.sh
bash /tmp/hermes-install.sh --non-interactive --skip-browser --skip-computer-use || true
export PATH="$HOME/.local/bin:$PATH"
mkdir -p "$HOME/.hermes"
if [ -n "$HERMES_AUTH_B64" ]; then
  echo "$HERMES_AUTH_B64" | base64 -d > "$HOME/.hermes/auth.json"
  chmod 600 "$HOME/.hermes/auth.json"
fi
hermes config set model.provider openrouter || true
hermes config set model.default "nvidia/nemotron-3.5-lightning:free" || true
cat > "$HOME/.hermes/.env" <<EOF
API_SERVER_ENABLED=true
API_SERVER_HOST=127.0.0.1
API_SERVER_PORT=8642
API_SERVER_KEY=$(openssl rand -hex 24)
EOF
chmod 600 "$HOME/.hermes/.env"
nohup hermes gateway run > "$HOME/hermes-gateway.log" 2>&1 &
sleep 20
{
  echo "date: $(date -u +%FT%TZ)"
  hermes --version || true
  curl -s -m 5 http://127.0.0.1:8642/health || echo "health FAIL"
  echo
  nproc; free -h | head -2
} > hermes-status.txt
git config user.name "hermes-runner"
git config user.email "hermes-runner@users.noreply.github.com"
git checkout -B hermes-status
git add hermes-status.txt
git commit -m "Hermes codespace status $(date -u +%FT%TZ)" || true
git push -f origin hermes-status || true
