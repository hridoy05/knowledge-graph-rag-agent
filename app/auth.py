from __future__ import annotations

from dataclasses import dataclass

from fastapi import Request


@dataclass(frozen=True)
class Principal:
    id: str


class UploadPolicy:
    def can_upload(self, principal: Principal) -> bool:
        return True


def get_principal(request: Request) -> Principal:
    settings = request.app.state.settings
    return Principal(id=settings.local_owner_id)


def get_upload_policy() -> UploadPolicy:
    return UploadPolicy()
