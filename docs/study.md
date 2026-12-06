# 번역 서비스 학습 노트

Cloudian Support Translate가 어떻게 만들어지고 운영되는지 정리한 문서입니다. 같은 내용을 웹에서 보려면 https://translate.soultreelee.com/study (Access 로그인 필요), 서버 전체 구성은 https://soultreelee.com 에 있습니다.

## 구성도
Cloudian 지원 메일을 한국어로 번역해 Telegram으로 알리고, Telegram에서 쓴 답장을 영어 메일로 바꿔 보냅니다. 위쪽은 들어오는 메일, 아래쪽은 나가는 회신입니다.

```mermaid
flowchart LR
  M[IMAP 메일함<br/>Cloudian 지원 메일] -->|새 메일| P
  A[관리자 브라우저] -->|Access 로그인 + 터널| W
  subgraph C[컨테이너 systemd-cloudian-support-translate]
    P[메일 확인<br/>mailbot_polling · imap] --> X[Codex 번역<br/>mailbot_codex]
    W[관리 화면 :8080<br/>mailbot_web] -->|설정 저장| S[(설정 · 처리 기록<br/>/data · /codex · secrets)]
    R[회신 초안<br/>mailbot_reply · Codex] --> O[발송 + 사본 저장]
  end
  X -->|원문 + 번역| T[Telegram]
  T -->|답장으로 본문 입력| R
  O -->|확인 후 발송| SM[SMTP 서버]
```
번역과 회신 초안은 컨테이너 안의 Codex CLI가 만듭니다. Codex 로그인 정보는 `/codex` 볼륨에 남아 재시작해도 다시 로그인하지 않습니다.

| 항목 | 내용 |
|---|---|
| 기술 | Python · Codex CLI |
| 이미지 | GHCR · ARM64/AMD64 |
| 로그인 | Cloudflare Access |

## 배포 흐름
```mermaid
flowchart LR
  A[linux-v* 태그 푸시] --> B[GitHub Actions<br/>테스트 · 빌드] --> C[GHCR에 이미지] --> D[Quadlet Image=<br/>태그 바꿔 커밋] --> E[서버 deploy.sh<br/>백업 · 교체] --> F{/healthz ok?}
  F -->|예| G[완료]
  F -->|아니오| H[previous.container로]
```
이 서비스만 서버에서 빌드하지 않습니다. GitHub Actions가 테스트한 이미지를 GHCR에 올리고, 서버는 Quadlet 파일에 적힌 태그를 받아 씁니다.

## 코드 구조
| 경로 | 하는 일 |
|---|---|
| `src/mailbot_web*.py` | 리눅스판 관리 화면, Access 검증, Codex 연결 |
| `src/mailbot_polling.py` · `imap` | 메일함을 주기적으로 확인 |
| `src/mailbot_message.py` | 메일 원문 해석, 중복 판정 |
| `src/mailbot_codex.py` | Codex로 번역 |
| `src/mailbot_reply.py` | 회신 초안 만들기와 SMTP 발송 |
| `src/mailbot_telegram.py` · `notifications` | Telegram 알림과 버튼 처리 |
| `src/mailbot_state.py` · `settings` | 처리 기록과 설정 저장 |
| `src/mailbot_gui*.py` · `windows` | Windows 앱 화면(서버판에서는 안 씀) |
| `src/static/study.html` | 이 학습 노트의 웹 버전 |
| `Dockerfile` · `compose.yaml` | 리눅스 이미지, Docker Compose 설치용 |
| `.github/workflows` | 이미지 빌드·검증·태그 발행 |
| `deploy/` · `deploy.sh` | OCI 서버용 Quadlet 파일과 배포 스크립트 |

## 운영 설명서
새 버전 배포:
1. `linux-v*` 태그를 푸시해 GitHub Actions가 이미지를 만들게 합니다.
2. `deploy/cloudian-support-translate.container`의 `Image=` 태그를 바꿔 커밋합니다.
3. 서버에서 배포합니다.
```sh
cd ~/projects/cloudian-support-translate && git pull --ff-only && ./deploy.sh
```
상태 확인:
```sh
curl -s http://127.0.0.1:18084/healthz
podman logs --tail 50 systemd-cloudian-support-translate
```
되돌리기:
```sh
cp ~/.local/share/cloudian-support-translate/backups/previous.container ~/.config/containers/systemd/cloudian-support-translate.container
systemctl --user daemon-reload && systemctl --user restart cloudian-support-translate
```
데이터 백업은 같은 폴더의 `*.tgz`(최근 5개)입니다. 파일 주인이 컨테이너 사용자라 풀 때는 `podman unshare tar`를 씁니다.

## 공부 포인트
- **CI에서 빌드, 서버는 받기만**: 서버의 CPU를 쓰지 않고, 서버에 빌드 도구가 없어도 됩니다. 대신 이미지 태그가 무엇을 가리키는지가 중요해집니다.
- **멀티 아키텍처 이미지**: 같은 태그 아래 ARM64와 AMD64 이미지가 함께 있어서, 서버 종류에 맞는 것을 Podman이 골라 받습니다.
- **graceful stop**: `StopTimeout=210`은 메일을 처리하던 중에 끊지 않도록, 끝날 때까지 최대 210초 기다리는 설정입니다.
- **`[skip ci]`**: 문서만 바꾼 커밋은 메시지에 `[skip ci]`를 넣어 이미지가 다시 빌드되지 않게 했습니다.

<details><summary>릴리즈 태그를 <code>linux-v1.0.12.11</code>이 아니라 <code>v1.0.12-linux.11</code>로 지은 이유는?</summary>

워크플로가 `linux-v*` 태그 푸시를 감지하면 이미지를 새로 빌드해 같은 이름으로 올립니다. 이미 검증된 이미지를 덮어쓰지 않으려고 다른 형식을 썼습니다.
</details>

<details><summary>Quadlet에서 이미지를 digest 대신 태그로 고정해도 괜찮은 이유는?</summary>

`linux-v*` 태그는 검증 워크플로만 만들고 다시 쓰지 않는다는 약속으로 운영합니다. 태그가 읽기 쉽고, 저장소에서 어떤 버전이 돌고 있는지 바로 보입니다. 더 엄격하게 하려면 digest로 고정합니다.
</details>
