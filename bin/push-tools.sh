#!/bin/bash
# Fusionne tous les fichiers *tools.json (un par web service + ceux de bases/mcp-server)
# en un seul fichier de config d'outils, puis l'envoie sur le serveur.
#
# À lancer depuis la racine du dépôt. Variables attendues (définies avant ce script) :
#   login, passw   identifiants du serveur
#   CURL_OUTFILE   fichier où curl écrit le code HTTP de la réponse

SERVICES_DIR="services"             # un dossier par web service
BASES_DIR="bases/mcp-server"        # outils de l'API ISTEX (et autres outils hors web services)

: "${login:?variable login non définie}" "${passw:?variable passw non définie}" "${CURL_OUTFILE:?variable CURL_OUTFILE non définie}"

# 1. Liste des fichiers d'outils : ceux qui finissent par "tools.json", directement dans
#    chaque dossier de service (si le service n'en a pas, il est simplement ignoré),
#    plus ceux de bases/mcp-server/.
mapfile -t tool_files < <(
    {
        find "${SERVICES_DIR}" -mindepth 2 -maxdepth 2 -type f -name '*tools.json'
        find "${BASES_DIR}" -maxdepth 1 -type f -name '*tools.json'
    } | sort
)

if [ "${#tool_files[@]}" -eq 0 ]; then
    echo "Aucun fichier *tools.json trouvé dans ${SERVICES_DIR}/ ni dans ${BASES_DIR}/ : rien envoyé." >&2
    exit 1
fi
echo "${#tool_files[@]} fichier(s) d'outils trouvé(s) :" >&2
printf '  %s\n' "${tool_files[@]}" >&2

# 2. Fusion en un seul fichier {"tools": [...]} : chaque fichier contient {"tools": [...]},
#    il faut donc regrouper les listes (une simple concaténation donnerait un JSON invalide).
#    Le résultat est mis en variable pour ne rien envoyer si la fusion échoue
#    (JSON invalide, ou deux outils portant le même nom : le serveur refuserait de démarrer).
merged=$(python3 - "${tool_files[@]}" <<'PY'
import json, sys

tools, origin = [], {}
for path in sys.argv[1:]:
    with open(path, encoding="utf-8") as f:
        for tool in json.load(f)["tools"]:
            name = tool["name"]
            if name in origin:
                sys.exit(f"Outil en double : '{name}' dans {path} et {origin[name]}")
            origin[name] = path
            tools.append(tool)
print(json.dumps({"tools": tools}, ensure_ascii=False))
PY
) || { echo "Fusion impossible : rien envoyé." >&2; exit 1; }

echo "$(printf '%s' "${merged}" | python3 -c 'import json,sys; print(len(json.load(sys.stdin)["tools"]))') outil(s) au total." >&2

# 3. Envoi du fichier fusionné (lu sur l'entrée standard par curl : -T -)
printf '%s\n' "${merged}" | curl --silent --user "${login}:${passw}" -T - "http://vpdaf.intra.inist.fr:35270/mcp-tools-1/data/config.json" --digest   --write-out "%{http_code}" --output /dev/null > "${CURL_OUTFILE}"
