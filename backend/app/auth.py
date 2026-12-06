"""Tożsamość żądania (PoC): rola i login z nagłówków, tokeny z env.

  X-Role: operator | agent      X-Token: <token roli>      X-Operator: <login operatora>
  BHL_OPERATOR_TOKEN, BHL_AGENT_TOKEN  - gdy żaden nie jest ustawiony: tryb deweloperski (dotychczasowe zachowanie,
  wartości approved_by/source/actor z ciała żądania są przyjmowane jak dotąd).

Gdy którykolwiek token jest ustawiony (tryb zabezpieczony):
  - zgoda człowieka (approved_by) jest ważna tylko z tokenem operatora; wartość ustawia serwer z X-Operator,
  - source="operator" w PATCH tylko z tokenem operatora, pozostali dostają source="ai" (próba operator = 403),
  - actor/author wyprowadza serwer z tokenu (pole z ciała jest ignorowane),
  - zły token lub nieznana rola = 401; brak nagłówków = rola 'anonymous' (bez uprawnień operatora).
Ograniczenie PoC: tokeny są współdzielone, bez wygasania i bez podpisu; wystarczy do rozdzielenia ról na demo."""
import hmac, os
from dataclasses import dataclass
from typing import Optional
from fastapi import HTTPException, Request


@dataclass(frozen=True)
class Principal:
    role: str                       # operator | agent | anonymous | dev
    login: Optional[str] = None     # login operatora (X-Operator)

    @property
    def dev(self):
        return self.role == "dev"

    @property
    def is_operator(self):
        return self.role == "operator"

    def actor(self, body_actor):
        """Kto jest sprawcą w audycie: w trybie dev wartość z ciała, w zabezpieczonym ustala serwer."""
        if self.dev:
            return body_actor
        return {"operator": self.login or "operator", "agent": "agent"}.get(self.role, "anonymous")

    def approver(self, body_approved_by):
        """Zgoda człowieka: dev = z ciała; zabezpieczony = tylko operator (login z X-Operator), inaczej None."""
        if self.dev:
            return body_approved_by
        return (self.login or "operator") if self.is_operator else None

    def source(self, requested):
        """Źródło pola: operator tylko dla operatora. Zwraca (source, odrzucone)."""
        if self.dev:
            return requested, False
        if requested == "operator" and not self.is_operator:
            return "ai", True
        return ("operator" if self.is_operator and requested == "operator" else "ai"), False


def _tokens():
    return {"operator": os.environ.get("BHL_OPERATOR_TOKEN") or None, "agent": os.environ.get("BHL_AGENT_TOKEN") or None}


def resolve(headers) -> Principal:
    tokens = _tokens()
    if not any(tokens.values()):
        return Principal("dev")
    role, token = (headers.get("x-role") or "").lower(), headers.get("x-token")
    if not role and not token:
        return Principal("anonymous")
    expected = tokens.get(role)
    if role not in tokens or not expected or not token or not hmac.compare_digest(token, expected):
        raise HTTPException(401, "zły token lub nieznana rola")
    return Principal(role, (headers.get("x-operator") or "").strip() or None if role == "operator" else None)


def principal(request: Request) -> Principal:
    """Zależność FastAPI."""
    return resolve(request.headers)
