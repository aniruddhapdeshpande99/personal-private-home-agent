#!/usr/bin/env bash
# UAT: build any branch into the test copy (:8080 on the tailnet), then promote it to live (:80).
#   ./deploy.sh test <branch>   build <branch>'s app/ into localhost/app:test and restart app-test
#   ./deploy.sh live            make the tested image live and restart app
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
case "${1:-}" in
  test)
    branch=${2:?usage: deploy.sh test <branch>}
    tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
    git -C "$here" fetch -q origin "$branch" 2>/dev/null || true
    ref=$(git -C "$here" rev-parse --verify -q "origin/$branch" || git -C "$here" rev-parse --verify "$branch")
    (cd "$here" && git archive "$ref" app) | tar -x -C "$tmp"
    podman build -q -t localhost/app:test "$tmp/app"
    systemctl --user restart app-test
    echo "test copy is $branch @ ${ref:0:7}: http://$(hostname):8080" ;;
  live)
    podman tag localhost/app:live localhost/app:prev 2>/dev/null || true
    podman tag localhost/app:test localhost/app:live
    systemctl --user restart app
    for _ in $(seq 20); do
      if curl -sf -m 2 -o /dev/null http://127.0.0.1:8800/healthz; then echo "live now runs the tested image"; exit 0; fi
      sleep 1
    done
    echo "live did not come up; rolling back to the previous image" >&2
    podman tag localhost/app:prev localhost/app:live
    systemctl --user restart app
    exit 1 ;;
  *) echo "usage: deploy.sh test <branch> | deploy.sh live" >&2; exit 2 ;;
esac
