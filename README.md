# Termux Contrôle

Salut Julu ! Ce projet, c'est un seul point d'entrée Python (`termux_controle.py`) qui fait deux choses avec le même code :

1. **Une page web de contrôle** servie par Termux, à ouvrir dans le navigateur du téléphone (`http://127.0.0.1:8081`). Tu as de gros boutons bleus pastel : batterie, Wi-Fi, volume, mode sonnerie, lampe torche, vibration, notification de test, toast, presse-papier, ouvrir une URL, tes scripts maison et une commande shell simple.
2. **Un serveur MCP** (JSON-RPC sur l'entrée/sortie standard) qui expose les mêmes actions comme outils, pour que Freebuff puisse piloter ton téléphone via une intégration.

Pas de root. Pas de dépendances Python à installer. Que du Python 3 et les commandes `termux-api`.

### Les fichiers du projet

| Fichier | Rôle |
| --- | --- |
| `termux_controle.py` | Le lanceur unique : `web` ou `mcp`, plus toutes les actions et le mode simulation |
| `page.html` | La page web (bleus pastel, gros boutons) |
| `web_termux.py` | Le petit serveur HTTP local qui sert la page et l'API |
| `mcp_termux.py` | Le serveur MCP pour Freebuff |
| `mcp.exemple.json` | La config MCP prête à copier |
| `tests/test_termux_controle.py` | Les tests hors téléphone |

Garde tous ces fichiers dans le même dossier : `termux_controle.py` charge les autres à côté de lui.

---

## 1. Installer sur le téléphone

Dans Termux (à installer depuis **F-Droid**, pas depuis le Play Store) :

```bash
pkg update
pkg install python termux-api git
```

Et surtout : installe aussi l'application **Termux:API** depuis **F-Droid**. Sans elle, les commandes `termux-*` ne peuvent rien faire. (Le paquet `termux-api` installe les commandes ; l'appli Termux:API fait le lien avec Android.)

Ensuite, récupère le projet :

```bash
cd ~
git clone https://github.com/mickeywillis20-hue/termux-controle.git
cd termux-controle
```

Vérifie que tout est prêt :

```bash
cd ~/termux-controle
python termux_controle.py web
```

Ouvre l'adresse affichée (`http://127.0.0.1:8081`) dans le navigateur de ton téléphone. La bannière en haut te dit si Termux:API répond.

---

## 2. Lancer la page web de contrôle

```bash
cd ~/termux-controle
python termux_controle.py web
```

Puis ouvre dans le navigateur du téléphone : **http://127.0.0.1:8081**

Astuce : depuis Termux, tu peux ouvrir la page directement avec :

```bash
termux-open-url http://127.0.0.1:8081
```

Options :

- `--port 8082` pour changer le port.
- `--host 0.0.0.0` pour écouter sur le réseau de la maison (attention : tout le monde sur le Wi-Fi peut alors ouvrir la page et lancer des commandes shell).
- `--simulation` pour une démo sans rien envoyer au téléphone.

Pour arrêter : `Ctrl+C` dans Termux.

Ce que tu peux faire depuis la page :

| Carte | Ce que ça fait |
| --- | --- |
| Batterie | Pourcentage, charge, température (`termux-battery-status`) |
| Réseau Wi-Fi | Nom du réseau, IP, débit (`termux-wifi-connectioninfo`) |
| Mode sonnerie | Normal / Vibreur / Silence (`cmd audio set-ringer-mode`) |
| Volume | Lire et régler le volume d'un flux (`termux-volume`) |
| Lampe torche | Allumer / éteindre (`termux-torch`) |
| Vibration | Faire vibrer 1 seconde (`termux-vibrate`) |
| Notification de test | Envoyer une notif (`termux-notification`) |
| Toast | Afficher un petit message (`termux-toast`) |
| Presse-papier | Lire / écrire (`termux-clipboard-get` / `termux-clipboard-set`) |
| Ouvrir une URL | Ouvre le navigateur (`termux-open`) |
| Scripts maison | Gestionnaire de sonneries, Mes photos |
| Commande shell | Tape une commande, tu vois le code retour et la sortie |

---

## 3. Tes scripts maison

Place tes scripts dans le dossier `scripts/` du projet, ou dans `~`, `~/bin`, `~/scripts`. L'appli cherche :

- **Gestionnaire de sonneries** : `gestionnaire-sonneries.sh`, `gestionnaire_sonneries.sh`, `gestionnaire-sonneries`, `sonneries.sh`, `sonneries`
- **Mes photos** : `mes-photos.sh`, `mes_photos.sh`, `mes-photos`, `photos.sh`, `photos`

Tu peux aussi donner le chemin exact avec des variables d'environnement (à mettre dans `~/.bashrc` si tu veux que ça reste) :

```bash
export TERMUX_CONTROLE_SCRIPT_SONNERIES="$HOME/mes-scripts/sonneries.sh"
export TERMUX_CONTROLE_SCRIPT_PHOTOS="$HOME/mes-scripts/photos.sh"
```

Les `.sh` sont lancés avec `bash`, les `.py` avec `python`, les autres directement. Si un script manque, l'appli te dit clairement où le mettre, sans planter.

---

## 4. Lancer le serveur MCP (pour Freebuff)

```bash
python termux_controle.py mcp
```

Le serveur parle JSON-RPC sur l'entrée/sortie standard (transport **stdio**). Tu n'as pas besoin de le lancer à la main pour Freebuff : Freebuff le démarre tout seul quand il lit la configuration.

### 4.1 La config exacte attendue par Freebuff / Codebuff

Freebuff (application de bureau et CLI Codebuff) lit les serveurs MCP dans ces fichiers, dans cet ordre (le dernier gagne pour un même nom) :

1. `.agents/mcp.json` dans le dossier du projet
2. `../.agents/mcp.json` dans le dossier parent
3. `~/.agents/mcp.json` dans ton dossier personnel (valable partout)

> Le fichier `~/.freebuff/mcp.json` sert à Freebuff Desktop pour garder les approbations et l'état de connexion. Ce n'est **pas** le fichier de configuration des serveurs. Les serveurs se déclarent dans `~/.agents/mcp.json`.
>
> Dans Freebuff Desktop, tu peux aussi passer par **Integrations → Custom → Add server** : mets le nom, la commande `python` et l'argument `/data/data/com.termux/files/home/termux-controle/termux_controle.py`. Desktop écrit ensuite tout seul dans `~/.agents/mcp.json`.

Format attendu (transport stdio) :

```json
{
  "mcpServers": {
    "termux-controle": {
      "type": "stdio",
      "command": "python",
      "args": ["/data/data/com.termux/files/home/termux-controle/termux_controle.py", "mcp"]
    }
  }
}
```

Le fichier tout prêt est dans [mcp.exemple.json](mcp.exemple.json).

### 4.2 La commande à copier-coller dans Termux

```bash
mkdir -p ~/.agents
cat > ~/.agents/mcp.json <<'EOF'
{
  "mcpServers": {
    "termux-controle": {
      "type": "stdio",
      "command": "python",
      "args": ["/data/data/com.termux/files/home/termux-controle/termux_controle.py", "mcp"]
    }
  }
}
EOF
```

Si tu as déjà un `~/.agents/mcp.json`, ajoute seulement le bloc `"termux-controle": { ... }` à l'intérieur de `"mcpServers"`. Vérifie que le JSON reste valide (une virgule en trop et Freebuff ignore le fichier).

Vérifie que la commande marche dans ton terminal :

```bash
python /data/data/com.termux/files/home/termux-controle/termux_controle.py --version
```

Puis relance Freebuff (ou ouvre un nouveau projet dans Desktop). Le serveur `termux-controle` apparaît, avec 13 outils. Dans Desktop, il faut approuver le serveur (Review → « Run it and show me its tools ») et choisir les outils autorisés.

### 4.3 Les outils exposés

| Outil | Ce qu'il fait |
| --- | --- |
| `termux_batterie` | État de la batterie |
| `termux_wifi` | Infos du Wi-Fi connecté |
| `termux_volume` | Lire les volumes ou régler un flux (`ring`, `alarm`, `music`, `notification`, `system`, `call`) |
| `termux_mode_sonnerie` | Mode sonnerie : `normal`, `vibreur`, `silence` |
| `termux_torche` | Lampe torche `on` / `off` |
| `termux_vibrer` | Vibrer (`duree_ms`) |
| `termux_notification` | Notification de test (`titre`, `contenu`) |
| `termux_toast` | Message toast (`texte`) |
| `termux_presse_papier` | Lire ou écrire le presse-papier |
| `termux_ouvrir_url` | Ouvrir une URL http/https |
| `termux_lancer_script` | Lancer `sonneries` ou `photos` |
| `termux_shell` | Lancer une commande shell et voir le résultat |
| `termux_verifier` | Vérifier que Termux:API est prêt |

Une fois le serveur connecté, demande par exemple à Freebuff : « utilise l'outil MCP termux pour lire la batterie de mon téléphone » ou « mets le téléphone en vibreur avec termux_mode_sonnerie ».

Toutes les erreurs (appli Termux:API absente, Android qui refuse le mode sonnerie, script introuvable…) reviennent en texte clair en français, jamais en plantage.

---

## 5. Mode sonnerie : à savoir

L'appli utilise `cmd audio set-ringer-mode normal|vibrate|silent`, comme ton script de sonneries. Sur certains téléphones récents ou certaines ROM, Android refuse cette commande pour une appli sans privilèges. Dans ce cas, tu verras un message clair du genre « Android a refusé de changer le mode sonnerie » : ce n'est pas un bug de l'appli, il faut alors changer le mode à la main dans les réglages.

---

## 6. Tester sur ordinateur (sans téléphone)

```bash
python3 -m unittest discover -s tests -v
python3 termux_controle.py web --simulation
```

Le mode `--simulation` (ou la variable `TERMUX_CONTROLE_SIMULATION=1`) fabrique de fausses réponses : la page et le serveur MCP sont utilisables sans aucune commande Android.

---

## 7. Ce qui a été testé, et ce qui ne peut pas l'être ici

Testé sur machine Linux (sans téléphone), avec des simulations :

- La syntaxe Python et les tests unitaires (`tests/test_termux_controle.py`) : toutes les actions, les erreurs, le JSON-RPC MCP, un vrai sous-processus MCP en stdio, le serveur HTTP et la page web.
- La page web a été ouverte dans un vrai navigateur (sur ordinateur, en mode simulation) : elle s'affiche bien, avec la batterie à 82 %, le Wi-Fi de démo et les boutons visibles.
- Le dépôt GitHub a été cloné dans un dossier neuf, puis les 50 tests et le serveur MCP ont tourné depuis ce clone.

Pas testable sans vrai téléphone Android + Termux + Termux:API :

- L'exécution réelle des commandes `termux-api` et le rendu Android (batterie, Wi-Fi, volumes, lampe, vibration, notification, toast, presse-papier, ouverture d'URL).
- `cmd audio set-ringer-mode` : son autorisation dépend du téléphone.
- Le lancement de tes vrais scripts maison et l'ouverture de Freebuff sur le téléphone avec cette config MCP.

---

## 8. Si ça coince

| Souci | Quoi faire |
| --- | --- |
| « Termux:API n'est pas installée ou ne répond pas » | Installe l'appli Termux:API depuis F-Droid, puis `pkg install termux-api` |
| La page ne s'ouvre pas | Vérifie que `python termux_controle.py web` tourne toujours, et que tu es sur `http://127.0.0.1:8081` |
| Le serveur MCP n'apparaît pas dans Freebuff | Vérifie `~/.agents/mcp.json` (JSON valide, chemin complet du script), puis relance Freebuff |
| Android refuse le mode sonnerie | Change le mode à la main dans les réglages ; certains téléphones bloquent `cmd audio set-ringer-mode` |
| Un script n'est pas trouvé | Mets-le dans `~/termux-controle/scripts/` ou donne son chemin via `TERMUX_CONTROLE_SCRIPT_...` |

Dis-moi le message exact affiché et ce que tu faisais, et on corrige ça vite.
