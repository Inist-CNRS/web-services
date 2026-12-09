#!/usr/bin/env python3

import sys
import json
import time
import requests
import os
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

        answer = call_llm(prompt)

        # Seul ce script écrit l'historique : c'est ici que la question
        # originale et la réponse finale sont connues simultanément et
        # forment un tour de conversation complet à persister. Les autres
        # services (classification, reformulation) ne produisent que des
        # informations intermédiaires qui ne font pas partie de l'historique.
        updated_historique = historique + [
            {"role": "user", "content": question},
            {"role": "assistant", "content": answer},
        ]
        save_historique(token, updated_historique)

        output = {
            "id": item["id"],
            "value": {
                "question": question,
                "documents": documents,
                "token": token,
                "answer": answer
            }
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
