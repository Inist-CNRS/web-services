
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import numpy as np
import logging

from sentence_transformers import SentenceTransformer
from nltk.corpus import stopwords


logging.basicConfig(level=logging.WARNING, format='%(asctime)s | %(levelname)s | %(message)s', datefmt='%Y-%m-%d %H:%M:%S')


def write_in_logs(message, error=None):
    if error:
        logging.error(f"Message: {message} | Python_error: {str(error)}")
    else:
        logging.warning(f"Message: {message}")


# Réglages APIs
# URL
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"  
CROSSREF = "https://api.crossref.org/works/"
IDCONV = "https://pmc.ncbi.nlm.nih.gov/tools/idconv/api/v1/articles/"
# Params
TOOL = "citeScreener"
NCBI_API_KEY = os.environ.get("NCBI_API_KEY")
CROSSREF_API_KEY = os.environ.get("CROSSREF_API_KEY")
if NCBI_API_KEY is None or CROSSREF_API_KEY is None:
    write_in_logs("Renseigner les clés d'API !")
    exit(1)
    
CROSSREF_DELAY = 0.11 if CROSSREF_API_KEY else 0.34
NCBI_DELAY = 0.11 if NCBI_API_KEY else 0.34

# Méthode à choisir : deux méthodes : "jaccard", "sbert".
METHOD = os.environ.get("CITATION_DETECT_METHOD", "sbert")
# thresholds obtenus dans optimized_metrics.py
DEFAULT_THRESHOLDS = {
    "sbert": 0.18,       # recommended range 0.16 - 0.19
    "jaccard": 0.0275
}
# Par défaut, sbert
if METHOD not in DEFAULT_THRESHOLDS:
    METHOD = "sbert"
THRESHOLD = DEFAULT_THRESHOLDS[METHOD]

if METHOD == "jaccard":
    stop_words = {w.replace("'", "") for w in stopwords.words("english")}

elif METHOD == "sbert":
    embedding_model = SentenceTransformer("./v1/all-MiniLM-L6-v2")


# Fonction de base
def _local(tag):
    """Nom local d'un tag XML (ignore le namespace JATS)."""
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _iter(elem, name):
    """Itere sur tous les elements d'un xml."""
    for e in elem.iter():
        if _local(e.tag) == name:
            yield e


def _text_of(elem):
    return re.sub(r"\s+", " ", "".join(elem.itertext())).strip()


def _clean_doi(doi):
    """Normalise un DOI : retire 'doi:', 'https://doi.org/' et la ponctuation finale."""
    doi = str(doi or "").strip()
    doi = re.sub(r"^(https?://doi\.org/|doi:\s?)", "", doi, flags=re.I)
    return doi.rstrip(" .;,") or None


def _get(url, headers=None, timeout=20, retries=3):
    """ Fonction classique pour une requête
    GET HTTP, version polie + retries.

    Les erreurs 4xx (sauf 429) ne sont pas rejouees.
    """
    last = None
    all_headers = {"User-Agent": TOOL, **(headers or {})}
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=all_headers)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if 400 <= e.code < 500 and e.code != 429:
                raise
            last = e
            time.sleep(1 + attempt)
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1 + attempt)
    raise last


# Reseau : conversion DOI en PMCID. Si pas dans pubmed on ne fait rien.
# Le prototype DOI ne fonctionnait pas avec Crossref dans `optimized_main.py`
def doi_to_pmcid(doi):
    """Convertit un DOI en PMCID via l'ID Converter de NCBI.

    Retourne (pmcid, None) si trouve, sinon (None, "message d'erreur").
    si l'article n'est pas dans pubmed, ciao bye bye lol.
    """
    doi = _clean_doi(doi)
    if not doi or not doi.startswith("10.") or "/" not in doi:
        return None, f"invalid DOI: {doi!r}"

    params = {"ids": doi, "format": "json", "tool": TOOL}
    if NCBI_API_KEY:
        params["api_key"] = NCBI_API_KEY
    url = IDCONV + "?" + urllib.parse.urlencode(params)
    data = json.loads(_get(url).decode("utf-8", errors="replace"))

    records = data.get("records") or []
    rec = records[0] if records else {}
    pmcid = rec.get("pmcid")
    if not pmcid:
        return None, f"DOI {doi} not found in PMC ({rec.get('errmsg', 'no PMCID')})"
    # Article embargo : le PMCID existe mais le texte integral n'est pas encore publie.
    if str(rec.get("live", "true")).lower() == "false":
        return None, (f"{pmcid}: full text not yet available in PMC "
                      f"(release date: {rec.get('release-date', 'unknown')})")
    return pmcid, None


def fetch_pmc_xml(pmcid):
    """Telecharge le XML d'un article PMC.
    Retourne le XML.
    """
    pmcid = str(pmcid).strip()
    if pmcid.upper().startswith("PMC"):
        pmcid = pmcid[3:]
    params = {
        "db": "pmc",
        "id": pmcid,
        "rettype": "xml",
        "retmode": "xml",
        "tool": TOOL
    }
    if NCBI_API_KEY:
        params["api_key"] = NCBI_API_KEY
    url = EUTILS + "efetch.fcgi?" + urllib.parse.urlencode(params)
    return _get(url).decode("utf-8", errors="replace")


def fetch_crossref_meta(doi):
    """Metadonnees Crossref d'un DOI : titre + abstract (texte brut).
    Retourne {"title": ..., "abstract": ...} ou None si introuvable.
    """
    if not doi:
        return None
    url = CROSSREF + urllib.parse.quote(doi, safe="")
    headers = ({"Crossref-Plus-API-Token": f"Bearer {CROSSREF_API_KEY}"}
               if CROSSREF_API_KEY else None)
    try:
        data = json.loads(_get(url, headers=headers).decode("utf-8", errors="replace"))
        msg = data.get("message", {})
        abstract = re.sub(r"<[^>]+>", " ", msg.get("abstract", "") or "")
        title = (msg.get("title") or [""])[0]
        return {"title": title, "abstract": re.sub(r"\s+", " ", abstract).strip()}
    except Exception:
        return None
    finally:
        time.sleep(CROSSREF_DELAY)


def fetch_pubmed_meta(pmid):
    """Titre + abstract d'un PMID via PubMed (repli quand Crossref n'a pas d'abstract)."""
    if not pmid:
        return None
    params = {"db": "pubmed", "id": pmid, "retmode": "xml", "tool": TOOL}
    if NCBI_API_KEY:
        params["api_key"] = NCBI_API_KEY
    url = EUTILS + "efetch.fcgi?" + urllib.parse.urlencode(params)
    try:
        root = ET.fromstring(_get(url).decode("utf-8", errors="replace"))
        title = ""
        for t in _iter(root, "ArticleTitle"):
            title = _text_of(t)
            break
        abstract = " ".join(_text_of(a) for a in _iter(root, "AbstractText"))
        return {"title": title, "abstract": abstract}
    except Exception:  # noqa: BLE001
        return None
    finally:
        time.sleep(NCBI_DELAY)


def get_cited_meta(doi, pmid, cache):
    """Titre + abstract de l'article cite : Crossref (DOI) puis PubMed (PMID).

    `cache` evite de re-interroger les API pour une meme reference.
    """
    key = (doi, pmid)
    if key in cache:
        return cache[key]
    meta = fetch_crossref_meta(doi) if doi else None
    if (not meta or not meta.get("abstract")) and pmid:
        pm = fetch_pubmed_meta(pmid)
        if pm and (pm.get("abstract") or not meta):
            meta = pm
    cache[key] = meta
    return meta


# Parsing du XML JATS : contextes de citation + references bibliographiques
def parse_citations(xml_text):
    """Extrait les citations (xref bibr) et leur contexte (le paragraphe <p>).

    Retourne une liste de dicts :
        {"rid", "label", "context", "doi", "pmid", "cited_title"}
    """
    root = ET.fromstring(xml_text)

    # Bibliographie : <ref id="B12"> -> DOI / PMID / titre de l'article cite
    refs = {}
    for ref in _iter(root, "ref"):
        rid = ref.get("id")
        if not rid:
            continue
        doi = pmid = None
        for pubid in _iter(ref, "pub-id"):
            typ = pubid.get("pub-id-type")
            if typ == "doi" and pubid.text and not doi:
                doi = _clean_doi(pubid.text)
            elif typ == "pmid" and pubid.text and not pmid:
                pmid = pubid.text.strip()
        if not doi:  # certains DOI ne sont que dans un <ext-link>
            for ext in _iter(ref, "ext-link"):
                if ext.get("ext-link-type") == "doi" and ext.text:
                    doi = _clean_doi(ext.text)
                    break
        title = ""
        for t in _iter(ref, "article-title"):
            title = _text_of(t)
            break
        lab = next(_iter(ref, "label"), None)
        refs[rid] = {
            "doi": doi,
            "pmid": pmid,
            "title": title,
            "label": _text_of(lab) if lab is not None else "",
        }

    # Citations dans le corps : <xref ref-type="bibr" rid="B12">[12]</xref>
    # un xref peut viser plusieurs references : rid="B20 B21 B22".
    citations = []
    seen = set()
    for p in _iter(root, "p"):
        context = _text_of(p)
        for xref in _iter(p, "xref"):
            if xref.get("ref-type") != "bibr":
                continue
            rids = (xref.get("rid") or "").split()
            for rid in rids:
                if rid not in refs or rid in seen:
                    continue
                seen.add(rid)
                label = (xref.text or "").strip() if len(rids) == 1 else refs[rid]["label"]
                citations.append({
                    "rid": rid,
                    "label": label or refs[rid]["label"],
                    "context": context,
                    "doi": refs[rid]["doi"],
                    "pmid": refs[rid]["pmid"],
                    "cited_title": refs[rid]["title"],
                })
    return citations


# Ici c'est une simplification des fonctions jaccard_score
def _tokens(text):
    text = text.lower().replace("'", "")
    return {t for t in re.findall(r"[a-z]+", text) if t not in stop_words and len(t) > 2}


def jaccard(a, b):
    s1, s2 = _tokens(a), _tokens(b)
    union = s1 | s2
    return len(s1 & s2) / len(union) if union else 0.0


def score(context: str, cited_text: str, method: str = METHOD):
    """Score de similarite entre le contexte et le texte de l'article cite."""
    if not cited_text:
        return None
    if method == "jaccard":
        return jaccard(context, cited_text)
    if method == "sbert":
        m = embedding_model
        emb = m.encode([context, cited_text])
        return float(np.dot(emb[0], emb[1]) / (np.linalg.norm(emb[0]) * np.linalg.norm(emb[1])))
    raise ValueError(f"unknown method {method!r} (expected one of {list(DEFAULT_THRESHOLDS)})")


def _create_output(line):
    """Sert à gérer les lignes qui n'ont pas d'id sans casser la sortie"""
    if "id" in line:
        return {"id": line.get("id"), "value": {}}
    return {"value": {}}

    
# Fonction pple avec PMCID
def extract_citation_and_miscitation(line0, threshold=THRESHOLD, method=METHOD):
    """entrée : json avec clé id value. La value doit être un PMCID."""
    out = _create_output(line0)
    pmcid = str(line0.get("value", "")).strip()
    if not pmcid:
        out["error"] = "empty PMCID"
        return out

    try:
        xml_text = fetch_pmc_xml(pmcid)
        if not re.search(r"<article[\s>]", xml_text):
            out["error"] = f"no full-text XML for {pmcid} (not in PMC Open Access?)"
            return out
        citations = parse_citations(xml_text)
        if not citations:
            out["error"] = f"no bibr citations parsed for {pmcid}"
            return out

        cache = {}
        for i, cit in enumerate(citations, start=1):
            if not cit["doi"] and not cit["pmid"]:
                tag, sc, cited_text = "no_doi", None, ""
            else:
                meta = get_cited_meta(cit["doi"], cit["pmid"], cache)
                if meta is None or not meta.get("abstract"):
                    tag, sc = "no_abstract", None
                    cited_text = meta["title"] if meta else ""
                else:
                    cited_text = (meta.get("title", "") + " " + meta["abstract"]).strip()
                    sc = score(cit["context"], cited_text, method)
                    tag = "OK" if sc >= threshold else "miscitation"

            out["value"][f"citation_{i}"] = {
                "tag": tag,
                "rid": cit["rid"],
                "label": cit["label"],
                "doi": cit["doi"],
                "pmid": cit["pmid"],
                "cited_title": cit["cited_title"],
                "context": cit["context"],
                "cited_abstract": cited_text[:600]+"..." if cited_text else "",
            }
    except Exception as e:
        out["error"] = f"{type(e).__name__}: {e}"
    return out


# Fonction pple avec DOI
def extract_citation_and_miscitation_from_doi(line0, threshold=THRESHOLD, method=METHOD):
    """entrée : json avec clé id value. La value doit être un DOI."""
    out = _create_output(line0)
    doi = str(line0.get("value", "")).strip()
    if not doi:
        out["error"] = "empty DOI"
        return out
    try:
        pmcid, err = doi_to_pmcid(doi)
    except Exception as e:
        out["error"] = f"{type(e).__name__}: {e}"
        return out
    if err:
        out["error"] = err
        return out

    res = extract_citation_and_miscitation(
        {"id": line0.get("id"), "value": pmcid}, threshold=threshold, method=method
    )
    res["doi"] = _clean_doi(doi)
    res["pmcid"] = pmcid
    return res
