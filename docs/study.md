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
| 테스트 | 배포 때 실행 |
| 로그인 | Cloudflare Access |

## 배포 흐름
```mermaid
flowchart LR
  A[GitHub 푸시] --> B[서버 git pull] --> C[빌드<br/>candidate] --> D{테스트<br/>통과?}
  D -->|아니오| X[멈춤 · 서비스 그대로]
  D -->|예| E[멈추고 백업] --> F[교체<br/>latest · previous] --> G{3분 안에<br/>/healthz ok?}
  G -->|예| OK[완료]
  G -->|아니오| H[previous로]
```
다른 서비스처럼 서버에서 소스로 빌드하고, 테스트를 통과해야만 교체합니다. GitHub에 있는 코드와 서버에서 돌고 있는 코드가 늘 같습니다. GitHub Actions는 다른 서버에 설치할 사람을 위한 GHCR 이미지를 따로 만듭니다.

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
| `src/static/guide.html` · `guide.css` · `guide.js` | 사용법 페이지(`/guide`). 움직이는 예시와 PC·휴대폰용 설명 |
| `Dockerfile` · `compose.yaml` | 리눅스 이미지, Docker Compose 설치용 |
| `tests/` | unittest. 배포 때 새 이미지 안에서 실행 |
| `.github/workflows` | 배포판(GHCR) 이미지 빌드·검증 |
| `deploy/` · `deploy.sh` | OCI 서버용 Quadlet 파일과 배포 스크립트 |

## 운영 설명서
배포:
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
podman tag localhost/cloudian-support-translate:previous localhost/cloudian-support-translate:latest
systemctl --user restart cloudian-support-translate
```
데이터 백업은 같은 폴더의 `*.tgz`(최근 5개)입니다. 파일 주인이 컨테이너 사용자라 풀 때는 `podman unshare tar`를 씁니다.

## 공부 포인트
- **서버에서 빌드하기로 바꾼 이유**: 예전에는 GitHub Actions가 만든 이미지를 받아 썼습니다. 그러려면 태그를 올리고, 빌드를 기다리고, Quadlet의 태그를 바꾸는 커밋을 한 번 더 해야 했습니다. 지금은 `git pull && ./deploy.sh` 하나로 끝나고, 다른 서비스와 방법이 같습니다.
- **멀티 아키텍처 이미지**: 같은 태그 아래 ARM64와 AMD64 이미지가 함께 있어서, 서버 종류에 맞는 것을 Podman이 골라 받습니다.
- **graceful stop**: `StopTimeout=210`은 메일을 처리하던 중에 끊지 않도록, 끝날 때까지 최대 210초 기다리는 설정입니다.
- **테스트를 이미지 밖에서 넣기**: `tests/`는 운영 이미지에 넣지 않고, 테스트할 때만 `-v`로 붙여 새 이미지 안에서 실행합니다.

<details><summary>릴리즈 태그를 <code>linux-v1.0.12.11</code>이 아니라 <code>v1.0.12-linux.11</code>로 지은 이유는?</summary>

워크플로가 `linux-v*` 태그 푸시를 감지하면 이미지를 새로 빌드해 같은 이름으로 올립니다. 이미 검증된 이미지를 덮어쓰지 않으려고 다른 형식을 썼습니다.
</details>

<details><summary>처음 바꿀 때 previous에는 무엇이 들어갔을까요?</summary>

`deploy.sh`는 지금 설치된 Quadlet의 `Image=`를 읽어 그 이미지를 previous로 남깁니다. 그래서 첫 배포 때는 GHCR에서 받아 쓰던 `linux-v1.0.12.13` 이미지가 previous가 됐습니다.
</details>
