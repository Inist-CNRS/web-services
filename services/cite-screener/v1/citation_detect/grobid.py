
import difflib
import json
import os
import re
import time
import unicodedata
import urllib.parse
import xml.etree.ElementTree as ET
import requests
from lxml import etree as LET  # utilise pour le script de "rattrapage"

from .functions import (
    CROSSREF, CROSSREF_API_KEY, CROSSREF_DELAY, DEFAULT_THRESHOLDS, METHOD,
    _clean_doi, _create_output, _get, _iter, _text_of, get_cited_meta, score,
    write_in_logs
)

# 'paragraph' ou 'title' : on utilise par défaut la même chose que pour le doi.
CONTEXT_MODE = os.environ.get("CITATION_DETECT_CONTEXT", "paragraph")
# fonction "retrouver des MD supplémentaires" de Grobid
# 0 sans, 1 toutes les MD, 2 juste DOI
# On commence par 0 mais à tester avec 2
GROBID_CONSOLIDATE = os.environ.get("GROBID_CONSOLIDATE", "0")
GROBID_TIMEOUT = int(os.environ.get("GROBID_TIMEOUT", "120"))
# Par défaut, on utilise une fonction qui permet de compléter les liens manquants citations/refs
# 0 sans, 1 avec
REPAIR_REFS = os.environ.get("CITATION_DETECT_REPAIR_REFS", "1")
TITLE_MATCH_MIN = 0.90  # à terme, sera remplacé par bibCheck
XML_ID = "{http://www.w3.org/XML/1998/namespace}id"

GROBID_API_URL = os.environ.get("GROBID_API_URL", None)

if GROBID_API_URL is None:
    write_in_logs("Variable GROBID_API_URL non définie.")


def _fulltext_url():
    url = os.environ.get("GROBID_API_URL", "").strip()
    if not url:
        raise RuntimeError("GROBID_API_URL non defini")
    base = url.split("/api/")[0].rstrip("/")
    return base + "/api/processFulltextDocument"


def grobid_fulltext(pdf_path, segment_sentences=False, retries=4):
    """Envoie le PDF a GROBID et retourne le TEI (bytes). Leve une exception en cas d'echec.

    Un 503 veut dire "tous les threads sont occupes", pas "panne" : on patiente
    (5-10 s recommandes par la doc GROBID) et on reessaie.
    """
    url = _fulltext_url()
    data = {
        "includeRawCitations": "1",
        "consolidateCitations": GROBID_CONSOLIDATE,
        "consolidateHeader": "0",
    }
    if segment_sentences:
        data["segmentSentences"] = "1"

    for attempt in range(retries):
        with open(pdf_path, "rb") as fh:
            resp = requests.post(
                url,
                files={"input": (os.path.basename(pdf_path), fh, "application/pdf")},
                data=data,
                headers={"Accept": "application/xml"},
                timeout=GROBID_TIMEOUT,
            )
        if resp.status_code == 200:
            return resp.content
        if resp.status_code == 503 and attempt < retries - 1:
            time.sleep(5 * (attempt + 1))
            continue
        raise RuntimeError(f"GROBID HTTP {resp.status_code}: {resp.text[:200]}")


_TEI_NS = {"t": "http://www.tei-c.org/ns/1.0"}
_REPAIR_STOP = {"et", "al", "and", "see", "eg", "ie", "cf", "in", "the"}


def _norm(s):
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z]", "", s.lower())


def _load_bibl(root):
    bibls = []
    for i, b in enumerate(root.xpath("//t:listBibl/t:biblStruct", namespaces=_TEI_NS)):
        authors = [
            _norm(s.text or "")
            for s in b.xpath(".//t:author/t:persName/t:surname", namespaces=_TEI_NS)
        ]
        date = b.xpath(".//t:monogr/t:imprint/t:date/@when | .//t:date/@when",
                       namespaces=_TEI_NS)
        m = re.match(r"\d{4}", date[0]) if date else None  # date mal formee -> pas d'annee
        marker = b.xpath("./t:note[@type='marker']/text()", namespaces=_TEI_NS)
        bibls.append({
            "id": b.get(XML_ID),
            "rank": i + 1,
            "authors": authors,
            "year": m.group(0) if m else None,
            "marker": re.sub(r"\D", "", marker[0]) if marker else None,
        })
    return bibls


def _match_numeric(text, bibls):
    nums = []
    for a, b in re.findall(r"(\d+)(?:\s*[-–—]\s*(\d+))?", text):
        a = int(a)
        nums.extend(range(a, int(b) + 1) if b and int(b) >= a else [a])
    by_marker = {b["marker"]: b for b in bibls if b["marker"]}
    ids = []
    for n in nums:
        b = by_marker.get(str(n)) or next(
            (x for x in bibls if x["rank"] == n and not by_marker), None)
        if b:
            ids.append(b["id"])
    return ids


def _match_author_year(text, bibls, to_check):
    """Apparie sur le PREMIER auteur + l'annee (convention des styles auteur-annee)."""
    m = re.search(r"((?:19|20)\d{2})((?:[a-z])(?:\s*(?:,|&|and|-|–)\s*[a-z]\b)*)?", text)
    if not m:
        return []
    year = m.group(1)
    letters = re.findall(r"[a-z]", m.group(2) or "")
    before = re.split(r"[(;\[]", text[: m.start()])[-1]  # dernier segment avant l'annee
    names = [_norm(w) for w in re.findall(r"[^\W\d_]{2,}(?:-[^\W\d_]+)?", before)]
    names = [n for n in names if n and n not in _REPAIR_STOP]
    if not names:
        return []
    first = names[0]
    second = names[1] if len(names) > 1 and re.search(r"\band\b|&", before) else None
    cands = [
        b for b in bibls
        if b["year"] == year and b["authors"] and b["authors"][0] == first
        and (second is None or second in b["authors"][1:2])
    ]
    if not cands:
        return []
    if not letters:
        return [cands[0]["id"]] if len(cands) == 1 else []
    # suffixes a, b, c... : attribues dans l'ordre de la liste (a verifier)
    idx = [ord(l) - ord("a") for l in letters]
    if any(i >= len(cands) for i in idx):
        return []
    ids = [cands[i]["id"] for i in idx]
    if len(cands) > 1:
        to_check.append((text, ids))
    return ids


def repair_tei_refs(tei):
    """TEI (bytes) -> (TEI corrige (bytes), rapport).

    Rapport : {"fixed": nb de liens ajoutes, "unresolved": [textes], "to_check": [textes]}.
    """
    root = LET.fromstring(tei)
    bibls = _load_bibl(root)
    fixed, failed, to_check = 0, [], []
    for ref in root.xpath("//t:text//t:ref[@type='bibr']", namespaces=_TEI_NS):
        if (ref.get("target") or "").strip():
            continue
        text = "".join(ref.itertext()).strip()
        n_check = len(to_check)
        if re.fullmatch(r"[\[\(]?[\d\s,;\-–—]+[\]\)]?", text):
            ids = _match_numeric(text, bibls)
        else:
            ids = _match_author_year(text, bibls, to_check)
        ids = [i for i in ids if i]  # ignore les biblStruct sans xml:id
        if ids:
            ref.set("target", " ".join("#" + i for i in ids))
            ref.set("repaired", "check" if len(to_check) > n_check else "1")
            fixed += 1
        else:
            failed.append(text)
    report = {"fixed": fixed, "unresolved": failed, "to_check": [t for t, _ in to_check]}
    return LET.tostring(root, encoding="utf-8", xml_declaration=True), report


def _parse_bibl(bibl):
    """Un <biblStruct> -> {"doi", "pmid", "title", "raw"}."""
    doi = pmid = None
    for idno in _iter(bibl, "idno"):
        typ = (idno.get("type") or "").lower()
        val = _text_of(idno)
        if typ == "doi" and val and not doi:
            doi = _clean_doi(val)
        elif typ == "pmid" and val and not pmid:
            pmid = val

    title = ""
    analytic = next(_iter(bibl, "analytic"), None)
    if analytic is not None:
        t = next(_iter(analytic, "title"), None)
        title = _text_of(t) if t is not None else ""
    if not title:  # livre / chapitre : titre de la monographie
        t = next(_iter(bibl, "title"), None)
        title = _text_of(t) if t is not None else ""

    raw = next((_text_of(n) for n in _iter(bibl, "note")
                if n.get("type") == "raw_reference"), "")
    return {"doi": doi, "pmid": pmid, "title": title, "raw": raw}


def parse_tei_citations(tei, context_mode="paragraph", all_occurrences=False):
    """TEI GROBID -> (nombre de references, liste de citations).

    Chaque citation : {"rid", "label", "context", "doi", "pmid", "cited_title", "raw", "link"}.
    context_mode : "paragraph" (le <p>) ou "sentence" (le <s>, si GROBID a segmente
    les phrases). all_occurrences : une entree par occurrence au lieu de la
    premiere seulement.
    """
    root = ET.fromstring(tei)

    refs = {}
    for bibl in _iter(root, "biblStruct"):
        rid = bibl.get(XML_ID)
        if rid:  # le biblStruct de l'en-tete (le document lui-meme) n'a pas d'id
            refs[rid] = _parse_bibl(bibl)

    scope = next(_iter(root, "text"), root)
    citations, seen = [], set()
    for p in _iter(scope, "p"):
        sentences = list(_iter(p, "s"))
        if context_mode == "sentence" and sentences:
            units = [(s, _text_of(s)) for s in sentences]
        else:
            units = [(p, _text_of(p))]

        for node, context in units:
            for ref in _iter(node, "ref"):
                if ref.get("type") != "bibr":
                    continue
                label = _text_of(ref)
                link = {"1": "repaired", "check": "repaired_to_check"}.get(
                    ref.get("repaired"), "grobid")
                for target in (ref.get("target") or "").split():
                    rid = target.lstrip("#")
                    if rid not in refs:
                        continue
                    key = (rid, context) if all_occurrences else rid
                    if key in seen:
                        continue
                    seen.add(key)
                    r = refs[rid]
                    citations.append({
                        "rid": rid, "label": label, "context": context,
                        "doi": r["doi"], "pmid": r["pmid"],
                        "cited_title": r["title"], "raw": r["raw"], "link": link,
                    })
    return len(refs), citations


def _norm_title(title):
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


def crossref_find_by_title(title):
    """Cherche un article Crossref par titre. Retourne {"doi","title","abstract"} ou None.
    """
    wanted = _norm_title(title)
    if len(wanted) < 5:
        return None
    params = {"query.bibliographic": title, "rows": 3, "select": "DOI,title,abstract"}
    url = CROSSREF.rstrip("/") + "?" + urllib.parse.urlencode(params)
    headers = ({"Crossref-Plus-API-Token": f"Bearer {CROSSREF_API_KEY}"}
               if CROSSREF_API_KEY else None)
    try:
        data = json.loads(_get(url, headers=headers).decode("utf-8", errors="replace"))
        best, best_ratio = None, 0.0
        for item in (data.get("message", {}).get("items") or []):
            found = (item.get("title") or [""])[0]
            ratio = difflib.SequenceMatcher(None, wanted, _norm_title(found)).ratio()
            if ratio > best_ratio:
                best, best_ratio = item, ratio
        if best is None or best_ratio < TITLE_MATCH_MIN:
            return None
        abstract = re.sub(r"<[^>]+>", " ", best.get("abstract", "") or "")
        return {
            "doi": _clean_doi(best.get("DOI")),
            "title": (best.get("title") or [""])[0],
            "abstract": re.sub(r"\s+", " ", abstract).strip(),
        }
    except Exception:
        return None
    finally:
        time.sleep(CROSSREF_DELAY)


def _resolve_cited(cit, cache):
    """-> (meta, matched_by, doi) ; DOI/PMID d'abord, titre en dernier recours."""
    if cit["doi"] or cit["pmid"]:
        meta = get_cited_meta(cit["doi"], cit["pmid"], cache["meta"])
        return meta, ("doi" if cit["doi"] else "pmid"), cit["doi"]

    key = _norm_title(cit["cited_title"])
    if key:
        if key not in cache["title"]:
            cache["title"][key] = crossref_find_by_title(cit["cited_title"])
        hit = cache["title"][key]
        if hit:
            return {"title": hit["title"], "abstract": hit["abstract"]}, "title", hit["doi"]
    return None, None, None


def extract_citation_and_miscitation_from_pdf(line0, threshold=None, method=METHOD,
                                              context_mode=CONTEXT_MODE,
                                              all_occurrences=False,
                                              repair_refs=REPAIR_REFS):
    """entrée : json avec clé id value. La value doit être le chemin d'un PDF."""
    out = _create_output(line0)
    pdf_path = str(line0.get("value", "")).strip()
    if not pdf_path:
        out["error"] = "empty PDF path"
        return out
    if not os.path.isfile(pdf_path):
        out["error"] = f"PDF not found: {pdf_path}"
        return out
    if method not in DEFAULT_THRESHOLDS:
        out["error"] = f"unknown method {method!r} (expected one of {list(DEFAULT_THRESHOLDS)})"
        return out
    if context_mode not in ("paragraph", "sentence"):
        out["error"] = f"unknown context_mode {context_mode!r} (paragraph | sentence)"
        return out
    if threshold is None:
        threshold = DEFAULT_THRESHOLDS[method]

    try:
        tei = grobid_fulltext(pdf_path, segment_sentences=(context_mode == "sentence"))
        if repair_refs:
            tei, out["repair"] = repair_tei_refs(tei)
        n_refs, citations = parse_tei_citations(tei, context_mode, all_occurrences)
        if not citations:
            out["error"] = (f"no in-text citations linked to a reference "
                            f"({n_refs} references found by GROBID)")
            return out

        cache = {"meta": {}, "title": {}}
        for i, cit in enumerate(citations, start=1):
            err = None
            matched_by, doi = None, cit["doi"]
            try:
                meta, matched_by, doi = _resolve_cited(cit, cache)
                has_id = bool(cit["doi"] or cit["pmid"])
                if meta is None or not meta.get("abstract"):
                    tag, sc = "no_abstract" if (has_id or meta) else "no_doi", None
                    cited_text = meta["title"] if meta else ""
                else:
                    cited_text = (meta.get("title", "") + " " + meta["abstract"]).strip()
                    sc = score(cit["context"], cited_text, method)
                    tag = "OK" if sc >= threshold else "miscitation"
            except Exception as e:
                tag, sc, cited_text = "error", None, ""
                err = f"{type(e).__name__}: {e}"

            entry = {
                "tag": tag,
                "rid": cit["rid"],
                "label": cit["label"],
                "doi": doi,
                "pmid": cit["pmid"],
                "matched_by": matched_by,
                "link": cit["link"],
                "cited_title": cit["cited_title"],
                "raw_reference": cit["raw"],
                "context": cit["context"],
                "cited_abstract": cited_text[:600] + ("..." if len(cited_text) > 600 else ""),
            }
            if err:
                entry["error"] = err
            out["value"][f"citation_{i}"] = entry
    except Exception as e:
        out["error"] = f"{type(e).__name__}: {e}"
    return out
