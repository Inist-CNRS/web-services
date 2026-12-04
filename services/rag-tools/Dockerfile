# syntax=docker/dockerfile:1.2

# ---------------------------------------------------------------------------
# Étape 1 : récupère le modèle via DVC et reconstruit le dossier du modèle
# ---------------------------------------------------------------------------
FROM ghcr.io/astral-sh/uv:0.12.12-python3.10-trixie-slim AS dvc-files
WORKDIR /dvc
RUN apt-get update && apt-get install -y --no-install-recommends git=1:2.47.3-0+deb13u1 && apt-get clean && rm -rf /var/lib/apt/lists/*
RUN uv pip install --system --no-cache dvc[webdav]==3.67.1
RUN --mount=type=secret,id=webdav_login \
    --mount=type=secret,id=webdav_password \
    --mount=type=secret,id=webdav_url \
    git init && \
    dvc init && \
    dvc remote add -d webdav-remote "$(cat /run/secrets/webdav_url)" && \
    dvc remote modify --local webdav-remote user "$(cat /run/secrets/webdav_login)" && \
    dvc remote modify --local webdav-remote password "$(cat /run/secrets/webdav_password)"
COPY ./v1/bge-m3.dvc /dvc

RUN dvc pull -v && \
    mkdir -p /models/BAAI && \
    cat bge-m3/x?? | tar -xf - -C /models/BAAI && \
    test -f /models/BAAI/bge-m3/config.json && \
    test -f /models/BAAI/bge-m3/modules.json

# ---------------------------------------------------------------------------
# Étape 2 : image finale
# ---------------------------------------------------------------------------
FROM cnrsinist/ezs-python-server:py3.10-no24-2.0.6

WORKDIR /app

# Installe torch en version CPU uniquement : le wheel par défaut de pip
# embarque tout le support CUDA (bibliothèques NVIDIA), qui représente à
# lui seul plusieurs Go, totalement inutile sans GPU.
RUN pip install --no-cache-dir torch --extra-index-url https://download.pytorch.org/whl/cpu
# sentence-transformers réutilise le torch CPU déjà installé ci-dessus.
RUN pip install --no-cache-dir \
    sentence-transformers \
    requests==2.32.5
# Récupère uniquement le modèle reconstruit à l'étape 1. Le reste de l'étape
# (git, dvc, identifiants WebDAV) n'est pas copié dans l'image finale.
COPY --from=dvc-files /models /models

WORKDIR /app/public

COPY --chown=daemon:daemon . /app/public/
COPY --chown=daemon:daemon ./config.json /app/config.json
