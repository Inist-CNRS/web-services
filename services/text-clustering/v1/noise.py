#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os
import sys
import json
import traceback
os.environ["TOKENIZERS_PARALLELISM"] = "false"

import numpy as np
from sentence_transformers import SentenceTransformer
from sklearn.preprocessing import StandardScaler
from sklearn.cluster import HDBSCAN
import umap


def center_reduce(matrix):
    if matrix is None or len(matrix) == 0:
        return matrix
    return StandardScaler().fit_transform(matrix)


model = SentenceTransformer('./v1/all-MiniLM-L6-v2')

all_data = []
for line in sys.stdin:
    line = json.loads(line)
    all_data.append(line)

len_data = len(all_data)

kept_idx = []
kept_texts = []
for i, line in enumerate(all_data):
    try:
        value = line.get("value") if isinstance(line, dict) else None
        if isinstance(value, list):
            text = " ".join(str(v) for v in value)
            ok = len(text.replace(" ", "")) >= 4
        elif isinstance(value, str):
            text = value
            ok = len(text) >= 4
        else:
            ok = False
        if ok:
            kept_idx.append(i)
            kept_texts.append(text)
    except Exception:
        pass

labels = None  # None => tout en "no_abstract"

if len(kept_texts) >= 2:
    try:
        embeddings = model.encode(
            kept_texts, batch_size=64, show_progress_bar=False
        )
        embeddings = np.asarray(embeddings)

        # UMAP
        try:
            reduced = umap.UMAP(
                n_neighbors=max(2, min(max(10, min(30, int(len_data / 20))),
                                       len(kept_texts) - 1)),
                n_components=2,
                metric='cosine',
                min_dist=0.0,
                random_state=42,
                n_jobs=1,
            ).fit_transform(embeddings)
        except Exception:
            reduced = center_reduce(embeddings)

        # HDBSCAN
        clusterer = HDBSCAN(
            algorithm='auto',
            metric='euclidean',
            min_cluster_size=2,
            cluster_selection_epsilon=0,
            min_samples=2,
            cluster_selection_method="eom",
            n_jobs=2,
        )
        clusterer.fit(reduced)
        labels = clusterer.labels_
        n_clusters = len(set(labels)) - (1 if -1 in labels else 0)
    except Exception:
        labels = None

# Sortie
label_by_idx = {}
if labels is not None:
    label_by_idx = {idx: int(lab) for idx, lab in zip(kept_idx, labels)}


for i, line in enumerate(all_data):
    if i not in label_by_idx:
        line["value"] = "no_abstract"
    elif label_by_idx[i] == -1:
        line["value"] = "noise"
    else:
        line["value"] = "relevant"
    sys.stdout.write(json.dumps(line, ensure_ascii=False) + "\n")
