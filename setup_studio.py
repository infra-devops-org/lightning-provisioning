#!/usr/bin/env python3
"""
Idempotent deployment of Ollama + Open WebUI on a Lightning.ai T4 Studio.

Usage:
    python setup_studio.py

Requires env vars:
    LIGHTNING_USER_ID  — from lightning.ai -> Settings -> Keys -> Programmatic Login
    LIGHTNING_API_KEY  — idem
"""

import os
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# ── Validate credentials ──────────────────────────────────────────────────────
for var in ("LIGHTNING_USER_ID", "LIGHTNING_API_KEY"):
    if not os.environ.get(var):
        print(f"[ERROR] Env var {var} is not set.")
        print("  -> lightning.ai -> Settings -> Keys -> Programmatic Login")
        sys.exit(1)

from lightning_sdk import Studio, Machine  # noqa: E402 (after env check)
from lightning_sdk.status import Status

STUDIO_NAME = "ollama-gemma4"
TARGET_MACHINE = Machine.T4

# ── Docker Compose stack ──────────────────────────────────────────────────────
DOCKER_COMPOSE = """\
services:

  ollama:
    image: ollama/ollama:latest
    container_name: ollama
    restart: unless-stopped
    ports:
      - "11434:11434"
    volumes:
      - ollama_data:/root/.ollama
    environment:
      - OLLAMA_KEEP_ALIVE=24h
    deploy:
      resources:
        reservations:
          devices:
            - driver: nvidia
              count: all
              capabilities: [gpu]

  model-puller:
    image: curlimages/curl:latest
    container_name: model-puller
    depends_on:
      - ollama
    restart: "no"
    entrypoint:
      - sh
      - -c
      - |
        echo 'Waiting for Ollama...';
        until curl -sf http://ollama:11434/api/tags > /dev/null; do sleep 3; done;
        echo 'Pulling gemma4:e4b...';
        curl -X POST http://ollama:11434/api/pull -H 'Content-Type: application/json' -d '{"name": "gemma4:e4b"}';
        echo 'Model ready!';

  open-webui:
    image: ghcr.io/open-webui/open-webui:main
    container_name: open-webui
    restart: unless-stopped
    ports:
      - "3000:8080"
    environment:
      - OLLAMA_BASE_URL=http://ollama:11434
    volumes:
      - webui_data:/app/backend/data
    depends_on:
      - ollama

volumes:
  ollama_data:
  webui_data:
"""

# ── Setup script (runs inside the Studio) ────────────────────────────────────
SETUP_SCRIPT = """\
#!/bin/bash
set -e

echo "=== 1. GPU check ==="
nvidia-smi

echo "=== 2. Docker installation ==="
if ! command -v docker &> /dev/null; then
    curl -fsSL https://get.docker.com | sh
    sudo systemctl enable --now docker
    sudo usermod -aG docker "$USER"
    echo "[OK] Docker installed"
else
    echo "[SKIP] Docker already installed: $(docker --version)"
fi

echo "=== 3. NVIDIA Container Toolkit ==="
if ! dpkg -l | grep -q nvidia-container-toolkit; then
    curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey \\
      | sudo gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg

    curl -s -L https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \\
      | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \\
      | sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list

    sudo apt-get update -q
    sudo apt-get install -y nvidia-container-toolkit
    sudo nvidia-ctk runtime configure --runtime=docker
    sudo systemctl restart docker
    echo "[OK] NVIDIA toolkit installed"
else
    echo "[SKIP] NVIDIA toolkit already installed"
fi

echo "=== 4. Stack launch ==="
cd ~/ollama-stack
docker compose up -d
echo "[OK] Stack started"

echo "=== 5. Model pull log (30 s) ==="
timeout 30 docker compose logs -f model-puller 2>/dev/null || true

echo "=== 6. SSH config — OCI tunnel (idempotent) ==="
mkdir -p ~/.ssh
if ! grep -q "Host oci-tunnel" ~/.ssh/config 2>/dev/null; then
    printf 'Host oci-tunnel\\n    HostName 140.238.152.241\\n    User opc\\n    IdentityFile ~/.ssh/oci_tunnel_key\\n    ServerAliveInterval 30\\n    ServerAliveCountMax 3\\n    StrictHostKeyChecking no\\n' >> ~/.ssh/config
    chmod 600 ~/.ssh/config
    echo "[OK] SSH config written"
else
    echo "[SKIP] SSH config already present"
fi

echo "=== 7. autossh reverse tunnel -> OCI demo (idempotent) ==="
if [ ! -f ~/.ssh/oci_tunnel_key ]; then
    echo "[WARN] ~/.ssh/oci_tunnel_key absent — setup unique requis (voir WB-11 Phase 2)"
else
    sudo apt-get install -y autossh -qq
    if ! ps aux | grep -q '[a]utossh'; then
        autossh -fN -M 0 -R 11434:localhost:11434 oci-tunnel
        sleep 3
        ps aux | grep -q '[a]utossh' \
            && echo "[OK] Tunnel started — OCI localhost:11434 -> Lightning:11434" \
            || echo "[ERROR] autossh failed to start, check SSH connectivity"
    else
        echo "[SKIP] Tunnel already running"
    fi
fi

echo ""
echo "✅ Setup complete — Open WebUI on port 3000, Ollama tunnelled to OCI demo"
"""


def _resolve_account() -> tuple[str, str]:
    """Return (teamspace_name, username) from the authenticated session."""
    from lightning_sdk.lightning_cloud.rest_client import LightningClient
    client = LightningClient()
    username = client.auth_service_get_user().username
    memberships = client.projects_service_list_memberships().memberships
    if not memberships:
        raise RuntimeError("No Lightning.ai teamspace found for this account.")
    ts_name = memberships[0].name
    return ts_name, username


def get_or_create_studio() -> Studio:
    """Return existing Studio or create it. Idempotent."""
    print(f"[1/4] Connecting to Studio '{STUDIO_NAME}' (create if absent)...")
    ts_name, username = _resolve_account()
    print(f"       -> teamspace={ts_name}  user={username}")
    studio = Studio(STUDIO_NAME, teamspace=ts_name, user=username, create_ok=True)
    return studio


def ensure_running_on_t4(studio: Studio) -> None:
    """Start the Studio on T4 if not already running on it. Idempotent."""
    status = studio.status
    machine = getattr(studio, "machine", None)

    print(f"[2/4] Current status={status}, machine={machine}")

    if status in (Status.Stopped, Status.NotCreated, None):
        print(f"       -> Starting on {TARGET_MACHINE}...")
        studio.start(TARGET_MACHINE)
        _wait_ready(studio)
    elif machine != TARGET_MACHINE:
        print(f"       -> Switching from {machine} to {TARGET_MACHINE}...")
        studio.switch_machine(TARGET_MACHINE)
        _wait_ready(studio)
    else:
        print("       -> Already running on T4, nothing to do.")


def _wait_ready(studio: Studio, timeout: int = 300) -> None:
    """Poll until Studio status is 'running'."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if studio.status == Status.Running:
            return
        print("       ... waiting for Studio to be ready")
        time.sleep(10)
    raise TimeoutError(f"Studio not ready after {timeout}s")


def deploy_stack(studio: Studio) -> None:
    """Upload compose file + setup script then launch the stack. Idempotent."""
    print("[3/4] Uploading files...")
    studio.run("mkdir -p ~/ollama-stack")
    studio.run(f"cat > ~/ollama-stack/docker-compose.yml << 'YAML'\n{DOCKER_COMPOSE}\nYAML")
    studio.run(f"cat > ~/ollama-stack/setup.sh << 'BASH'\n{SETUP_SCRIPT}\nBASH")
    studio.run("chmod +x ~/ollama-stack/setup.sh")

    print("[4/4] Running setup (3-5 min first run)...")
    output = studio.run("bash ~/ollama-stack/setup.sh")
    print(output)


def main() -> None:
    studio = get_or_create_studio()
    ensure_running_on_t4(studio)
    deploy_stack(studio)

    print("\n[OK] DONE")
    print(f"  Studio  : https://lightning.ai/s/{os.environ['LIGHTNING_USER_ID']}/{STUDIO_NAME}")
    print("  WebUI   : port 3000 (open via Lightning Studio interface)")
    print("  Ollama  : port 11434")


if __name__ == "__main__":
    main()
