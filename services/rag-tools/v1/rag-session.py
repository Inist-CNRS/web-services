#!/usr/bin/env python3

import sys
import json
import time
import requests
import os
import re
import uuid

# ==============================
# Configuration
# ==============================


API_KEY = os.getenv("ILAAS_API_KEY")
MODEL_NAME = "qwen-3.8-27b"
MAX_RETRIES = 4
RETRY_DELAY = 2
BATCH_SIZE = 32

PROMPT_PATH = "v1/prompt.json"
PROMPT_ID_RAG = "rag_template"
PROMPT_ID_DEFINITION = "definition_extraction_template"
# Balise écrite par le LLM, au tout début de sa réponse, lorsque les documents
# ne permettent pas de répondre (voir les prompts rag_template et
# definition_extraction_template dans prompt.json). Elle sert uniquement à
# calculer le champ booléen "answered" : elle est retirée de "answer" avant
# l'envoi, l'utilisateur ne la voit jamais.
NO_ANSWER_TAG = "<<AUCUNE_REPONSE>>"

# Balises entourant la phrase de relance, écrite par le LLM à la fin de sa
# réponse, dans la langue de la question. Le contenu est extrait dans le champ
# "followup" et les balises sont retirées de "answer".
FOLLOWUP_OPEN_TAG = "<<FOLLOWUP>>"
FOLLOWUP_CLOSE_TAG = "<<FIN_FOLLOWUP>>"
# Tolère une balise fermante oubliée par le LLM : dans ce cas, la phrase de
# relance court jusqu'à la fin du texte.
FOLLOWUP_PATTERN = re.compile(
    re.escape(FOLLOWUP_OPEN_TAG)
    + r"(.*?)(?:" + re.escape(FOLLOWUP_CLOSE_TAG) + r"|$)",
    re.DOTALL
)

NO_HISTORY_TEXT = "Aucun historique de conversation disponible."

TMP_DIR = "/tmp"



# ==============================
# Logs
# ==============================

def print_log(message):
    print(message, file=sys.stderr)


# ==============================
# Arguments optionnels
# ==============================

rag_type = sys.argv[sys.argv.index("-p") + 1] if "-p" in sys.argv else "rag"
rag_type = "rag" if rag_type not in ["definition"] else rag_type
print_log("Rag type : " + rag_type)

prompt_id = PROMPT_ID_RAG
if rag_type == "definition":
    prompt_id = PROMPT_ID_DEFINITION
print_log("Prompt ID : " + prompt_id)
# ==============================
# Chargement du prompt
# ==============================

def load_prompt(prompt_id):
    with open(PROMPT_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)

    for prompt in data["prompts"]:
        if prompt["id"] == prompt_id:
            return prompt["content"]

    raise ValueError(f"Prompt {prompt_id} not found")


PROMPT_TEMPLATE = load_prompt(prompt_id)



# ==============================
# Gestion de la session (token -> historique persisté sur disque)
# ==============================

def session_dir(token: str) -> str:
    return os.path.join(TMP_DIR, token)


def history_path(token: str) -> str:
    return os.path.join(session_dir(token), f"{token}.json")


def generate_token() -> str:
    return uuid.uuid4().hex


def load_historique(token: str) -> list:
    """Charge l'historique associé à un token. Renvoie une liste vide si
    le fichier n'existe pas encore."""
    path = history_path(token)
    if not os.path.exists(path):
        print_log(f"Aucun historique trouvé pour le token {token}, historique vide utilisé")
        return []

    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_historique(token: str, historique: list) -> None:
    """Écrit l'historique mis à jour sur disque, dans tmp/<token>/<token>.json.
    Crée le dossier de session s'il n'existe pas encore (premier appel)."""
    os.makedirs(session_dir(token), exist_ok=True)
    path = history_path(token)

    with open(path, "w", encoding="utf-8") as f:
        json.dump(historique, f, ensure_ascii=False, indent=2)


def resolve_session(token_value):
    """
    `token_value` est ce qui se trouve dans value["historique"] en entrée :
    - absent / None / chaîne vide -> premier appel, on génère un nouveau
      token et l'historique de départ est vide.
    - une chaîne non vide -> token existant, on charge l'historique
      correspondant depuis le disque.

    Renvoie (token, historique).
    """
    if not token_value:
        new_token = generate_token()
        print_log(f"Aucun token fourni, nouvelle session créée : {new_token}")
        return new_token, []

    return token_value, load_historique(token_value)


# ==============================
# Appel LLM
# ==============================

def call_llm(prompt: str) -> str:
    base_url = "https://llm.ilaas.fr/v1"

    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json"
    }

    payload = {
        "model": MODEL_NAME,
        "messages": [
            {
                "role": "user",
                "content": f"{prompt}"
            }
        ],
        "stream": False,
        "max_tokens": 10000
    }

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = requests.post(
                f"{base_url}/chat/completions",
                headers=headers,
                json=payload,
                timeout=60
            )

            result = response.json()

            print_log(
                "LLM result call : "
                + result["choices"][0]["message"]["content"]
            )

            print_log(
                result["choices"][0]["message"].get(
                    "reasoning_content",
                    None
                )
            )

            return result["choices"][0]["message"]["content"]

        except Exception:
            print_log(
                f"Error while calling LLM "
                f"(attempt {attempt}/{MAX_RETRIES})"
            )

            if attempt == MAX_RETRIES:
                return "Error"

            time.sleep(RETRY_DELAY * attempt)
            print_log(
                "Sleeping "
                + str(RETRY_DELAY * attempt)
            )


# ==============================
# Construction de l'historique
# ==============================

def build_history_text(historique):
    """
    Construit le texte de l'historique de la conversation.

    `historique` est attendu comme une liste de tours de dialogue,
    chaque tour étant un dict avec les clés "role" et "content",
    par exemple :
        [
            {"role": "user", "content": "..."},
            {"role": "assistant", "content": "..."}
        ]

    Si aucun historique n'est fourni (liste vide), un texte par défaut
    est renvoyé.
    """
    if not historique:
        return NO_HISTORY_TEXT

    lines = []

    for turn in historique:
        role = turn.get("role", "inconnu")
        content = turn.get("content", "")
        lines.append(f"{role} : {content}")

    return "\n".join(lines)


# ==============================
# Sérialisation des métadonnées
# ==============================

def format_metadata_block(metadata: dict) -> str:
    """
    Construit un bloc texte lisible à partir des métadonnées d'un document.
    Les champs absents sont simplement ignorés (pas de ligne vide/"None").
    """
    if not metadata:
        return ""

    lines = []

    if metadata.get("titre"):
        lines.append(f"Titre : {metadata['titre']}")

    auteurs = metadata.get("auteurs")
    if auteurs:
        lines.append(f"Auteurs : {', '.join(auteurs)}")

    if metadata.get("date_publication"):
        lines.append(f"Date de publication : {metadata['date_publication']}")

    if metadata.get("journal"):
        journal_line = f"Journal : {metadata['journal']}"
        details = []
        if metadata.get("volume"):
            details.append(f"volume {metadata['volume']}")
        if metadata.get("numero"):
            details.append(f"numéro {metadata['numero']}")
        if metadata.get("pages"):
            details.append(f"pages {metadata['pages']}")
        if details:
            journal_line += " (" + ", ".join(details) + ")"
        lines.append(journal_line)

    if metadata.get("doi"):
        lines.append(f"DOI : {metadata['doi']}")

    mots_cles = metadata.get("mots_cles")
    if mots_cles:
        lines.append(f"Mots-clés : {', '.join(mots_cles)}")

    if metadata.get("resume"):
        lines.append(f"Résumé de l'article : {metadata['resume']}")

    return "\n".join(lines)


# ==============================
# Construction du prompt RAG
# ==============================

def build_prompt(question, documents, historique):
    documents_text = ""

    for i, doc in enumerate(documents, start=1):
        # L'identifiant du chunk (ex: "doi:10.xxxx/xxx#chunk1") sert de
        # label de citation dans la réponse finale du LLM, plutôt qu'un
        # simple numéro de position. Fallback sur "Document i" si l'id
        # est absent (ne devrait pas arriver en usage normal).
        doc_label = doc.get("id") or f"Document {i}"

        metadata_block = format_metadata_block(doc.get("metadata"))
        text = doc.get("text", "")

        block = f"--- {doc_label} ---\n"
        if metadata_block:
            block += metadata_block + "\n"
        block += f"Contenu :\n{text}\n"
        block += f"--- Fin du document {doc_label} ---\n\n"

        documents_text += block

    historique_text = build_history_text(historique)

    return PROMPT_TEMPLATE.format(
        question=question,
        documents=documents_text,
        historique=historique_text
    )


# ==============================
# Balises du LLM : réponse trouvée ? phrase de relance
# ==============================

def has_technical_tags(raw_answer: str) -> bool:
    return (
        NO_ANSWER_TAG in raw_answer
        or FOLLOWUP_OPEN_TAG in raw_answer
        or FOLLOWUP_CLOSE_TAG in raw_answer
    )


def clean_answer(raw_answer: str) -> str:
    """Retire de la réponse du LLM toutes les balises techniques
    (absence de réponse et phrase de relance)."""
    if not has_technical_tags(raw_answer):
        return raw_answer

    cleaned = FOLLOWUP_PATTERN.sub("", raw_answer)
    cleaned = cleaned.replace(FOLLOWUP_CLOSE_TAG, "")
    cleaned = cleaned.replace(NO_ANSWER_TAG, "")

    return cleaned.strip()


def is_answered(raw_answer: str) -> bool:
    """
    True si le LLM a répondu à partir des documents.
    False si la balise d'absence de réponse est présente, si la réponse est
    vide (balises comprises) ou si l'appel au LLM a échoué ("Error").
    """
    if not raw_answer or raw_answer == "Error":
        return False

    if NO_ANSWER_TAG in raw_answer:
        return False

    return bool(clean_answer(raw_answer).strip())


def extract_followup(raw_answer: str):
    """
    Renvoie la phrase de relance écrite par le LLM entre les balises
    <<FOLLOWUP>> et <<FIN_FOLLOWUP>>, ou None s'il n'y en a pas (appel LLM
    échoué, balise oubliée ou phrase vide).
    """
    if not raw_answer or raw_answer == "Error":
        return None

    match = FOLLOWUP_PATTERN.search(raw_answer)
    if not match:
        return None

    return match.group(1).strip() or None


# ==============================
# Traitement batch
# ==============================

def process_batch(batch):
    if not batch:
        return

    for item in batch:
        question = item["value"]["question"]
        documents = item["value"]["documents"]
        token, historique = resolve_session(item["value"].get("historique"))

        prompt = build_prompt(
            question,
            documents,
            historique
        )

        raw_answer = call_llm(prompt)
        answered = is_answered(raw_answer)
        followup = extract_followup(raw_answer)

        # Les balises techniques (absence de réponse, phrase de relance) ont
        # servi à calculer "answered" et "followup" : elles sont retirées du
        # texte renvoyé, "answered" et "followup" suffisent au front.
        answer = clean_answer(raw_answer)

        # Seul ce script écrit l'historique : c'est ici que la question
        # originale et la réponse finale sont connues simultanément et
        # forment un tour de conversation complet à persister. Les autres
        # services (classification, reformulation) ne produisent que des
        # informations intermédiaires qui ne font pas partie de l'historique.
        # L'historique contient ce que l'utilisateur a vu : la réponse suivie de la
        # phrase de relance (followup). La relance est une vraie proposition à
        # laquelle l'utilisateur peut répondre ("oui") : sans elle dans
        # l'historique, ni la reformulation ni la génération ne sauraient à quoi
        # il répond. La balise d'absence de réponse n'y figure pas (retirée
        # ci-dessus).
        assistant_turn = answer
        if followup:
            assistant_turn = f"{answer}\n\n{followup}" if answer else followup

        updated_historique = historique + [
            {"role": "user", "content": question},
            {"role": "assistant", "content": assistant_turn},
        ]
        save_historique(token, updated_historique)

        value = {
            "question": question,
            "documents": documents,
            "token": token,
            "answer": answer,
            "answered": answered
        }

        # Absent si le LLM n'a pas écrit de phrase de relance (ou si l'appel a échoué)
        if followup:
            value["followup"] = followup

        output = {
            "id": item["id"],
            "value": value
        }

        sys.stdout.write(
            json.dumps(
                output,
                ensure_ascii=False
            )
        )
        sys.stdout.write("\n")


# ==============================
# Main
# ==============================

batch = []

for line in sys.stdin:
    line = line.strip()

    if not line:
        continue

    data = json.loads(line)

    batch.append(data)

    if len(batch) >= BATCH_SIZE:
        process_batch(batch)
        batch = []


# Dernier batch incomplet
process_batch(batch)
