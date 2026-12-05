#!/bin/sh
set -eu
test "$#" = 0
test "$(/usr/bin/id -u)" = 0
test "${SUDO_USER:-}" = qffabricci
cd /
client=/private/var/db/quant-fabric-ci/fabric-docker
test "$(/usr/bin/shasum -a 256 "$client" | /usr/bin/cut -d ' ' -f1)" = cbcda5a0eb03c42037e90fff45ceb78763c8f80509c0f5009c117e0ef7779b96
exec /usr/bin/env -i PATH=/usr/bin:/bin HOME=/var/empty DOCKER_CONFIG=/var/empty \
  "$client" --host unix:///Users/macmini/.colima/quant-fabric/docker.sock \
  run --rm -i --pull=never --network none --cpus 0.2 --memory 192m --pids-limit 48 --user 0:0 \
  --read-only --tmpfs /tmp:rw,exec,nosuid,nodev,mode=1777,size=80m \
  --cap-drop ALL --cap-add SETUID --cap-add SETGID --security-opt no-new-privileges \
  --entrypoint /bin/sh sha256:0aca0d03bcddab1a767b3e1afb859f8ea27be6b588bdad614997b6dbc99b0f4a \
  -c 'set -eu
      umask 022
      mkdir /tmp/fabric-job
      cd /tmp/fabric-job
      tar --no-same-owner --no-same-permissions -xf -
      chmod -R a+rX,go-w .
      exec /usr/bin/timeout -k 3s 90s /usr/bin/env -i PATH=/usr/local/bin:/usr/bin:/bin HOME=/nonexistent python -I -B /tmp/fabric-job/trusted/sandbox.py'
