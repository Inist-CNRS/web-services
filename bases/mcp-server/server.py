#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Serveur MCP classique (SDK officiel `mcp`), transport Streamable HTTP.

Chaque outil de tools_config*.json correspond à un web service distant.
Les web services Inist-CNRS attendent un TABLEAU d'objets {"id", "value"}
et renvoient un tableau de même forme. Modes disponibles :

- mode "single" (défaut) : un appel d'outil = un document. L'outil prend
  {"value": <ce que CE web service attend>} ; le serveur envoie un tableau
  à un élément et renvoie le "value" de la réponse.

- mode "batch" : pour les services qui traitent un CORPUS (le résultat de
  chaque document dépend des autres). L'outil prend
  {"items": [{"id": ..., "value": ...}, ...]} ; le serveur envoie le
  tableau tel quel et renvoie le tableau complet de la réponse.

- mode "tarball_batch" / "retrieve" : corpus envoyé en .tar.gz, résultat
  récupéré avec un jeton (ex. text-clustering, services data-*). Champs :
  url, retrieve_url, retrieve_tool (nom de l'outil "retrieve" cité dans
  l'erreur d'attente), archive_folder, poll_*_seconds, et query_params /
  fixed_query / flag_params comme en mode "rest" (paramètres d'URL du service).

- mode "rest" : API REST classique en GET (ex. API ISTEX), qui n'utilise PAS
  le format {id, value}. Les arguments de l'outil sont injectés dans l'URL
  (variables de chemin) et dans la query string. Voir call_webservice_rest.

Deux façons d'exposer le catalogue au LLM (variable MCP_MODE) :

- "full" (défaut) : tools/list renvoie tous les outils avec leur schéma.
- "meta" : tools/list ne renvoie que 3 outils fixes (search_tools,
  describe_tool, run_tool). Le catalogue complet reste côté serveur ; le LLM
  cherche, lit la fiche de l'outil voulu, puis l'exécute. Utile quand il y a
  beaucoup d'outils (le catalogue complet coûte des milliers de jetons).

Le champ "value" n'est jamais interprété : texte, objet, liste... il est
transmis tel quel. Son schéma est décrit dans le fichier de config.
"""

import asyncio
import codecs
import difflib
import glob
import io
import json
import math
import os
import re
import sys
import tarfile
import time
import unicodedata
import urllib.parse
import uuid
from pathlib import Path
from typing import Any

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.types import Tool, TextContent

try:  # dépendance du SDK mcp ; sert à valider les arguments de run_tool
    import jsonschema
except ImportError:  # pragma: no cover
    jsonschema = None

# Fichier d'outils : par défaut /app/data/config.json (fichier unique envoyé dans le dossier
# "data" de l'instance ezmaster ; ce n'est PAS le configPath d'ezmaster, /app/config.json).
# MCP_TOOLS_CONFIG (facultatif, pour les tests en local) le remplace par un ou plusieurs
# fichiers séparés par des virgules, motifs acceptés, ex. :
#   MCP_TOOLS_CONFIG=tools_config.json,tools_config_v3.json
#   MCP_TOOLS_CONFIG=generated/*.tools.json
# Fichier d'outils par défaut : celui que le déploiement envoie dans le dossier de données (dataPath) d'ezmaster.
DEFAULT_CONFIG = "/app/data/config.json"
CONFIG_FILES = os.environ.get("MCP_TOOLS_CONFIG", DEFAULT_CONFIG)
HOST = os.environ.get("MCP_HOST", "0.0.0.0")
PORT = int(os.environ.get("MCP_PORT", "8000"))
DEFAULT_TIMEOUT = float(os.environ.get("MCP_HTTP_TIMEOUT", "30"))
# "full" : tous les outils dans tools/list ; "meta" : 3 outils de recherche/appel
MODE = os.environ.get("MCP_MODE", "full").strip().lower()
if MODE not in ("full", "meta"):
    raise ValueError(f"MCP_MODE doit valoir 'full' ou 'meta' (reçu : '{MODE}')")


def _config_paths(config_files: str) -> list:
    """Fichiers séparés par des virgules ; un motif (*, ?, [) est développé, ex. generated/*.tools.json."""
    paths: list = []
    for raw in config_files.split(","):
        raw = raw.strip()
        if not raw:
            continue
        if any(c in raw for c in "*?["):
            matches = sorted(glob.glob(raw))
            if not matches:
                raise FileNotFoundError(f"Aucun fichier de config ne correspond au motif '{raw}'")
            paths.extend(Path(m) for m in matches)
        else:
            paths.append(Path(raw))
    return paths


def load_tools(config_files: str) -> dict:
    """Charge et fusionne les outils de tous les fichiers de config indiqués."""
    tools: dict = {}
    for path in _config_paths(config_files):
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            # un config.json vide ({}) est accepté : le serveur démarre sans outil
            for tool in ([] if data == {} else data["tools"]):
                if tool["name"] in tools:
                    raise ValueError(f"Outil en double '{tool['name']}' (fichier {path})")
                tools[tool["name"]] = tool
    return tools


if "MCP_TOOLS_CONFIG" not in os.environ and not Path(DEFAULT_CONFIG).is_file():
    # Premier démarrage, avant l'envoi du fichier d'outils : on démarre sans outil plutôt que de planter.
    # (Si MCP_TOOLS_CONFIG est défini explicitement, un fichier manquant reste une erreur.)
    print(f"[mcp] ATTENTION : {DEFAULT_CONFIG} absent, démarrage sans outil.", file=sys.stderr, flush=True)
    TOOLS_CONFIG: dict = {}
else:
    TOOLS_CONFIG = load_tools(CONFIG_FILES)
print(
    f"[mcp] mode '{MODE}', {len(TOOLS_CONFIG)} outil(s) chargé(s) depuis {CONFIG_FILES} : "
    f"{', '.join(TOOLS_CONFIG)}",
    file=sys.stderr,
    flush=True,
)
if not TOOLS_CONFIG:
    print(
        f"[mcp] ATTENTION : aucun outil chargé (fichier {CONFIG_FILES} absent, vide ou sans outil). "
        "Envoyez le fichier d'outils dans le dossier data de l'instance, puis redémarrez.",
        file=sys.stderr,
        flush=True,
    )

META_INSTRUCTIONS = (
    "Ce serveur donne accès à un catalogue de web services (extraction de termes, "
    "résumé, affiliations, ORCID, API ISTEX...) via trois outils : "
    "1) search_tools pour trouver un outil (sans argument : liste des services) ; "
    "2) describe_tool pour lire la fiche et le schéma d'arguments exact d'un outil ; "
    "3) run_tool pour l'exécuter. Ne devinez pas les arguments : lisez d'abord describe_tool."
)

mcp = FastMCP(
    "webservices-mcp",
    instructions=META_INSTRUCTIONS if MODE == "meta" else None,
    host=HOST,
    port=PORT,
)

# Client HTTP partagé (réutilisation des connexions vers les web services)
_http_client = httpx.AsyncClient(timeout=DEFAULT_TIMEOUT)


def _check_status(resp: httpx.Response) -> None:
    """Comme raise_for_status, mais l'erreur contient le corps de la réponse du service distant."""
    if resp.status_code >= 400:
        raise RuntimeError(
            f"HTTP {resp.status_code} depuis {resp.request.url} : {_short(resp.text)}"
        )


async def _post(spec: dict, payload: list) -> list:
    """Envoie `payload` (tableau d'objets id/value) et renvoie le tableau de réponse."""
    url = spec["url"]
    resp = await _http_client.request(
        spec.get("method", "POST").upper(),
        url,
        json=payload,
        timeout=spec.get("timeout", DEFAULT_TIMEOUT),
        headers=spec.get("headers", {}),
    )
    _check_status(resp)
    data = resp.json()

    if not isinstance(data, list):
        raise RuntimeError(
            f"Réponse inattendue du web service '{url}' (tableau attendu): {data!r}"
        )
    return data


async def call_webservice(spec: dict, value: Any) -> Any:
    """Mode single : un document, renvoie le "value" de la réponse."""
    data = await _post(spec, [{"id": str(uuid.uuid4()), "value": value}])
    if not data:
        raise RuntimeError(f"Réponse vide du web service '{spec['url']}'")

    item = data[0]
    if not isinstance(item, dict) or "value" not in item:
        raise RuntimeError(
            f"Élément de réponse du web service '{spec['url']}' sans champ 'value': {item!r}"
        )
    return item["value"]


async def call_webservice_batch(spec: dict, items: Any) -> list:
    """Mode batch : un corpus entier, renvoie le tableau complet de la réponse."""
    if not isinstance(items, list) or not items:
        raise ValueError("'items' doit être un tableau non vide d'objets {id, value}.")

    payload = []
    for index, item in enumerate(items):
        if not isinstance(item, dict) or "value" not in item:
            raise ValueError(f"items[{index}] doit être un objet avec un champ 'value'.")
        payload.append({"id": item.get("id", index), "value": item["value"]})

    return await _post(spec, payload)


def _build_tar_gz(items: list, folder: str) -> bytes:
    """
    Construit en mémoire (sans rien écrire sur disque) un .tar.gz contenant
    un fichier JSON par document, sous un dossier `folder`. Chaque fichier
    contient un seul objet {"id", "value"}.
    """
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for index, item in enumerate(items):
            doc = {"id": item.get("id", index), "value": item["value"]}
            raw = json.dumps(doc, ensure_ascii=False).encode("utf-8")
            info = tarfile.TarInfo(name=f"{folder}/doc_{index}.json")
            info.size = len(raw)
            info.mtime = int(time.time())
            tar.addfile(info, io.BytesIO(raw))
    return buf.getvalue()


def _looks_like_not_ready_yet(status_code: int, body: Any) -> bool:
    """
    Le service renvoie un 400 tant que le résultat n'est pas prêt, avec une
    erreur interne du type "FILELoad ... File location check failed.".
    On ne retente QUE sur ce message précis ; toute autre erreur 400 est
    considérée comme une vraie erreur et remontée telle quelle.
    """
    if status_code != 400:
        return False
    text = json.dumps(body) if not isinstance(body, str) else body
    return "File location check failed" in text or "FILELoad" in text


async def call_webservice_tarball_batch(spec: dict, items: Any, arguments: dict | None = None) -> list:
    """
    Mode tarball_batch (ex. text-clustering) :
      1. empaquette `items` en .tar.gz en mémoire et le soumet à `url`,
         ce qui renvoie un token : [{"id": "...", "value": "<token>"}]
      2. interroge `retrieve_url` avec ce token jusqu'à ce que le résultat
         soit prêt (tant qu'il ne l'est pas, le service renvoie un 400
         "File location check failed" -> on patiente et on réessaie), avec
         un backoff croissant borné par poll_timeout_seconds.
    """
    if not isinstance(items, list) or not items:
        raise ValueError("'items' doit être un tableau non vide d'objets {id, value}.")
    for index, item in enumerate(items):
        if not isinstance(item, dict) or "value" not in item:
            raise ValueError(f"items[{index}] doit être un objet avec un champ 'value'.")

    folder = spec.get("archive_folder", "data")
    tar_bytes = _build_tar_gz(items, folder)

    submit_headers = {"Content-Type": "application/x-gzip", **spec.get("headers", {})}
    # Paramètres d'URL du service (nbCluster, nbTopic, threshold...) : mêmes champs que le mode "rest"
    submit_url = spec["url"]
    query = _build_query(spec, _apply_schema_defaults(spec, arguments))
    if query:
        submit_url = f"{submit_url}{'&' if '?' in submit_url else '?'}{query}"

    submit_resp = await _http_client.post(
        submit_url,
        content=tar_bytes,
        headers=submit_headers,
        timeout=spec.get("timeout", DEFAULT_TIMEOUT),
    )
    _check_status(submit_resp)
    submit_data = submit_resp.json()

    if not isinstance(submit_data, list) or not submit_data or "value" not in submit_data[0]:
        raise RuntimeError(f"Réponse de soumission inattendue de '{spec['url']}': {submit_data!r}")
    token = submit_data[0]["value"]

    retrieve_url = spec["retrieve_url"]
    retrieve_tool = spec.get("retrieve_tool", "text_clustering_retrieve")   # outil de récupération à citer dans l'erreur
    interval = spec.get("poll_interval_seconds", 3)
    max_interval = spec.get("poll_interval_max_seconds", 15)
    deadline = time.monotonic() + spec.get("poll_timeout_seconds", 300)

    while True:
        retrieve_resp = await _http_client.post(
            retrieve_url,
            json=[{"value": token}],
            headers=spec.get("headers", {}),
            timeout=spec.get("timeout", DEFAULT_TIMEOUT),
        )

        if retrieve_resp.status_code == 200:
            result = retrieve_resp.json()
            if not isinstance(result, list):
                raise RuntimeError(f"Réponse inattendue de '{retrieve_url}': {result!r}")
            return result

        try:
            body = retrieve_resp.json()
        except ValueError:
            body = retrieve_resp.text

        if _looks_like_not_ready_yet(retrieve_resp.status_code, body):
            if time.monotonic() >= deadline:
                raise TimeoutError(
                    f"Résultat pas encore prêt après {spec.get('poll_timeout_seconds', 300)}s "
                    f"d'attente (traitement toujours en cours côté serveur distant, pas une erreur). "
                    f"Jeton : '{token}'. Rappelez l'outil {retrieve_tool} avec "
                    f"{{\"token\": \"{token}\"}} dans quelques secondes à quelques dizaines de "
                    f"secondes selon la taille du corpus, en répétant si besoin jusqu'à obtenir "
                    f"le résultat."
                )
            await asyncio.sleep(interval)
            interval = min(interval * 1.5, max_interval)
            continue

        # Toute autre erreur (400 avec un autre message, 4xx/5xx...) : on la remonte
        _check_status(retrieve_resp)
        raise RuntimeError(f"Erreur inattendue de '{retrieve_url}': {body!r}")


async def call_webservice_retrieve(spec: dict, token: str) -> list:
    """
    Interroge directement retrieve_url avec un token déjà obtenu (un seul
    essai, pas de polling) : sert à relancer une récupération plus tard, en
    dehors du cycle complet de text_clustering_run.
    """
    resp = await _http_client.post(
        spec["retrieve_url"],
        json=[{"value": token}],
        headers=spec.get("headers", {}),
        timeout=spec.get("timeout", DEFAULT_TIMEOUT),
    )
    if resp.status_code == 200:
        data = resp.json()
        if not isinstance(data, list):
            raise RuntimeError(f"Réponse inattendue de '{spec['retrieve_url']}': {data!r}")
        return data

    try:
        body = resp.json()
    except ValueError:
        body = resp.text

    if _looks_like_not_ready_yet(resp.status_code, body):
        raise RuntimeError(
            "Résultat pas encore prêt (traitement toujours en cours côté serveur distant, "
            f"pas une erreur) : rappelez {spec.get('name', 'text_clustering_retrieve')} avec le même token dans "
            "quelques secondes à quelques dizaines de secondes, en répétant si besoin."
        )

    _check_status(resp)
    raise RuntimeError(f"Erreur inattendue de '{spec['retrieve_url']}': {body!r}")


# --------------------------------------------------------------------------- #
# Mode "rest" : API REST classique en GET (ex. API ISTEX)
#
# Champs de configuration d'un outil en mode "rest" :
#   url            Gabarit d'URL. {nom} = variable de chemin obligatoire ;
#                  {/nom} = segment facultatif (devient "/valeur", ou rien).
#   method         GET par défaut.
#   query_params   Arguments de l'outil envoyés en query string. Liste de noms
#                  (même nom côté API) ou dict {argument: "nom_api"} ou
#                  {argument: {"name": "nom_api", "prefix": "info:doi/"}}.
#   fixed_query    Paramètres constants {nom: valeur}.
#   fixed_flags    Drapeaux constants sans valeur (ex. ["noredirect"]).
#   flag_params    {argument: "drapeau"} : ajoute "?drapeau" si l'argument vaut true.
#   json_drop_keys Clés de premier niveau à retirer des réponses JSON.
#   max_response_chars  Taille max d'une réponse JSON (défaut 50000).
#   default_max_chars   Taille d'une page de texte (défaut 20000), modifiable
#                  par les arguments "offset" / "max_chars" de l'outil.
# Les valeurs "default" du input_schema sont appliquées aux arguments absents.
# --------------------------------------------------------------------------- #

_PATH_VAR = re.compile(r"\{(/?)([A-Za-z_][A-Za-z0-9_]*)\}")


def _apply_schema_defaults(spec: dict, arguments: dict | None) -> dict:
    """Le SDK valide les arguments mais ne remplit pas les valeurs par défaut."""
    properties = (spec.get("input_schema") or {}).get("properties", {})
    args = dict(arguments or {})
    for name, prop in properties.items():
        if args.get(name) is None and "default" in prop:
            args[name] = prop["default"]
    return args


def _expand_path(template: str, args: dict) -> str:
    def replace(match: re.Match) -> str:
        optional, name = match.group(1) == "/", match.group(2)
        value = args.get(name)
        if value is None or value == "":
            if optional:
                return ""
            raise ValueError(f"Paramètre obligatoire manquant : {name}")
        return ("/" if optional else "") + urllib.parse.quote(str(value), safe="")

    return _PATH_VAR.sub(replace, template)


def _build_query(spec: dict, args: dict) -> str:
    pairs: list[tuple[str, str]] = []

    params = spec.get("query_params", [])
    if isinstance(params, list):
        params = {name: name for name in params}
    for arg_name, target in params.items():
        value = args.get(arg_name)
        if value is None or value == "":
            continue
        if isinstance(target, str):
            target = {"name": target}
        if isinstance(value, bool):
            value = "true" if value else "false"
        pairs.append((target["name"], f"{target.get('prefix', '')}{value}"))

    for key, value in spec.get("fixed_query", {}).items():
        pairs.append((key, str(value)))

    query = urllib.parse.urlencode(pairs, quote_via=urllib.parse.quote, safe="")

    flags = list(spec.get("fixed_flags", []))
    for arg_name, flag in spec.get("flag_params", {}).items():
        if args.get(arg_name) is True:
            flags.append(flag)

    return "&".join(part for part in (query, "&".join(flags)) if part)


def _looks_textual(content: bytes) -> bool:
    """Heuristique : pas d'octet nul et UTF-8 valide (une coupure de caractère en fin d'échantillon est tolérée)."""
    sample = content[:2000]
    if b"\x00" in sample:
        return False
    try:
        codecs.getincrementaldecoder("utf-8")().decode(sample, final=False)
        return True
    except UnicodeDecodeError:
        return False


def _short(text: str, limit: int = 500) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[:limit] + "…"


async def call_webservice_rest(spec: dict, arguments: dict | None) -> str:
    """
    Appelle une API REST en GET et renvoie du texte :
      - JSON  -> renvoyé tel quel (compact), erreur explicite s'il est trop gros ;
      - texte / XML -> découpé en pages (arguments offset / max_chars) avec un
        pied de page indiquant le total et le décalage de la suite ;
      - binaire -> erreur explicite (inutilisable par un LLM).
    Les erreurs HTTP remontent avec le corps de la réponse, pour être
    compréhensibles (ex. 501 = champ "output" inexistant côté ISTEX).
    """
    args = _apply_schema_defaults(spec, arguments)

    url = _expand_path(spec["url"], args)
    query = _build_query(spec, args)
    if query:
        url = f"{url}{'&' if '?' in url else '?'}{query}"

    resp = await _http_client.request(
        spec.get("method", "GET").upper(),
        url,
        headers=spec.get("headers", {}),
        timeout=spec.get("timeout", DEFAULT_TIMEOUT),
    )
    status = resp.status_code

    if status == 300:
        return (
            "[HTTP 300 : plusieurs documents correspondent, précisez la recherche "
            f"(DOI, ISSN + volume + page...)] {_short(resp.text, 2000)}"
        )
    if 300 < status < 400:
        return f"[Redirection HTTP {status} vers {resp.headers.get('location', '?')}]"
    if status >= 400:
        raise RuntimeError(f"HTTP {status} depuis {url} : {_short(resp.text)}")

    content_type = resp.headers.get("content-type", "").lower()

    if "json" in content_type:
        try:
            data = resp.json()
        except ValueError:
            data = None
        if data is not None:
            if isinstance(data, dict):
                for key in spec.get("json_drop_keys", []):
                    data.pop(key, None)
            text = json.dumps(data, ensure_ascii=False)
            limit = spec.get("max_response_chars", 50000)
            if len(text) > limit:
                raise ValueError(
                    f"La réponse JSON fait {len(text)} caractères (limite {limit}) : "
                    "réduisez 'size' ou limitez les champs demandés."
                )
            return text

    is_text = content_type.startswith("text/") or "xml" in content_type or _looks_textual(resp.content)
    if not is_text:
        raise ValueError(
            f"Format binaire non supporté (content-type '{content_type or 'inconnu'}') : "
            "cet outil ne renvoie que du texte ou du JSON."
        )

    text = resp.text
    total = len(text)
    offset = max(int(args.get("offset") or 0), 0)
    max_chars = int(args.get("max_chars") or spec.get("default_max_chars", 20000))

    if total and offset >= total:
        raise ValueError(f"offset={offset} dépasse la taille du texte ({total} caractères).")

    chunk = text[offset : offset + max_chars]
    end = offset + len(chunk)
    footer = f"\n\n[Caractères {offset}-{end} sur {total}."
    footer += f" Suite : offset={end}.]" if end < total else " Fin du texte.]"
    return chunk + footer


# --------------------------------------------------------------------------- #
# Exécution d'un outil (commune aux modes "full" et "meta")
# --------------------------------------------------------------------------- #


async def execute_tool(name: str, arguments: dict) -> str:
    """Exécute l'outil `name` du catalogue et renvoie le résultat sous forme de texte."""
    spec = TOOLS_CONFIG[name]
    mode = spec.get("mode")

    if mode == "rest":
        result = await call_webservice_rest(spec, arguments)
    elif mode == "tarball_batch":
        result = await call_webservice_tarball_batch(spec, arguments.get("items"), arguments)
    elif mode == "retrieve":
        result = await call_webservice_retrieve(spec, arguments.get("token"))
    elif mode == "batch":
        result = await call_webservice_batch(spec, arguments.get("items"))
    else:
        # Le schéma MCP d'un outil doit être de type "object" ; la donnée réelle
        # est portée par sa propriété "value" (forme propre à chaque web service).
        result = await call_webservice(spec, arguments.get("value"))

    return result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)


# --------------------------------------------------------------------------- #
# Mode "meta" : search_tools / describe_tool / run_tool
#
# Le LLM ne voit que 3 outils. Le catalogue (TOOLS_CONFIG) reste côté serveur.
# Un outil appartient à un "service" : champ facultatif "service" de sa config,
# sinon déduit de son URL (ner-tagger.services.istex.fr -> "ner-tagger",
# api.istex.fr -> "istex"), sinon du début de son nom.
# --------------------------------------------------------------------------- #

_STOPWORDS = {
    "de", "du", "des", "la", "le", "les", "un", "une", "et", "ou", "en", "au",
    "aux", "pour", "sur", "dans", "par", "avec", "the", "of", "for", "to", "and",
    "in", "on", "a", "an", "with",
}


def _norm(text: str) -> str:
    """Minuscules, sans accents, ponctuation -> espaces (ner-tagger_geo -> 'ner tagger geo')."""
    text = unicodedata.normalize("NFKD", str(text).lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def _service_of(name: str, spec: dict) -> str:
    if spec.get("service"):
        return str(spec["service"])
    host = urllib.parse.urlparse(spec.get("url") or spec.get("retrieve_url") or "").hostname or ""
    labels = [label for label in host.split(".") if label]
    if re.fullmatch(r"[\d.]+", host) or host == "localhost":
        labels = []  # adresse IP / localhost : pas de nom de service à en tirer
    if len(labels) >= 3:
        return labels[1] if labels[0] in ("api", "www") else labels[0]
    return name.split("_")[0]


def _summary(description: str, limit: int = 200) -> str:
    """Première phrase de la description, tronquée."""
    text = " ".join(str(description).split())
    match = re.search(r"(?<=[.!?])\s", text)
    first = text[: match.start()] if match else text
    return first if len(first) <= limit else first[: limit - 1].rstrip() + "…"


# Index de recherche construit une fois au démarrage.
_INDEX: dict[str, dict] = {}
for _name, _spec in TOOLS_CONFIG.items():
    _service = _service_of(_name, _spec)
    _INDEX[_name] = {
        "name": _name,
        "service": _service,
        "summary": _summary(_spec.get("description", "")),
        "name_n": _norm(_name),
        "service_n": _norm(_service),
        "desc_n": _norm(_spec.get("description", "")),
    }
    _INDEX[_name]["all_n"] = " ".join(
        (_INDEX[_name]["name_n"], _INDEX[_name]["service_n"], _INDEX[_name]["desc_n"])
    )


def _stem(token: str) -> str:
    """Racine grossière : 'résumer' ~ 'résume', 'extraire' ~ 'extrait', 'termes' ~ 'terme'."""
    if len(token) > 6:
        return token[:6]
    if len(token) > 3:
        return token.rstrip("sx")
    return token


def _token_weights(stems: list[str]) -> dict[str, float]:
    """Un mot présent dans presque tous les outils ('texte') pèse moins qu'un mot rare ('résumer')."""
    total = max(len(_INDEX), 1)
    weights = {}
    for stem in stems:
        df = sum(1 for e in _INDEX.values() if stem in e["all_n"])
        weights[stem] = math.log(1 + total / df) if df else 0.0
    return weights


def _score(entry: dict, stems: list[str], weights: dict[str, float]) -> float:
    score = 0.0
    name_words = [_stem(w) for w in entry["name_n"].split()]
    service_words = [_stem(w) for w in entry["service_n"].split()]
    for stem in stems:
        boost = 0.0
        if stem in name_words:
            boost += 3
        elif stem in entry["name_n"]:
            boost += 2
        if stem in service_words:
            boost += 2
        elif stem in entry["service_n"]:
            boost += 1
        position = entry["desc_n"].find(stem)
        if position >= 0:
            # une description commence par ce que fait l'outil : début de texte = signal fort
            boost += 1 + (1.5 if position < 30 else 0)
        score += boost * weights[stem]
    return score


def _services_overview() -> list[dict]:
    services: dict[str, list[str]] = {}
    for entry in _INDEX.values():
        services.setdefault(entry["service"], []).append(entry["name"])
    return [
        {"service": service, "tools": len(names), "examples": names[:3]}
        for service, names in sorted(services.items())
    ]


def search_tools(query: str = "", service: str = "", limit: int = 10) -> str:
    query, service = (query or "").strip(), (service or "").strip()
    limit = max(1, min(int(limit or 10), 50))

    if not query and not service:
        return json.dumps(
            {
                "total_tools": len(_INDEX),
                "services": _services_overview(),
                "hint": "Rappelez search_tools avec query (mots-clés) et/ou service pour lister des outils.",
            },
            ensure_ascii=False,
        )

    candidates = list(_INDEX.values())
    if service:
        wanted = _norm(service)
        candidates = [e for e in candidates if wanted and wanted in e["service_n"]]

    stems = list(dict.fromkeys(
        _stem(t) for t in _norm(query).split() if len(t) >= 2 and t not in _STOPWORDS
    ))
    if stems:
        weights = _token_weights(stems)
        scored = [(_score(e, stems, weights), e) for e in candidates]
        scored = [(sc, e) for sc, e in scored if sc > 0]
        scored.sort(key=lambda pair: (-pair[0], pair[1]["name"]))
        matches = [e for _, e in scored]
    else:
        matches = sorted(candidates, key=lambda e: e["name"])

    if not matches:
        return json.dumps(
            {
                "total": 0,
                "tools": [],
                "message": "Aucun outil trouvé : essayez d'autres mots-clés, ou search_tools sans argument pour voir les services.",
                "services": [s["service"] for s in _services_overview()],
            },
            ensure_ascii=False,
        )

    return json.dumps(
        {
            "total": len(matches),
            "shown": min(len(matches), limit),
            "tools": [
                {"name": e["name"], "service": e["service"], "summary": e["summary"]}
                for e in matches[:limit]
            ],
        },
        ensure_ascii=False,
    )


def _unknown_tool_error(name: str) -> ValueError:
    close = difflib.get_close_matches(name, list(TOOLS_CONFIG), n=3, cutoff=0.5)
    suggestion = f" Vouliez-vous dire : {', '.join(close)} ?" if close else ""
    return ValueError(
        f"Outil inconnu : '{name}'.{suggestion} Utilisez search_tools pour trouver le bon nom."
    )


def describe_tool(name: str) -> str:
    if name not in TOOLS_CONFIG:
        raise _unknown_tool_error(name)
    spec = TOOLS_CONFIG[name]
    return json.dumps(
        {
            "name": name,
            "service": _INDEX[name]["service"],
            "description": spec.get("description", ""),
            "input_schema": spec.get(
                "input_schema",
                {"type": "object", "properties": {}, "additionalProperties": True},
            ),
            "how_to_call": f'run_tool avec {{"name": "{name}", "arguments": <objet conforme à input_schema>}}',
        },
        ensure_ascii=False,
    )


def _validate_arguments(name: str, spec: dict, arguments: dict) -> None:
    """En mode méta le SDK ne connaît pas le schéma de l'outil visé : on le valide ici."""
    schema = spec.get("input_schema")
    if not schema or jsonschema is None:
        return
    try:
        jsonschema.validate(arguments, schema)
    except jsonschema.ValidationError as exc:
        where = ".".join(str(p) for p in exc.absolute_path)
        raise ValueError(
            f"Arguments invalides pour '{name}'"
            + (f" (champ '{where}')" if where else "")
            + f" : {exc.message}. Consultez describe_tool pour le schéma exact."
        ) from None


async def run_tool(name: str, arguments: Any) -> str:
    if name not in TOOLS_CONFIG:
        raise _unknown_tool_error(name)
    # Certains LLM envoient l'objet d'arguments sous forme de chaîne JSON.
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments) if arguments.strip() else {}
        except ValueError:
            raise ValueError("'arguments' doit être un objet JSON.") from None
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        raise ValueError("'arguments' doit être un objet JSON.")
    _validate_arguments(name, TOOLS_CONFIG[name], arguments)
    return await execute_tool(name, arguments)


META_TOOLS = [
    Tool(
        name="search_tools",
        description=(
            "Cherche dans le catalogue de web services (extraction de termes, résumé, "
            "affiliations, ORCID, API ISTEX...). Renvoie nom, service et résumé des outils "
            "trouvés. Sans argument : liste des services et leur nombre d'outils. "
            "Étape 1 : à appeler avant describe_tool et run_tool."
        ),
        inputSchema={
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Mots-clés décrivant le besoin, ex. \"extraire termes\" ou \"résumer texte\".",
                },
                "service": {
                    "type": "string",
                    "description": "Restreint la recherche à un service (nom exact ou partiel, ex. \"istex\").",
                },
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 50,
                    "default": 10,
                    "description": "Nombre maximal d'outils renvoyés.",
                },
            },
        },
    ),
    Tool(
        name="describe_tool",
        description=(
            "Renvoie la fiche complète d'un outil du catalogue : description détaillée et "
            "schéma JSON de ses arguments. Étape 2 : à lire avant d'appeler run_tool."
        ),
        inputSchema={
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Nom exact de l'outil (voir search_tools)."}
            },
            "required": ["name"],
        },
    ),
    Tool(
        name="run_tool",
        description=(
            "Exécute un outil du catalogue avec ses arguments et renvoie son résultat. "
            "Étape 3 : les arguments doivent respecter le schéma donné par describe_tool."
        ),
        inputSchema={
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Nom exact de l'outil."},
                "arguments": {
                    # "string" toléré : certains LLM envoient l'objet sérialisé en JSON
                    "type": ["object", "string"],
                    "description": "Objet des arguments de l'outil, selon son input_schema.",
                    "additionalProperties": True,
                },
            },
            "required": ["name"],
        },
    ),
]


async def _meta_call(name: str, arguments: dict) -> str:
    if name == "search_tools":
        return search_tools(
            arguments.get("query", ""), arguments.get("service", ""), arguments.get("limit", 10)
        )
    if name == "describe_tool":
        return describe_tool(str(arguments.get("name", "")))
    if name == "run_tool":
        return await run_tool(str(arguments.get("name", "")), arguments.get("arguments"))
    if name in TOOLS_CONFIG:
        raise ValueError(
            f"'{name}' n'est pas appelable directement dans ce serveur : utilisez "
            f"run_tool avec name=\"{name}\" (voir describe_tool pour les arguments)."
        )
    raise ValueError(f"Outil inconnu : {name}")


# --------------------------------------------------------------------------- #
# Enregistrement auprès du SDK
# --------------------------------------------------------------------------- #


def _tools_list() -> list[Tool]:
    if MODE == "meta":
        return META_TOOLS
    return [
        Tool(
            name=name,
            description=spec.get("description", ""),
            inputSchema=spec.get(
                "input_schema",
                {"type": "object", "properties": {}, "additionalProperties": True},
            ),
        )
        for name, spec in TOOLS_CONFIG.items()
    ]


@mcp._mcp_server.list_tools()
async def list_tools() -> list[Tool]:
    return _tools_list()


@mcp._mcp_server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    arguments = arguments or {}
    if MODE == "meta":
        text = await _meta_call(name, arguments)
    else:
        if name not in TOOLS_CONFIG:
            raise ValueError(f"Outil inconnu : {name}")
        text = await execute_tool(name, arguments)
    return [TextContent(type="text", text=text)]


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
