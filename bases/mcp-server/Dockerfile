# Il n'existe pas d'image de base "officielle" toute prête contenant déjà
# le SDK MCP pour du Python générique (seuls certains serveurs MCP publics
# ont leur propre image pré-construite sur Docker Hub / GHCR, pas une base
# réutilisable pour un serveur custom). On repart donc de votre image de
# base habituelle et on installe le SDK MCP dessus.
FROM cnrsinist/python-node:py3.10-no24-2.1.0

RUN apt-get update && \
    apt-get upgrade -y && \
    apt-get install -y --no-install-recommends tini && \
    apt-get clean && rm -rf /var/lib/apt/lists/* && \
    echo '{ \
    "httpPort": 8000, \
    "configPath": "/app/config.json", \
    "dataPath": "/app/data" \
    }' > /etc/ezmaster.json

WORKDIR /app/public
WORKDIR /app/data
WORKDIR /app

# Dépendances Python du serveur MCP (SDK officiel, branche 1.x/FastMCP)
COPY requirements.txt /app/requirements.txt
RUN python3 -m pip install --no-cache-dir -r requirements.txt && \
    chmod a+w /app

# Code du serveur MCP (voir .dockerignore pour ce qui est effectivement copié).
# Les outils ne sont plus dans l'image : le serveur lit /app/data/config.json, le fichier
# d'outils unique envoyé dans le dossier "data" de l'instance ezmaster (dataPath). Il est
# volontairement distinct du configPath d'ezmaster (/app/config.json) : sur le même chemin,
# le fichier envoyé serait masqué par la configuration d'ezmaster.
COPY . /app/

# MCP_TOOLS_CONFIG n'est volontairement pas défini : le serveur lit alors /app/data/config.json.
# Pour des tests en local, on peut le passer à l'exécution (docker run -e MCP_TOOLS_CONFIG=...).
# MCP_MODE=meta : le LLM ne voit que 3 outils (search_tools, describe_tool, run_tool) au lieu de
# tout le catalogue. Pour la liste complète : docker run -e MCP_MODE=full ...
ENV MCP_HOST=0.0.0.0 \
    MCP_PORT=8000 \
    MCP_MODE=meta \
    PYTHONUNBUFFERED=1

ENTRYPOINT [ "/usr/bin/tini", "-g", "--" ]
CMD [ "python3", "/app/server.py" ]

EXPOSE 8000
