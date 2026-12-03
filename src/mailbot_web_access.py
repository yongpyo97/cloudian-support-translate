"""Verify Cloudflare Access application tokens before serving the console."""

import re

import jwt


class CloudflareAccess:
    def __init__(self, team, audience):
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", team) or not re.fullmatch(r"[a-f0-9]{64}", audience):
            raise ValueError("MAILBOT_CF_ACCESS_TEAM과 MAILBOT_CF_ACCESS_AUD를 확인하세요.")
        self.issuer = f"https://{team}.cloudflareaccess.com"
        self.audience = audience
        self.keys = jwt.PyJWKClient(f"{self.issuer}/cdn-cgi/access/certs", timeout=5)

    def identity(self, token):
        if not token:
            return None
        try:
            key = self.keys.get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token, key.key, algorithms=["RS256"], issuer=self.issuer, audience=self.audience,
                options={"require": ["iss", "aud", "exp", "iat", "sub", "email"]},
            )
        except jwt.PyJWTError:
            return None
        if not isinstance(claims["email"], str) or not claims["email"] or not claims["sub"]:
            return None
        return claims["sub"]
