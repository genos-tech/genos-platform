# uptime-dispatch

A Cloudflare Worker cron that starts genos-frontend's `uptime` workflow every 10 minutes.
GitHub's own schedule runs it only a few times a day. Runbook: genos-docs
`operations/ALERTS.md`, section "Uptime".

Nothing deploys this from CI. Test: `node --test tools/uptime-dispatch/worker.test.mjs`.

## Deploy (once)

1. GitHub → Settings → Developer settings → Fine-grained tokens → Generate new token.
   Resource owner `genos-tech`; repository access: only `genos-frontend`; repository
   permission **Actions: Read and write** and nothing else; set an expiry.
2. From this folder:

   ```sh
   npx wrangler login
   npx wrangler deploy
   npx wrangler secret put GH_DISPATCH_TOKEN   # paste the token at the prompt
   ```

3. Record the creation date and expiry in genos-docs `operations/SECRETS_INVENTORY.md`.

Never put the token in a file, a command argument, a chat or a task.

## Check

After 20 minutes, `workflow_dispatch` runs appear every 10 minutes:

```sh
gh run list -R genos-tech/genos-frontend --workflow uptime.yml --event workflow_dispatch
```

A full day should show about 144. A failed dispatch is logged in the Worker's logs.

## New token

Create it as in step 1, run `npx wrangler secret put GH_DISPATCH_TOKEN`, check, then
delete the old token on GitHub.
