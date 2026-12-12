#!/bin/sh
# Fusionne tous les fichiers *tools.json (un par web service + ceux de bases/mcp-server)
# en un seul fichier de config d'outils, puis l'envoie sur le serveur.
# Script POSIX : fonctionne avec sh (dash), bash, etc.
#
# Usage (depuis la racine du dépôt) :
#   push-tools.sh        fusionne et envoie
#   push-tools.sh -n     affiche le fichier fusionné (indenté) sans l'envoyer
#                        (ex. push-tools.sh -n | less    ou    push-tools.sh -n > tools.json)
#
# Variables attendues pour l'envoi (définies avant ce script) : login, passw

SERVICES_DIR="services"             # un dossier par web service
BASES_DIR="bases/mcp-server"        # outils de l'API ISTEX (et autres outils hors web services)

# Option -n : afficher le fichier sans l'envoyer
dry_run=0
case "${1:-}" in
    -n|--dry-run) dry_run=1 ;;
    "") ;;
    *) echo "Usage : $0 [-n]" >&2; exit 1 ;;
esac

# 1. Liste des fichiers d'outils : ceux qui finissent par "tools.json", directement dans
#    chaque dossier de service (si le service n'en a pas, il est simplement ignoré),
#    plus ceux de bases/mcp-server/.
tool_files=$(
    {
        find "${SERVICES_DIR}" -mindepth 2 -maxdepth 2 -type f -name '*tools.json'
        find "${BASES_DIR}" -maxdepth 1 -type f -name '*tools.json'
    } | sort
)

# La liste devient les arguments du script ($1, $2...), un fichier par ligne
IFS='
'
set -f
# shellcheck disable=SC2086
set -- ${tool_files}
unset IFS
set +f

if [ "$#" -eq 0 ]; then
    echo "Aucun fichier *tools.json trouvé dans ${SERVICES_DIR}/ ni dans ${BASES_DIR}/ : rien envoyé." >&2
    exit 1
fi
echo "$# fichier(s) d'outils trouvé(s) :" >&2
printf '  %s\n' "$@" >&2

# 2. Fusion en un seul fichier {"tools": [...]} : chaque fichier contient {"tools": [...]},
#    il faut donc regrouper les listes (une simple concaténation donnerait un JSON invalide).
#    Le résultat est mis en variable pour ne rien envoyer si la fusion échoue
#    (JSON invalide, ou deux outils portant le même nom : le serveur refuserait de démarrer).
merged=$(python3 - "$@" <<'PY'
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
print(len(tools), "outil(s) au total.", file=sys.stderr)
print(json.dumps({"tools": tools}, ensure_ascii=False))
PY
) || { echo "Fusion impossible : rien envoyé." >&2; exit 1; }

# Mode -n : on affiche le fichier fusionné (sur la sortie standard) et on s'arrête là
if [ "${dry_run}" -eq 1 ]; then
    printf '%s\n' "${merged}" | python3 -c 'import json,sys; print(json.dumps(json.load(sys.stdin), ensure_ascii=False, indent=2))'
    echo "Mode -n : rien envoyé." >&2
    exit 0
fi

# 3. Envoi du fichier fusionné (lu sur l'entrée standard par curl : -T -)
: "${login:?variable login non définie}" "${passw:?variable passw non définie}"

# Fichier temporaire où curl écrit le code HTTP de la réponse (supprimé à la fin)
CURL_OUTFILE=$(mktemp)
trap 'rm -f "${CURL_OUTFILE}"' EXIT

printf '%s\n' "${merged}" | curl --silent --user "${login}:${passw}" -T - "http://vitdmservices.intra.inist.fr:35270/mcp-test-1/data/config.json" --digest   --write-out "%{http_code}" --output /dev/null > "${CURL_OUTFILE}" \
    || { echo "Envoi impossible : curl a échoué." >&2; exit 1; }

# 4. Vérification du code HTTP (2xx = envoyé)
HTTP_CODE=$(cat "${CURL_OUTFILE}")
echo "${HTTP_CODE}"
case "${HTTP_CODE}" in
    2??) echo "Fichier d'outils envoyé." >&2 ;;
    *)   echo "Échec de l'envoi (HTTP ${HTTP_CODE})." >&2; exit 1 ;;
esac
