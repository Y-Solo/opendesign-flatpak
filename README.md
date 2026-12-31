# OpenDesign Flatpak — dépôt personnel, mise à jour automatique

Ce dépôt empaquette **OpenDesign** (`nexu-io/open-design`, Apache-2.0) en
**Flatpak** à partir de l'**image de conteneur officielle**
`ghcr.io/nexu-io/od:latest`, et le publie comme dépôt Flatpak personnel sur
GitHub Pages.

Il n'est **pas officiel** et n'est **pas publié sur Flathub**.

## Pourquoi ce dépôt existe

- OpenDesign n'est distribué ni en Flatpak ni en AppImage : l'image
  `ghcr.io/nexu-io/od` est la voie officielle la plus simple.
- L'objectif est d'avoir une application **Flatpak** (données isolées dans
  `~/.var/app/app.nexu.OpenDesign`, pas de fichiers éparpillés dans le home)
  avec **mise à jour automatique via `uupd`**.
- OpenDesign doit pouvoir **détecter et lancer OpenCode**. Le Flatpak n'a pas
  accès au home : un petit pont (`flatpak-spawn --host`) lance le CLI contenu
  dans le **Flatpak OpenCode** (`io.github.ysolo.OpenCode`, dépôt
  `opencode-flatpak`), qui garde sa config, son authentification et ses
  données dans son propre `~/.var/app/io.github.ysolo.OpenCode`.

## Installation

```bash
flatpak remote-add --user --if-not-exists opendesign \
  https://y-solo.github.io/opendesign-flatpak/opendesign.flatpakrepo
flatpak install --user opendesign app.nexu.OpenDesign
```

Le premier téléchargement (~300–400 Mo) récupère la charge utile OpenDesign
depuis une release GitHub de ce dépôt (source `extra-data`).

## Utilisation

Lancer **OpenDesign** depuis le menu des applications (ou `flatpak run
app.nexu.OpenDesign`). Le lanceur :

1. démarre le daemon OpenDesign sur `127.0.0.1:7456` ;
2. ouvre `http://127.0.0.1:7456` dans le navigateur par défaut dès que le
   daemon répond ;
3. laisse le daemon tourner en arrière-plan (relancer l'application rouvre
   simplement l'onglet du navigateur).

- Dans OpenDesign : **IA locale → OpenCode** est détecté automatiquement
  (`opencode v2.7.0` sur la machine de test).
- Arrêter le daemon : `flatpak kill app.nexu.OpenDesign`.
- Données : `~/.var/app/app.nexu.OpenDesign/data/opendesign` (projets, base
  SQLite, réglages).
- Jeton API : `~/.var/app/app.nexu.OpenDesign/config/opendesign/od.env`. Les
  requêtes venant de `127.0.0.1` sont considérées comme locales par OpenDesign
  (pas de mot de passe à saisir dans le navigateur).

## Tray GNOME (icône de notification)

Le dépôt fournit un petit indicateur GNOME (`tray/od-tray-indicator.py`,
StatusNotifierItem/AppIndicator) qui affiche l'icône OpenDesign dans la barre
du haut tant que le daemon tourne. Il utilise l'extension **AppIndicator**,
déjà active sur Bluefin.

- clic gauche sur l'icône : ouvrir l'interface OpenDesign dans le navigateur ;
- clic droit : **Ouvrir OpenDesign** / **Arrêter OpenDesign** (`flatpak kill`) ;
- l'icône disparaît quand OpenDesign est arrêté.

Installation (côté hôte, sans sudo) :

```bash
bash tray/install-tray.sh
```

Le script copie l'indicateur dans `~/.local/bin/od-tray-indicator.py`, crée
l'autostart `~/.config/autostart/od-tray-opendesign.desktop` et démarre
l'indicateur ; il sera relancé à chaque connexion GNOME. Le même script gère
aussi OpenCode (`od-tray-indicator.py opencode`, voir le dépôt
`opencode-flatpak`).

Désinstallation :

```bash
rm -f ~/.local/bin/od-tray-indicator.py ~/.config/autostart/od-tray-opendesign.desktop
pkill -f 'od-tray-indicator.py opendesign' || true
```

Dépannage : vérifier l'extension AppIndicator et l'enregistrement de l'item :

```bash
gnome-extensions list --enabled | grep appindicator
gdbus call --session --dest org.kde.StatusNotifierWatcher \
  --object-path /StatusNotifierWatcher \
  --method org.freedesktop.DBus.Properties.Get \
  org.kde.StatusNotifierWatcher RegisteredStatusNotifierItems
```

Prérequis : Python 3 + PyGObject (`Gio`/`GLib`), le CLI `flatpak` et l'extension
GNOME AppIndicator (tous présents sur Bluefin).

## Mise à jour automatique

- **Workflow GitHub Actions** quotidien (`43 5 * * *` UTC) : il interroge le
  digest de `ghcr.io/nexu-io/od:latest`, reconstruit la charge utile et le
  Flatpak seulement si l'image a changé, signe le dépôt et le déploie sur
  GitHub Pages.
- **`uupd`** sur Bluefin exécute périodiquement `flatpak update --user` : le
  Flatpak est donc mis à jour tout seul.
- Après une mise à jour, relancer l'application pour quitter l'ancien daemon :
  `flatpak kill app.nexu.OpenDesign` puis relancer depuis le menu.
- Mise à jour manuelle : `flatpak update --user app.nexu.OpenDesign`.

## Comment cela fonctionne

```
ghcr.io/nexu-io/od:latest
        │  podman pull (par digest) + export du rootfs
        ▼
scripts/build-payload.sh
  - smoke test du daemon exporté (/api/health + page d'accueil)
  - archive déterministe opendesign-rootfs.tar.zst (zstd -19)
  - upload GitHub Release (asset par digest, les 3 derniers sont gardés)
        │
        ▼
scripts/update-manifest.py
  - met à jour le bloc extra-data du manifeste (URL, SHA-256, taille)
        │
        ▼
flatpak-builder + signature GPG + build-update-repo
        │
        ▼
GitHub Pages : dépôt Flatpak signé + opendesign.flatpakrepo
        │
        ▼
flatpak update (uupd) → apply_extra décompresse /app/extra/rootfs
```

Points de robustesse :

- **Rien n'est publié si le smoke test échoue.** Le manifeste, le digest et la
  version ne sont commités **qu'après** le déploiement Pages réussi ; en cas
  d'échec, l'ancienne version reste servie et le prochain passage réessaie.
- L'archive extra-data est **épinglée par SHA-256 et taille** dans le
  manifeste. Les assets sont nommés par digest et les trois derniers sont
  conservés (pas de fenêtre de course pendant un `flatpak update`).
- L'archive est créée avec des métadonnées déterministes (tri, mtime fixe,
  uid/gid 0).
- `apply_extra` vérifie la présence de Node, du loader musl et du daemon après
  extraction, puis supprime l'archive.

## Accès à OpenCode (OpenCode Flatpak)

Le manifeste n'ouvre **pas** le home :

```yaml
finish-args:
  - --share=network
  - --share=ipc
  - --talk-name=org.freedesktop.Flatpak
```

`/app/bin/opencode` (installé aussi comme `opencode-cli`) est trouvé par la
détection d'agents d'OpenDesign et lance le CLI **dans le Flatpak OpenCode**
via `flatpak-spawn --host` :

```
OpenDesign Flatpak → flatpak-spawn --host
  → flatpak run --command=opencode-cli --cwd=<projet> --env=…
      io.github.ysolo.OpenCode …
```

- OpenCode tourne donc dans **son propre sandbox Flatpak**, avec son
  `XDG_DATA_HOME` (`~/.var/app/io.github.ysolo.OpenCode/data`), sa config et
  son authentification ; rien dans le home.
- Le Flatpak OpenCode reçoit l'accès en lecture/écriture à
  `~/.var/app/app.nexu.OpenDesign/data` (où vivent les projets et le dossier
  temporaire d'OpenDesign) : ses projets sont visibles directement par le CLI.
- Les variables préparées par OpenDesign pour l'agent
  (`OPENCODE_CONFIG_CONTENT` avec la config MCP et les permissions, variables
  personnalisées, proxy) sont transmises en `--env=` au `flatpak run`.
- Le wrapper force `--standalone` : le CLI tourne dans sa propre instance
  Flatpak et son service d'arrière-plan gérerait sinon un conflit de port avec
  l'application OpenCode Desktop (même espace réseau de l'hôte).
- Dépôt OpenCode associé : `https://github.com/Y-Solo/opencode-flatpak`
  (`io.github.ysolo.OpenCode`).

### Shim de compatibilité OpenCode 1.x → 2.x

OpenDesign 0.27.3 parle le dialecte CLI d'OpenCode 1.x ; le CLI OpenCode 2.x
(v2.7.0) dont certains drapeaux diffèrent. Le wrapper traduit à la volée :

| OpenDesign (1.x) | CLI 2.x |
|---|---|
| `--dir <chemin>` | supprimé (`flatpak run --cwd=<chemin>` lance déjà le CLI dans ce dossier) |
| `--pure` | supprimé |
| `--variant <v>` + `-m <modèle>` | `-m <modèle>#<v>` |
| `--dangerously-skip-permissions` | `--auto` (le wrapper ajoute `--auto` aux commandes `run`) |
| `models --verbose` | `models` (sortie une-ligne-par-modèle, acceptée par OpenDesign) |
| — | `--standalone` ajouté aux commandes `run` et `models` |

Si une future version d'OpenCode change encore son CLI, c'est **ce fichier
`opencode`** qu'il faut ajuster (le reste du dépôt n'a pas à changer).

## MCP OpenDesign (`od mcp`)

OpenDesign embarque un **serveur MCP stdio officiel** (`od mcp`), qui expose
les projets, fichiers et artefacts OpenDesign à un agent (Claude Code, Codex,
OpenCode…). Le Flatpak expose le CLI officiel `od` dans `/app/bin/od` ; il
parle au daemon OpenDesign qui écoute sur `127.0.0.1:7456` (lancer
l'application OpenDesign ou son icône de tray avant, le daemon doit tourner).

- Depuis l'hôte :
  ```bash
  flatpak run --user --command=od app.nexu.OpenDesign mcp
  ```
- Depuis **OpenCode Flatpak** (V2 : `mcp.servers`) :
  ```json
  {
    "$schema": "https://opencode.ai/config.json",
    "mcp": {
      "servers": {
        "opendesign": {
          "type": "local",
          "command": [
            "/usr/bin/flatpak-spawn",
            "--host",
            "/usr/bin/flatpak",
            "run",
            "--user",
            "--command=od",
            "app.nexu.OpenDesign",
            "mcp"
          ]
        }
      }
    }
  }
  ```
- Outils exposés : `list_projects`, `get_active_context`, `get_artifact`,
  `get_project`, etc. (le détail : `flatpak run --user --command=od app.nexu.OpenDesign mcp --help`).
- `od mcp` est le serveur officiel d'OpenDesign ; `od mcp install <agent>`
  installe la config côté hôte pour les autres agents (non nécessaire ici si
  on passe par la config MCP ci-dessus).

## Permissions du Flatpak

- `--share=network` : interface sur `127.0.0.1:7456` + appels aux fournisseurs
  de modèles.
- `--share=ipc` : nécessaire à certains outils enfants.
- `--talk-name=org.freedesktop.Flatpak` : autorise `flatpak-spawn --host`,
  ce qui permet de lancer le Flatpak OpenCode (et, techniquement, d'exécuter
  des commandes sur l'hôte). Aucun accès direct au système de fichiers du home
  n'est accordé.
- Vérifiable avec :
  `flatpak info --user --show-permissions app.nexu.OpenDesign`.

## Chaîne de confiance

| Élément | Qui le contrôle / ce qui est vérifié |
|---|---|
| Code applicatif | Image officielle `ghcr.io/nexu-io/od`, épinglée par digest dans le workflow et le manifeste. |
| Smoke test | Exécuté sur le rootfs exporté avant toute publication (`/api/health`, page d'accueil). |
| Packaging Flatpak | Fichiers de ce dépôt, construits par GitHub Actions. |
| Signature du dépôt | Clé GPG dédiée, clé privée uniquement dans les secrets Actions (`GPG_PRIVATE_KEY`, `GPG_KEY_ID`) ; clé publique dans `opendesign.flatpakrepo`. |
| Hébergement | GitHub Pages (métadonnées + petit Flatpak) et GitHub Releases (archive rootfs). |

Ce que cela **ne garantit pas** :

- OpenDesign n'est pas affilié à ce dépôt ; seul le compte GitHub qui possède
  ce dépôt et ses secrets contrôle ce qui est publié ici ;
- l'image GHCR est récupérée par son digest, la confiance repose sur
  `ghcr.io/nexu-io/od` et HTTPS ;
- un futur changement cassant d'OpenDesign ou d'OpenCode peut nécessiter une
  réparation (voir ci-dessous).

## Réparer / revenir en arrière

1. **Relancer le workflow** : onglet *Actions* → *Build and publish OpenDesign
   Flatpak* → *Run workflow*.
   - `force` : reconstruit même si le digest n'a pas changé ;
   - `digest` : construit un digest précis (ex.
     `sha256:796b5db7...`, sans le préfixe `sha256:` accepté aussi). Utile pour
     épingler une version ou **revenir à un digest précédent** (les assets des
     3 derniers builds sont conservés ; l'historique de `IMAGE_DIGEST` donne
     les digests passés). Un digest forcé sera remplacé au prochain passage
     quotidien par le `latest` : désactiver le workflow si l'on veut rester
     épinglé.
2. **Vérifier l'état local** :
   ```bash
   flatpak info --user app.nexu.OpenDesign
   flatpak run --user app.nexu.OpenDesign            # logs du daemon dans le terminal
   flatpak run --user --command=opencode-cli app.nexu.OpenDesign --version
   ```
   Puis dans OpenDesign : **IA locale → Réanalyser**.
3. **Réinstaller** :
   ```bash
   flatpak update --user app.nexu.OpenDesign
   # ou, en cas de dépôt/asset corrompu :
   flatpak reinstall --user app.nexu.OpenDesign
   ```
4. **Reconstruire en local** (nécessite `podman`, `flatpak-builder`,
   `org.freedesktop.Sdk//26.08`) :
   ```bash
   DIGEST=$(skopeo inspect --format '{{.Digest}}' docker://ghcr.io/nexu-io/od:latest)
   SHORT=$(printf '%s' "${DIGEST#sha256:}" | cut -c1-12)
   bash scripts/build-payload.sh "ghcr.io/nexu-io/od@${DIGEST}" /tmp/od-payload
   . /tmp/od-payload/meta.env
   python3 scripts/update-manifest.py \
     --url "https://github.com/Y-Solo/opendesign-flatpak/releases/download/payload/opendesign-rootfs-${SHORT}.tar.zst" \
     --sha256 "$PAYLOAD_SHA256" --size "$PAYLOAD_SIZE"
   # Construire le Flatpak (l'archive extra-data doit exister dans la release
   # pour que l'installation fonctionne ; en local, on peut aussi tester le
   # comportement avec un manifeste qui embarque le rootfs dans /app/extra).
   flatpak-builder --user --force-clean --disable-rofiles-fuse --install build-dir app.nexu.OpenDesign.yml
   ```

## Désinstallation

```bash
flatpak uninstall --user --delete-data app.nexu.OpenDesign
flatpak remote-delete --user opendesign
```

## Dépannage

- **Le navigateur ne s'ouvre pas** : ouvrir `http://127.0.0.1:7456`
  manuellement ; vérifier qu'aucun autre processus n'occupe le port 7456
  (`ss -ltnp | grep 7456`).
- **OpenCode non détecté** : vérifier le Flatpak OpenCode
  (`flatpak run --user --command=opencode-cli io.github.ysolo.OpenCode --version`),
  puis *Réanalyser* dans OpenDesign (IA locale).
- **`flatpak update` échoue sur l'extra-data** : relancer plus tard (asset en
  cours de remplacement) ou `flatpak reinstall` ; vérifier les logs du
  workflow et que l'asset correspondant existe dans la release `payload`.
- **Après mise à jour, l'ancienne version tourne encore** :
  `flatpak kill app.nexu.OpenDesign` puis relancer.

## Notes de version

- Dernière image testée : OpenDesign **0.27.3**
  (`sha256:796b5db7ccddddb3021498e9f2ae4f0532f3890f16e8ca3e0bcc1873b76cc959`),
  OpenCode Flatpak `io.github.ysolo.OpenCode` **2.7.0** (CLI `opencode v2.7.0`),
  runtime `org.freedesktop.Platform//26.08`.
