# Черга недоставлених повідомлень — dead-letter queue (бонус 5)

## Налаштування

Terraform ([`terraform/queue.tf`](../terraform/queue.tf)):

```hcl
resource "aws_sqs_queue" "dlq" {
  name                      = "iot-lab3-measurements-dlq"
  message_retention_seconds = 1209600     # 14 діб на розбір
}

resource "aws_sqs_queue" "measurements" {
  visibility_timeout_seconds = var.queue_visibility_timeout   # за замовч. 360 с = 6 × таймаут обробника (60 с)
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn
    maxReceiveCount     = 3               # після 3 невдалих спроб — у DLQ
  })
}
```

Механіка: при кожній видачі повідомлення споживачу SQS збільшує лічильник `ApproximateReceiveCount`. Якщо обробник не видалив
повідомлення (бо воно в `batchItemFailures` або функція впала), воно знову стає видимим після `visibility timeout`. Коли лічильник
перевищує `maxReceiveCount`, SQS **сам** переносить повідомлення в DLQ. Інші повідомлення пачки не зачіпаються,
оскільки обробник повертає часткову відповідь (`ReportBatchItemFailures`).

Додатково: CloudWatch-аларм `iot-lab3-dlq-not-empty` спрацьовує, коли в DLQ є хоча б одне повідомлення
(листа на пошту можна отримувати, задавши `alarm_email` у `terraform.tfvars`).

## Демонстрація

Потрібен запущений емулятор (щоб показати, що **решта обробки не зупиняється**) — в окремому терміналі.

```bash
source scripts/env.sh
# термінал 1: потік даних
docker run --rm -e INGEST_URL -e API_KEY -e DURATION_SECONDS=600 iot-emulator
# термінал 2: журнал обробника в реальному часі
scripts/tail_logs.sh processor
# термінал 3: надіслати «отруйні» повідомлення
scripts/send_poison.sh
```

Скрипт надсилає два повідомлення:

1. **Через публічний API** — за схемою валідне, але фізично неможливе: вологість 250 %. Приймач відповідає `202`
   (він не обробляє дані), а обробник відхиляє його (`message_failed … outside the sensor range`).
2. **Напряму в чергу** — рядок, що не є JSON (імітація пошкодженого повідомлення від іншого продюсера).

У журналі обробника видно, що коректні повідомлення продовжують оброблятись (`processed`, `batch_done … failed=1`), а «погані»
повторюються. Повідомлення потрапляє в DLQ приблизно через `3 × visibility timeout` (за замовчуванням 3 × 360 с ≈ **18 хв**). Щоб показати це на захисті без очікування,
або надішліть «отруйні» повідомлення за 20 хв до демонстрації, або тимчасово прискоріть:
`terraform apply -var queue_visibility_timeout=60` (≈ 3–4 хв; мінімум — таймаут функції). Після цього вони з'являються в DLQ:

```bash
aws sqs get-queue-attributes --queue-url "$DLQ_URL" --attribute-names ApproximateNumberOfMessages
aws sqs receive-message --queue-url "$DLQ_URL" --max-number-of-messages 5 --attribute-names All \
    --visibility-timeout 0 --query 'Messages[].[MessageId,Body]' --output text
```

<!-- TODO (Ксенія): після запуску вставити сюди реальний вивід команд вище та скріншот черги DLQ з консолі AWS
     (SQS → iot-lab3-measurements-dlq → Messages available) і фрагмент журналу processor з message_failed. -->

## Хто і як розбирає DLQ

* **Хто:** відповідальний за систему (черговий інженер / власник пайплайну); сповіщення — аларм CloudWatch (+ email через SNS).
* **Що дивитись:** тіло повідомлення (`receive-message`), причину — у журналі `processor` за `message_id` (`event: message_failed`/`message_rejected`).
* **Класифікація і дії:**
  * **Дефект даних/датчика** (вологість 250 %, не-JSON) → повторна обробка безглузда; розібрати джерело, повідомлення видалити (`purge`/`delete-message`) або заархівувати.
  * **Дефект коду** (баг в обробнику) → виправити, розгорнути, **повернути повідомлення в основну чергу**:
    ```bash
    aws sqs start-message-move-task --source-arn "$DLQ_ARN" --destination-arn "$QUEUE_ARN"
    ```
  * **Тимчасова інфраструктурна проблема** (БД була недоступна довше за ретраї) → так само повернути в основну чергу.
* Повторна обробка безпечна, бо обробник **ідемпотентний** ([PROCESSING.md](PROCESSING.md)).
* DLQ зберігає повідомлення 14 діб — після цього вони безповоротно видаляються, тому аларм і реакція мають бути раніше.

## Нюанс дизайну

Фізично неможливе значення — «постійна» помилка, і три повтори тут не допомагають. Ми свідомо не вводимо окрему логіку «не повторювати»:
SQS-лічильник простіший і надійніший, а таке повідомлення швидко опиняється в DLQ. У промисловій системі постійні помилки
можна відправляти в DLQ одразу (власна публікація) і економити повтори.
