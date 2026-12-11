# Running with Docker

| File | What it is for |
|---|---|
| `Dockerfile` | The recipe for the image: Python + packages + the app's code. No personal data. |
| `.dockerignore` | What the recipe must never copy in (database, keys, PDFs, MP3s, `.venv`, `.git`). |
| `docker/entrypoint.sh` | Runs when the container starts: back up DB → migrate → start gunicorn. |
| `requirements-docker.txt` | Extra packages for the container (gunicorn, the production web server). |
| `compose.yaml` | How to run it: port, data folders, settings file, restart policy. |
| `docker.env.example` | Template for `docker.env` (secrets — git-ignored, never committed). |
| `.github/workflows/docker-publish.yml` | GitHub Actions: on every push, test → build → publish to ghcr.io. |
| `.gitattributes` | Keeps `.sh` files in Linux line endings so they run in the container. |

## First run on this PC

```powershell
Copy-Item docker.env.example docker.env     # then edit: JSH_SECRET_KEY and JSH_SITE_PASSWORD
docker compose up -d --build                # build the image and start it in the background
docker compose ps                           # wait for "healthy"
```

Open http://localhost:8080. Stop `runserver` first: both would write to the same database file.

| Task | Command |
|---|---|
| Logs (Ctrl+C to leave) | `docker compose logs -f` |
| Stop / start | `docker compose stop` / `docker compose start` |
| Remove the container (data stays) | `docker compose down` |
| Update to the image GitHub built | `docker compose pull; docker compose up -d` |
| A shell inside the container | `docker compose exec app sh` |

## On another computer

1. Install Docker Desktop. Copy `compose.yaml`, your `docker.env`, and your `private_data` and `exams` folders.
2. If the package on GitHub is private: `docker login ghcr.io -u <github-user>` with a token that has `read:packages`.
3. `docker compose pull; docker compose up -d` (it downloads the image instead of building it).

## Online through a Cloudflare tunnel

Fill in `docker.env`: `JSH_ALLOWED_HOSTS=study.example.com`, `JSH_CSRF_TRUSTED_ORIGINS=https://study.example.com`,
`JSH_BEHIND_PROXY=true`, a strong `JSH_SITE_PASSWORD`, then `docker compose up -d`. Point the tunnel at
`http://localhost:8080`.
