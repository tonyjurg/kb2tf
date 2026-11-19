---
title: GaLAHaD Docker guide
description: Optional GaLAHaD setup for historical Dutch POS and lemma tagging.
permalink: /galahad-docker/
---

# GaLAHaD Docker service

This guide builds a local Docker image for the INT GaLAHaD historical Dutch tagger and runs its
tokenized-TEI interface as a small HTTP service. The image downloads the GaLAHaD runner and model
repository during build, including Git LFS files. It does not make the model files part of this
Git repository. Keep the image local unless you have confirmed redistribution rights for all
upstream components.

The service listens on TCP port `8765`. `GET /health` checks that the HTTP process is responding;
`POST /tag` accepts tokenized TEI XML and returns tagged TEI XML. The endpoint has no
authentication. On Docker Desktop it binds to host loopback. On a NAS it is reachable on the NAS
network interfaces; use the NAS firewall to restrict access to trusted clients.

## Requirements

- Docker Desktop with Linux containers and Compose on Windows, or Docker Engine with Compose on
  the NAS.
- Internet access on the machine that builds the image. The build clones both upstream Git
  repositories and downloads Git LFS model files.
- Several gigabytes of available disk space for the image and Docker build cache. A book export
  may take a while because GaLAHaD loads its POS and ByT5 lemmatization models.
- An `amd64` NAS is the expected target. ARM NAS devices may not have compatible PyTorch wheels
  for the upstream dependency versions; the image build must be checked on the target architecture.
- The INT runner is marked prerelease upstream. Review its current repository instructions and
  terms before use. GaLAHaD model files and the runner are fetched from their own repositories;
  neither is vendored in `kb2tf`.

The Dockerfile defaults to the upstream `master` branches. To build from pinned refs, use Docker
build arguments `TAGGER_REF` and `MODEL_REF` so a reproducible build can be associated with the
commit or tag you selected.

## Windows with Docker Desktop

1. Install and start Docker Desktop. Keep it in **Linux containers** mode (the image uses a Linux
   Python base). Docker Desktop includes the Docker CLI and Compose. See the official
   [Windows installation guide](https://docs.docker.com/desktop/setup/install/windows-install/)
   and [Compose installation information](https://docs.docker.com/compose/install/).
2. Open PowerShell and change to the repository root, the directory containing `pyproject.toml`.
   Confirm the Docker engine and Compose plugin respond:

   ```powershell
   docker version
   docker compose version
   ```

3. Build the image. The first build clones GaLAHaD and pulls model assets through Git LFS, so it
   needs internet access and can take a while:

   ```powershell
   docker compose -f docker/galahad/compose.yaml build --pull
   ```

   The image is tagged locally as `kb2tf-galahad:local`. To pin upstream revisions, pass
   `--build-arg TAGGER_REF=<tag-or-commit> --build-arg MODEL_REF=<tag-or-commit>` after `build`.

4. Start the service and check its HTTP health endpoint:

   ```powershell
   docker compose -f docker/galahad/compose.yaml up -d
   Invoke-WebRequest http://localhost:8765/health
   docker compose -f docker/galahad/compose.yaml logs --tail 100 galahad
   ```

   A successful health check returns HTTP 200 and `ok`. It checks the service process, not that a
   full tagging request has already loaded and exercised the model. For a model check, send a
   small tokenized TEI file to `POST /tag` or run a short export.

5. Configure `kb2tf` in `%USERPROFILE%\.kb2tf.json`:

   ```json
   {
     "historical_dutch_tagger_url": "http://localhost:8765"
   }
   ```

   Then run the normal XML export. POS and lemma features are produced when the tagger returns
   them:

   ```powershell
   kb2tf export-xml-tf .\notebooks\coor001disp02_01.xml --doc coor001disp02_01 --out .\tf\xml
   Get-ChildItem .\tf\xml\pos.tf, .\tf\xml\lemma.tf
   ```

   You can instead pass `--tagger-url http://localhost:8765` on each export. If the converter is
   itself running in a container, `localhost` refers to that converter container; use the
   GaLAHaD service name on a shared Docker network or the Docker host's reachable address.

6. Stop the service when finished:

   ```powershell
   docker compose -f docker/galahad/compose.yaml down
   ```

   `down` stops and removes the container. The locally built image and Docker build cache remain
   until you remove them with Docker Desktop or the Docker CLI.

## NAS deployment with Portainer

Portainer can manage the service stack, but the image needs to be built first. Portainer documents
that build steps inside Compose stacks are not supported for remote Docker environments; its
recommended workaround is to build outside the stack, then deploy a stack that refers to the
resulting image. See Portainer's [Compose build FAQ](https://docs.portainer.io/faqs/known-issues/docker-compose-files-including-build-steps-fail),
[image build page](https://docs.portainer.io/user/docker/images/build), and
[stack deployment guide](https://docs.portainer.io/user/docker/stacks/add).

### 1. Put the build files on the NAS

The build context only needs these files:

```text
docker/galahad/
├── .dockerignore
├── Dockerfile
└── service.py
```

You can clone the repository on the NAS, or copy this directory there from your development
computer. For a clone, replace the example path and repository URL:

```sh
mkdir -p /volume1/docker/kb2tf
cd /volume1/docker/kb2tf
git clone https://github.com/tonyjurg/kb2tf.git source
cd source
```

If the repository is private, use a NAS-supported authenticated clone method. Do not put access
tokens in the Dockerfile or the image. If you copy files instead, copy the three files above and
use the directory containing them as the Docker build context.

### 2. Build on the NAS Docker host

Connect to the NAS over SSH, ensure SSH/terminal access is enabled, and run this from the
repository root:

```sh
docker build \
  --tag kb2tf-galahad:local \
  --file docker/galahad/Dockerfile \
  docker/galahad
```

The NAS downloads the upstream runner and model assets during this build. Keep the SSH session
open until the build completes and inspect the output for Git LFS or Python dependency errors.
Confirm the image exists:

```sh
docker image inspect kb2tf-galahad:local
```

If Portainer controls a remote endpoint via an Agent, build the image on that endpoint's Docker
host. A local image on a different machine is not automatically available to the NAS. For a
multi-node Swarm, the image must be available to every node, typically by pushing it to a registry
you control and updating the stack to use that registry image.

### 3. Deploy the stack in Portainer

1. Open Portainer and select the NAS's **Docker Standalone** environment.
2. Select **Stacks** → **Add stack**. Give the stack a name such as `galahad`.
3. Choose **Web editor** and paste the contents of
   `docker/galahad/compose.portainer.yaml`:

   ```yaml
   services:
     galahad:
       image: kb2tf-galahad:local
       ports:
         - "8765:8765"
       restart: unless-stopped
   ```

4. Deploy the stack. Portainer should create a container using the already-built local image.
   Open the container logs if it does not start.
5. In a browser on the NAS LAN, open `http://<NAS-LAN-IP>:8765/health`. Expect HTTP 200 and `ok`.
   This checks service availability. A small `POST /tag` request is needed to check model loading.

If you cannot use SSH to build, Portainer can also build the image from its **Images** page:

1. Select **Images** → **Build a new image** and set the image name to
   `kb2tf-galahad:local`.
2. Choose **Web editor**, then paste the contents of `docker/galahad/Dockerfile` into the
   Dockerfile editor.
3. Use **Select files** to upload `docker/galahad/service.py`. The Dockerfile's `COPY service.py`
   instruction expects this uploaded file. Portainer does not build from arbitrary files already
   on the NAS host; include the needed source file through the upload control.
4. Select the NAS node and build. After it completes, deploy the stack above on that same Docker
   Standalone environment.

The SSH build is the recommended route because it uses the repository's Dockerfile and build
context exactly as checked in. Portainer's web build is useful when you only have the Portainer UI.

The supplied `compose.portainer.yaml` publishes the port on all NAS interfaces so a converter on
another computer can reach it. Because this service has no authentication, create a NAS firewall
rule that allows TCP 8765 only from trusted LAN addresses. Do not forward port 8765 from the
public internet.

To update GaLAHaD, rebuild `kb2tf-galahad:local` on the NAS after fetching the intended repo
refs, then open the Portainer stack and redeploy/recreate the service so it uses the new image.
Keep a note of the upstream refs used for each build.

## Check the endpoint directly

The TEI runner expects tokenized `<w>` elements with `xml:id` values. For example, save the
following as `sample.tei.xml`:

```xml
<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader/><text><body><s>
    <w xml:id="w1">Dit</w><w xml:id="w2">is</w>
    <w xml:id="w3">een</w><w xml:id="w4">zin</w><pc>.</pc>
  </s></body></text>
</TEI>
```

From PowerShell, post the file to the local Desktop service:

```powershell
curl.exe --fail-with-body http://localhost:8765/tag `
  -H "Content-Type: application/tei+xml" `
  --data-binary "@sample.tei.xml" `
  --output sample.tagged.tei.xml
Get-Content .\sample.tagged.tei.xml
```

For a NAS service, replace `localhost` with the NAS LAN IP. Tagged `<w>` elements should contain
`pos` and, where produced, `lemma` attributes. GaLAHaD may leave some annotations empty. The
converter maps these attributes back to its diplomatic tokens by their XML IDs.

## Troubleshooting

- **Build cannot clone/download files:** confirm outbound network access, GitHub access, and Git
  LFS availability from the machine doing the build. The image is built locally from upstream;
  no GaLAHaD model is fetched by `kb2tf` itself.
- **Port 8765 is already in use:** stop the existing listener or change the host-side port in the
  Compose file. If you change it, also change `historical_dutch_tagger_url` to that port.
- **Health works but `/tag` fails:** inspect container logs. The model config, LFS assets, or
  upstream runner dependencies may have changed; rebuild after checking the upstream README.
- **The Windows converter cannot reach the NAS:** use the NAS LAN address, confirm the stack
  publishes port 8765, and allow that port from the Windows machine in the NAS firewall.
- **`pos.tf` and `lemma.tf` are absent:** the exporter did not receive nonempty model annotations.
  Confirm the URL setting, make a direct `/tag` request, and inspect the output XML for `pos` and
  `lemma` attributes before rerunning the export.
