import asyncio
import logging
import signal
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path

import resend
from aio_pika import ExchangeType, connect_robust
from aio_pika.abc import AbstractIncomingMessage
from jinja2 import Environment, FileSystemLoader, select_autoescape
from redis.asyncio import Redis
from redis.asyncio.lock import Lock
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import SessionLocal
from app.models import *  # noqa: F403
from app.modules.incidents.repository import IncidentRepository
from app.modules.notifications.enums import NotificationChannel, NotificationStatus
from app.modules.notifications.models import Notification
from app.modules.notifications.schemas import IncidentEventPayload

logger = logging.getLogger(__name__)

_running = True


async def _renew_lock(lock: Lock, ttl: int) -> None:
    """Продлевает Redis lock каждые ttl/3 секунд. При потере lock — останавливает воркер."""

    global _running
    interval = max(1, ttl // 3)
    while True:
        await asyncio.sleep(interval)
        try:
            await lock.extend(ttl, replace_ttl=True)
            logger.debug("Lock TTL продлён на %s сек", ttl)
        except Exception as e:
            logger.error("Не удалось продлить блокировку: %s. Останавливаю воркер.", e)
            _running = False
            return


def _handle_signal(signum: int, _frame: object) -> None:
    """Вызывается, когда ОС шлёт SIGTERM/SIGINT."""

    global _running
    logger.info("Получен сигнал %s, корректное завершение работы...", signum)
    _running = False


_template_dir = Path(__file__).parent.parent / "modules/notifications/templates"
jinja_env = Environment(
    loader=FileSystemLoader(_template_dir), autoescape=select_autoescape(["html"])
)


async def send_incident_email(
    session: AsyncSession, payload: IncidentEventPayload, event_type: str
) -> None:
    """Отправляет email-уведомление об инциденте через Resend."""

    repo = IncidentRepository(session)
    incident = await repo.get_with_relations(payload.incident_id)

    if incident is None:
        logger.warning("Инцидент incident_id=%s не найден, пропускаю", payload.incident_id)
        return

    user = incident.service.user
    service = incident.service

    if not user.notify_via_email:
        logger.info("Email-уведомления отключены для user_id=%s, пропускаю", user.id)
        return

    stmt = select(Notification).where(
        Notification.incident_id == incident.id,
        Notification.channel == NotificationChannel.EMAIL,
        Notification.status == NotificationStatus.SENT,
    )
    existing = await session.scalar(stmt)

    if existing is not None:
        logger.info(
            "Уведомление уже отправлено для incident_id=%s (notification_id=%s), пропускаю",
            incident.id,
            existing.id,
        )
        return

    notification = Notification(
        incident_id=incident.id,
        channel=NotificationChannel.EMAIL,
        status=NotificationStatus.PENDING,
    )
    session.add(notification)
    await session.commit()

    try:
        template_name = (
            "incident_opened.html"
            if event_type == "incident.opened"
            else "incident_resolved.html"
        )
        html = jinja_env.get_template(template_name).render(incident=incident, service=service)
        action = "недоступен" if event_type == "incident.opened" else "восстановлен"
        subject = f"[Monitoring] {service.name}: {action}"

        params: resend.Emails.SendParams = {
            "from": settings.email_from,
            "to": [user.email],
            "subject": subject,
            "html": html,
        }
        await asyncio.to_thread(resend.Emails.send, params)

        notification.status = NotificationStatus.SENT
        now = datetime.now(UTC)
        notification.sent_at = now
        incident.last_notified_at = now
        incident.message_count += 1
        await session.commit()
    except Exception as e:
        notification.status = NotificationStatus.FAILED
        notification.error_message = str(e)[:500]
        await session.commit()
        raise


async def on_message(message: AbstractIncomingMessage) -> None:
    """Обрабатывает сообщение из RMQ: парсит payload, отправляет email, ack."""

    try:
        event_type = message.routing_key
        if event_type is None:
            logger.warning("Сообщение без routing_key, пропускаю")
            return

        payload = IncidentEventPayload.model_validate_json(message.body)
        async with SessionLocal() as session:
            await send_incident_email(session, payload, event_type)
    except Exception:
        logger.exception("Ошибка обработки сообщения из RMQ")
    finally:
        await message.ack()


async def main() -> None:
    """Точка входа для notification worker."""

    global _running
    _running = True
    resend.api_key = settings.resend_api_key

    logging.basicConfig(
        level=settings.log_level, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )
    logging.getLogger("aio_pika").setLevel(logging.WARNING)
    logging.getLogger("aiormq").setLevel(logging.WARNING)
    logging.getLogger("redis.asyncio.connection").setLevel(logging.WARNING)

    loop = asyncio.get_running_loop()
    loop.add_signal_handler(signal.SIGTERM, _handle_signal, signal.SIGTERM, None)
    loop.add_signal_handler(signal.SIGINT, _handle_signal, signal.SIGINT, None)
    logger.info("Notification worker запускается...")

    async with Redis.from_url(url=settings.redis_url) as redis:
        lock = redis.lock("notification_worker:lock", timeout=settings.worker_lock_ttl)
        acquired = await lock.acquire(blocking=False)

        if not acquired:
            logger.info("Блокировка занята другим notification worker'ом, выхожу")
            return

        renew_task = asyncio.create_task(_renew_lock(lock, settings.worker_lock_ttl))
        logger.info("Блокировка получена, начинаю цикл обработки сообщений")
        try:
            connection = await connect_robust(settings.rabbitmq_url)

            async with connection:
                channel = await connection.channel()
                await channel.set_qos(prefetch_count=1)
                exchange = await channel.declare_exchange(
                    settings.rabbitmq_exchange, ExchangeType.TOPIC, durable=True
                )
                queue = await channel.declare_queue(settings.notification_queue, durable=True)
                await queue.bind(exchange, routing_key="incident.*")
                logger.info(
                    "Consumer запущен: queue=%s, exchange=%s, routing_key=incident.*",
                    settings.notification_queue,
                    settings.rabbitmq_exchange,
                )

                while _running:
                    message = await queue.get(fail=False, timeout=5)
                    if message is None:
                        continue
                    await on_message(message)
        finally:
            renew_task.cancel()
            with suppress(asyncio.CancelledError):
                await renew_task
            try:
                await lock.release()
            except Exception as e:
                logger.warning("Не удалось освободить блокировку: %s", e)

    logger.info("Notification worker корректно завершил работу")


if __name__ == "__main__":
    asyncio.run(main())
