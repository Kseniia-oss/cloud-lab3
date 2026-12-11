# Лабораторна робота 3 — Опрацювання даних з IoT-сенсорів (serverless, AWS)

**Виконала:** Штогрин Ксенія, група ІР-33

Конвеєр обробки подій: емулятор датчиків → REST (API Gateway) → черга (SQS) → serverless-функції (Lambda) →
бази даних (Aurora PostgreSQL + DynamoDB) → REST-запит історії. Для камер — завантаження знімків напряму в S3
за підписаним URL. Постійно запущених контейнерів немає: усі обчислення виконують функції, що запускаються подіями.

> **Публічна адреса приймача:** `https://<api-id>.execute-api.eu-north-1.amazonaws.com/measurements`
> *(актуальна адреса — вивід `terraform output ingest_url`; ключ доступу — `terraform output -raw api_key`, у репозиторії його немає)*

## Архітектура коротко

```mermaid
flowchart LR
    E["Емулятор датчиків<br/>(emulator/, Docker)"] -->|"POST /measurements<br/>x-api-key"| GW["API Gateway<br/>HTTP API"]
    GW --> ING["λ ingest<br/>перевірка ключа + валідація"]
    ING -->|SendMessage| Q[("SQS<br/>measurements")]
    Q -->|"пачки до 10"| PRC["λ processor<br/>диспетчер за sensor_type"]
    Q -. "після 3 невдач" .-> DLQ[("SQS DLQ")]
    PRC --> SQL[("Aurora PostgreSQL<br/>через Data API")]
    PRC --> NOSQL[("DynamoDB<br/>сирі дані")]
    PRC -->|"HeadObject (камера)"| S3[("S3<br/>знімки")]
    E -->|"POST /uploads/presign"| GW
    GW --> PRE["λ presign"]
    E -. "PUT за підписаним URL" .-> S3
    CL["Клієнт"] -->|"GET /sensors/{id}/history"| GW
    GW --> HIS["λ history"]
    HIS --> SQL
    HIS --> NOSQL
    HIS -->|"підписані URL для читання"| S3
```

Детально — у [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Структура проєкту

| Каталог / файл | Призначення |
|---|---|
| `emulator/` | Емулятор датчиків (Python), `Dockerfile`, приклад конфігурації, локальний приймач для розробки без хмари |
| `functions/src/` | Код Lambda-функцій: `ingest`, `processor`, `history`, `presign`, `db_init` + `schema.sql` |
| `functions/tests/` | Модульні тести (`pytest`) |
| `terraform/` | Уся інфраструктура: мережа, Aurora, SQS+DLQ, DynamoDB, S3, Lambda, IAM, API Gateway, аларм |
| `docs/` | Документація за завданнями (див. нижче) |
| `scripts/` | Допоміжні скрипти для демонстрації (змінні з Terraform, SQL, історія, логи, DLQ) |

### Документація

| Файл | Завдання |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Схема конвеєра і призначення кожного компонента |
| [docs/INGEST.md](docs/INGEST.md) | Завдання 2 — приймання даних у чергу |
| [docs/PROCESSING.md](docs/PROCESSING.md) | Завдання 3 — обробка функціями |
| [docs/DATA.md](docs/DATA.md) | Завдання 4 — схема БД та історія |
| [docs/DLQ.md](docs/DLQ.md) | Бонус 5 — черга недоставлених повідомлень |
| [docs/NOSQL.md](docs/NOSQL.md) | Бонус 6 — нереляційна база для сирих даних |
| [docs/BLOB.md](docs/BLOB.md) | Бонус 7 — бінарні дані в об'єктному сховищі |

## Швидкий старт

Потрібно: AWS-акаунт із бюджетом і сповіщенням (лаба 1), `aws cli` (налаштований), `terraform >= 1.6`, Docker або Python 3.13.

```bash
# 1. Інфраструктура (~10-15 хв, переважно створення Aurora)
cd terraform
terraform init
terraform apply

# 2. Змінні (адреси, ключ) з Terraform
cd .. && source scripts/env.sh

# 3. Емулятор у Docker (5–10 хв, потім зупиняється сам)
docker build -t iot-emulator emulator/
docker run --rm -e INGEST_URL -e API_KEY -e DURATION_SECONDS=300 iot-emulator
#   (докладніше — emulator/README.md; з камерою: монтуйте config.yaml з camera.enabled: true)

# 4. Подивитись результат
scripts/tail_logs.sh processor                       # обробка в реальному часі
scripts/db_query.sh "SELECT sensor_type, count(*), count(*) FILTER (WHERE is_anomaly) AS anomalies FROM measurements GROUP BY 1"
scripts/query_history.sh temp-001 5                  # GET /sensors/temp-001/history

# 5. Після захисту — ОБОВ'ЯЗКОВО видалити все
cd terraform && terraform destroy
```

## Тести

```bash
pip install pytest boto3 pyyaml requests pillow
python -m pytest functions emulator/tests -q
```

## Безпека

* Секрети не зберігаються в репозиторії: ключ API генерується Terraform і лежить в SSM Parameter Store (SecureString);
  пароль БД створює і зберігає Secrets Manager (`manage_master_user_password`).
* База не має публічного доступу: окрема VPC без Internet Gateway, функції ходять у БД через Data API (IAM).
* У кожної функції окрема IAM-роль із мінімальними правами; S3-бакет закритий для публічного доступу.
* Файл `terraform.tfstate` містить згенерований ключ API — він у `.gitignore`, не публікувати.
