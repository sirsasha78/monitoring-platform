# ADR-0003: Outbox pattern для гарантии доставки уведомлений

**Status:** Accepted
**Date:** 2026-12-04
**Deciders:** [sirsasha]

## Context

При открытии/закрытии инцидента нужно отправить email. Наивный путь:
`process_check` коммитит `Incident` в БД, потом публикует событие в
RabbitMQ. Если процесс упадёт **между** commit и publish — инцидент в БД,
событие не опубликовано, email не уйдёт. Пользователь не узнает о сбое.

Обратная проблема: если публиковать **до** commit, а commit упадёт —
событие в RMQ есть, инцидента нет. Consumer попытается отправить email
для несуществующего инцидента.

## Decision

Используем **outbox pattern**. В той же транзакции, что `Incident`,
пишем строку в `outbox_messages` (`event_type`, `payload`,
`deduplication_key`). Отдельный `outbox_publisher` worker читает
неопубликованные строки, публикует в RabbitMQ, помечает
`published_at`. Если publisher упадёт — строка останется
неопубликованной, следующий цикл повторит.

`deduplication_key` (`f"{event_type}:{incident_id}"`) с UNIQUE
защищает от дублей при retry на уровне БД. Consumer идемпотентен:
перед отправкой email проверяет, нет ли уже `Notification(SENT)`
для этого `incident_id` + канала.

## Alternatives

1. **Прямая публикация в RMQ из `process_check`.**
   Отвергнуто: при падении между `commit` и `publish` событие
   теряется. Это классическая проблема dual-write.

2. **Публикация до `commit` (commit — после).**
   Отвергнуто: если `commit` упадёт, consumer получит событие для
   несуществующего инцидента. Нужна компенсация (отправка «отмена»),
   что усложняет логику и не решает все edge cases.

3. **Two-phase commit (2PC) между БД и RMQ.**
   Отвергнуто: RabbitMQ не поддерживает XA/2PC. Даже если бы
   поддерживал — 2PC дорогой и хрупкий, для пет-проекта overkill.

4. **Redis Streams / Kafka вместо outbox.**
   Отвергнуто: не решает dual-write (та же проблема «записать в БД
   и в очередь»). Outbox — стандартное решение.

## Consequences

**Positive:**
- At-least-once гарантия: событие не теряется при падении publisher'а.
- Атомарность: incident + outbox-запись в одной транзакции.
- Retry бесплатно: publisher сам повторит на следующем цикле.
- Идемпотентность consumer'а защищает от дублей.

**Negative:**
- +1 таблица (`outbox_messages`), +1 воркер (publisher).
- At-least-once, не exactly-once: возможны дубли → обязательна
  идемпотентность consumer'а.
- Retention: старые `published` строки нужно чистить (TODO).

**Triggers to revisit:**
- Если понадобится exactly-once — перейти на Kafka + idempotent
  producer / transactional outbox.