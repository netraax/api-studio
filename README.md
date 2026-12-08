# API Studio

Petit studio local indépendant pour inventorier les clés API IA, leurs expirations, leurs quotas et leurs catalogues de modèles. Palette Marketing Studio : fond #0C0E14, surfaces #14171F / #1C202C, lime #C2F785, violet #A391FF.

## Démarrage Windows

Python 3.11+ (aucun npm, Docker, cloud ou package Python supplémentaire).

1. Cloner le dépôt : `git clone https://github.com/netraax/api-studio.git`.
2. Ouvrir le dossier api-studio et double-cliquer sur `start.bat` (ou exécuter `py -3 server.py`).
3. Ouvrir http://127.0.0.1:8766 dans le navigateur.
4. Ajouter les clés dans Mes clés puis Vérifier. Devin peut être ajouté comme abonnement manuel, sans secret.

Le studio écoute uniquement sur 127.0.0.1:8766. Ne pas exposer le port sur Internet ou un tunnel. Fermer la fenêtre Python pour arrêter.

## Fonctionnalités V1

- Dashboard avec alertes de quotas et dates d'expiration.
- Fiches indépendantes par clé, groupe compte/projet, saisie manuelle des quotas, dates et notes. Ne jamais coller un secret dans les notes.
- Coffre DPAPI Windows (utilisateur courant). Base SQLite sous %LOCALAPPDATA%/APIStudio/studio.sqlite3, hors dépôt. Aucun fallback en clair. Ne pas partager le compte Windows avec des personnes non autorisées. La sauvegarde des secrets DPAPI n'est pas portable vers un autre utilisateur/PC ; conserver les clés originales dans un coffre sûr.
- Vérification en lecture seule : NVIDIA, Gemini, Groq, OpenRouter, ModelScope international/Chine, Z.ai, Cohere, SambaNova, Cerebras, Alibaba et SiliconFlow. Les endpoints moins documentés peuvent retourner 404 : état explicite. Cloudflare, Devin et autres : suivi manuel V1.
- OpenRouter : GET /api/v1/key pour quota gratuit si présent, dépenses par clé, plafond de dépenses (pas le solde de crédits), expiration si retournée. Catalogue :free identifié.
- Groq : headers de quotas s'ils sont réellement retournés par le endpoint catalogue ; sinon saisie manuelle. Les limites des modèles peuvent différer.
- Autres fournisseurs : listes de modèles et informations manuelles ; pas de déduction de quotas à partir d'une simple liste.
- Historique des contrôles et des relevés ; déduplication par identifiant de modèle exact (insensible à la casse), pas par architecture ou famille.
- Aucun appel de génération, aucune transaction, aucun achat, aucune connexion aux autres studios. Les GET de métadonnées peuvent compter dans les limites techniques. L'application ne mesure pas les appels externes.
- Aucune mise à jour automatique de quotas en arrière-plan : vérification manuelle pour cette V1. La liste des modèles ne démontre ni l'authentification de tous les endpoints publics ni la disponibilité réelle pour l'inférence. Les dates inconnues restent inconnues.

## Tests

`py -3 -m unittest discover -s tests -v`

Tests unitaires sur réponses fournisseurs simulées et base temporaire, aucun secret réel. Le chiffrement Windows doit être testé sur Windows avec une clé fictive avant usage. Pour l'intégration live, ajouter une seule vraie clé localement puis vérifier les métadonnées.

## Documentation des connecteurs

- OpenRouter : https://openrouter.ai/docs/api/api-reference/api-keys/get-current-api-key
- Groq : https://console.groq.com/docs/rate-limits
- NVIDIA : https://docs.api.nvidia.com/nim/reference/llm-apis
- Gemini : https://ai.google.dev/api/models
- Cohere : https://docs.cohere.com/reference/list-models
- ModelScope : https://modelscope.ai/posts/434362
- Z.ai : https://docs.z.ai/

Les droits, tarifs et quotas changent. La V1 ne fait aucune hypothèse de gratuité à partir du fournisseur. Aucune clé ne doit être commitée.
