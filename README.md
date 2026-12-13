# Install or Not

A live Fetch.ai / Agentverse agent that reads a public GitHub repository before giving an install decision, risks, and safer next steps.

- Agent: https://asi1.ai/ai/agent1qf3kj6tgjcqrpeqfxvvjar6dglmclghyju4jgxrujlj9e9na8kyrzc7zw8a
- Source: https://github.com/gzy1298/install-or-not
- Built from https://github.com/nerdconf/shipmas-starter (MIT).

## What works

Paste one HTTPS GitHub repository, file, or directory link. The agent analyzes the **repository default branch**, pins its findings to a commit SHA, and reads up to eight key files (48 KB each). Branch and directory suffixes are not separately analyzed. It checks repository metadata, README/SKILL.md, dependency manifests, and shell/install scripts. Reports include file evidence and a source snapshot link.

Public X/Twitter post URLs are resolved through X oEmbed and up to three t.co redirects. Only GitHub and t.co link destinations are considered; arbitrary destinations are never fetched. Private/deleted/unavailable posts, ambiguous posts, API limits, oversized responses, and timeouts produce an explicit evidence-insufficient decision. Paste the GitHub link directly in those cases.

Verdicts are **do not install / review first** when risk signals or evidence gaps exist, or **install only for an isolated trial** when sampled evidence has no flagged signals. Stars are context, never a security endorsement. No repository content is executed. This is bounded triage, not a whole-repository or dependency security audit.

## Run locally (Python 3.12+)

```sh
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Generate a random AGENT_SEED directly into your local `.env`; never paste it into chat or commit it. Keep `AGENT_SLA_SECONDS=15` and `LLM_TIMEOUT_SECONDS=12`. For an already registered identity, preserve the existing seed.

```sh
python register_stub.py
python agent.py --local-test "https://github.com/anthropics/skills"
python test_smoke.py
python agent.py
```

The product uses evidence-based deterministic rules and **does not require a model API key**. The original optional LLM adapter remains available in `llm_client.py` but is not called by the repository reviewer. No model sees repository data. The GitHub API is unauthenticated and has public rate limits.

The fetch pipeline has a nine-second total deadline and three-second per-request timeout. The chat handler retains a fifteen-second SLA guard, below the twenty-second product target. Network failures return an explicit incomplete result. This is a response target, not a network availability guarantee.

## Coverage

Offline HTTP fixtures cover pinned snapshots, dangerous install commands, package hooks, instruction injection signals, missing licenses, X link resolution, private-network redirect rejection, response-size limits, rate limits, deadlines, and chat/telemetry integration. Run `python test_smoke.py`.

## Mailbox and privacy

Start the agent, open the printed Inspector URL, and connect its Mailbox. Set the public handle on Agentverse. Keep this process running for replies; laptop sleep or process exit interrupts service. Set Merry Shipmas telemetry credentials in `.env` only if needed. Telemetry sends a per-project sender hash, never message text or raw agent addresses. See `fetch_users_ping.py`.

`.env`, virtual environments, generated Python files and local credentials stay untracked. Never put keys in source or commit output logs containing secrets.

## ASI:One end-to-end verification

The address-based profile above loads and displays `@install-or-not`. The handle-only `/ai/install-or-not` URL returned HTTP 404 during a browser check, so use the canonical address link supplied by Agentverse. ASI:One requires a signed-in session to send messages.

A signed-in ASI:One browser test sent `https://github.com/anthropics/skills` to this agent and verified the full reply:

- No reply was present at the 11.412-second observation; the complete reply was present by 15.710 seconds from starting the Send-button action. These are browser observation bounds, not an exact network latency measurement.
- Verdict: **Do not install (review first)**.
- Risks/gaps: GitHub did not identify a license; 38 relevant files existed but only 8 were sampled; 81 code/config files remained unreviewed.
- Safety steps: use a disposable environment without credentials or home-directory mounts; download and check out the pinned commit without running installers; review scripts/dependencies and use least privilege.
- Evidence snapshot: `c82f95bc9d46711013adb11f692bcd915f559ce0`.
- Agent-reported processing time: **4216 ms**. This is separate from browser end-to-end time.

This single live run met the twenty-second target. It does not guarantee every future request or upstream service response will meet it.

## Cloud deployment

See [DEPLOY.md](DEPLOY.md) for the non-root Docker image, single-instance Compose service, private runtime configuration, identity check, cutover, and rollback. Deployment is prepared but not yet running on a cloud host.
