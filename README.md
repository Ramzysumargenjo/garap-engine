# Garap Engine

Automation engine for airdrop/testnet farming, quest/content bounties, bug
bounty hunting, and hackathons — with hard scope blocks, a key-free signer
policy, and manual approval gates for anything that moves money.

## Quick start (offline, no dependencies)

```bash
cd garap-engine
PYTHONPATH=src python3 -m garap_engine.cli smoke
PYTHONPATH=src python3 -m garap_engine.cli scope-check api.example.com --in-domain '*.example.com'
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## Live scout (public DefiLlama API)

```bash
PYTHONPATH=src python3 -m garap_engine.cli scout-defillama --limit 20
```

## Optional extras

```bash
pip install -e '.[browser,postgres,web]'
playwright install chromium
```

- Postgres: set `DATABASE_URL` (see `docker-compose.yml`); otherwise SQLite.
- Telegram alerts: set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`.
- Signing: wire an external signer delegate (hardware wallet / signer
  service / user-controlled wallet extension). This engine never holds keys.

Full module map: `docs/ARCHITECTURE.md`.
