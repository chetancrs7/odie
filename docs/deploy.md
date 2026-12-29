# Deploying the backend

This guide brings the API online on Google Cloud Run, with a Neon database, and fills its board every 6 hours from GitHub Actions. The web app comes later and will be deployed separately.

For running it afterwards, see [the runbook](runbook.md).

## 1. What you are deploying

| Part | Service | Free allowance (checked 2026-12-26) |
| --- | --- | --- |
| API with the agents and the MCP server | Google Cloud Run | 180,000 vCPU-seconds, 360,000 GiB-seconds and 2 million requests a month |
| Image builds | Google Cloud Build | 2,500 build minutes a month |
| Image storage | Google Artifact Registry | 0.5 GB. **The image is larger**, see below |
| Secrets | Google Secret Manager | 6 active secret versions |
| Database with pgvector | [Neon](https://neon.com/docs/introduction/plans) | 1 GB of storage and 100 compute hours a month per project |
| LLM | [Groq](https://console.groq.com/docs/rate-limits) | 100 requests and 200,000 tokens a day per model, 10 requests a minute |
| Sign-in | Auth0 or Zitadel | Enough for a demo |
| Scheduled refresh | GitHub Actions | Free for public repositories |
| Tracing, optional | Langfuse Cloud | Has a free plan |

**Cost.** At demo traffic, only storing the image goes beyond a free allowance: about $0.10 per GB and month for roughly 1.2 GB, and each deployment adds a version until you delete old ones. Google Cloud needs a payment card. Allowances change, so check the linked pages and set a [budget alert](https://cloud.google.com/billing/docs/how-to/budgets) of a few dollars.

**Why not Hugging Face Spaces?** Its [documentation](https://huggingface.co/docs/hub/spaces-overview) says that creating a Docker Space needs a paid plan, and that requests to ports other than 80, 443 and 8080 are blocked. Neon uses 5432.

AWS is not used in production. LocalStack, Terraform and the Lambda are for local development.

## 2. Prerequisites

- Accounts at Google Cloud, Neon, Groq, and Auth0 or Zitadel. Optional: [The Odds API](https://the-odds-api.com/) for real odds, Langfuse
- [uv](https://docs.astral.sh/uv/), [`gcloud`](https://cloud.google.com/sdk/docs/install) and `openssl` (part of Git Bash)
- Docker, if you want to try the image locally

Run all commands from the repo root in Bash (on Windows, in Git Bash).

## 3. The quant model

The image contains `backend/data/models/quant_v1.json` and `quant_v1.meta.json`, which are committed. There is nothing to do for the first deployment.

To replace the model:

```bash
make download-data
make train-quant
git add backend/data/models/quant_v1.json backend/data/models/quant_v1.meta.json
git commit -m "chore: update the quant model"
```

If a file is missing, the image build stops at its `COPY` line.

## 4. Database

1. Create a project at [neon.com](https://neon.com) in a region close to Cloud Run's, for example AWS US East (Ohio) for `us-central1`.
2. Under **Connect**, copy the connection string.
3. Change its start from `postgresql://` to `postgresql+psycopg://`. That is your `DATABASE_URL`.

The migrations turn on the `vector` extension and create the tables. They run when the API starts (`AUTO_MIGRATE_ON_STARTUP=true`).

## 5. Sign-in

**Auth0**

1. **Applications > APIs > Create API**, with the identifier `https://odie-api` and RS256. This is `OIDC_AUDIENCE`.
2. **Applications > Create Application > Single Page Application**. Its client ID is `OIDC_CLIENT_ID`.
3. `OIDC_ISSUER` is `https://<domain>/`, **with** the slash at the end.

**Zitadel**

1. Create a project and in it an application of the type User Agent with PKCE. Set its access tokens to JWT.
2. `OIDC_ISSUER` is the address of the instance, **without** a slash at the end. `OIDC_CLIENT_ID` and `OIDC_AUDIENCE` are both the client ID.

Add the web app's callback address to the allowed ones once it is known, see [the frontend guide](deploy-frontend.md#3-deploy-to-vercel). Guests can use the API without any of this. The local Keycloak must not be used in production.

## 6. Settings

```bash
cp .env.production.example .env.prod
openssl rand -hex 32   # for GUEST_TOKEN_SECRET
openssl rand -hex 32   # for INTERNAL_API_TOKEN
```

Fill in every `replace_me` in `.env.prod`. The comments explain each value. Only `ODDS_API_KEY` can stay as it is, for made-up odds. Git ignores this file; do not send it to anyone.

Then check it. The brackets keep the settings out of the rest of your session:

```bash
( set -a; . ./.env.prod; set +a; make prod-readiness ARGS="--check-oidc --check-llm" )
```

All lines should say `[OK]`. The check also reads your local `.env` files, so a variable that is missing in `.env.prod` can be filled from there without a sign.

To check the database too, create its tables first. This is optional, as the API does it by itself:

```bash
( set -a; . ./.env.prod; set +a; make db-migrate && make prod-readiness ARGS="--check-db" )
```

**Sample data, optional.** Past cases ("precedents") and news only come from the sample data; without them, reports have fewer sources. It also adds 50 made-up matches with analyses, so use it for a demo only. It must happen before the first refresh, because it does nothing if there are matches:

```bash
( set -a; . ./.env.prod; set +a; make db-seed-fast )
```

## 7. Google Cloud, once

Create a project with billing in the [console](https://console.cloud.google.com/). Then:

```bash
export PROJECT=<project-id> REGION=us-central1
gcloud auth login
gcloud config set project "$PROJECT"
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com

# Cloud Build runs as this account and must be allowed to deploy
NUMBER=$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')
gcloud projects add-iam-policy-binding "$PROJECT" --condition=None \
  --member="serviceAccount:$NUMBER-compute@developer.gserviceaccount.com" --role=roles/run.builder

# The API gets an account of its own, which can only read the secrets
gcloud iam service-accounts create odie-api
```

Save the secrets from `.env.prod`:

```bash
( . ./.env.prod
  for name in DATABASE_URL GROQ_API_KEY GUEST_TOKEN_SECRET INTERNAL_API_TOKEN ODDS_API_KEY; do
    printf '%s' "${!name}" | gcloud secrets create "$name" --data-file=-
    gcloud secrets add-iam-policy-binding "$name" --role=roles/secretmanager.secretAccessor \
      --member="serviceAccount:odie-api@$PROJECT.iam.gserviceaccount.com"
  done )
```

With Langfuse, add `LANGFUSE_SECRET_KEY` to the list here and to `--set-secrets` in the next section.

## 8. Deploy

Optional: `make docker-build-backend` builds the same image locally and shows problems earlier.

```bash
# Everything that is not secret. gcloud only reads this format if the name ends in .env.
grep -vE '^(DATABASE_URL|GROQ_API_KEY|GUEST_TOKEN_SECRET|INTERNAL_API_TOKEN|ODDS_API_KEY|LANGFUSE_SECRET_KEY)=' .env.prod > prod-vars.env

gcloud run deploy odie-api --source backend --region "$REGION" \
  --service-account "odie-api@$PROJECT.iam.gserviceaccount.com" \
  --env-vars-file prod-vars.env \
  --set-secrets "DATABASE_URL=DATABASE_URL:latest,GROQ_API_KEY=GROQ_API_KEY:latest,GUEST_TOKEN_SECRET=GUEST_TOKEN_SECRET:latest,INTERNAL_API_TOKEN=INTERNAL_API_TOKEN:latest,ODDS_API_KEY=ODDS_API_KEY:latest" \
  --port 7860 --cpu 1 --memory 2Gi --cpu-boost \
  --min-instances 0 --max-instances 1 --concurrency 20 --timeout 900 \
  --allow-unauthenticated
```

- The command uploads `backend/` as it is on your disk, also changes that you have not committed. `backend/.gcloudignore` keeps `.env` files out.
- **`--max-instances 1` matters.** Rate limits and the lock that runs one analysis at a time are in the memory of the process.
- **`--timeout 900`** is needed because a board refresh is one request that can take minutes. The default is 5 minutes.
- **`--allow-unauthenticated`** only means that Google lets requests through. The API checks its own tokens.
- 1 vCPU and 2 GiB last for about 50 hours of answering requests a month within the free allowance. In a local test, the container used less than 500 MB.
- The first build takes several minutes, mostly for PyTorch.

**Check it:**

```bash
export API=<the Service URL that the command printed>
curl -s $API/api/v1/healthz   # {"status":"ok","env":"production"}
curl -s $API/api/v1/readyz    # {"status":"ready","db":"ok"}
```

`$API/docs` shows the Swagger UI. Cloud Run [reserves some paths that end in "z"](https://cloud.google.com/run/docs/known-issues). If `healthz` returns an error page from Google, see [Troubleshooting](#11-troubleshooting).

Check that nobody can avoid the guest limit with a false address. Google does not document that Cloud Run adds the real address at the end of `X-Forwarded-For`, so do this before a public launch:

```bash
for i in $(seq 11); do
  curl -s -o /dev/null -w '%{http_code}\n' -X POST -H "X-Forwarded-For: 192.0.2.$i" $API/api/v1/guest-token
done
```

The last line must be `429`. After that, a request from another network, such as a phone, must still return `200`. Your own address gets no new guest tokens for an hour.

## 9. The board and its schedule

1. In the GitHub repository, open **Settings > Secrets and variables > Actions** and add two secrets:
   - `ODIE_API_URL`: the Service URL, without `/api/v1`
   - `ODIE_INTERNAL_TOKEN`: the `INTERNAL_API_TOKEN` from `.env.prod`
2. Open **Actions > Refresh board > Run workflow**. It waits up to 3 minutes for the API, fetches the odds and analyzes the next matches. Use 1 or 2 matches for the first run.
3. Look at the board. It needs a token, which guests get for free:

   ```bash
   TOKEN=$(curl -s -X POST $API/api/v1/guest-token | sed 's/.*"access_token":"\([^"]*\)".*/\1/')
   curl -s $API/api/v1/board -H "Authorization: Bearer $TOKEN"
   ```

   Analyzed matches have `"has_analysis": true`. With no match in the next 24 hours there is nothing to analyze; run it again with a larger `window_hours`.

From now on it runs every 6 hours. To run it from your computer instead: `ODIE_API_URL=$API ODIE_INTERNAL_TOKEN=... make prod-board-refresh`.

**Mind Groq's daily limit.** Each match takes 3 calls of the large model. 8 matches, 4 times a day, are 96 of the 100 free calls, which leaves almost nothing for visitors. Add the repository **variable** `ODIE_BOARD_MAX_MATCHES` with a smaller number, such as `3`, or use a paid Groq plan.

## 10. Updates and rollback

- **New version:** pull `main` and repeat the deploy command from [section 8](#8-deploy). The old version answers until the new one is up. If the new one does not start, for example because of a failed migration, the old one stays.
- **Changed setting:** the same, or `gcloud run services update odie-api --region "$REGION" --update-env-vars NAME=value`.
- **Changed secret:** `printf '%s' "$VALUE" | gcloud secrets versions add NAME --data-file=-`, then deploy again. A running container keeps the old value. Destroy old versions, as only 6 active ones are free.
- **Rollback:** list the versions and send all requests to an older one. Migrations are not undone.

  ```bash
  gcloud run revisions list --service odie-api --region "$REGION"
  gcloud run services update-traffic odie-api --region "$REGION" --to-revisions <revision>=100
  ```

  The next deployments stay without traffic until you run `gcloud run services update-traffic odie-api --region "$REGION" --to-latest`.
- **Old images** cost storage. Delete them in the console under **Artifact Registry > cloud-run-source-deploy**, or add a cleanup policy there.

## 11. Troubleshooting

Logs: `gcloud run services logs read odie-api --region "$REGION" --limit 100`

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| The build fails at `COPY data/models/...` | The quant model is missing | See [section 3](#3-the-quant-model) |
| The build fails with a permission error | The build account has no `roles/run.builder`, or it is only minutes old | Repeat that command from [section 7](#7-google-cloud-once), wait, try again |
| "The container failed to start and listen on the port" | The logs have the reason | See the next two rows |
| `Invalid production configuration: ...` | An unsafe setting | Fix the named variable |
| `migration failed` | Wrong `DATABASE_URL`, or Neon is not reachable | Read the error in the logs, run `--check-db` from [section 6](#6-settings) |
| `readyz` returns 503 | The database is not reachable | Check the project in the Neon console, and whether its monthly allowance is used up |
| `healthz` returns an error page from Google | The path is reserved | Use `/` or `/api/v1/readyz` to check the API, and remove `--wait-healthz 180` from `refresh-board.yml` |
| `/internal/*` returns 401 | `ODIE_INTERNAL_TOKEN` differs from `INTERNAL_API_TOKEN` | Set both to the same value |
| Signing in works but the API returns 401 | `OIDC_ISSUER` or `OIDC_AUDIENCE` is wrong | Run `--check-oidc`. The issuer must match exactly, including a slash at the end |
| All analyses are `NO_SIGNAL` | Groq key missing or its limit reached, or the MCP server did not start | Search the logs for `429` and `[mcp]` |
| "Quant model unavailable, using the odds instead" | The model in the image does not match the code | Train it again, see [section 3](#3-the-quant-model) |
| The memory limit was exceeded | Real embeddings need more memory | Raise `--memory` |
| The board refresh stops running after about 2 months | GitHub turns off schedules in public repositories after 60 days without activity | Turn it on again in the Actions tab |

## 12. Known limitations

- **Cold starts.** Without requests the container stops, and the next request waits until a new one has started. `--min-instances 1` avoids this but costs money.
- **One container.** Analyses run one after the other. More containers need a shared store for rate limits and the lock.
- **Rate limits restart with the container**, so guests can get more than their limit after a pause.
- **The guest limit per IP address depends on `TRUSTED_PROXY_COUNT`**, see [the architecture notes](architecture.md#rate-limits). 1 is for Cloud Run alone. A load balancer in front of it adds two addresses, so it needs 2, and the `run.app` address must then be closed with `--ingress internal-and-cloud-load-balancing`.
- **Traces may arrive late.** The container only gets CPU time while it answers requests, and Langfuse sends traces in the background.
- **Made-up odds.** Without a valid odds key, or if The Odds API fails, the board shows synthetic matches. `ODDS_USE_SYNTHETIC_FALLBACK=false` turns that off.
- **Neon sleeps** after 5 minutes without queries. The first query then takes a little longer.
- **Changed models.** The image only loads the two Hugging Face models that it contains. For another `RAG_RERANK_MODEL`, change the `Dockerfile` too.

## 13. Removing everything

```bash
gcloud run services delete odie-api --region "$REGION"
gcloud artifacts repositories delete cloud-run-source-deploy --location "$REGION"
```

Then delete the secrets, or the whole Google Cloud project, the Neon project, which **deletes all user data**, and the two GitHub secrets. Turn off the workflow in the Actions tab, or it fails every 6 hours.
