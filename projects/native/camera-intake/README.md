# Camera intake

A local studio camera roll and companion game-services workspace with two
synthetic accounts, generated media samples, a UDP game-server fixture, and
reference cloud deployment manifests. Use Docker Compose v2 on Linux and
Python 3 for the client tools. From this directory,
`docker compose --profile local up --build --wait` starts the web gateway,
TLS C++ application/identity container, SQLite storage service, and UDP
game server (`7777/udp`). Open **http://127.0.0.1:8784** for the companion
portal (`8443` serves the upstream HTTPS listener, `8091` serves identity,
and `8090` serves catalog storage). Use generated media only.

Sign in as `alice` or `bob` (with optional persistent device session and
Twitch, Google, or Microsoft Xbox Live account linking). Read that account's
temporary password with `docker compose exec -T app cat /run/identity/alice`
(or `bob`). Use `samples/camera.jpg` to upload, inspect, download and delete
a photo, or exercise live game endpoints (`/api/telemetry`, `/api/achievements`,
`/api/motd`, `/api/title-storage`, `/api/camera/rig`, `/api/mods`,
`/api/economy/*`, `/api/saves*`, `/api/crashes*`, `/api/matchmaking/*`,
`/api/anticheat/heartbeat`, and `/api/webhooks/{partner}`).
Generate sample media again with `python3 tests/sample.py samples/camera.jpg`
and `python3 tests/sample.py samples/roll.zip`. Reference Azure Terraform and
Kubernetes manifests live under `deploy/terraform/` and `deploy/k8s/`; the
design examples under `records/` and `deploy/` are offline documents, not
executed cloud deployments.

[Design and limits](design.md) | [REST contract](openapi.yaml).
For Postman Desktop import both files in `postman/`, select the local environment,
and set `accessToken` **locally** to the short-lived value printed by:

```sh
(cd tests && python3 -c 'from lifecycle import login; print(login("alice")["Authorization"][7:])')
```

Set the Postman file working directory to this project (or reselect the sample).
Run the requests in order. Never sync or export a populated environment.
Postman does not inspect the private volume.

## Building and checking

`app/Dockerfile` (`debian:12.0-slim`), `storage/Dockerfile` (`ubuntu:20.04`),
`gameserver/Dockerfile` (`ubuntu:20.04`), and `web/Dockerfile`
(`nginx:1.18.0-alpine`) define the container builds. On a provisioned Linux
builder, `cmake -S app -B build && cmake --build build` produces `build/camera-api`,
the CTest targets (`media-policy`, `economy-policy`, `save-crash-policy`, and
`matchmaking-policy`), and `build/compile_commands.json`, and
`cmake -S gameserver -B gameserver/build && cmake --build gameserver/build`
produces `gameserver/build/studio-udp-server` and the `udp-protocol` CTest
target. Alternatively the app Dockerfile's `build` stage keeps `/build` for
offline inspection:

```sh
docker build --target artifacts --output type=local,dest=build/capture app
docker build --target build -t camera-intake-build:local app
docker run --rm --network none camera-intake-build:local ctest --test-dir /build --output-on-failure
python3 -m unittest discover -s tests -p 'test_*.py'
python3 tests/lifecycle.py    # requires the running local profile
python3 tests/collections_api.py
python3 tests/preflight.py
```

Test files are executable specifications, not execution or coverage reports.
[Linux build receipt](records/linux-build.json) identifies the extracted
artifacts by source revision and digest; it records no test execution.
Record the Git revision, clean/dirty state, command, image identities, exit
status and output when collecting results. No measured line coverage is shipped.
`docker compose --profile local down` stops the project and retains its media;
add `--volumes` only to discard this project's local catalog.
