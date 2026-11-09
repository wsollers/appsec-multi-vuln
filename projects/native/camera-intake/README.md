# Camera intake

A local camera roll with two synthetic accounts and a generated camera sample.
Use Docker Compose v2 on Linux and Python 3 for the client tools. From this
directory, `docker compose --profile local up --build -d` starts the three
services. Open **http://127.0.0.1:8784**, not `localhost`: the issuer, redirect
and browser origin are exact. Use generated media only. Do not publish, tunnel,
or change the host binding.

Sign in as `alice` or `bob`. Read that account's temporary password with
`docker compose exec -T app cat /run/identity/alice` (or `bob`). The identities
are fixed; the credentials, signing key, codes and tokens are not. Restarting
the identity worker invalidates them. Use `samples/camera.jpg` to upload,
inspect, download and delete a photo. Generate it again with
`python3 tests/sample.py samples/camera.jpg`.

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

The app's Dockerfile lists the Ubuntu 24.04 dependencies. On a provisioned Linux
builder, `cmake -S app -B build && cmake --build build` produces `build/camera-api`,
`build/media-policy` and `build/compile_commands.json`. Alternatively the
Dockerfile's `build` stage keeps `/build` for offline inspection:

```sh
docker build --target build -t camera-intake-build:local app
docker run --rm --network none camera-intake-build:local ctest --test-dir /build --output-on-failure
python3 -m unittest discover -s tests -p 'test_*.py'
python3 tests/lifecycle.py    # requires the running local profile
```

Test files are executable specifications, not execution or coverage reports.
Record the Git revision, clean/dirty state, command, image identities, exit
status and output when collecting results. No measured line coverage is shipped.
`docker compose --profile local down` stops the project and retains its media;
add `--volumes` only to discard this project's local catalog.
