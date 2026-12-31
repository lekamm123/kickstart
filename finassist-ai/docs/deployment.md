# Deployment

**The app has no login.** Anyone who can open it can use it, and in live mode can spend your
allowances. Keep it on your own computer, or put a login in front of it as shown below.

| Option | Good for | Who can open it | Status |
|---|---|---|---|
| Docker Compose on your computer | Development and demos | Only you | Tested |
| The same on a small cloud server, through an SSH tunnel | Showing it from elsewhere | People with SSH access | Not tested |
| AWS server with HTTPS and a password | Demos with the real model, on only when needed | People with the password | Deployed 2026-12-30. Update and delete not tested |
| Google Cloud Run with Identity-Aware Proxy | Sharing with named people | Google accounts you list | Not tested |

The cloud steps follow the providers' documentation as read on 2026-12-28. Only the AWS option
has been deployed, and every cloud option can cost money.

## What any host must provide

- About 2 GB of memory for the API and 0.5 GB for the web page. The image includes the search model.
- **One copy of the API only.** Profiles, conversations, the article index and the Alpha Vantage
  count are held in memory. A restart clears them, and two copies would not agree.
- WebSocket support for the web page.
- Outgoing internet access in live mode. Demo mode needs none.

## Docker Compose on your computer

```bash
docker compose --env-file .env.example up --build -d --wait   # demo mode
uv run python scripts/smoke_test.py
docker compose down                                           # stop
```

Open http://localhost:8501. Leave out `--env-file .env.example` to use your own `.env`. If it says
`APP_MODE=live` with OpenAI, each question costs money.

## A cloud server with an SSH tunnel

Compose binds every port to `127.0.0.1`, so nothing is open to the internet. That is what makes
this option safe: do not change it.

1. Create a Linux server with at least 4 GB of memory. Allow only SSH (port 22) in its firewall.
2. Install Docker with the Compose plugin: https://docs.docker.com/engine/install/
3. On the server:

   ```bash
   git clone https://github.com/lekamm123/kickstart.git
   cd kickstart/finassist-ai
   docker compose --env-file .env.example up --build -d --wait
   ```

4. On your own computer, open the tunnel and leave it running:

   ```bash
   ssh -N -L 8501:127.0.0.1:8501 you@SERVER_ADDRESS
   ```

5. Open http://localhost:8501.

To update, run `git pull` and the `docker compose` command again. Delete the server when you finish.

## AWS with a password

[`deploy/aws`](../deploy/aws) creates one Ubuntu server (`t3.medium`) that runs the app in live mode.
Caddy adds HTTPS and one shared user name and password. The API and SSH are not open to the internet.
The API keys are stored encrypted in Parameter Store.

![AWS deployment: visitors reach Caddy over HTTPS, which passes them to the web page and API on one server](architecture-aws.png)

[The same diagram as a PDF](architecture-aws.pdf)

Costs in us-east-1, read on 2026-12-30: about 5 cents an hour while it is on ($0.0416 for the server
and $0.005 for its address), and about $5 a month for the address and disk even when it is off. OpenAI
usage is extra. The server turns itself off 8 hours after each start.

First set a spending limit at OpenAI, and sign in to the AWS CLI with an administrator that is not the
root user. Then, from the `finassist-ai` folder:

```bash
export AWS_PROFILE=your-profile
alias aws-app="uv run --with boto3 --with bcrypt python deploy/aws/manage.py"
aws-app settings   # copies the keys from .env, encrypted, and makes a password
aws-app create     # creates the server and prints the link
aws-app password   # shows the user name and password to share
aws-app stop       # turns it off; start turns it on again with the same link
aws-app update     # gets the latest version from GitHub
aws-app delete     # removes everything, including the stored keys
```

- The first start took about 11 minutes, because the server builds the app.
  Later starts take about a minute and a half. The page can answer sooner and then drop once.
- The server runs what is on GitHub, not the files on your computer.
- The link uses sslip.io, a free service that turns an IP address into a name, so that a certificate
  can be issued. No domain is needed.
- Everyone shares one password and the same daily allowances. Use invented figures only.

## Google Cloud Run with a login

[`deploy/cloudrun.yaml`](../deploy/cloudrun.yaml) runs the web page and the API as two containers in
one service. Only the web page receives traffic. The API is reachable only by the web page, over
`localhost`. Identity-Aware Proxy (IAP) asks each visitor to sign in with a Google account.

1. Install the [gcloud CLI](https://docs.cloud.google.com/sdk/docs/install), then set your values:

   ```bash
   export PROJECT=your-project REGION=us-central1
   gcloud config set project $PROJECT
   gcloud services enable run.googleapis.com cloudbuild.googleapis.com \
     artifactregistry.googleapis.com iap.googleapis.com
   gcloud artifacts repositories create finassist --repository-format=docker --location=$REGION
   ```

2. Build the image from the `finassist-ai` folder:

   ```bash
   gcloud builds submit --tag $REGION-docker.pkg.dev/$PROJECT/finassist/app --timeout=30m
   ```

   `.gcloudignore` and `.dockerignore` keep `.env` out of the upload and the image.

3. Deploy, then turn on the login:

   ```bash
   sed "s|IMAGE|$REGION-docker.pkg.dev/$PROJECT/finassist/app|" deploy/cloudrun.yaml > /tmp/service.yaml
   gcloud run services replace /tmp/service.yaml --region=$REGION
   gcloud run services update finassist --region=$REGION --iap
   ```

4. Allow IAP to call the service, and choose who may open it. Follow
   [Configure IAP for Cloud Run](https://docs.cloud.google.com/run/docs/securing/identity-aware-proxy-cloud-run)
   for the two permission commands. A project without an organization may also need its own
   OAuth client, which that page explains.
5. Open the service's address in a private window. **It must ask you to sign in.** If it does not,
   delete the service.

For live mode, store each key in Secret Manager and refer to it in `cloudrun.yaml`. Never write a
key in the file. Set a spending limit at OpenAI first.

To remove everything: `gcloud run services delete finassist --region=$REGION`, then delete the
`finassist` repository in Artifact Registry.

## Before real users

A login in front of the app is not enough for real people's data. See
[security.md](security.md#before-any-public-deployment) for the full list.
