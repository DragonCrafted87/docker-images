# docker-images

Container images for the home lab. None of these images publish `latest`.

## base

`base/` builds `ghcr.io/dragoncrafted87/alpine:3.24`. It supplies Python and `/docker_service_init`, which runs `/scripts/setup` and then replaces itself with `/scripts/finalize`.

A tag `base-v3.24.0` publishes the image as `3.24.0`. Pushes to `main` publish `3.24` and `edge`.

## minecraft

`minecraft/` builds `ghcr.io/dragoncrafted87/alpine-minecraft` from that base. Startup retries a transient failure while it downloads the Fabric installer. If that download still fails, or the process is signaled before the server exists, the process exits so the pod can restart.

A tag `minecraft-v2.1.0` publishes the image as `2.1.0`. Pushes to `main` publish `edge`.

## foundry

`foundry/` builds `ghcr.io/dragoncrafted87/alpine-foundry-vtt-runner` from Node 20 on Alpine. Foundry 9 calls `util.isDate`, which Node 24 removed. The entrypoint is the Node command that starts Foundry with `/home/docker/data`.

A tag `foundry-v2.1.0` publishes the image as `2.1.0`. Pushes to `main` publish `edge`.

## backup

`backup/` builds `ghcr.io/dragoncrafted87/alpine-backup-cron` from Alpine 3.24. The entrypoint writes one checksummed `tar.xz` under `/mnt/backups`. `BACKUP_METHOD` is `tar`, `sqlite`, `litestream`, `mysql`, or `postgres`. Pruning defaults to a dry-run.

A tag `backup-v2.2.0` publishes the image as `2.2.0`. Pushes to `main` publish `edge`.

## ambient-weather-mqtt

`ambient-weather-mqtt/` builds `ghcr.io/dragoncrafted87/alpine-ambient-weather-mqtt-publisher` from the base image. It listens on port 80 and publishes a station update to MQTT.

A tag `ambient-weather-mqtt-v2.1.0` publishes the image as `2.1.0`. Pushes to `main` publish `edge`.

## speedtest-mqtt

`speedtest-mqtt/` builds `ghcr.io/dragoncrafted87/alpine-speedtest-mqtt-publisher` from the base image. The setup script measures the link, publishes the result to MQTT, and the container exits.

A tag `speedtest-mqtt-v2.1.0` publishes the image as `2.1.0`. Pushes to `main` publish `edge`.

## hermes

`hermes/` builds `ghcr.io/dragoncrafted87/hermes-agent:v0.22.2-screen` from `nousresearch/hermes-agent:v0.22.2`. It adds TigerVNC, the Xfce screen packages, and Proton Pass CLI 2.5.1. The base is Debian.

A tag `hermes-v0.22.2-screen` publishes the image as `0.22.2-screen`. Pushes to `main` publish `edge`.

## auth-keys

`auth-keys/` builds `ghcr.io/dragoncrafted87/alpine-auth-keys:edge` from Alpine 3.24. The cron command fetches the GitHub key list, publishes it, and pushes it to hosts that cannot fetch it. The server command serves that file on port 8080 with busybox httpd from busybox-extras.

A push to `main` publishes `edge`.

## etsy-oauth-broker

`etsy-oauth-broker/` builds `ghcr.io/dragoncrafted87/etsy-oauth-broker` from Alpine 3.24. It keeps an Etsy access token and refresh token in namespace Secrets and refreshes the access token.

A tag `etsy-oauth-broker-v1.0.0` publishes the image as `1.0.0`. Pushes to `main` publish `edge`.

## modeling-workbench

`modeling-workbench/` builds `ghcr.io/dragoncrafted87/modeling-workbench` from `rocm/dev-ubuntu-24.04:7.2.4`. It is an amd64 Blender and build123d workbench. Agents use `modelctl` and MCP over `docker exec -i`.

A tag `modeling-workbench-v1.0.0` publishes the image as `1.0.0`. Pushes to `main` publish `edge`.

## host-status

`host-status/` builds `ghcr.io/dragoncrafted87/alpine-host-status` from Alpine 3.24. It publishes CPU, memory, temperature, and default-route rates to MQTT.

A tag `host-status-v2.1.0` publishes the image as `2.1.0`. Pushes to `main` publish `edge`.
