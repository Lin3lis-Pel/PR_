# GDPR PR Reviewer: the review service on Cloud Run

The service is `POST /review` (diff in, findings out) and `GET /healthz`. It never talks to
GitHub. The GitHub Action calls it; so can anything else that has the token. This page
deploys it to Google Cloud Run, with the OpenRouter key and the token in Secret Manager.

## Before you deploy: what this costs and where data goes

- **Data:** each request's diff goes to the service, then to OpenRouter and the upstream
  model provider. The service logs metadata only (sizes, counts, cost, latency, model),
  never the diff or the findings. Deploy it in an EU region if your callers expect that;
  OpenRouter and the provider are a separate transfer either way.
- **Money:** Cloud Run scales to zero, so an idle service costs nothing. Model spend is
  capped by the credit limit on the OpenRouter key, not by the service
  ([ADR 0006](../docs/adr/0006-bearer-token-and-the-cost-ceiling.md)). Set that limit
  first. Anyone with the token can spend up to it.
- **Access:** Cloud Run lets anyone reach the URL (`--allow-unauthenticated`); the service
  itself refuses every request without the bearer token. GitHub OIDC can replace the shared
  token later (same ADR).

## 1. One-time setup

You need the [gcloud CLI](https://cloud.google.com/sdk/docs/install), a Google Cloud
project with billing, and an OpenRouter key with a credit limit.

```powershell
gcloud auth login
gcloud config set project YOUR_PROJECT_ID
gcloud services enable run.googleapis.com secretmanager.googleapis.com artifactregistry.googleapis.com cloudbuild.googleapis.com
```

A service account for the service, allowed to read its two secrets and nothing else:

```powershell
gcloud iam service-accounts create gdpr-reviewer --display-name "GDPR PR Reviewer service"
```

## 2. Secrets

Type the OpenRouter key yourself when the first command waits for input (then press Enter
and Ctrl+Z, Enter on Windows, or Ctrl+D elsewhere). Nothing writes it to a file.

```powershell
gcloud secrets create openrouter-api-key --data-file=-
```

The bearer token is random and goes straight into Secret Manager. It is never printed or
saved to a file; step 4 reads it from there.

```powershell
python -c "import secrets; print(secrets.token_hex(32))" | gcloud secrets create gdpr-reviewer-token --data-file=-
```

```powershell
foreach ($s in 'openrouter-api-key','gdpr-reviewer-token') { gcloud secrets add-iam-policy-binding $s --member "serviceAccount:gdpr-reviewer@$(gcloud config get-value project).iam.gserviceaccount.com" --role roles/secretmanager.secretAccessor }
```

## 3. Deploy

From the repo root. Cloud Build builds the [Dockerfile](../Dockerfile), which holds only
`reviewer/` and `service/`; `.dockerignore` keeps `.env`, benchmark cases and field-test
data out of the build.

```powershell
gcloud run deploy gdpr-reviewer --source . --region europe-west1 --service-account "gdpr-reviewer@$(gcloud config get-value project).iam.gserviceaccount.com" --set-secrets "OPENROUTER_API_KEY=openrouter-api-key:latest,GDPR_REVIEWER_TOKEN=gdpr-reviewer-token:latest" --set-env-vars "GDPR_REVIEWER_MODEL=xiaomi/mimo-v2.6-pro,GDPR_REVIEWER_PROVIDER=xiaomi,GDPR_REVIEWER_CONFIG=v2" --allow-unauthenticated --max-instances 2 --concurrency 4 --memory 512Mi --timeout 120
```

- The model is chosen here, as in `.env` locally. The README's model chart shows the
  trade-off; MiMo pro is the cheapest model that scored at the top on the benchmark.
- `--max-instances 2` and `--concurrency 4` cap parallel reviews at 8.
- `--timeout 120` matches the Action's own wait for a reply.

Check it (the deploy command prints the URL):

```powershell
curl.exe -fsS https://YOUR-SERVICE-URL/healthz
```

It answers with the config and model names and no secrets.

## 4. Point the Action at it

In each repo that should be reviewed, add two repository secrets, read straight from Google
Cloud so the token never shows on screen (run these in that repo's folder, with the
[GitHub CLI](https://cli.github.com)):

```powershell
gh secret set GDPR_REVIEWER_URL --body (gcloud run services describe gdpr-reviewer --region europe-west1 --format "value(status.url)")
```

```powershell
gh secret set GDPR_REVIEWER_TOKEN --body (gcloud secrets versions access latest --secret gdpr-reviewer-token)
```

Then the workflow step is:

```yaml
- uses: Lin3lis-Pel/PR_/action@main
  with:
    service-url: ${{ secrets.GDPR_REVIEWER_URL }}
    service-token: ${{ secrets.GDPR_REVIEWER_TOKEN }}
```

Setup details, inputs and `.gdpr-reviewer.yml`: [action/README.md](../action/README.md).
This repo's own workflow keeps starting the service inside the job, so its PR checks do not
depend on the deployment.

## Updating and rotating

- **New code or model:** run the deploy command again. Each deploy is a new revision;
  `gcloud run services update-traffic gdpr-reviewer --to-revisions REVISION=100 --region
  europe-west1` rolls back.
- **New token:** add a secret version, redeploy (or update the service), then update
  `GDPR_REVIEWER_TOKEN` in every calling repo in the same change (ADR 0006).

## Run the image locally

```powershell
docker build -t gdpr-reviewer .
docker run --rm -p 8080:8080 --env-file .env -e GDPR_REVIEWER_TOKEN=local-test-token gdpr-reviewer
```
