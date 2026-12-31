# Hosting the public demo

How the public demo (DECISION_LOG.md D-071, D-073) is deployed, updated, watched and rebuilt.
It runs the ingredient check only: no accounts, no planner, and none of the full API.

**Status:** running on an Oracle Always Free Micro since 2026-12-30, without the model (D-073).
The first deploy below was run on it as written.

## What runs where

One Oracle Cloud Always Free AMD server, VM.Standard.E2.1.Micro: 1 GB of memory and 1/8 of a
CPU core that can borrow more (`nproc` says 2). Ubuntu 24.04, home region US West (Phoenix).
Oracle never had free Arm (A1) capacity, so the planned 6 GB server never came (D-073). It runs
Docker Compose ([infra/demo/compose.yaml](../infra/demo/compose.yaml)):

| Service | What it does | Reachable from |
|---|---|---|
| `caddy` | HTTPS with a Let's Encrypt certificate it renews itself; no access log | the internet, ports 80 and 443 |
| `app` | the demo app, `backend/app/demo`, as a non-root user on a read-only filesystem | Caddy only |
| `postgres` | CosIng and the rules; the app signs in as a role that can only read two tables | the app only |

No model: 1 GB has no room for it, so the rule-based splitter reads every photo, and the page
says so at the top. On a server with about 4 GB or more,
[compose.model.yaml](../infra/demo/compose.model.yaml) adds Ollama with the fine-tuned cleanup
model, `dewbetter-cleanup:q8_0` (below, "With the model").

Postgres (and Ollama) sit on a Docker network with no route out. Every service restarts by itself
(`restart: unless-stopped`), and Docker starts at boot, so a reboot brings the demo back.

Swap is zram: compressed, in memory, as large as the memory itself
([zram_swap.sh](../infra/demo/zram_swap.sh)). Never a swap file on disk, where memory paged out
could hold a visitor's photo or text after the request.

Secrets live in one file on the server, `infra/demo/.env`, which only its owner can read. It's
never in git or in a chat. [make-env.sh](../infra/demo/make-env.sh) writes it.

## Staying at $0

- The account is Free Tier with no payment method on file. Check it any time: Billing & Cost
  Management → Billing → Upgrade and Manage Payment should say **Plan type: Free Tier**. Never
  press any Upgrade button there.
- Only resources the console marks Always Free-eligible: the E2.1.Micro shape (up to two per
  account), the Ubuntu image, the default boot volume (well under the free 200 GB), one VCN.
- Let's Encrypt certificates are free. The uptime monitor, not chosen yet, must be a free plan
  that needs no card.

## Oracle's idle rule

Oracle may reclaim an Always Free server if, over 7 days, its 95th-percentile CPU and its network
are both under 20% (memory counts only on A1). A demo that few people visit will likely count
as idle, and Oracle's page doesn't say whether reclaiming means stopped or deleted. The demo
makes no load of its own to dodge the rule. Instead the uptime monitor says when it's gone, and
the rebuild below brings it back. Watch the numbers in the console: Compute → Instances → the
server → Monitoring (the Compute Instance Monitoring agent is on).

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
   It installs Docker from Docker's own repository, turns on zram swap on a small server,
   clones this repo, and stops at its step 4 because there's no `.env` yet. It signs in with
   `~/.ssh/dewbetter_demo`. Until D-073 is merged, add the branch:
   `infra/demo/deploy.sh ubuntu@<address> demo-micro`.
4. **Write the secrets yourself, on the server:**
   ```sh
   ssh -i ~/.ssh/dewbetter_demo ubuntu@<server address>
   DewBetter/infra/demo/make-env.sh
   ```
   Paste one line at a time: a second line pasted with `ssh` is lost while it connects. Type
   the domain (`demo.<your domain>`), press Enter at both password prompts, so the server makes
   random ones that nobody needs to know, and answer **N** to the model on the Micro.
5. **Run the deploy again.** It builds, sets up the database, starts everything and waits for
   the health check:
   ```sh
   infra/demo/deploy.sh ubuntu@<server address>
   ```

## Update

Merge to `main`, then from the Mac. Until D-073 is merged, deploy its branch, `demo-micro`,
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
docker compose logs --tail 100 app    # or caddy, postgres (and ollama with the model)
```

What's in them: start-up lines, errors, and, with the model, why the splitter read a photo
(`Cleanup model not used (timeout)`). What's never in them: photos, ingredient text, profiles,
visitor addresses or paths. uvicorn's access log is off, Caddy has no `log` directive, and
Postgres never logs a failing statement's text. Caddy still logs a request that fails, such as
a 502 while the app starts, so its log filter drops the request from every line
([incidents.md](incidents.md)); `infra/demo/check_caddy_logs.sh` checks that in CI. Docker
keeps at most 3 × 10 MB per service.

## Restart

```sh
docker compose restart app     # one service
docker compose up --detach     # anything that's down
sudo reboot                    # the whole server; the demo comes back by itself
```

On 2026-12-31 a reboot took 116 s from the command to `/health` answering 200 from outside.
Caddy answered from 77 s, with 502s until the app was up.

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

If Oracle reclaims or deletes the server: create a new one the same way. Pick the shape first,
**VM.Standard.E2.1.Micro** (Change shape → Virtual machine → Specialty and previous
generation), then the image, **Canonical Ubuntu 24.04**, whose build name has no `aarch64`.
Then `dewbetter-demo-vcn`'s public subnet, a public IPv4 address and the
`~/.ssh/dewbetter_demo.pub` key. Check both shape and image on the review page: the form has
reset them after errors. Update the GoDaddy A record to the new address, and run the first
deploy again. Nothing on the server needs saving: the data comes from the CosIng snapshot in
git, and visitors' checks are never stored.

## With the model

On a server with about 4 GB of memory or more, such as an Arm A1 if Oracle ever has one: answer
**y** to make-env.sh's model question, which adds `COMPOSE_FILE=compose.yaml:compose.model.yaml`
to `.env`. Then deploy.sh copies the model from the Mac (`ml/outputs/gguf/`, 500 MB) and up.sh
loads it into Ollama. To switch an existing server, add or remove that line in `.env` and deploy
again.

## Trying it on the Mac

With Docker Desktop running, in `infra/demo/`: an `.env` with `DEMO_SITE=http://:80` and two
random passwords, then `./up.sh`. For the model too, add the `COMPOSE_FILE` line above and copy
the model into `model/` (see [up.sh](../infra/demo/up.sh)). The page is at http://localhost, and at the Mac's address for a phone on the same
Wi-Fi. Plain HTTP: the real site is HTTPS. `docker compose down` stops it.
