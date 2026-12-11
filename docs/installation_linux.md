# Installation sous Linux (Ubuntu / Linux Mint / Debian)

À faire une seule fois par machine. Comptez 15 à 20 minutes, plus le téléchargement
des images Docker (environ 2 Go).

## 1. Outils de base

```bash
sudo apt update
sudo apt install -y git make python3 python3-venv python3-pip ca-certificates curl
```

## 2. Docker Engine et Docker Compose

Le dépôt officiel de Docker fournit des versions plus récentes que le paquet `docker.io` d'Ubuntu.

```bash
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] \
https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}") stable" \
  | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin

# Utiliser Docker sans sudo (puis SE DÉCONNECTER / RECONNECTER de la session)
sudo usermod -aG docker $USER
```

> Sous **Debian**, remplacez `linux/ubuntu` par `linux/debian` dans les deux URL.

Après reconnexion, vérifiez :

```bash
docker run --rm hello-world
docker compose version
```

## 3. Récupérer le projet et l'environnement Python

```bash
cd ~
unzip smartgrid-analytics.zip          # ou : git clone <url-du-depot>
cd smartgrid-analytics
cp .env.example .env

python3 -m venv .venv
source .venv/bin/activate              # à refaire à chaque nouveau terminal
pip install -r requirements.txt
```

## 4. Premier démarrage

```bash
make demarrer        # télécharge les images au premier lancement (quelques minutes)
# patienter environ 2 minutes (démarrage de Cassandra)
make verifier
```

Résultat attendu : six coches vertes et « Infrastructure prête ».

Interfaces web optionnelles : `make outils`, puis
- Kafka UI : http://localhost:8080 (topics et messages)
- pgAdmin : http://localhost:5050. Ajoutez un serveur avec l'hôte `postgres`, le port `5432`, l'utilisateur `smartgrid` et le mot de passe `smartgrid_dev`.

DBeaver installé sur le PC fonctionne aussi : utilisez l'hôte `localhost` et le port `5432`, avec les mêmes identifiants.

## Budget mémoire (16 Go)

| Service | Limite | Remarque |
|---|---|---|
| Cassandra | 3 Go | tas Java de 2 Go |
| PostgreSQL | 3 Go | `shared_buffers` de 1 Go, réglé pour SSD |
| Kafka | 1,5 Go | tas Java de 768 Mo |
| Redis | 512 Mo | 384 Mo de données au maximum, sans éviction |
| Kafka UI + pgAdmin | 1 Go | seulement avec `make outils` |

Il reste environ 7 Go pour le système, le navigateur et les scripts Python (ETL).
Arrêtez les services quand vous ne travaillez pas sur le projet : `make arreter`.

## Dépannage

| Symptôme | Solution |
|---|---|
| `permission denied ... docker.sock` | Vous ne vous êtes pas reconnecté après `usermod`. Fermez la session et rouvrez-la (ou lancez `newgrp docker`). |
| Cassandra est `unhealthy` ou redémarre en boucle | Consultez `docker compose logs cassandra --tail 50`. Le plus souvent, la mémoire manque : fermez des applications. |
| Kafka : `AccessDeniedException` sur `/var/lib/kafka/data` | Lancez `docker compose down`, puis `docker volume rm smartgrid_kafka_data`, puis `make demarrer`. |
| Le port 5432 est déjà utilisé | Un PostgreSQL est déjà installé sur le PC. Arrêtez-le avec `sudo systemctl stop postgresql`. |
| Repartir de zéro | `make reinitialiser` (supprime toutes les données des bases). |
