# lightning-provisioning

Déploiement automatisé et **idempotent** d'un stack Ollama + Open WebUI sur un Studio Lightning.ai (GPU T4 gratuit).

## Prérequis

- Python 3.10+
- Compte Lightning.ai avec les clés API (`LIGHTNING_USER_ID` / `LIGHTNING_API_KEY`)
- `lightning-sdk` : `pip install lightning-sdk`

## Démarrage rapide

```bash
# 1. Configurer les variables d'environnement
export LIGHTNING_USER_ID="ton_user_id"
export LIGHTNING_API_KEY="ton_api_key"

# 2. Lancer le déploiement
python setup_studio.py
```

Le script est **idempotent** : si le Studio existe déjà, il le redémarre ou met à jour le stack sans recréer de ressources.

## Ce que ça déploie

| Service | Port | Description |
|---|---|---|
| Ollama | 11434 | Serveur d'inférence LLM avec GPU T4 |
| Open WebUI | 3000 | Interface web ChatGPT-like |
| model-puller | — | Télécharge `gemma4:e4b` au démarrage |

## Fichiers

```
setup_studio.py      ← script principal (idempotent)
docker-compose.yml   ← stack Ollama + WebUI (référence locale)
docs/guide.html      ← documentation complète (SSH, API, modèles…)
```

## Documentation complète

Ouvrir [`docs/guide.html`](docs/guide.html) dans un navigateur pour le guide complet : connexion SSH, utilisation de l'API Ollama, changement de modèle, etc.

> **Note Windows** : la CLI `lightning` n'est pas compatible Windows (dépendance `termios`). Le SDK Python fonctionne normalement via les variables d'environnement.
