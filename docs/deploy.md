# Deployment Guide (Local macOS, Oracle Always Free, and Hetzner)

Optz-Spark uses one `docker-compose.yml` and three zero-flag `make` commands
across local macOS and Ubuntu Linux VMs. FastAPI serves both the static Next.js
UI and `/api/*` from `http://127.0.0.1:8000`, while every internal service
binds strictly to `127.0.0.1`.

## Commands (Identical Everywhere)

- **Local only** (`http://127.0.0.1:8000`):

```bash
make local
```

- **Public HTTPS (free instant `*.trycloudflare.com` URL, zero open ports)**:

```bash
make public
```

- **Public HTTPS with a custom domain**:

```bash
make public DOMAIN=optz.yourdomain.com TUNNEL_TOKEN=<token>
```

- **Use 2 Spark workers** (`12 GB+` RAM recommended):

```bash
make public WORKERS=2
```

- **Stop everything** (Docker, FastAPI, Celery, and Cloudflare Tunnel; volumes preserved):

```bash
make stop
```

## Oracle Always Free / Hetzner VM Checklist

1. Provision an **Ubuntu 24.04 ARM64** VM (`Oracle Ampere A1` `2 OCPU / 12 GB`
   or `Hetzner CAX21`/`CAX31`).
2. Keep all inbound firewall ports closed except SSH (`22`).
3. Clone this repository and run `make public`.
4. Copy the printed `Public HTTPS` URL and generated login credentials.
