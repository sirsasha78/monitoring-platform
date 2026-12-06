# ADR-0004: Heartbeat для Redis lock в воркерах

**Status:** Accepted
**Date:** 2026-12-04
**Deciders:** [sirsasha]

## Context

Scheduler, outbox_publisher и notification_worker запускаются по одному
инстансу (защита через Redis lock). Lock берётся с TTL=60 и должен
освобождаться при graceful shutdown через `lock.release()` в `finally`.

Проблема: воркер работает **часами**, а TTL=60 секунд. Через минуту
после старта Redis автоматически удаляет ключ. Воркер продолжает
работать **без lock'а**. Если в этот момент запустится второй
экземпляр — он возьмёт «свободный» lock и будет работать параллельно.
Дубли проверок / публикаций / email'ов. При остановке первого воркера
`lock.release()` бросает `LockNotOwnedError` (ключ уже чужой или удалён).

## Decision

Каждый воркер после `lock.acquire()` запускает background task
`_renew_lock(lock, ttl)`: каждые `ttl // 3` секунд вызывает
`lock.extend(ttl, replace_ttl=True)`. `replace_ttl=True` держит TTL
константным (60), не накапливает. При `LockError` (lock потерян —
например, Redis рестартовал или кто-то удалил ключ) — лог ERROR и
`_running = False`: воркер завершается fail-fast, не работает без lock'а.

В `finally` порядок: `renew_task.cancel()` → `await renew_task`
(дождаться фактического завершения) → `lock.release()`. Отмена до
release — иначе renewal может продлить уже освобождённый lock.

## Alternatives

1. **TTL = 1 час (большой).**
   Отвергнуто: если воркер упадёт (`kill -9`), второй экземпляр ждёт
   час. При деплое — простой в час. Неприемлемо.

2. **Lock без TTL.**
   Отвергнуто: deadlock при падении без release. Redis не знает, что
   клиент умер.

3. **Single-instance без lock'а.**
   Отложено как YAGNI: сейчас один контейнер. Но при горизонтальном
   масштабировании или случайном `docker compose up --scale scheduler=2`
   — дубли. Lock с heartbeat — страховка.

4. **Postgres advisory lock (вместо Redis).**
   Отвергнуто ранее в пользу Redis: Redis уже в инфраструктуре,
   auto-release при disconnect, единый инструмент для кэша/лимитов.

## Consequences

**Positive:**
- Lock живёт весь срок работы воркера, не истекает.
- При падении — второй экземпляр стартует через ≤TTL (60 сек).
- Fail-fast при потере lock'а — воркер не работает «вслепую».

**Negative:**
- +1 background task на воркер.
- При shutdown — задержка до `ttl/3` (мгновенно через cancel, но
  нужно `await` для чистого завершения).
- 3 копии `_renew_lock` (scheduler, publisher, notification_worker) —
  TODO: вынести в shared helper.

**Triggers to revisit:**
- 4-й воркер → вынести `_renew_lock` в `app/workers/lock_heartbeat.py`.