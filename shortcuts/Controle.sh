#!/data/data/com.termux/files/usr/bin/bash
# Raccourci Termux:Widget pour lancer Termux Contrôle en mode public (URL + jeton pour Freebuff).
#
# Installation :
#   mkdir -p ~/.shortcuts
#   cp ~/termux-controle/shortcuts/Controle.sh ~/.shortcuts/Controle.sh
#   chmod +x ~/.shortcuts/Controle.sh
# Puis ajoute le widget Termux:Widget sur l'écran d'accueil et choisis « Controle ».
# Pense à mettre Termux en « sans restriction de batterie ».

cd "$HOME/termux-controle" || {
  echo "Dossier ~/termux-controle introuvable."
  echo "Lance d'abord : git clone https://github.com/mickeywillis20-hue/termux-controle.git"
  exit 1
}

python termux_controle.py public
