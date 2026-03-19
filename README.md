# Video → Audio Converter

An AI agent that converts video files to MP3 audio. Built with [Google ADK](https://google.github.io/adk-docs/), Vertex AI (Gemini), and an MCP server that handles the actual ffmpeg conversion.

## Architecture

```
Browser / API client
       │
       ▼
  agent (port 8000)          ← FastAPI + Google ADK + Gemini
       │  SSE
       ▼
  mcp-server (port 8001)     ← MCP tool server with ffmpeg
       │
  shared Docker volume       ← files exchanged between containers
```

## Prerequisites

- [Docker](https://docs.docker.com/get-docker/) with Compose v2
- A Google Cloud project with the **Vertex AI API** enabled
- A service account with the **Vertex AI User** role (`roles/aiplatform.user`)

### Enable the API and grant the role (run as a project owner)

```bash
gcloud services enable aiplatform.googleapis.com --project=YOUR_PROJECT

gcloud projects add-iam-policy-binding YOUR_PROJECT \
  --member="serviceAccount:YOUR_SA@YOUR_PROJECT.iam.gserviceaccount.com" \
  --role="roles/aiplatform.user"
```

## Setup

1. **Clone the repo and enter the directory**

   ```bash
   git clone <repo-url> && cd <repo-dir>
   ```

2. **Create your `.env` file**

   ```bash
   cp .env.example .env
   ```

   Fill in the values:

   | Variable | Description |
   |----------|-------------|
   | `GOOGLE_CLOUD_PROJECT` | Your GCP project ID |
   | `GOOGLE_CLOUD_LOCATION` | Vertex AI region (e.g. `us-central1`) |
   | `GOOGLE_APPLICATION_CREDENTIALS_HOST_PATH` | Absolute path to your service account key JSON on the host machine |

3. **Place your service account key** at the path set in `GOOGLE_APPLICATION_CREDENTIALS_HOST_PATH`.

## Running

```bash
docker compose up --build
```

| Service | URL |
|---------|-----|
| Agent (UI + API) | http://localhost:8000 |
| MCP server | http://localhost:8001 |

Both containers expose a `/health` endpoint that returns `{"status": "ok"}` when ready.

## Usage

### Browser

Open http://localhost:8000, select a video file, and click **Convert to MP3**. The converted file downloads automatically.

### API

```bash
curl -X POST http://localhost:8000/convert \
  -F "file=@/path/to/video.mp4" \
  --output audio.mp3
```

### Supported formats

`.mp4`, `.avi`, `.mov`, `.mkv`, `.webm`, `.flv`, `.wmv`, `.m4v`, `.3gp`, `.ts`, `.mpeg`, `.mpg`, `.m2ts`, `.vob`

## Dev Container (VS Code)

This repo includes a dev container configuration. Ports `8000` and `8001` are forwarded to your host automatically when the container starts.

1. Open the repo in VS Code
2. When prompted, click **Reopen in Container**
3. Run `docker compose up --build` in the integrated terminal
