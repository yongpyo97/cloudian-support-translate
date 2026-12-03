FROM python:3.12-slim AS codex
ARG TARGETARCH
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*
RUN set -eu; \
    case "${TARGETARCH:-$(dpkg --print-architecture)}" in \
      arm64) arch=aarch64; digest=a85c2cbc13783d191e1828c2474e86099a6d9350dddff42aa5fd88b6d07c39cc ;; \
      amd64) arch=x86_64; digest=9f2e6e3cc1979d74c262aab702db9c1140d3c7480594e7bc02955544ccd24619 ;; \
      *) exit 1 ;; \
    esac; \
    asset="codex-${arch}-unknown-linux-musl"; \
    curl --fail --silent --show-error --location --retry 3 -o /tmp/codex.tar.gz \
      "https://github.com/openai/codex/releases/download/rust-v0.173.0/${asset}.tar.gz"; \
    printf '%s  %s\n' "$digest" /tmp/codex.tar.gz | sha256sum --check; \
    tar -xzf /tmp/codex.tar.gz -C /tmp "$asset"; \
    install -m 0755 "/tmp/$asset" /usr/local/bin/codex

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 CODEX_HOME=/codex TZ=Asia/Seoul
WORKDIR /app
COPY requirements-linux.txt .
RUN pip install --no-cache-dir -r requirements-linux.txt \
    && groupadd -g 10001 mailbot && useradd -u 10001 -g 10001 -M mailbot \
    && install -d -m 0700 -o mailbot -g mailbot /data /codex \
    && install -d -m 0755 /run/secrets
COPY --from=codex /usr/local/bin/codex /usr/local/bin/codex
COPY src/ /app/
USER 10001:10001
EXPOSE 8080
CMD ["python", "-m", "mailbot_web"]
