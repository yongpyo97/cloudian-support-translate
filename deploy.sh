#!/bin/sh
# OCI 서버에서 실행: 소스로 이미지를 빌드하고 테스트를 통과하면 서비스를 교체한다. 먼저 git pull.
set -eu
umask 077  # 백업에 비밀 파일이 들어간다
cd "$(dirname "$0")"
unit=cloudian-support-translate
repo=localhost/$unit
installed=$HOME/.config/containers/systemd/$unit.container
data=$HOME/.local/share/$unit

# candidate 태그로 빌드하고 테스트를 통과해야만 latest로 올린다. 실패하면 여기서 멈추고 서비스는 그대로.
podman build -t $repo:candidate .
podman run --rm -e PYTHONPATH=/app -v "$PWD/tests:/tests:ro,Z" $repo:candidate python -m unittest discover -q -s /tests
podman run --rm $repo:candidate codex --version >/dev/null

# docs/linux-docker.md 안내대로 멈춘 상태에서 state·codex·secrets를 백업한다 (최근 5개 보관).
systemctl --user stop $unit
trap "systemctl --user start $unit" EXIT  # 중간에 실패해도 서비스가 꺼진 채로 남지 않게
install -d -m 700 "$data/backups"
podman unshare tar -C "$data" -czf "$data/backups/$(date -u +%Y%m%dT%H%M%SZ).tgz" state codex secrets
ls -1t "$data"/backups/*.tgz | tail -n +6 | xargs -r rm -f

# 지금 돌던 이미지를 previous로 남기고 새 이미지를 latest로.
podman tag "$(sed -n 's/^Image=//p' "$installed")" $repo:previous
podman tag $repo:candidate $repo:latest
podman rmi $repo:candidate >/dev/null
cp "$installed" "$data/backups/previous.container"
cp deploy/$unit.container "$installed"
systemctl --user daemon-reload
systemctl --user start $unit

# 3분 안에 /healthz가 ok가 아니면 직전 이미지와 설정으로 되돌린다.
i=0
until [ "$(curl -fs http://127.0.0.1:18084/healthz || true)" = ok ]; do
  i=$((i + 1))
  if [ "$i" -ge 90 ]; then
    echo "새 버전이 응답하지 않아 직전 버전으로 되돌립니다." >&2
    podman logs --tail 30 systemd-$unit >&2 || true
    podman tag $repo:previous $repo:latest
    cp "$data/backups/previous.container" "$installed"
    systemctl --user daemon-reload
    systemctl --user restart $unit
    exit 1
  fi
  sleep 2
done
podman image prune -f >/dev/null  # 이름 없는 옛 빌드 층 정리
echo "배포 완료: $(git describe --tags --always)"
