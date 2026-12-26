# Termux Contrôle 🎛️

Salut Julu ! Ce projet, c'est un seul point d'entrée Python (`termux_controle.py`) qui fait plusieurs choses avec le même code :

1. **Une page web de contrôle** servie par Termux, à ouvrir dans le navigateur du téléphone (`http://127.0.0.1:8081`). Tu as de gros boutons bleus pastel : batterie, Wi-Fi, volume, mode sonnerie, lampe torche, vibration, notification de test, toast, presse-papier, ouvrir une URL, tes scripts maison et une commande shell simple.
2. **Un serveur MCP local** (JSON-RPC sur l'entrée/sortie standard) pour Freebuff sur l'ordinateur / la CLI.
3. **Un mode public protégé par jeton** : le même serveur MCP exposé sur `/mcp` en Streamable HTTP, ouvert sur internet par un tunnel cloudflared, pour l'ajouter dans Freebuff (l'appli) via **More → Integrations → Custom MCP**.
4. **Un diagnostic** : `python termux_controle.py diagnostic` vérifie le jeton, le serveur local et le tunnel, puis réaffiche l'URL et le jeton à coller dans Freebuff.

Pas de root. Pas de dépendances Python à installer. Que du Python 3, les commandes `termux-api` et (pour le mode public) `cloudflared`.

### Les fichiers du projet

| Fichier | Rôle |
| --- | --- |
| `termux_controle.py` | Le lanceur unique : `web`, `mcp`, `public`, `jeton` ou `diagnostic`, plus toutes les actions et le mode simulation |
| `page.html` | La page web (bleus pastel, gros boutons) |
| `web_termux.py` | Serveur HTTP local : page, API et MCP Streamable HTTP (`/mcp`) protégé par jeton |
| `mcp_termux.py` | Les 36 outils MCP et JSON-RPC pour Freebuff (stdio) |
| `public_termux.py` | Jeton secret (`~/.termux-controle-token`), tunnel cloudflared et commande `diagnostic` |
| `shortcuts/Controle.sh` | Raccourci Termux:Widget pour lancer le mode public d'un appui |
| `mcp.exemple.json` | La config MCP stdio prête à copier |
| `tests/` | Les tests hors téléphone (simulations), dont `tests/test_diagnostic.py` |

Garde tous ces fichiers dans le même dossier : `termux_controle.py` charge les autres à côté de lui.

---

## 1. Installer sur le téléphone

Dans Termux (à installer depuis **F-Droid**, pas depuis le Play Store) :

```bash
pkg update
pkg install python termux-api git cloudflared
```

Et surtout : installe aussi l'application **Termux:API** depuis **F-Droid**. Sans elle, les commandes `termux-*` ne peuvent rien faire. (Le paquet `termux-api` installe les commandes ; l'appli Termux:API fait le lien avec Android.)

Ensuite, récupère le projet :

```bash
cd ~
git clone https://github.com/mickeywillis20-hue/termux-controle.git
cd termux-controle
```

Pour mettre à jour un clone déjà installé plus tard :

```bash
cd ~/termux-controle
git pull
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
- `--host 0.0.0.0` pour écouter sur le réseau de la maison (attention : les appels `/api/...` venant d'une autre machine demandent alors le jeton du mode public, voir plus bas).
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

## 4. Serveur MCP local (Freebuff Desktop / CLI sur l'ordinateur)

```bash
python termux_controle.py mcp
```

Le serveur parle JSON-RPC sur l'entrée/sortie standard (transport **stdio**). Tu n'as pas besoin de le lancer à la main pour Freebuff : Freebuff le démarre tout seul quand il lit la configuration.

Freebuff (application de bureau et CLI Codebuff) lit les serveurs MCP dans ces fichiers, dans cet ordre (le dernier gagne pour un même nom) :

1. `.agents/mcp.json` dans le dossier du projet
2. `../.agents/mcp.json` dans le dossier parent
3. `~/.agents/mcp.json` dans ton dossier personnel (valable partout)

> Le fichier `~/.freebuff/mcp.json` sert à Freebuff Desktop pour garder les approbations et l'état de connexion. Ce n'est **pas** le fichier de configuration des serveurs. Les serveurs se déclarent dans `~/.agents/mcp.json`.
>
> Dans Freebuff Desktop, tu peux aussi passer par **Integrations → Custom → Add server** : mets le nom, la commande `python` et l'argument `/data/data/com.termux/files/home/termux-controle/termux_controle.py`.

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

### Les 36 outils MCP

| Catégorie | Outils |
| --- | --- |
| Lire le téléphone | `termux_batterie`, `termux_wifi`, `termux_infos_appareil`, `termux_stockage`, `termux_luminosite`, `termux_localisation`, `termux_capteurs`, `termux_notifications`, `termux_applications`, `termux_sms`, `termux_contacts`, `termux_journal_appels`, `termux_volume`, `termux_presse_papier`, `termux_verifier` |
| Fichiers (lire, modifier, chercher) | `termux_lister_fichiers`, `termux_lire_fichier`, `termux_ecrire_fichier`, `termux_chercher_fichiers` |
| Contrôler le téléphone | `termux_toucher`, `termux_glisser`, `termux_saisir_texte`, `termux_touche`, `termux_capture_ecran`, `termux_photo`, `termux_ouvrir_app`, `termux_ouvrir_url`, `termux_media`, `termux_parler`, `termux_mode_sonnerie`, `termux_torche`, `termux_vibrer`, `termux_notification`, `termux_toast`, `termux_lancer_script`, `termux_shell` |

Le fichier tout prêt est dans [mcp.exemple.json](mcp.exemple.json). Commande à copier-coller dans Termux :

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

> Ce mode stdio ne sert que sur la même machine que Freebuff (ordinateur). Pour piloter le téléphone depuis l'appli Freebuff / le cloud, utilise le **mode public** ci-dessous.

---

## 5. Utiliser depuis Freebuff (Intégrations → Custom MCP)

C'est le mode **public** : le serveur MCP du téléphone devient joignable depuis le cloud à une adresse HTTPS, protégé par un jeton secret.

### 5.1 Préparer le téléphone (une fois)

```bash
pkg install cloudflared           # le tunnel (déjà fait à l'étape 1)
termux-wake-lock                  # facultatif : garde Termux éveillé
```

Et dans Android : **Paramètres → Applications → Termux → Batterie → Sans restriction** (le nom varie selon le téléphone). Sans ça, Android peut endormir Termux et le tunnel s'arrête.

### 5.2 Lancer le mode public

```bash
cd ~/termux-controle
python termux_controle.py public
```

Au premier lancement, un jeton secret long est créé et rangé dans `~/.termux-controle-token` (droits 600 : toi seul peux le lire). Le serveur local démarre sur `127.0.0.1:8081` (page web + `/mcp`), puis cloudflared ouvre le tunnel. Au bout de quelques secondes, Termux affiche un encadré clair, par exemple :

```
============================================================
  Termux Contrôle — mode PUBLIC (protégé par jeton)
============================================================
À coller dans Freebuff : More → Integrations → Custom MCP
  URL du serveur MCP : https://joyeux-lapin-bleu-42.trycloudflare.com/mcp
  Jeton (Bearer)     : XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX
```

Garde ce terminal ouvert : c'est lui qui fait tourner le tunnel. `Ctrl+C` l'arrête.

> **L'URL change à chaque redémarrage du tunnel.** Il faudra la recliquer dans Freebuff à chaque fois (sauf si tu prends plus tard un tunnel nommé avec ton propre domaine, par exemple avec ton compte Cloudflare). Le jeton, lui, ne change pas.

Commandes utiles :

```bash
python termux_controle.py jeton              # réafficher le jeton
python termux_controle.py jeton --nouveau    # générer un nouveau jeton (l'ancien ne marche plus)
python termux_controle.py public --nouveau-jeton   # idem, puis démarrer le tunnel
python termux_controle.py public --port 8082 # changer le port local
python termux_controle.py diagnostic         # tout vérifier (dans un second onglet Termux)
```

### 5.3 Tout vérifier : le diagnostic

Si tu as un doute (URL, jeton, serveur, tunnel), ouvre un **second onglet Termux** (garde `public` ouvert dans le premier) et lance :

```bash
cd ~/termux-controle
python termux_controle.py diagnostic
```

Il vérifie et affiche, avec `[OK]` ou `[KO]` et la marche à suivre :

- le **jeton** (`~/.termux-controle-token`, droits 600) ;
- le **serveur local** (`http://127.0.0.1:8081`) : la page web répond, `/mcp` refuse sans jeton (401) et accepte avec (36 outils) ;
- le **tunnel** : `cloudflared` tourne, et l'URL `https://….trycloudflare.com/mcp` répond avec le jeton et donne les 36 outils ;
- `Termux:API` : les commandes `termux-*` sont présentes.

À la fin, il affiche en clair ce qu'il faut coller dans Freebuff : **URL du serveur MCP** et **Jeton (Bearer)**. Le mode `public` note l'URL du tunnel dans `~/.termux-controle-tunnel` (effacé à l'arrêt) ; pour tester une URL précise : `python termux_controle.py diagnostic --url https://xxxx.trycloudflare.com`.

### 5.4 Le raccourci widget Termux (un appui)

1. Installe **Termux:Widget** depuis F-Droid.
2. Copie le raccourci :

```bash
mkdir -p ~/.shortcuts
cp ~/termux-controle/shortcuts/Controle.sh ~/.shortcuts/Controle.sh
chmod +x ~/.shortcuts/Controle.sh
```

3. Ajoute le widget Termux:Widget sur l'écran d'accueil et choisis **Controle**. Un appui lance `python termux_controle.py public` et affiche l'URL + le jeton.

### 5.5 Dans Freebuff (l'appli)

1. Ouvre Freebuff, puis **More → Integrations**.
2. Choisis **Custom MCP** (parfois appelé « Add custom MCP »). Sur mobile, si tu ne vois qu'une barre de recherche, ouvre Freebuff sur le site web : More → Integrations → Custom MCP.
3. Donne un nom, par exemple **Termux Julu**.
4. Dans **URL**, colle l'adresse complète qui finit par `/mcp`, par exemple `https://joyeux-lapin-bleu-42.trycloudflare.com/mcp`. Elle doit être en `https://`, sans nom d'utilisateur ni paramètre `?…`.
5. Dans le champ du jeton (**Bearer token**), colle le jeton affiché par Termux. Ne le mets jamais dans le chat ni dans un fichier.
6. Clique sur **Review tools** / **Revoir les outils** : Freebuff contacte le serveur et affiche les 36 outils.
7. Coche ceux que tu autorises (tu peux tout cocher, ou laisser `termux_shell` de côté si tu veux être prudent) puis valide (**Enable selected tools** / **Approuver**).
8. Dans un chat, demande par exemple : **« lis la batterie de mon téléphone »**, ou « mets mon téléphone en vibreur », « affiche un toast Bonjour Julu », « lis ce qu'il y a dans le presse-papier ».

Si Freebuff dit « Custom MCP does not connect » : vérifie que Termux tourne toujours (le tunnel), que l'URL est exactement celle affichée et finit par `/mcp`, et que le jeton est le bon (`python termux_controle.py jeton`). Si l'URL affichée par Freebuff dans l'erreur n'est pas celle de Termux, c'est que le tunnel a redémarré : remets la nouvelle URL. En cas de doute, lance `python termux_controle.py diagnostic` dans un second onglet Termux.

### 5.6 Détails techniques (pour les curieux)

- Endpoint : `POST /mcp` sur le serveur HTTP local (port 8081). Transport **MCP Streamable HTTP** : chaque message est un POST JSON-RPC 2.0, la réponse est du JSON (`application/json`). Pas de flux SSE permanent nécessaire : `GET /mcp` répond 405 avec `Allow: POST`, ce qui est permis par la spécification. Les lots JSON-RPC (`[ … ]`) sont acceptés, les notifications répondent 202 sans corps.
- Méthodes gérées : `initialize`, `notifications/initialized`, `ping`, `tools/list`, `tools/call`. Les 36 outils sont exactement les mêmes qu'en mode stdio.
- Authentification : en-tête `Authorization: Bearer <jeton>` obligatoire sur `/mcp` (401 sinon, avec `WWW-Authenticate: Bearer`). Les appels `/api/...` venant d'une adresse non locale (donc via le tunnel) demandent aussi le jeton ; en direct sur `127.0.0.1` (le téléphone lui-même), la page web fonctionne sans jeton.

### 5.7 Adresse fixe (par exemple Tailscale Funnel)

Par défaut, l'URL trycloudflare change à chaque lancement. Pour garder toujours la même adresse, range-la une fois dans un fichier, par exemple :

```bash
echo "https://nom-du-telephone.tailXXXX.ts.net" > ~/.termux-controle-url-fixe
```

Ensuite, `python termux_controle.py public` lit ce fichier : il n'utilise plus cloudflared et affiche cette adresse fixe. Le jeton ne change pas. La variable `TERMUX_CONTROLE_URL_FIXE` marche aussi. Pour revenir à l'ancien comportement : `rm ~/.termux-controle-url-fixe`.

---

## 6. Sécurité — à lire avant d'ouvrir le tunnel

- **Qui a l'URL ET le jeton peut lancer des commandes shell sur ton téléphone** (outil `termux_shell`), lire ton presse-papier, ouvrir des URL, etc. Ne partage ni l'URL ni le jeton. Ne les mets pas dans un chat, une capture d'écran ou un fichier public.
- Le jeton est dans `~/.termux-controle-token` avec les droits 600 (lisible seulement par toi). Il n'est jamais écrit dans les logs du serveur (seule la ligne de requête est journalisée, pas l'en-tête `Authorization`). Il n'apparaît que dans l'encadré du mode public, avec la commande `jeton` et avec `diagnostic`, quand tu le demandes.
- Limites de `termux_shell` : **500 caractères maximum** par commande et **60 secondes maximum** par commande (réglables dans `termux_controle.py` : `LONGUEUR_MAX_SHELL`, `DELAI_MAX_SHELL`). Les sorties sont coupées au-delà de 8 000 caractères.
- **Quand tu n'utilises plus Freebuff : `Ctrl+C` dans Termux pour fermer le tunnel** (le serveur local s'arrête aussi). L'URL trycloudflare ne répond alors plus.
- En cas de doute (jeton montré par erreur, téléphone prêté) : `python termux_controle.py jeton --nouveau`, puis remets le nouveau jeton dans Freebuff (l'ancien est refusé immédiatement).
- Dans Freebuff, n'approuve que les outils dont tu as besoin. Tu peux désactiver `termux_shell` et le réactiver plus tard.
- L'URL trycloudflare est publique : n'importe qui peut tenter de s'y connecter, mais sans le jeton tout est refusé (401). Le jeton fait 43 caractères aléatoires (`secrets.token_urlsafe(32)`).

---

## 7. Mode sonnerie : à savoir

L'appli utilise `cmd audio set-ringer-mode normal|vibrate|silent`, comme ton script de sonneries. Sur certains téléphones récents ou certaines ROM, Android refuse cette commande pour une appli sans privilèges. Dans ce cas, tu verras un message clair du genre « Android a refusé de changer le mode sonnerie » : ce n'est pas un bug de l'appli, il faut alors changer le mode à la main dans les réglages.

---

## 8. Tester sur ordinateur (sans téléphone)

```bash
python3 -m unittest discover -s tests -v
python3 termux_controle.py web --simulation
```

Le mode `--simulation` (ou la variable `TERMUX_CONTROLE_SIMULATION=1`) fabrique de fausses réponses : la page, le serveur MCP stdio et le serveur MCP HTTP `/mcp` sont utilisables sans aucune commande Android. Pour tester le mode public sans vrai tunnel : `TERMUX_CONTROLE_CLOUDFLARED=/chemin/vers/faux-script python3 termux_controle.py public --simulation`.

---

## 9. Ce qui a été testé, et ce qui ne peut pas l'être ici

Testé sur machine Linux (sans téléphone), avec des simulations :

- La syntaxe Python et les 99 tests (`tests/test_termux_controle.py`, `tests/test_public.py`, `tests/test_diagnostic.py` et `tests/test_url_fixe.py`) : toutes les actions, les erreurs, le JSON-RPC MCP stdio, un vrai sous-processus MCP en stdio, le serveur HTTP et la page web.
- Le transport MCP Streamable HTTP `/mcp` avec un vrai client HTTP : `initialize`, `notifications/initialized` (202), `tools/list` (36 outils), `tools/call` (`termux_batterie` → « 82 % », `termux_toast`), lot JSON-RPC, JSON invalide, `GET`/`DELETE` → 405, outil inconnu.
- L'authentification : 401 sans jeton, 401 avec un mauvais jeton ou un en-tête mal formé, 200 avec `Authorization: Bearer <jeton>` ; `/api/etat` accepté en local et refusé (401) depuis un hôte public sans jeton.
- Le jeton : création dans un dossier temporaire, droits 600, stabilité, régénération, commande `jeton`.
- Le mode `public` de bout en bout avec un **faux cloudflared** : lancement de `python termux_controle.py public`, URL `https://….trycloudflare.com/mcp` lue et affichée, jeton affiché, serveur local réellement joignable sur `/mcp` avec le jeton, arrêt propre par Ctrl+C (SIGINT).
- La commande `diagnostic` : cas « tout est prêt » (serveur local réel + tunnel simulé vers ce même serveur), serveur absent, tunnel mort, URL passée en `--url`, URL invalide, fichier de tunnel absent, jeton du serveur différent du fichier, et lancement par la ligne de commande (code retour 0 ou 1). Le mode `public` note bien l'URL du tunnel dans `~/.termux-controle-tunnel` puis l'efface à l'arrêt.
- L'adresse fixe : lecture de `~/.termux-controle-url-fixe` et de `TERMUX_CONTROLE_URL_FIXE`, normalisation de l'adresse (`/mcp` et `/` de fin retirés), refus d'une adresse qui n'est pas en `https://`.
- Limites de `termux_shell` : commande trop longue refusée, délai plafonné à 60 s, commande à la limite acceptée.
- La page web a été ouverte dans un vrai navigateur (sur ordinateur, en mode simulation) lors de l'étape précédente : elle s'affiche bien.

Pas testable ici, **à vérifier sur le téléphone** :

- Le vrai `cloudflared` de Termux : installation (`pkg install cloudflared`), ouverture réelle du tunnel, récupération de l'URL `trycloudflare.com`, et accès depuis le cloud Freebuff à travers ce tunnel.
- Le vrai Tailscale Funnel de Termux : installation, ouverture du funnel, et accès à l'adresse `https://….ts.net`.
- Le branchement réel de l'URL + du jeton dans Freebuff (More → Integrations → Custom MCP), la revue des outils et un appel d'outil depuis le chat Buffy.
- Les commandes `termux-api` réelles et le rendu Android (batterie, Wi-Fi, volumes, lampe, vibration, notification, toast, presse-papier, ouverture d'URL).
- `cmd audio set-ringer-mode` : son autorisation dépend du téléphone.
- Le maintien du tunnel quand l'écran s'éteint (d'où le conseil « sans restriction de batterie » et `termux-wake-lock`).

---

## 10. Si ça coince

| Souci | Quoi faire |
| --- | --- |
| « Termux:API n'est pas installée ou ne répond pas » | Installe l'appli Termux:API depuis F-Droid, puis `pkg install termux-api` |
| La page ne s'ouvre pas | Vérifie que `python termux_controle.py web` tourne toujours, et que tu es sur `http://127.0.0.1:8081` |
| `cloudflared n'est pas installé` | `pkg install cloudflared`, puis relance `python termux_controle.py public` |
| Le tunnel n'affiche pas d'URL | Vérifie la connexion internet, relance la commande ; le message d'erreur français te dit quoi faire |
| L'adresse fixe ne répond pas | Vérifie que Tailscale Funnel tourne (`tailscale funnel status`) et que `python termux_controle.py public` est lancé |
| Freebuff répond 401 / jeton refusé | Recopie le jeton avec `python termux_controle.py jeton` (attention aux espaces), et vérifie qu'il n'a pas été régénéré |
| Freebuff n'arrive pas à joindre le serveur | Termux doit rester ouvert sur `public` ; l'URL change à chaque redémarrage, remets celle affichée en entier avec `/mcp` à la fin. En cas de doute : `python termux_controle.py diagnostic` dans un second onglet Termux |
| Le serveur MCP stdio n'apparaît pas dans Freebuff Desktop | Vérifie `~/.agents/mcp.json` (JSON valide, chemin complet du script), puis relance Freebuff |
| Android refuse le mode sonnerie | Change le mode à la main dans les réglages ; certains téléphones bloquent `cmd audio set-ringer-mode` |
| Un script n'est pas trouvé | Mets-le dans `~/termux-controle/scripts/` ou donne son chemin via `TERMUX_CONTROLE_SCRIPT_...` |

Dis-moi le message exact affiché et ce que tu faisais, et on corrige ça vite.
