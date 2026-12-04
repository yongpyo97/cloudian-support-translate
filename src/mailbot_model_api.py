"""OpenAI-compatible model transport for the Linux web service."""

import http.client
import json
import re
from contextlib import closing
from dataclasses import dataclass, field
from urllib.parse import urlsplit


API_CONNECTION = "model-api"
MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}")


def api_base_url(value):
    value = value.strip().rstrip("/")
    if len(value) > 500 or not re.fullmatch(r"https://[A-Za-z0-9.-]+(?::[0-9]{1,5})?(?:/[A-Za-z0-9._~-]+)*", value):
        raise ValueError("API 기본 URL을 HTTPS 주소로 입력하세요.")
    endpoint = urlsplit(value)
    try:
        port = endpoint.port
    except ValueError:
        raise ValueError("API 기본 URL의 포트를 확인하세요.") from None
    if port == 0 or any(part in {".", ".."} for part in endpoint.path.split("/")):
        raise ValueError("API 기본 URL을 확인하세요.")
    if endpoint.path.endswith("/chat/completions"):
        raise ValueError("API 기본 URL만 입력하세요. 예: https://api.openai.com/v1")
    return value


def api_models(receive, reply):
    if not MODEL_ID.fullmatch(receive) or not MODEL_ID.fullmatch(reply):
        raise ValueError("API의 수신 모델과 회신 모델 ID를 모두 입력하세요.")
    return receive, reply


@dataclass(frozen=True)
class ModelAPI:
    base_url: str
    key: str = field(repr=False)

    def request(self, path, *, payload=None):
        endpoint = urlsplit(self.base_url)
        headers = {"Accept": "application/json", "Authorization": "Bearer " + self.key}
        body = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(payload).encode()
        try:
            with closing(http.client.HTTPSConnection(endpoint.hostname, endpoint.port,
                                                      timeout=15 if payload is None else 90)) as connection:
                connection.request("GET" if body is None else "POST", endpoint.path + path, body, headers)
                response = connection.getresponse()
                if response.status != 200:
                    raise RuntimeError(f"모델 API 요청 실패 (HTTP {response.status})")
                data = response.read(2_000_001)
            if len(data) > 2_000_000:
                raise RuntimeError("모델 API 응답이 너무 큽니다.")
            return json.loads(data)
        except (OSError, http.client.HTTPException, ValueError) as error:
            raise RuntimeError("모델 API에 연결하지 못했거나 응답을 읽을 수 없습니다.") from error

    def models(self):
        result = self.request("/models")
        data = result.get("data") if isinstance(result, dict) else None
        if not isinstance(data, list):
            raise RuntimeError("모델 API가 목록을 반환하지 않았습니다.")
        return sorted({item["id"] for item in data if isinstance(item, dict)
                       and isinstance(item.get("id"), str) and MODEL_ID.fullmatch(item["id"])})

    def complete(self, prompt, model, schema):
        if schema is not None:
            prompt = "Return only a JSON object matching this schema:\n" + json.dumps(schema) + "\n\n" + prompt
        result = self.request("/chat/completions", payload={
            "model": model, "messages": [{"role": "user", "content": prompt}],
        })
        try:
            message = result["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            message = None
        if not isinstance(message, str) or not message.strip():
            raise RuntimeError("모델 API가 번역문을 반환하지 않았습니다.")
        message = message.strip()
        if schema is not None:
            fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", message, re.DOTALL | re.IGNORECASE)
            if fenced:
                return fenced[1]
        return message
