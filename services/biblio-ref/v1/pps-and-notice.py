#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json
import sys
import pickle
import os
from functools import lru_cache
from requests_ratelimiter import LimiterSession

# Tout le tralala <- j'espère que ce commentaire sera vu, il est le fruit d'une réflexion intense pour catégoriser
# ces trois objets qui sont très bien nommés, et qui auraient donc pu se passer de commentaire
with open("v1/all-pps-classes.pickle", "rb") as file:
    all_classes = pickle.load(file)

CROSSREF_API_KEY = os.getenv("CROSSREF_API_KEY", None)

session = LimiterSession(per_second=10)


# Functions
def get_classes_for_doi(doi):
    return all_classes.get(doi, [])


# on limite à 100 000 entrée : ça devrait représenter max 80MO.
# À modifier/supprimer si on s'apperçoit que ça prend toute la ram
@lru_cache(maxsize=100_000)
def get_doi_retractation_notice(doi, crossref_api_key=CROSSREF_API_KEY):
    doi = doi.strip().lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        if doi.startswith(prefix):
            doi = doi[len(prefix):]

    headers = {}
    if crossref_api_key:
        headers["Crossref-Plus-API-Token"] = f"Bearer {crossref_api_key}"

    try:
        r = session.get(
            "https://api.crossref.org/works",
            params={"filter": f"doi:{doi}", "select": "DOI,updated-by"},
            headers=headers,
            timeout=30,
        )
        r.raise_for_status()
        items = r.json()["message"]["items"]
        updates = items[0].get("updated-by", []) if items else []
        sys.stderr.write(str(updates))
    except (requests.RequestException, ValueError, KeyError):
        return None

    # On ne garde que les notices de rétractation, la plus récente en premier
    notices = [u for u in updates if u.get("type").lower() == "retraction" and u.get("DOI")]
    sys.stderr.write(str(notices))
    notices.sort(key=lambda u: (u.get("updated") or {}).get("date-parts", [[0]])[0], reverse=True)

    doi_retractation_notice = notices[0]["DOI"].lower() if notices else None
    return doi_retractation_notice


for line in sys.stdin:
    data = json.loads(line)
    doi = data["value"]

    if "id" in data:
        output = {"id": data["id"], "value": {"tags": [], "doi_retractation_notice": None}}
    else:
        output = {"value": {"tags": [], "doi_retractation_notice": None}}

    if isinstance(doi, str):
        classes = get_classes_for_doi(doi)
        output["value"]["tags"] = classes
        if "annulled" in classes:
            doi_retractation_notice = get_doi_retractation_notice(doi)
            output["value"]["doi_retractation_notice"] = doi_retractation_notice


    json.dump(output, sys.stdout)
    sys.stdout.write("\n")
