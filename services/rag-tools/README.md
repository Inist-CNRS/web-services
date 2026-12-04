# ws-rag-tools@0.5.0

# Pipeline RAG conversationnel (ISTEX / iLaaS)

Pipeline RAG (Retrieval-Augmented Generation) sur un corpus d'articles scientifiques au format ISTEX. Il est composé de **microservices Python** indépendants, chacun lisant du NDJSON sur `stdin` et écrivant du NDJSON sur `stdout`. Un serveur externe les expose en HTTP.

- **Stockage vectoriel** : MongoDB Atlas (`$vectorSearch`)
- **LLM** : `gemma-4-31b` par défaut via l'API iLaaS (`https://llm.ilaas.fr/v1/chat/completions`)
- **Embedding** : `BAAI/bge-m3`, en local (CPU) ou via l'API iLaaS
- **Deux modes de gestion de l'historique** : explicite (liste de tours) ou par **session** (token)

---

## Sommaire

1. [Vue d'ensemble](#1-vue-densemble)
2. [Contrat de données commun](#2-contrat-de-données-commun)
3. [Prérequis et configuration](#3-prérequis-et-configuration)
4. [Documentation des services](#4-documentation-des-services)
5. [Ordre des opérations](#5-ordre-des-opérations)
6. [Mode normal (historique explicite)](#6-mode-normal-historique-explicite)
7. [Mode session (token)](#7-mode-session-token)
8. [Comparaison des deux modes](#8-comparaison-des-deux-modes)
9. [Points d'attention](#9-points-dattention)

---

## 1. Vue d'ensemble

```
question → [classification] → "rag" | "definition"
                ↓
         [reformulation]  (prompt différent selon le type)
                ↓
         [vectorisation de la question reformulée]
                ↓
         [recherche vectorielle MongoDB, top-K]
                ↓
         [reranking LLM, top-N]
                ↓
         [génération RAG]  (prompt différent selon le type)
                ↓
         [mise à jour de l'historique]
```

Deux types de requêtes sont reconnus :

| Type | Description |
|---|---|
| `rag` | Question classique, réponse construite à partir des documents retrouvés |
| `definition` | Demande de définition, prompt spécifique autorisant un complément par connaissances générales (séparé strictement des sources) |

---

## 2. Contrat de données commun

**Entrée et sortie de tous les services : une liste d'objets `{"id": ..., "value": ...}`.**
En ligne de commande, c'est un objet JSON par ligne (NDJSON). Seul le contenu de `value` change d'un service à l'autre.

```json
{"id": "q1", "value": { ... }}
```

L'`id` est recopié tel quel de l'entrée vers la sortie.

### Métadonnées d'un document

Toutes optionnelles : un champ absent est simplement ignoré. Les services `rerank` et `rag` les affichent dans le prompt, dans cet ordre :

| Champ | Type | Affiché comme |
|---|---|---|
| `titre` | string | Titre |
| `auteurs` | liste de string | Auteurs |
| `date_publication` | string | Date de publication |
| `journal` | string | Journal, suivi de `(volume, numéro, pages)` si présents |
| `doi` | string | DOI |
| `mots_cles` | liste de string | Mots-clés |
| `resume` | string | Résumé de l'article |

Tout autre champ présent dans `metadata` est conservé tel quel dans les sorties, mais n'est pas affiché dans les prompts.

### Format d'un document dans le pipeline

```json
{
  "id": "doi:10.xxxx/xxx#chunk1",
  "text": "Contenu du chunk...",
  "metadata": { "titre": "...", "auteurs": ["..."], "resume": "..." }
}
```

---

## 3. Prérequis et configuration

### Variables d'environnement

| Variable | Utilisée par | Rôle |
|---|---|---|
| `ILAAS_API_KEY` | tous les scripts LLM, `embedding-api.py` | Clé de l'API LLM iLaaS |
| `ILAAS_API_RAG_KEY` | `embedding-api.py` | Clé de l'API d'embedding iLaaS |

### Fichier de prompts

Tous les scripts LLM chargent `v1/prompt.json` (chemin relatif au répertoire de lancement). Ce fichier contient une liste `prompts`, chaque prompt ayant un `id` et un `content` :

| Identifiant | Utilisé par | Variables du template |
|---|---|---|
| `classification_template` | classification | `{question}`, `{historique}` |
| `reformulation_template` | reformulate | `{question}`, `{historique}` |
| `definition_reformulation_template` | reformulate (`-p definition`) | `{question}`, `{historique}` |
| `rerank_template` | rerank | `{question}`, `{documents}`, `{top_n}` |
| `rag_template` | rag | `{question}`, `{documents}`, `{historique}` |
| `definition_extraction_template` | rag (`-p definition`) | `{question}`, `{documents}`, `{historique}` |

### Paramètres communs des scripts LLM

| Paramètre | Valeur |
|---|---|
| `MODEL_NAME` | `gemma-4-31b` |
| `MAX_RETRIES` | 4 (délai `RETRY_DELAY * tentative`, base 2 s) |
| `BATCH_SIZE` | 32 |
| Timeout HTTP | 60 s |

Les logs sont écrits sur `stderr`, les résultats sur `stdout`.

---

## 4. Documentation des services

### 4.1 `classification.py` — `/v1/classification`

Détermine le type de la requête.

| | |
|---|---|
| **Arguments** | aucun |
| **Prompt** | `classification_template` |
| **`max_tokens`** | 20 |

**Entrée**
```json
{"id": "q1", "value": {"question": "Qu'est-ce que la bibliométrie ?", "historique": []}}
```
`historique` : liste de `{"role", "content"}`, optionnelle.

**Sortie**
```json
{"id": "q1", "value": "definition"}
```

**Comportement** : la réponse du LLM est normalisée (minuscules, ponctuation retirée). Si elle n'est pas dans `VALID_TYPES = {"rag", "definition"}`, ou en cas d'erreur, le service retombe sur `DEFAULT_TYPE = "rag"`. Pour ajouter un type : l'ajouter à `VALID_TYPES` et décrire le nouveau type dans `classification_template`.

---

### 4.2 `reformulate.py` — `/v1/reformulate`

Reformule la question en résolvant les références à l'historique (« et pour X, c'est pareil ? » devient une question autonome).

| | |
|---|---|
| **Arguments** | `-p definition` (optionnel) : utilise `definition_reformulation_template`. Toute autre valeur ou l'absence de l'argument : `reformulation_template`. Route HTTP : `?type=definition` |
| **`max_tokens`** | 2000 |

**Entrée**
```json
{"id": "q1", "value": {"question": "Et pour le deuxième ?", "historique": [
  {"role": "user", "content": "..."}, {"role": "assistant", "content": "..."}]}}
```

**Sortie**
```json
{"id": "q1", "value": "Question reformulée autonome"}
```

**Comportement**
- Historique vide : **aucun appel LLM**, la question est renvoyée telle quelle.
- Échec du LLM : repli sur la question d'origine.

---

### 4.3 `embedding.py` — `/v1/embedding`

Vectorise des textes avec `BAAI/bge-m3` en local, sur CPU.

| | |
|---|---|
| **Arguments** | aucun |
| **Modèle** | `/models/BAAI/bge-m3` |
| **Paramètres** | `BATCH_SIZE=64`, `MAX_SEQ_LENGTH=512`, embeddings normalisés |

**Entrée** : `value` est soit une chaîne (question), soit `{text, metadata}` (chunk de document).
```json
{"id": "q1", "value": "ma question"}
{"id": "c1", "value": {"text": "contenu...", "metadata": {"titre": "..."}}}
```

**Sortie**
```json
{"id": "q1", "value": {"vector": [0.01, ...], "text": "ma question"}}
{"id": "c1", "value": {"vector": [0.02, ...], "text": "contenu...", "metadata": {"titre": "..."}}}
```
`metadata` n'est présent en sortie que s'il l'était en entrée.

**Comportement** : lit tout `stdin` avant de traiter (pour connaître le total de lots). Optimisé CPU : `OMP_NUM_THREADS` et `MKL_NUM_THREADS` sont fixés **avant** l'import de torch, ainsi que `set_num_threads`, `set_num_interop_threads(1)` et `set_flush_denormal(True)`.

---

### 4.4 `embedding-api.py` — `/v1/embedding-api`

Même contrat que `embedding.py`, mais appelle l'API iLaaS (`https://rag-api.ilaas.fr/v1/embeddings`, modèle `bge-m3`) au lieu de charger le modèle. Il coexiste avec `embedding.py` et ne le remplace pas.

| | |
|---|---|
| **Arguments** | aucun |
| **Variables requises** | `ILAAS_API_KEY` (vérifiée au démarrage), `ILAAS_API_RAG_KEY` (utilisée pour l'appel) |
| **Parallélisme** | un appel HTTP par document, `MAX_WORKERS=8` threads, lots de 32 |

**Entrée / sortie** : identiques à `embedding.py`.

**Comportement** : 4 tentatives par document. Si un document échoue, il est **ignoré** : il n'apparaît pas dans la sortie (un warning est écrit sur `stderr`). Le nombre de résultats peut donc être inférieur au nombre d'entrées.

---

### 4.5 `rerank.py` — `/v1/rerank`

Reclasse les documents candidats avec le LLM et ne garde que les `top_n` meilleurs.

| | |
|---|---|
| **Arguments** | aucun |
| **Prompt** | `rerank_template` |
| **`max_tokens`** | 200 |
| **`top_n` par défaut** | 6 |

**Entrée**
```json
{"id": "q1", "value": {
  "question": "question reformulée",
  "documents": [{"id": "doc1", "text": "...", "metadata": {...}}, ...],
  "top_n": 4
}}
```
`top_n` est optionnel.

**Sortie**
```json
{"id": "q1", "value": {"documents": [ {...}, {...} ]}}
```
Les documents sont ceux d'origine (`id`, `text`, `metadata` conservés), réordonnés par pertinence.

**Comportement** : le prompt présente chaque document numéroté (de 1 à N, avec ses métadonnées). Le LLM renvoie une liste d'**indices** (`"3,1,5"`), pas le texte. Indices hors bornes et doublons sont ignorés. En cas d'erreur ou de réponse non parsable, repli sur les `top_n` premiers documents dans l'ordre d'origine. Si `documents` est vide, la sortie est `{"documents": []}` sans appel LLM.

---

### 4.6 `rag.py` — `/v1/rag`

Génère la réponse finale à partir des documents retenus.

| | |
|---|---|
| **Arguments** | `-p definition` (optionnel) : utilise `definition_extraction_template`, sinon `rag_template`. Route HTTP : `?type=definition` |
| **`max_tokens`** | 10000 |

**Entrée**
```json
{"id": "q1", "value": {
  "question": "...",
  "documents": [{"id": "doi:10.xxx#chunk1", "text": "...", "metadata": {...}}],
  "historique": [{"role": "user", "content": "..."}, {"role": "assistant", "content": "..."}]
}}
```

**Sortie**
```json
{"id": "q1", "value": {
  "question": "...",
  "documents": [...],
  "historique": [...],
  "answer": "Réponse avec citations [doi:10.xxx#chunk1]"
}}
```

**Comportement** : chaque document est introduit dans le prompt avec son `id` comme étiquette (`--- doi:10.xxx#chunk1 ---`) et ses métadonnées. Le LLM cite donc ses sources au format `[IDENTIFIANT]` (l'`id` du chunk, pas un numéro de position). Le service **ne modifie pas l'historique** : c'est à l'appelant d'y ajouter le tour.

---

### 4.7 Variantes `-session`

Elles remplacent l'historique explicite par un **token de session**. Voir la section [Mode session](#7-mode-session-token).

#### `classification-session.py` — `/v1/classification-session`

| | |
|---|---|
| **Arguments** | aucun |
| **Accès disque** | lecture seule |

Entrée : `{"question": "...", "historique": "<token ou vide>"}`
Sortie :
```json
{"id": "q1", "value": {"type": "rag", "token": "3f2a9c..."}}
```

#### `reformulate-session.py` — `/v1/reformulate-session`

| | |
|---|---|
| **Arguments** | `-p definition` (optionnel), comme `reformulate.py` |
| **Accès disque** | lecture seule |

Entrée : `{"question": "...", "historique": "<token ou vide>"}`
Sortie :
```json
{"id": "q1", "value": {"question": "question reformulée", "token": "3f2a9c..."}}
```

#### `rag-session.py` — `/v1/rag-session`

| | |
|---|---|
| **Arguments** | `-p definition` (optionnel), comme `rag.py` |
| **Accès disque** | lecture **et écriture** : seul point d'écriture de l'historique |

Entrée : `{"question": "...", "documents": [...], "historique": "<token ou vide>"}`
Sortie :
```json
{"id": "q1", "value": {"question": "...", "documents": [...], "token": "3f2a9c...", "answer": "..."}}
```

Après génération, il écrit `historique + [{"role":"user","content":question}, {"role":"assistant","content":answer}]` dans `/tmp/<token>/<token>.json`. C'est le seul endroit où la question d'origine et la réponse finale sont connues ensemble.

> `embedding.py`, `embedding-api.py` et `rerank.py` n'ont **pas** de variante session : ils n'ont jamais eu de champ `historique`.

---

## 5. Ordre des opérations

Prérequis : les documents ont été vectorisés (`embedding` ou `embedding-api`) et stockés dans MongoDB Atlas avec un index vectoriel.

À chaque question :

| Étape | Service | Mode normal | Mode session |
|---|---|---|---|
| 1 | Classification | `classification` | `classification-session` |
| 2 | Reformulation (`-p definition` si type `definition`) | `reformulate` | `reformulate-session` |
| 3 | Vectorisation de la question reformulée | `embedding` ou `embedding-api` | idem |
| 4 | Recherche vectorielle MongoDB (`$vectorSearch`) | par l'appelant | idem |
| 5 | Reranking | `rerank` | idem |
| 6 | Génération (`-p definition` si type `definition`) | `rag` | `rag-session` |
| 7 | Mise à jour de l'historique | par l'appelant | automatique (dans `rag-session`) |

Le type `definition` détecté à l'étape 1 sert à choisir le prompt aux étapes 2 et 6. Le reranking n'a pas de variante.

---

## 6. Mode normal (historique explicite)

Scripts : `classification.py`, `reformulate.py`, `embedding.py` (ou `embedding-api.py`), `rerank.py`, `rag.py`.

L'appelant garde l'historique (par exemple en mémoire, dans une `list[dict]`) et le passe à chaque étape qui en a besoin.

```
historique = []                                        # liste en mémoire

1. classification   ← {question, historique}           → "rag" | "definition"
2. reformulate      ← {question, historique}           → question reformulée
3. embedding        ← question reformulée              → {vector, text}
4. MongoDB $vectorSearch (vector)                      → documents candidats (par l'appelant)
5. rerank           ← {question reformulée, documents, top_n}  → documents triés
6. rag              ← {question, documents, historique}        → answer
7. historique += [{"role":"user",...}, {"role":"assistant", "content": answer}]
```

Exemple d'appel d'un service (la route est préfixée par le serveur HTTP, par exemple `http://localhost:31976`) :
```bash
curl -X POST "http://localhost:31976/v1/classification" \
  -H "Content-Type: application/json" \
  -d '[{"id":"q1","value":{"question":"Qu'\''est-ce que X ?","historique":[]}}]'
```
Ou en ligne de commande :
```bash
echo '{"id":"q1","value":{"question":"Qu'\''est-ce que X ?","historique":[]}}' | python3 classification.py
```

**Avantages** : pas de dépendance au disque, état entièrement contrôlé par l'appelant, simple à tester.
**Limites** : l'appelant doit stocker et renvoyer l'historique complet à chaque appel.

---

## 7. Mode session (token)

Scripts : `classification-session.py`, `reformulate-session.py`, `embedding.py`, `rerank.py`, `rag-session.py`.

### Principe

Le champ `value["historique"]` n'est plus une liste mais un **token** (chaîne) :

| Valeur de `historique` | Comportement |
|---|---|
| absent, `null` ou `""` | Nouvelle session : génération d'un token (`uuid4().hex`), historique vide |
| token non vide | Chargement de `/tmp/<token>/<token>.json` |
| token sans fichier associé | Historique vide (avec un message sur `stderr`) |

Seul `rag-session` écrit sur le disque. Les autres services renvoient simplement le token.

### Enchaînement

```
Tour 1 (aucun token)
1. classification-session  ← {question, historique: ""}      → {type, token: T}
2. reformulate-session     ← {question, historique: T}       → {question reformulée, token: T}
3. embedding               ← question reformulée
4. MongoDB $vectorSearch
5. rerank                  ← {question reformulée, documents}
6. rag-session             ← {question, documents, historique: T}
                           → {answer, token: T}   + écriture de /tmp/T/T.json

Tour 2 et suivants : réutiliser le même token T à l'étape 1 et le propager jusqu'à l'étape 6.
```

Le token est généré à l'étape 1 et doit être **propagé tel quel** de l'étape 1 à l'étape 6, puis réutilisé au tour suivant. Si l'on envoie un champ `historique` vide à l'étape 2 ou 6, un nouveau token est créé et la conversation est coupée.

Pour l'étape 6, on passe la **question d'origine** (non reformulée) : c'est elle qui est enregistrée comme tour `user` dans l'historique.

Exemple de fichier de session (`/tmp/<token>/<token>.json`) :
```json
[
  {"role": "user", "content": "Qu'est-ce que la bibliométrie ?"},
  {"role": "assistant", "content": "La bibliométrie est ... [doi:10.xxx#chunk0]"}
]
```

**Avantages** : le client ne manipule qu'un token, l'historique reste côté serveur, protocole plus léger.
**Limites** : l'état est stocké sur disque dans `/tmp` et il n'y a **aucun nettoyage automatique** des sessions abandonnées.

---

## 8. Comparaison des deux modes

| | Mode normal | Mode session |
|---|---|---|
| Champ `historique` en entrée | liste de `{"role","content"}` | token (chaîne) ou vide |
| Qui stocke l'historique | l'appelant | le serveur (`/tmp/<token>/<token>.json`) |
| Qui met à jour l'historique | l'appelant, après `rag` | `rag-session`, automatiquement |
| Sortie classification | `"rag"` ou `"definition"` | `{"type": ..., "token": ...}` |
| Sortie reformulation | chaîne | `{"question": ..., "token": ...}` |
| Sortie génération | `{question, documents, historique, answer}` | `{question, documents, token, answer}` |
| Scripts spécifiques | `classification`, `reformulate`, `rag` | `classification-session`, `reformulate-session`, `rag-session` |
| Scripts communs | `embedding`, `embedding-api`, `rerank` | `embedding`, `embedding-api`, `rerank` |
| Routes HTTP | `/v1/classification`, `/v1/reformulate`, `/v1/rag` | `/v1/classification-session`, `/v1/reformulate-session`, `/v1/rag-session` |

Les deux jeux de scripts peuvent coexister sur le même serveur. Il ne faut pas mélanger les deux modes au sein d'une même conversation.

---

## 9. Points d'attention

- **Variables d'environnement** : sans `ILAAS_API_KEY`, les appels LLM échouent. `embedding-api.py` quitte immédiatement si elle est absente.
- **Chemin des prompts** : `v1/prompt.json` est relatif au répertoire de lancement.
- **Repli sur erreur** : classification retombe sur `rag`, reformulation sur la question d'origine, rerank sur l'ordre d'origine. Une panne LLM dégrade donc la qualité sans bloquer le pipeline, mais elle se voit uniquement dans les logs `stderr`.
- **`classification` et `max_tokens=20`** : si le modèle produit du `reasoning_content`, les tokens peuvent être épuisés avant la réponse, ce qui provoque un repli permanent sur `rag`. À vérifier dans les logs.
- **`embedding-api.py`** : un document dont l'embedding échoue est ignoré, ce qui crée un décalage entre entrées et sorties.
- **Sessions** : pas de nettoyage automatique de `/tmp/<token>/`. Prévoir une purge (cron, TTL) si le service tourne durablement.
- **Citations** : la réponse cite les sources via l'`id` des chunks. Les `id` doivent donc être uniques et stables.
