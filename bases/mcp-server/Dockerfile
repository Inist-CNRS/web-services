FROM cnrsinist/python-node:py3.10-no24-2.1.1

RUN apt-get update && \
    apt-get upgrade -y && \
    apt-get install -y --no-install-recommends tini && \
    apt-get clean && rm -rf /var/lib/apt/lists/* && \
    echo '{ \
    "httpPort": 8000, \
    "configPath": "/app/config.json", \
    "dataPath": "/app" \
    }' > /etc/ezmaster.json

WORKDIR /app/public
WORKDIR /app

# Dépendances Python du serveur MCP (SDK officiel, branche 1.x/FastMCP)
COPY requirements.txt /app/requirements.txt
RUN python3 -m pip install --no-cache-dir -r requirements.txt && \
    chmod a+w /app

# Code du serveur MCP (voir .dockerignore pour ce qui est effectivement copié).
# Les outils ne sont plus dans l'image : le serveur lit /app/config.json (configPath
# d'ezmaster), le fichier d'outils unique envoyé au déploiement.
COPY . /app/

# MCP_TOOLS_CONFIG n'est volontairement pas défini : le serveur lit alors /app/config.json.
# Pour des tests en local, on peut le passer à l'exécution (docker run -e MCP_TOOLS_CONFIG=...).
ENV MCP_HOST=0.0.0.0 \
    MCP_PORT=8000 \
    MCP_MODE=meta \
    PYTHONUNBUFFERED=1

ENTRYPOINT [ "/usr/bin/tini", "-g", "--" ]
CMD [ "python3", "/app/server.py" ]

EXPOSE 8000
