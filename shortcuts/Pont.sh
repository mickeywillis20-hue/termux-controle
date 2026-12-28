#!/data/data/com.termux/files/usr/bin/bash
# Raccourci Termux:Widget pour lancer le pont avec Buffy (commandes déposées sur GitHub).
#
# Installation :
#   mkdir -p ~/.shortcuts
#   cp ~/termux-controle/shortcuts/Pont.sh ~/.shortcuts/Pont.sh
#   chmod +x ~/.shortcuts/Pont.sh
# Puis ajoute le widget Termux:Widget sur l'écran d'accueil et choisis « Pont ».
# Pense à mettre Termux en « sans restriction de batterie ».
# Arrêter : ouvre Termux et fais Ctrl+C.

cd "$HOME/termux-controle" || {
  echo "Dossier ~/termux-controle introuvable."
  echo "Lance d'abord : git clone https://github.com/mickeywillis20-hue/termux-controle.git"
  exit 1
}

python pont.py
