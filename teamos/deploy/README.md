# Setting it up, step by step

Run every command from the repository root.

## 1. Set the three values in the env file

In `teamos/deploy/plane.env` you set three values yourself:

- `SECRET_KEY` and `LIVE_SERVER_SECRET_KEY`: run this once for each key and paste in what it prints:

  ```bash
  openssl rand -hex 32
  ```

- `TEAMOS_ADMIN_EMAIL`: the address of the super user (the instance admin). Only this address can set up God mode.

Never paste the keys into a commit, an issue or a chat.

## 2. Build the images

```bash
teamos/deploy/build-images.sh
```

This builds `web`, `admin` and `backend`, tagged `dev`. Docker must be running. The first build takes several minutes. After a code change, you can rebuild one image only, for example `teamos/deploy/build-images.sh dev backend`.

## 3. Start the containers

```bash
docker compose -f deployments/cli/community/docker-compose.yml \
     -f teamos/deploy/docker-compose.teamos.yml --env-file teamos/deploy/plane.env up -d
```

Check that they are up:

```bash
docker compose -f deployments/cli/community/docker-compose.yml \
     -f teamos/deploy/docker-compose.teamos.yml --env-file teamos/deploy/plane.env ps
```

`migrator` runs Plane's migrations and ours, then exits: that is expected. If the stack was already running, `up -d` recreates the containers with the new values. A new `SECRET_KEY` signs everyone out.

## 4. Set up God mode as the super user

Open http://localhost/god-mode/ and fill in the setup form with the `TEAMOS_ADMIN_EMAIL` address. That account becomes the super user (the instance admin). God mode keeps its own password.

## 5. Set up email (SMTP)

In God mode, click **Email** in the sidebar and enter your SMTP server's details. Do this before anything else: people sign in to the web app with a code sent by email, so until email works nobody can sign in there.

## 6. Create the workspace (the company)

In God mode, click **Workspaces** in the sidebar, then **Create workspace**. One workspace is one company. Workspaces can be created only here, never from the web app.

## 7. Sign in to the web app

Open http://localhost and enter the super user's address (`TEAMOS_ADMIN_EMAIL`). TeamOS emails a code to that address: enter it to sign in. There is no password in the web app; every sign-in uses a new code.

The company is ready. Invite its people from the workspace, then set up its structure in the TeamOS pages.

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

2. Make the env file. `teamos/deploy/plane.env` is ignored by git:

   ```bash
   teamos/deploy/setup.sh
   ```

   It copies `plane.env.example` (Plane's own `variables.env`, plus our settings) and fills in:
   - `APP_RELEASE`: the Plane release this repository is built on, from the `version` in `package.json`. Never set it to `stable`: that is Plane's newest release, and `space`, `live` and `proxy` must run the same Plane version as our images.
   - `SECRET_KEY`, `LIVE_SERVER_SECRET_KEY`, `POSTGRES_PASSWORD`, `RABBITMQ_PASSWORD`, `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`: fresh random values, printed nowhere.

   It refuses to overwrite an existing `plane.env`, because the database and the queue already use its passwords. Given a path, it writes that file instead: `teamos/e2e/stack.sh` makes the env file of the end-to-end tests' installation so. Then, in `plane.env`, set `APP_DOMAIN` and `WEB_URL`, and `LISTEN_HTTP_PORT` and `LISTEN_HTTPS_PORT` if ports 80 and 443 are taken. Set `TEAMOS_ADMIN_EMAIL` to the address of whoever will set up God mode: only that address may, so nobody else who opens `/god-mode/` first takes the installation ([admin.md](../docs/admin.md#who-sets-it-up)). Left empty, the first to open it does, as in Plane. `TEAMOS_RELEASE` is the tag the images were built with (`dev` by default), and `TEAMOS_REGISTRY` where they come from (`local` for images built on this machine).

3. Start it:

   ```bash
   docker compose -f deployments/cli/community/docker-compose.yml \
     -f teamos/deploy/docker-compose.teamos.yml --env-file teamos/deploy/plane.env up -d
   ```

   The same `-f`, `-f` and `--env-file` go on every other `docker compose` command for this installation (`ps`, `logs`, `down`).

Workspaces are created in God mode only: `docker-compose.teamos.yml` gives the api `DISABLE_WORKSPACE_CREATION` (`1` unless `plane.env` sets it), from which Plane sets its own God mode setting "Prevent anyone else from creating a workspace" the first time it starts. After that the setting is God mode's: changing the variable no longer changes it. How many workspaces the installation may hold (one unless set) is in God mode › TeamOS ([admin.md](../docs/admin.md#workspaces)).

Sign-up is by invitation only and sign-in by a unique code emailed to the address, with no password in the web app: `plane.env` has `ENABLE_SIGNUP=0`, `ENABLE_EMAIL_PASSWORD=0` and `ENABLE_MAGIC_LINK_LOGIN=1` (the same are the defaults in `docker-compose.teamos.yml`), from which Plane sets its own God mode › Authentication settings, "Allow anyone to sign up even without an invite", "Passwords" and "Unique codes", the first time it starts. After that they are God mode's. A code needs email: set up God mode › Email right after the instance setup, since until then nobody can sign in to the web app; God mode keeps its own password ([backend.md](../docs/backend.md#sign-up-and-sign-in), [ADR 0008](../docs/adr/0008-sign-up-by-invitation-sign-in-by-code.md)).

`TEAMOS_E2E` stays `0`. Only the installation of the end-to-end tests has `1` (`teamos/e2e/stack.sh` sets it), which lets `manage.py teamos_scenario` make workspaces and people in it ([teamos/e2e/README.md](../e2e/README.md)).

Plane's web and God mode images allow each address 300 file requests a minute (`rate_limit` in `apps/web/caddy/Caddyfile` and `apps/admin/caddy/Caddyfile`), and one page of Plane loads well over a hundred files the first time. People who reach TeamOS from one address, an office behind one public address for example, share that limit: Plane answers 429 Too Many Requests, a blank page, until the minute is over. Browsers keep the files afterwards, so it is met mostly when several people open TeamOS for the first time, or after an upgrade, at once. Plane's API also allows each address 30 requests a minute without a sign-in (`"anon"` in `apps/api/plane/settings/common.py`), and every page asks `GET /api/instances/` that way when it opens or is reloaded: when an office opens or reloads TeamOS more than 30 times in a minute, the next ones see "Looks like Plane didn't start up correctly!" until the minute is over. A TeamOS installation keeps both of Plane's limits; only the installation of the end-to-end tests raises them ([teamos/e2e/README.md](../e2e/README.md)).

Never commit `plane.env`, and never paste its values into an issue, a pull request or a doc: name the variable instead.

## Upgrading

After a Plane release is merged into `main` ([README.md](../README.md#upgrading-plane)), rebuild the images, set `APP_RELEASE` to the new Plane version and `TEAMOS_RELEASE` to the new tag, back up the database, and run step 3 again. Plane's migrator applies Plane's migrations and ours. If the release changed Plane's `deployments/cli/community/variables.env`, make the same change in `plane.env.example` (`setup.sh` warns about a variable it lacks) and in each installation's `plane.env`.
