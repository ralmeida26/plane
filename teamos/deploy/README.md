# Running TeamOS

TeamOS runs as Plane's own self-host installation, with three of Plane's images swapped for ours. Plane's compose file stays exactly as Plane ships it (`deployments/cli/community/docker-compose.yml`); `docker-compose.teamos.yml` here changes only the image of the six services that run our code.

| Service                                              | Image                                             |
| ---------------------------------------------------- | ------------------------------------------------- |
| `web`                                                | `$TEAMOS_REGISTRY/teamos-web:$TEAMOS_RELEASE`     |
| `admin`                                              | `$TEAMOS_REGISTRY/teamos-admin:$TEAMOS_RELEASE`   |
| `api`, `worker`, `beat-worker`, `migrator`           | `$TEAMOS_REGISTRY/teamos-backend:$TEAMOS_RELEASE` |
| `space`, `live`, `proxy`                             | Plane's own images, at `$APP_RELEASE`             |
| `plane-db`, `plane-redis`, `plane-mq`, `plane-minio` | Plane's own (Postgres, Valkey, RabbitMQ, MinIO)   |

That is Plane's 13 containers and no more. The Compose project is named `teamos`, so the containers are `teamos-api-1` and so on.

## Running it on one machine

1. Build the images from this repository, with Plane's own Dockerfiles (the same build CI runs):

   ```bash
   teamos/deploy/build-images.sh            # all three, tagged dev
   teamos/deploy/build-images.sh dev backend  # only one of them
   ```

2. Make the env file from Plane's example. `teamos/deploy/plane.env` is ignored by git:

   ```bash
   cp deployments/cli/community/variables.env teamos/deploy/plane.env
   ```

   Then, in `plane.env`:
   - Set `APP_RELEASE` to the Plane release `main` is built on, such as `v1.5.0`, never `stable`. `stable` is Plane's newest release, and `space`, `live` and `proxy` must run the same Plane version as our images.
   - Add `TEAMOS_RELEASE=dev` (the tag the images were built with) and, for images from a registry, `TEAMOS_REGISTRY`.
   - Replace every placeholder password and key with a value of your own: `SECRET_KEY`, `POSTGRES_PASSWORD`, `RABBITMQ_PASSWORD`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` and `LIVE_SERVER_SECRET_KEY`.
   - Set `APP_DOMAIN`, `WEB_URL` and, if ports 80 and 443 are taken, `LISTEN_HTTP_PORT` and `LISTEN_HTTPS_PORT`.

3. Start it:

   ```bash
   docker compose -f deployments/cli/community/docker-compose.yml \
     -f teamos/deploy/docker-compose.teamos.yml --env-file teamos/deploy/plane.env up -d
   ```

   The same `-f`, `-f` and `--env-file` go on every other `docker compose` command for this installation (`ps`, `logs`, `down`).

Never commit `plane.env`, and never paste its values into an issue, a pull request or a doc: name the variable instead.

## Upgrading

After a Plane release is merged into `main` ([README.md](../README.md#upgrading-plane)), rebuild the images, set `APP_RELEASE` to the new Plane version and `TEAMOS_RELEASE` to the new tag, back up the database, and run step 3 again. Plane's migrator applies Plane's migrations and ours.
