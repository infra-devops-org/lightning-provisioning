Oui, c'est possible ! Lightning AI a un **SDK Python officiel** (`lightning-sdk`) qui permet de tout contrôler programmatiquement. Voici le guide complet.

---

## PARTIE 1 — Générer un token API dans Lightning AI

### Où trouver les clés API

1. Connecte-toi sur **https://lightning.ai**
2. Clique sur ton **avatar** en haut à droite → **"Settings"**
3. Va dans l'onglet **"Keys"**
4. Clique **"Programmatic Login"**
5. Tu vois deux valeurs à copier :
   - `LIGHTNING_USER_ID`
   - `LIGHTNING_API_KEY` ← c'est ton token

Garde ces deux valeurs, tu en auras besoin.

---

## PARTIE 2 — Utiliser le SDK Python pour tout automatiser

Le SDK utilise les variables d'environnement `LIGHTNING_USER_ID` et `LIGHTNING_API_KEY` trouvées dans les paramètres de ton compte → Keys → Programmatic Login. Si tu utilises le SDK depuis l'intérieur d'un Studio, ces variables sont déjà disponibles automatiquement.

### Installation du SDK (sur ta machine locale)

```bash
pip install lightning-sdk
```

### Script Python complet — `setup_studio.py`

Ce script crée le Studio, switche sur GPU, copie le `docker-compose.yml` et lance tout :

```python
import os
import time
from lightning_sdk import Studio, Machine

# ── Credentials (ou utilise des variables d'env) ──────────────────
os.environ["LIGHTNING_USER_ID"] = "TON_USER_ID"
os.environ["LIGHTNING_API_KEY"] = "TON_API_KEY"

STUDIO_NAME = "ollama-gemma4"

print("🚀 Création du Studio...")
s = Studio(STUDIO_NAME, create_ok=True)

print("▶️  Démarrage du Studio sur CPU d'abord...")
s.start()

print("⚡ Switch vers GPU T4...")
s.switch_machine(Machine.T4)
print(f"Machine actuelle: {s.machine}")

# ── Contenu du docker-compose.yml ────────────────────────────────
DOCKER_COMPOSE = """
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
    entrypoint: >
      sh -c "
        echo 'Attente Ollama...';
        until curl -sf http://ollama:11434/api/tags > /dev/null; do
          sleep 3;
        done;
        echo 'Téléchargement gemma4:e4b...';
        curl -X POST http://ollama:11434/api/pull
          -H 'Content-Type: application/json'
          -d '{\\\"name\\\": \\\"gemma4:e4b\\\"}';
        echo 'Modèle prêt!';
      "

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

# ── Script de setup complet ───────────────────────────────────────
SETUP_SCRIPT = """
#!/bin/bash
set -e

echo "=== 1. Vérification GPU ==="
nvidia-smi

echo "=== 2. Installation Docker ==="
if ! command -v docker &> /dev/null; then
    curl -fsSL https://get.docker.com | sh
    sudo systemctl enable --now docker
    sudo usermod -aG docker $USER
fi

echo "=== 3. Installation NVIDIA Container Toolkit ==="
curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey \\
  | sudo gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg

curl -s -L https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \\
  | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \\
  | sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list

sudo apt-get update -q
sudo apt-get install -y nvidia-container-toolkit
sudo nvidia-ctk runtime configure --runtime=docker
sudo systemctl restart docker

echo "=== 4. Lancement du stack ==="
cd ~/ollama-stack
docker compose up -d

echo "=== 5. Suivi du téléchargement du modèle ==="
docker compose logs -f model-puller &

echo ""
echo "✅ Stack lancé! Open WebUI disponible sur le port 3000"
"""

# ── Écriture des fichiers dans le Studio ─────────────────────────
print("📁 Création des fichiers dans le Studio...")

s.run("mkdir -p ~/ollama-stack")

# Écrire le docker-compose.yml
s.run(f"cat > ~/ollama-stack/docker-compose.yml << 'YAML'\n{DOCKER_COMPOSE}\nYAML")

# Écrire et exécuter le script de setup
s.run(f"cat > ~/ollama-stack/setup.sh << 'BASH'\n{SETUP_SCRIPT}\nBASH")
s.run("chmod +x ~/ollama-stack/setup.sh")

print("🔧 Lancement du setup (Docker + NVIDIA toolkit + Compose)...")
print("   (cela peut prendre 3-5 minutes)")
output = s.run("bash ~/ollama-stack/setup.sh")
print(output)

print("\n✅ DONE!")
print(f"📊 Studio: https://lightning.ai/{STUDIO_NAME}")
print("🌐 Open WebUI: port 3000 (via l'interface Lightning)")
```

---

## PARTIE 3 — Lancer le script

```bash
# Sur ta machine locale
python setup_studio.py
```

Le script va :
1. Créer le Studio automatiquement
2. Switcher sur GPU T4
3. Installer Docker + NVIDIA toolkit
4. Copier le `docker-compose.yml`
5. Lancer Ollama + télécharger Gemma 4 + démarrer Open WebUI

---

## Machines disponibles dans le SDK

Tu peux switcher de machine avec `s.switch_machine(Machine.L4)` par exemple, ou démarrer directement sur une machine GPU avec `s.start(Machine.L4)`.

| Code SDK | GPU | VRAM | Usage |
|---|---|---|---|
| `Machine.T4` | NVIDIA T4 | 16 Go | gemma4:e4b ✅ |
| `Machine.L4` | NVIDIA L4 | 24 Go | gemma4:e4b / 26b |
| `Machine.A10G` | NVIDIA A10G | 24 Go | gemma4:26b ✅ |
| `Machine.A100` | NVIDIA A100 | 40/80 Go | gemma4:31b ✅ |

---

## Commandes SDK utiles

```python
# Voir le status
print(s.status)

# Exécuter une commande dans le Studio
print(s.run("docker compose ps"))
print(s.run("nvidia-smi"))
print(s.run("docker exec ollama ollama list"))

# Arrêter le Studio (stoppe la facturation GPU)
s.stop()

# Redémarrer
s.start(Machine.T4)

# Dupliquer le Studio
clone = s.duplicate()

# Supprimer
s.delete()
```