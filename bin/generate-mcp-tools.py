#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Génère le fichier d'outils MCP d'un web service du dépôt Inist-CNRS/web-services.

Usage (depuis la racine du dépôt) :
    python3 generate-mcp-tools.py services/example-service

Résultat : services/example-service/example-service.tools.json

Principe : chaque route du service est décrite par l'en-tête de son fichier
services/<service>/v1/**/*.ini (notation pointée : résumé, description, paramètres,
exemples). Chaque route JSON -> JSON devient un outil MCP. Le chemin du fichier donne
l'URL de la route : v1/teeft/fr.ini  ->  /v1/teeft/fr.
Les routes qui ne sont pas JSON -> JSON (PDF, tar.gz, CSV...), les routes "retrieve*"
et celles qui ne sont pas en POST sont ignorées.
"""

import hashlib
import json
import re
import sys
from pathlib import Path

HIDDEN_PARAMS = {"indent", "path"}                    # paramètres d'URL inutiles pour un LLM
HOST_TEMPLATE = "https://{service}.services.istex.fr"  # adresse par défaut du service
TIMEOUT = 120                                          # délai (secondes) d'un appel au service
MAX_DESCRIPTION = 1200                                 # longueur maximale du texte de description
MAX_EXAMPLE = 300                                      # longueur maximale d'un exemple affiché

# Champs OpenAPI qui peuvent suivre un type de contenu (ex. "application/json.example")
AFTER_CONTENT_TYPE = ("example", "examples", "schema", "encoding")
# Types d'un paramètre OpenAPI -> types JSON Schema
TYPE_MAP = {"boolean": "boolean", "string": "string", "number": "number", "integer": "integer", "int": "integer"}
# Un nombre ou un booléen : la notation pointée écrit 5 et "5" pareil, on ne peut donc pas trancher
AMBIGUOUS_SCALAR = re.compile(r"^(-?\d+(\.\d+)?|true|false)$", re.IGNORECASE)


# --------------------------------------------------------------------------- #
# Lecture de l'en-tête d'un fichier .ini
# --------------------------------------------------------------------------- #
def split_key(key):
    """Découpe 'a.b.application/json.example' en ['a', 'b', 'application/json', 'example'].
    Le type de contenu contient un point (ex. 'text/x.y') : on le garde en un seul morceau."""
    parts, result, i = key.split("."), [], 0
    while i < len(parts):
        token = parts[i]
        if "/" in token:
            while i + 1 < len(parts) and parts[i + 1] not in AFTER_CONTENT_TYPE:
                i += 1
                token += "." + parts[i]
        result.append(token)
        i += 1
    return result


def to_lists(node):
    """Transforme les dictionnaires dont toutes les clés sont des nombres ('0', '1'...) en listes."""
    if isinstance(node, dict):
        node = {k: to_lists(v) for k, v in node.items()}
        if node and all(k.isdigit() for k in node):
            return [node[k] for k in sorted(node, key=int)]
    return node


def read_header(text):
    """Lit l'en-tête d'un .ini (lignes 'a.b.c = valeur', jusqu'à la première section [...])
    et le transforme en dictionnaires imbriqués."""
    root = {}
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):          # début du corps du fichier : l'en-tête est fini
            break
        match = re.match(r"^([^=:\s]+)\s*[=:]\s*(.*)$", line)
        if not match or line[0] in "#;":  # ligne vide, commentaire ou autre
            continue
        *path, last = split_key(match.group(1))
        node = root
        for part in path:
            if not isinstance(node.get(part), dict):
                node[part] = {}
            node = node[part]
        node[last] = match.group(2)
    return to_lists(root)


def clean_text(text):
    """Nettoie un texte de l'en-tête : '^M' devient un saut de ligne, espaces et lignes vides en trop retirés."""
    if not isinstance(text, str):
        return ""
    text = text.replace("^M", "\n")
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


# --------------------------------------------------------------------------- #
# Schéma de `value` déduit des exemples
# --------------------------------------------------------------------------- #
def infer_schema(value):
    """Déduit un JSON Schema d'une valeur d'exemple (texte, objet ou liste)."""
    if isinstance(value, dict):
        return {"type": "object", "properties": {k: infer_schema(v) for k, v in value.items()}}
    if isinstance(value, list):
        return {"type": "array", "items": merge_schemas([infer_schema(v) for v in value]) if value else {}}
    if isinstance(value, str) and AMBIGUOUS_SCALAR.match(value):
        return {}                          # type indéterminé : tout est accepté
    return {"type": "string"}


def merge_schemas(schemas):
    """Fusionne plusieurs schémas en un seul (identiques : un seul ; sinon objets fusionnés ou 'anyOf')."""
    unique = []
    for schema in schemas:
        if schema not in unique:
            unique.append(schema)
    if len(unique) == 1:
        return unique[0]
    objects = [s for s in unique if s.get("type") == "object"]
    arrays = [s for s in unique if s.get("type") == "array"]
    others = [s for s in unique if s.get("type") not in ("object", "array")]
    merged = []
    if objects:                            # tous les objets deviennent un objet avec l'union des champs
        fields = {}
        for schema in objects:
            for key, sub in schema["properties"].items():
                fields.setdefault(key, []).append(sub)
        merged.append({"type": "object", "properties": {k: merge_schemas(v) for k, v in fields.items()}})
    if arrays:
        merged.append({"type": "array", "items": merge_schemas([s["items"] for s in arrays])})
    if {} in others:                       # un type indéterminé absorbe les autres
        others = [{}]
    merged.extend(others)
    return merged[0] if len(merged) == 1 else {"anyOf": merged}


def example_values(content_node):
    """Renvoie les `value` des exemples d'un bloc 'content.<type>' (ou None s'il n'y en a pas)."""
    example = (content_node or {}).get("example")
    if example is None:
        return None
    items = example if isinstance(example, list) else [example]
    values = [item["value"] for item in items if isinstance(item, dict) and "value" in item]
    return values or None


def response_example(op):
    """Renvoie la `value` du premier exemple de réponse JSON de la route (ou None)."""
    for response in (op.get("responses") or {}).values():
        if isinstance(response, dict):
            values = example_values(response.get("content", {}).get("application/json"))
            if values:
                return values[0]
    return None


def short_json(value):
    """Écrit une valeur en JSON sur une ligne, tronquée si elle est trop longue."""
    text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= MAX_EXAMPLE else text[:MAX_EXAMPLE].rstrip() + "…"


# --------------------------------------------------------------------------- #
# Construction d'un outil
# --------------------------------------------------------------------------- #
def snake(text):
    """Met un texte en snake_case : 'orcidDisambiguation' -> 'orcid_disambiguation'."""
    text = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", text)
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_").lower()


def tool_name(service, url_path):
    """Nom de l'outil : le service + les segments de l'URL, sans répétition.
    Ex. ('terms-extraction', '/v1/teeft/fr') -> 'terms_extraction_teeft_fr'."""
    parts = url_path.strip("/").split("/")
    version = parts[0] if re.fullmatch(r"v\d+", parts[0]) else None
    service_words = set(snake(service).split("_"))
    names = [snake(service)]
    for part in parts[1:] if version else parts:
        segment = snake(part)
        # on saute un segment qui répète le service ou un segment déjà présent
        if segment in names or all(word in service_words for word in segment.split("_")):
            continue
        names.append(segment)
    name = "_".join(names)
    if version and version != "v1":
        name += "_" + version
    if len(name) > 64:                     # limite de longueur d'un nom d'outil
        name = name[:55].rstrip("_") + "_" + hashlib.sha1(name.encode()).hexdigest()[:8]
    return name


def content_types(node):
    """Types de contenu déclarés dans un bloc OpenAPI (requestBody ou response)."""
    return set((node or {}).get("content", {}))


def is_json_route(op, method, filename):
    """Vrai si la route devient un outil : POST, entrée et sortie JSON (ou non déclarées),
    et pas une route de récupération asynchrone (retrieve*)."""
    response_types = set()
    for response in (op.get("responses") or {}).values():
        if isinstance(response, dict):
            response_types |= content_types(response)
    return (
        method == "post"
        and not content_types(op.get("requestBody")) - {"application/json"}
        and not response_types - {"application/json"}
        and not filename.startswith("retrieve")
    )


def read_parameters(op):
    """Lit les paramètres d'URL de la route. Renvoie (schémas des paramètres,
    correspondance nom d'outil -> nom d'URL, noms des paramètres obligatoires)."""
    properties, query_params, required = {}, {}, []
    for param in op.get("parameters") or []:
        name = param.get("name") if isinstance(param, dict) else None
        # on ne garde que les paramètres d'URL utiles ('value' est la donnée, pas un paramètre)
        if not name or param.get("in", "query") != "query" or name in HIDDEN_PARAMS or name == "value":
            continue
        schema = param.get("schema") or {}
        json_type = TYPE_MAP.get(schema.get("type"), "string")
        prop = {"type": json_type}
        if "default" in schema:
            default = schema["default"]
            try:
                if json_type == "boolean":
                    default = str(default).lower() == "true"
                elif json_type == "integer":
                    default = int(default)
                elif json_type == "number":
                    default = float(default)
                    default = int(default) if default.is_integer() else default
                prop["default"] = default
            except ValueError:
                pass                       # défaut illisible : on l'ignore
        if clean_text(param.get("description")):
            prop["description"] = clean_text(param["description"])
        properties[name] = prop
        query_params[name] = name
        if str(param.get("required", "")).lower() == "true":
            required.append(name)
    return properties, query_params, required


def build_description(op, request_values, response_value):
    """Description de l'outil lue par le LLM : résumé + description de la route + exemples."""
    summary = clean_text(op.get("summary"))
    body = clean_text(op.get("description"))
    # on coupe une éventuelle section "Bibliographie / Références / Sources"
    body = re.split(r"\n#{1,6}\s*(?:Bibliograph\w*|R[ée]f[ée]rences?|Sources?)\b", body, maxsplit=1, flags=re.IGNORECASE)[0].strip()
    text = "\n\n".join(part for part in (summary, body if body != summary else "") if part)
    if len(text) > MAX_DESCRIPTION:
        text = text[:MAX_DESCRIPTION].rstrip() + "…"
    parts = [text]
    if request_values:
        parts.append("Exemple de `value` en entrée : " + short_json(request_values[0]))
    if response_value is not None:
        parts.append("Exemple de `value` en sortie : " + short_json(response_value))
    return "\n\n".join(parts)


def build_tool(name, url, op):
    """Construit l'outil MCP d'une route (op = en-tête OpenAPI de la route, url = son adresse complète)."""
    request_node = (op.get("requestBody") or {}).get("content", {}).get("application/json")
    request_values = example_values(request_node)
    # forme de `value` : déduite des exemples d'entrée, sinon un simple texte
    value_schema = merge_schemas([infer_schema(v) for v in request_values]) if request_values else {"type": "string"}
    properties, query_params, required = read_parameters(op)
    tool = {
        "name": name,
        "description": build_description(op, request_values, response_example(op)),
        "url": url,
        "timeout": TIMEOUT,
        "input_schema": {
            "type": "object",
            "properties": {"value": value_schema, **properties},
            "required": ["value"] + required,
        },
    }
    if query_params:
        tool["query_params"] = query_params
    return tool


# --------------------------------------------------------------------------- #
# Programme principal
# --------------------------------------------------------------------------- #
def find_base_url(service_dir):
    """Adresse publique du service : celle que citent ses README / examples.http
    (https://<service>.services.istex.fr ou .inist.fr), sinon l'adresse par défaut."""
    service = service_dir.name
    pattern = re.compile(rf"https?://{re.escape(service)}\.services\.(?:istex|inist)\.fr")
    counts = {}
    for doc in [*service_dir.glob("*.md"), *service_dir.glob("examples.http")]:
        for match in pattern.findall(doc.read_text(encoding="utf-8", errors="replace")):
            url = match.replace("http://", "https://")
            counts[url] = counts.get(url, 0) + 1
    return max(counts, key=counts.get) if counts else HOST_TEMPLATE.format(service=service)


def main():
    """Lit toutes les routes du service et écrit <service>/<service>.tools.json."""
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_dir():
        sys.exit("Usage : python3 generate-mcp-tools.py services/<nom-du-service>")
    service_dir = Path(sys.argv[1]).resolve()
    service = service_dir.name
    base_url = find_base_url(service_dir)

    tools, names = [], set()
    for ini in sorted(service_dir.rglob("*.ini")):
        route = ini.relative_to(service_dir).as_posix()        # ex. 'v1/teeft/fr.ini'
        if not re.match(r"v\d+/", route):                      # seules les routes versionnées comptent
            continue
        header = read_header(ini.read_text(encoding="utf-8", errors="replace"))
        method = next((m for m in ("post", "get", "put", "delete", "patch") if isinstance(header.get(m), dict)), None)
        if not method or not is_json_route(header[method], method, ini.name):
            continue
        url_path = "/" + route[:-len(".ini")]                  # ex. '/v1/teeft/fr'
        name = base = tool_name(service, url_path)
        count = 2
        while name in names:                                   # deux routes ne doivent pas avoir le même nom
            name, count = f"{base}_{count}", count + 1
        names.add(name)
        tools.append(build_tool(name, base_url + url_path, header[method]))

    if not tools:
        sys.exit(f"Aucune route JSON dans {service_dir} : aucun fichier écrit.")
    output = service_dir / f"{service}.tools.json"
    output.write_text(json.dumps({"tools": tools}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{len(tools)} outil(s) -> {output}")


if __name__ == "__main__":
    main()
