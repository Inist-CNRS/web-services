# Détecteur de Texte Invisible dans les PDFs

Web service permettant de détecter et d'extraire le texte invisible ou caché dans les fichiers PDF, utile notamment pour identifier des tentatives de manipulation de contenu 

---

## Fonctionnement

Le script analyse chaque caractère d'un PDF et le signale comme suspect s'il répond à l'un des critères suivants :

| Type de détection | Description |
|---|---|
| **Hors page** | Texte positionné en dehors des limites de la page (coordonnées négatives ou dépassant les dimensions) |
| **Taille microscopique** | Taille de police inférieure à 2 pt |
| **Texte de la même couleur que son fond** | Texte dont la couleur se confond avec celle de son rectangle de fond |

---

### Format d'entrée

```json
{"filename": "chemin/vers/fichier.pdf"}
```

### Format de sortie

```json
{
  "filename": "chemin/vers/fichier.pdf",
  "value": [
    {
      "Page": 1,
      "Texte_suspect": "texte caché ici",
      "Motif": ["Texte de la même couleur que son fond"]
    }, 
    {
        "Page": 5,
        "Texte_suspect": "texte caché ici",
        "Motif": [
          "Texte hors des limites de la page"
        ]
    },
  ]
}
```

Le champ `value` est un dictionnaire indexé par numéro de page. Chaque page contient une liste de **spans suspects**, chacun avec le texte détecté et les raisons de sa détection.

Si l'objet d'entrée ne contient pas de clé `filename`, le champ `value` vaut `"No data to process"`.

---

## Paramètres

Les seuils de détection sont fixés :

| Paramètre | Défaut | Description |
|---|---|---|
| `min_font_size` | `2.0` | Taille minimale (en points) en dessous de laquelle un caractère est considéré invisible |
| `color_tolerance` | `0.05` | Écart maximal (0-1) par composante entre la couleur du texte et celle du fond pour les juger identiques |

---

## Limitations connues

- Le texte **posé sur une image** n'est pas évalué (fond inconnu), donc du texte caché dans une image n'est pas détecté.
- Les textes blancs de **grande taille** (> 20 pt) sont ignorés, car probablement visibles sur fond sombre.
- Les PDFs avec des **encodages exotiques** ou des polices non embarquées peuvent produire des caractères mal extraits.
- Les spans de **4 caractères ou moins sont écartés** pour limiter le bruit (étiquettes de graphiques, etc.). Du texte caché très fragmenté peut passer inaperçu.
- Le fond est **supposé blanc en l'absence de forme sous le caractère**, et l'ordre de superposition des formes est approximatif (rectangles et courbes sont concaténés).

---

## Dépendances

- [`pdfplumber`](https://github.com/jsvine/pdfplumber)
- [`PyMuPDF`](https://github.com/pymupdf/pymupdf)
