# Hosting the public demo

How the public demo (DECISION_LOG.md D-071) is deployed, updated, watched and rebuilt. It runs
the ingredient check only: no accounts, no planner, and none of the full API.

**Status:** the whole stack has run in Docker on the Mac (2026-12-27). The Oracle server isn't
created yet: Oracle had no free Arm capacity in any of Phoenix's three availability domains on
2026-12-27, so the server steps below haven't been run on a server yet.

## What runs where

One Oracle Cloud Always Free Arm server (VM.Standard.A1.Flex, Ubuntu 24.04), home region US
West (Phoenix), running Docker Compose ([infra/demo/compose.yaml](../infra/demo/compose.yaml)):

| Service | What it does | Reachable from |
|---|---|---|
| `caddy` | HTTPS with a Let's Encrypt certificate it renews itself; no access log | the internet, ports 80 and 443 |
| `app` | the demo app, `backend/app/demo`, as a non-root user on a read-only filesystem | Caddy only |
| `postgres` | CosIng and the rules; the app signs in as a role that can only read two tables | the app only |
| `ollama` | the fine-tuned cleanup model, `dewbetter-cleanup:q8_0`, kept loaded | the app only |

Postgres and Ollama sit on a Docker network with no route out. Every service restarts by itself
(`restart: unless-stopped`), and Docker starts at boot, so a reboot brings the demo back.

Secrets live in one file on the server, `infra/demo/.env`, which only its owner can read. It's
never in git or in a chat. [make-env.sh](../infra/demo/make-env.sh) writes it.

## Staying at $0

- The account is Free Tier with no payment method on file. Check it any time: Billing & Cost
  Management → Billing → Upgrade and Manage Payment should say **Plan type: Free Tier**. Never
  press any Upgrade button there.
- Only resources the console marks Always Free-eligible: the A1 shape, the Ubuntu image, the
  default boot volume (well under the free 200 GB), one VCN.
- Let's Encrypt certificates are free. The uptime monitor, not chosen yet, must be a free plan
  that needs no card.

## Oracle's idle rule

Oracle may reclaim an Always Free server if, over 7 days, its 95th-percentile CPU, its network
and (A1 only) its memory are all under 20%. A demo's CPU and network are nearly always low, so
memory decides. The model stays loaded so that memory should sit above 20% of the server's 6 GB with
real use, not made-up load. Whether it does is measured, not assumed: check it after a few days in the console: Compute → Instances →
dewbetter-demo → Monitoring (needs the Compute Instance Monitoring agent, which is on). If the
server is reclaimed anyway, rebuild it (below).

## First deploy

From the Mac, in the repo:

1. **Open the ports.** Console → Networking → Virtual cloud networks → `dewbetter-demo-vcn` →
   the security list used by its public subnet. Add two ingress rules, source `0.0.0.0/0`, TCP, ports `80`
   and `443`. SSH (22) is already there. Nothing else.
2. **Point the domain at the server.** In GoDaddy's DNS for the domain, add an **A** record:
   name `demo`, value the server's public IPv4 address.
3. **Install and copy everything:**
   ```sh
   infra/demo/deploy.sh ubuntu@<server address>
   ```
   It installs Docker from Docker's own repository, clones this repo, copies the model, and
   stops at its step 4 because there's no `.env` yet. It signs in with `~/.ssh/dewbetter_demo`.
   Until the demo is merged, add the branch: `infra/demo/deploy.sh ubuntu@<address> public-demo`.
4. **Write the secrets yourself, on the server:**
   ```sh
   ssh -i ~/.ssh/dewbetter_demo ubuntu@<server address>
   DewBetter/infra/demo/make-env.sh
   ```
   Type the domain (`demo.<your domain>`), and press Enter at both password prompts, so the
   server makes random ones that nobody needs to know.
5. **Run the deploy again.** It builds, sets up the database, loads the model, starts
   everything and waits for the health check:
   ```sh
   infra/demo/deploy.sh ubuntu@<server address>
   ```

## Update

Merge to `main`, then from the Mac. Until the demo is merged, deploy its branch, `public-demo`,
which has to be pushed first:

```sh
infra/demo/deploy.sh ubuntu@<server address>          # main
infra/demo/deploy.sh ubuntu@<server address> <tag>    # or a tag, branch or commit
```

`up.sh` is safe to rerun: the migrations and the CosIng loader only add what's missing, and the
read-only role is reset to the same grants. On the Mac a rerun took 18 seconds.

## Logs

```sh
ssh -i ~/.ssh/dewbetter_demo ubuntu@<server address>
cd DewBetter/infra/demo
docker compose ps                     # every service: up, and healthy where it has a check
docker compose logs --tail 100 app    # or caddy, postgres, ollama
```

What's in them: start-up lines, errors, and why the splitter read a photo
(`Cleanup model not used (timeout)`). What's never in them: photos, ingredient text, profiles,
visitor addresses or paths. uvicorn's access log is off, Caddy has no `log` directive, and
Postgres never logs a failing statement's text. Docker keeps at most 3 × 10 MB per service.

## Restart

```sh
docker compose restart app     # one service
docker compose up --detach     # anything that's down
sudo reboot                    # the whole server; the demo comes back by itself
```

## Roll back

Deploy the last commit that worked:

```sh
infra/demo/deploy.sh ubuntu@<server address> <last good commit or tag>
```

The demo only reads the ingredient tables, so older code runs against the same database.

## When the uptime monitor fires

The monitor checks `https://demo.<your domain>/health`, which runs a known list through the
matcher, the rules and the database. It says `{"status":"ok"}`, or 503 with what failed.

1. **Is the server running?** Console → Compute → Instances. If it's stopped, start it. If it's
   gone, rebuild it (below).
2. **Is the demo?** `ssh` in, then `docker compose ps`. Start anything that's down with
   `docker compose up --detach`, and read its log.
3. **503 `database`:** Postgres is down or full. `docker compose logs postgres`; `df -h` for
   disk space.
4. **503 `wrong answer`:** the ingredient tables changed or emptied. Rerun `up.sh`, which
   reloads them.
5. **No answer at all, but everything is up:** the certificate or DNS. `docker compose logs
   caddy`, and check the GoDaddy A record still points at the server's address.

Write what happened in [docs/incidents.md](incidents.md): only what really happened, with times.

## Rebuild from nothing

If Oracle reclaims or deletes the server: create a new one the same way (VM.Standard.A1.Flex,
Ubuntu 24.04, `dewbetter-demo-vcn`'s public subnet, a public IPv4 address, the
`~/.ssh/dewbetter_demo.pub` key), update the GoDaddy A record to its new address, and run the
first deploy again. Nothing on the server needs saving: the data comes from the CosIng snapshot
in git, the model from the Mac, and visitors' checks are never stored.

## Trying it on the Mac

With Docker Desktop running, in `infra/demo/`: an `.env` with `DEMO_SITE=http://:80` and two
random passwords, the model copied into `model/` (see [up.sh](../infra/demo/up.sh)), then
`./up.sh`. The page is at http://localhost, and at the Mac's address for a phone on the same
Wi-Fi. Plain HTTP: the real site is HTTPS. `docker compose down` stops it.
