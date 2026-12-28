# Règles du projet termux-controle (à lire avant de modifier)

- Tout est en **français** : messages, commentaires, README, interface.
- **Pas de dépendance externe** : Python 3 et sa bibliothèque standard seulement. Côté téléphone : `termux-api`, `git`, `cloudflared` (optionnel), `tailscale` (optionnel).
- **Jamais de jeton** (jeton GitHub, jeton MCP `~/.termux-controle-token`, …) dans le code, un fichier du dépôt, un commit, un message de chat ou une sortie de journal. Les jetons restent dans `~/` avec les droits 600.
- **On n'efface jamais les données de l'utilisateur** : ni ses fichiers dans `~`, ni les fichiers `~/.termux-controle-*`, ni `~/.pont-termux-id`, ni les résultats du pont.
- **Ne pas casser l'existant** : `web`, `mcp`, `public`, `jeton`, `diagnostic` et la page web doivent continuer de marcher.
- **Pont avec Buffy** (`pont.py`) : une commande n'est jamais exécutée deux fois (l'id est noté dans `~/.pont-termux-id` avant le lancement) ; délai max 120 s ; sortie tronquée à 4 000 caractères ; un seul id en attente dans `pont/commande.json`.
- **Tester avant de pousser** : `python3 -m unittest discover -s tests`. Les tests tournent sans téléphone (simulations, faux serveurs, dépôt local).
- Mise à jour des gros fichiers via l'API GitHub : un fichier par appel, contenus ≤ ~28 Ko.
