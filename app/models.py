"""Реестр всех ORM-моделей для Alembic.

Этот файл импортирует все модели, чтобы они зарегистрировались в Base.metadata.
Alembic через env.py импортирует только этот файл — так проще поддерживать.
"""

from app.modules.auth.models import RefreshToken, User
from app.modules.incidents.models import Incident
from app.modules.monitoring.models import CheckResult, Service
from app.modules.notifications.models import Notification, OutboxMessage

__all__ = [
    "CheckResult",
    "Incident",
    "Notification",
    "OutboxMessage",
    "RefreshToken",
    "Service",
    "User",
]
