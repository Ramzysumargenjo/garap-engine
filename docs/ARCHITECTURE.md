# Garap Engine — architecture map (31 items)

Status key: **built** = working code with tests · **adapter** = interface built, operator wires the official source/tool · **plan-only** = generates a checked plan, execution is manual/gated.

## CORE (dipakai semua)
1. Orchestrator — `core/orchestrator.py` — task queue, priority scheduler, state machine, retry with backoff. **built**
2. Signer/wallet — `core/signer.py` — external signer delegate + policy engine (chain/contract allowlists, value caps, no unlimited approvals). Raw keys/mnemonics are rejected in code; keys never enter this process or an LLM. **built**
3. Chain — `core/chain.py` — RPC pool with failover, `eth_call` simulation, gas estimate, swap plans with a non-zero floor. **built**
4. Browser — `core/browser.py` — Playwright persistent profile wrapper. **adapter** (needs `playwright install`)
5. Security guard — `core/security_guard.py` — prompt-injection scan, drainer selector/approval detection, revoke plan builder. **built**
6. Memory/DB — `core/db.py` — SQLite default, Postgres via `DATABASE_URL`; tasks, events, playbooks, claims, PnL, findings. **built**
7. Notifier + approval gate — `core/notifier.py` — manual approval records for money actions; Telegram via env, local log otherwise. **built**

## AIRDROP / TESTNET
8. Scout — `airdrop.py` — DefiLlama live fetch + scoring (no-token/TVL/free); RootData adapter gated on API key. **built/adapter**
9. Task executor — `airdrop.py` — playbook runner with user-decided-skip, no-KYC, zero-capital checks before any step. **built**
10. Claim + PnL tracker — `airdrop.py` + `core/db.py`. **built**

## BOUNTY (quest/content)
11. Quest scraper — `bounty.py` — Galxe/Zealy/Layer3/TaskOn adapter registry. **adapter**
12. Quest verifier — `bounty.py` — on-chain (`eth_call`) and social condition checks before submit. **built**
13. Social engine — `bounty.py` — draft-first, rate-limited, review-gated posting. **built**
14. Content bounty — `bounty.py` — thread/article drafts, `draft -> reviewed -> posted` manual flow. **built**

## BUG BOUNTY
15. Program intel — `bugbounty_scope.py` — Immunefi/HackerOne/Bugcrowd/Cantina/Sherlock/Code4rena registry + filter (live, free, no passport KYC, clear max bounty). Immunefi adapter wired to the public program payload (fee/KYC fields); other platforms remain operator adapters. **built/adapter**
16. Scope parser — `bugbounty_scope.py` — in/out scope for domains (wildcards), contracts, repos. Out-of-scope wins; anything not positively in scope is **hard-blocked**. **built + tested**
17. Recon — `bugbounty_hunt.py` — subfinder/amass/httpx/katana/gau/nuclei/ffuf runners, scope-checked, dry-run by default. **built**
18. Web vuln hunter — `bugbounty_hunt.py` — JS endpoint analysis, API diff, IDOR/auth test plans using operator-owned accounts only. **built**
19. Smart contract static — `bugbounty_hunt.py` — Slither/Aderyn/Semgrep runners + pattern DB (ERC-4626 inflation, unchecked calls, MEV floor, governance, privileged mint, arbitrary call). **built**
20. Smart contract dynamic — `bugbounty_hunt.py` — Foundry fuzz/invariant, Echidna, Halmos runners. **built**
21. Fork/PoC engine — `bugbounty_hunt.py` — Anvil fork command, Foundry PoC template, profit validation. **built**
22. Code understanding — `bugbounty_hunt.py` — clone plan, Solidity call graph, git diff stat, architecture map. **built**
23. Triage/dedup — `bugbounty_scope.py` — similarity vs known issues/audits before PoC effort. **built**
24. Report generator — `bugbounty_scope.py` — Immunefi/HackerOne format with scope evidence; submission stays **manual**. **built**

## HACKATHON
25. Hackathon scout — `hackathon.py` — ETHGlobal/DoraHacks/Devpost/Colosseum/Encode/Gitcoin registry + prize filter. **built/adapter**
26. Sponsor prize matcher — `hackathon.py` — stacks overlapping sponsor prizes per idea. **built + tested**
27. Idea validator — `hackathon.py` — similarity vs past winners. **built**
28. Scaffold/builder — `hackathon.py` — Foundry starter files with sponsor integration notes. **built**
29. Test + deploy — `hackathon.py` — testnet deploy plan behind the approval gate. **plan-only**
30. Demo engine — `hackathon.py` — demo script, pitch, README generators. **built**
31. Submission packer — `hackathon.py` — repo/video/deploy/track checklist; submit stays manual. **built**

## Non-negotiable gates
- Scope hard block (16) runs before every recon/hunt tool (17-20).
- Money actions (2, 3, 29) require an approval record (7).
- Social/content (13, 14) never posts unreviewed drafts.
- Bug-bounty submission (24) and hackathon submission (31) are manual.
- User-decided skips override any scout pass (9).
