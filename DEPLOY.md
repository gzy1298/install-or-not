# Persistent mailbox deployment

Status: deployment files prepared; no cloud host provisioned or verified yet.

Use an existing always-on Linux host with Docker Engine and Compose v2. One
container runs the Python agent as a non-root user. No host ports are published.
The existing Agentverse mailbox and handle stay registered; do not create a new
agent or generate a replacement seed.

## Identity and secrets

Transfer the existing local `.env` to the selected server over SSH/SCP, directly
to a private `.env` file. Do not paste its contents into chat, command arguments,
source code, GitHub, image build arguments, or logs. Set its permissions to 600.
The Docker build context is an explicit source-file allowlist and excludes `.env`
and `.git`. Compose injects `.env` only at container runtime. Host administrators
and the Docker daemon can access container environment variables.

`AGENT_EXPECTED_ADDRESS` in Compose pins the existing public identity. Startup
fails if the supplied seed derives a different address. Keep the state volume
private; it may hold SDK identity/state data.

## Cutover (one active instance)

1. Clone this repository on the selected host and check out the reviewed commit.
2. Transfer `.env` privately and run `chmod 600 .env`.
3. Verify Docker is already available and configured to start after reboot.
   Do not print `docker compose config` or container environment inspection;
   those can expose secrets.
4. Run `docker compose build`. Before stopping the local process, verify identity:
   `docker compose run --rm --no-deps agent python -c "from agent import create_uagent; a=create_uagent(); print(a.address)"`.
   This does not call `agent.run()` or start a second mailbox poller.
5. Stop the original laptop agent, then run `docker compose up -d --wait`.
6. Check `docker compose ps` and bounded logs for successful mailbox registration.
   The healthcheck only confirms the local agent port, not Agentverse delivery.
7. With no local process listening on port 8001, send a fresh GitHub link in the
   signed-in ASI:One chat. Record browser end-to-end time and verify verdict,
   risks, installation steps, and the cloud log receiving that query.
8. Restart the container and repeat the live test to verify recovery.

`restart: unless-stopped` restarts the container after exits and daemon restarts
unless explicitly stopped. A Docker healthcheck marking it unhealthy does not
itself restart a container. SDK mailbox reconnection handles transient network
failures. A sleeping/deallocated VM cannot serve requests; keep the host running.

## Updates and rollback

Pull and check out the intended commit, build, then run
`docker compose up -d --wait`. Keep the previous image/commit for rollback. To roll
back, check out that commit, rebuild, and start the same Compose service. Preserve
`.env` and the named state volume. Never use `down -v` for a normal update.

The lock file records the locally tested Python dependencies. The Linux image
still requires a build and smoke check on the target host before deployment can
be marked complete. No OS packages, firewall rules, paid plans, or system service
settings are changed by these deployment files.
