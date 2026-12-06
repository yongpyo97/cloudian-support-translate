# Cloudian Support Translate

Cloudian 지원 메일을 한국어로 번역해 Telegram으로 알려주는 서비스입니다. SMTP를 설정하면 Telegram에서 회신 초안을 확인한 뒤 바로 이메일로 보낼 수 있습니다. 번역과 회신 초안은 Codex로 만듭니다.

## 두 가지 판
| 판 | 쓰는 곳 | 받는 곳 |
|---|---|---|
| **리눅스 서버판** | 웹 관리 화면, Docker/Podman 서버 | `ghcr.io/yongpyo97/cloudian-support-translate:linux-v*` |
| **Windows 앱** | Windows x64 PC, 트레이에서 실행 | [v1.0.12 ZIP](https://github.com/yongpyo97/cloudian-support-translate/releases/tag/v1.0.12) |

## 주요 기능
- **메일 번역 알림**: IMAP 메일함의 새 Cloudian 메일을 번역해 Telegram으로 보냅니다. 제목과 수신 시각을 먼저 보여주고, 원문과 번역은 펼쳐서 봅니다. 긴 메일은 TXT 파일로 받습니다.
- **Telegram에서 회신**: 알림에 답장으로 한국어 본문을 쓰면, 다듬은 한국어·보낼 영어·한국어 역번역을 보여줍니다. 확인하고 [메일 보내기]를 누르면 SMTP로 보내고 보낸 편지함에 사본을 저장합니다.
- **중복 정리**: 같은 Cloudian 답변이 여러 번 와도 알림은 한 번만 보냅니다.
- **그룹 사용**: 그룹 채팅에서 허용한 팀원만 회신 초안을 만들고 보낼 수 있습니다.
- **UID 조회·재번역**: 받은 메일을 찾아 다시 번역해 보낼 수 있습니다.

## 운영 서버 (OCI)
- 주소: https://translate.soultreelee.com (Cloudflare Access 로그인)
- Podman Quadlet 서비스 `cloudian-support-translate`. 설정 파일은 [`deploy/`](deploy)에 있습니다.
- 데이터: 서버의 `~/.local/share/cloudian-support-translate` (`state`, `codex`, `secrets`). `state`는 매일 OCI Object Storage로 백업됩니다.

배포:
```sh
cd ~/projects/cloudian-support-translate && git pull --ff-only && ./deploy.sh
```
- `deploy.sh`는 서버에서 소스로 이미지를 빌드하고, 그 안에서 `tests/`를 돌립니다. 테스트가 실패하면 서비스는 그대로 둡니다.
- 통과하면 서비스를 멈추고 데이터를 백업(최근 5개)한 뒤 교체합니다. 3분 안에 `/healthz`가 `ok`가 아니면 직전 이미지로 되돌립니다.
- 직접 되돌리기: `podman tag localhost/cloudian-support-translate:previous localhost/cloudian-support-translate:latest && systemctl --user restart cloudian-support-translate`

## 이미지 빌드와 릴리스
다른 서버에 Docker로 설치할 때 쓰는 GHCR 이미지입니다. 운영 서버(OCI)는 이 이미지를 쓰지 않고 직접 빌드합니다.
- `main`에 푸시하면 GitHub Actions가 이미지를 테스트하고 `linux-preview` 태그로 올립니다.
- `linux-v*` 태그를 푸시하면 그 이름으로 정식 이미지를 올립니다.
- ARM64와 AMD64 이미지를 함께 만듭니다.

## 문서
- [학습 노트: 구성도와 운영 방법](docs/study.md) (웹: https://translate.soultreelee.com/study)
- 사용법: https://translate.soultreelee.com/guide (메일 계정 연결부터 텔레그램 회신까지 움직이는 예시로 설명, PC·휴대폰 설명이 따로 나옵니다)
- [Windows 앱 사용법](docs/windows.md)
- [리눅스 서버 설치와 Windows에서 옮기기](docs/linux-docker.md)
- [Windows와 웹 기능 대응표](docs/windows-web-migration.md)
- [소스에서 빌드하기](BUILD.md)
