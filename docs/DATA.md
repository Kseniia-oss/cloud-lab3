# Збереження і читання історії (завдання 4)

## Схема

Реляційна БД — **Aurora PostgreSQL Serverless v2** (повний DDL: [`functions/src/schema.sql`](../functions/src/schema.sql)).
Таблицю створює функція `db_init`, яку Terraform викликає при `apply`.

```sql
CREATE TABLE measurements (
    sensor_id        text             NOT NULL,
    measured_at      timestamptz      NOT NULL,
    sensor_type      text             NOT NULL,      -- temperature | humidity | light | camera
    value            double precision NOT NULL,      -- як надіслав датчик
    unit             text             NOT NULL,
    normalized_value double precision NOT NULL,      -- °C, %, лк, байти
    normalized_unit  text             NOT NULL,
    delta            double precision,
    is_anomaly       boolean          NOT NULL DEFAULT false,
    anomaly_reason   text,
    lat              double precision NOT NULL,
    lon              double precision NOT NULL,
    object_key       text,                           -- лише камера
    received_at      timestamptz      NOT NULL DEFAULT now(),
    PRIMARY KEY (sensor_id, measured_at)
);
CREATE INDEX idx_measurements_type_time ON measurements (sensor_type, measured_at DESC);
CREATE INDEX idx_measurements_anomalies ON measurements (measured_at DESC) WHERE is_anomaly;
```

### Одна таблиця чи таблиця на тип?

**Вибрано одну таблицю з полем `sensor_type`.**

| | Одна таблиця (вибрано) | Таблиця на кожен тип |
|---|---|---|
| Структура вимірювань | однакова для всіх типів (id, час, значення, одиниця, координати) | потрібна, коли поля типів суттєво різні |
| Запит історії за `sensor_id` | один запит, один індекс | треба знати таблицю наперед або `UNION ALL` |
| Новий тип датчика | нічого міняти в схемі | нова таблиця, міграція, зміни в коді |
| Запити «по всіх датчиках» (дашборд, аномалії) | прості | `UNION` по всіх таблицях |
| Типізація/обмеження | загальні типи; `CHECK` на перелік типів | можна окремі обмеження і типи (`numeric(5,2)`) |
| Розмір таблиці/індексів | одна велика (тут не проблема; за потреби — партиціювання за часом) | менші |

Наші типи мають однакову форму даних, відрізняються лише значенням, одиницею і правилами обробки (які живуть у коді, а не в схемі).
Особливості типу (`object_key` камери, `delta`) — nullable-колонки. Якби типи мали по 10 унікальних полів, обрали б окремі таблиці.

### Індекси

* `PRIMARY KEY (sensor_id, measured_at)` — це B-tree індекс, який **одночасно** (1) гарантує ідемпотентність і (2) обслуговує запит історії:
  рівність по `sensor_id` + діапазон по `measured_at`; сортування «від нових до старих» виконується читанням індексу у зворотному
  напрямку без окремого сортування. Тому другий індекс на ці самі колонки не потрібен (він лише сповільнював би запис).
* `(sensor_type, measured_at DESC)` — запити по всіх датчиках типу.
* Частковий індекс `WHERE is_anomaly` — малий і швидкий пошук аномалій.

Перевірити план запиту:

```bash
scripts/db_query.sh "EXPLAIN SELECT * FROM measurements WHERE sensor_id='temp-001' AND measured_at BETWEEN now() - interval '1 hour' AND now() ORDER BY measured_at DESC LIMIT 100"
```

## Запит історії

`GET /sensors/{sensor_id}/history?from=…&to=…&limit=…[&source=sql|dynamodb]` — Lambda `history`
([`history.py`](../functions/src/history.py)), той самий API Gateway і той самий `x-api-key`.

| Параметр | Опис |
|---|---|
| `from`, `to` | межі за `measured_at`, ISO 8601 із часовим поясом (`2026-12-11T10:00:00Z`); необов'язкові, включно |
| `limit` | 1…1000, за замовчуванням 100 |
| `source` | `sql` (за замовчуванням) або `dynamodb` ([NOSQL.md](NOSQL.md)); джерело повертається в заголовку `x-data-source` |

Приклад:

```bash
curl -s -H "x-api-key: $API_KEY" \
  "$API_URL/sensors/temp-001/history?from=2026-12-11T10:00:00Z&to=2026-12-11T10:05:00Z&limit=2"
```

Відповідь — **масив**, від нових до старих:

```json
[
  {
    "sensor_id": "temp-001", "sensor_type": "temperature",
    "value": 21.43, "unit": "C", "normalized_value": 21.43, "normalized_unit": "C",
    "delta": 0.04, "is_anomaly": false, "anomaly_reason": null,
    "location": {"lat": 50.4501, "lon": 30.5234},
    "measured_at": "2026-12-11T10:04:59.871204Z", "object_key": null
  },
  {
    "sensor_id": "temp-001", "sensor_type": "temperature",
    "value": 21.39, "unit": "C", "normalized_value": 21.39, "normalized_unit": "C",
    "delta": -0.02, "is_anomaly": false, "anomaly_reason": null,
    "location": {"lat": 50.4501, "lon": 30.5234},
    "measured_at": "2026-12-11T10:04:59.821190Z", "object_key": null
  }
]
```

*(Значення в прикладі ілюстративні; реальну відповідь — `scripts/query_history.sh temp-001 2`.)*
Для камери замість `object_key` повертаються `image_url` (підписаний URL для читання) і `image_url_expires_in`. Помилки параметрів — `400` з описом, без ключа — `401`.

## Як функція підключається до бази

Функції **не відкривають TCP-з'єднання** з PostgreSQL. Вони викликають **RDS Data API** (`rds-data:ExecuteStatement`) — це HTTPS-запит
до сервісу AWS, який сам тримає пул з'єднань до кластера:

* автентифікація — IAM-роль функції (`rds-data:ExecuteStatement` + `secretsmanager:GetSecretValue` на секрет БД);
  пароль БД створює і ротує Secrets Manager, у коді та змінних середовища його немає;
* функції **не в VPC**, а БД у ізольованій VPC без публічного доступу, NAT і Internet Gateway;
* адреса кластера, секрет і ім'я БД передаються змінними середовища, які задає Terraform;
* [`db.py`](../functions/src/db.py) — тонка обгортка з повтором, коли Aurora «прокидається» після автопаузи.

### Чому кількість одночасних з'єднань — обмеження для serverless

PostgreSQL створює на кожне з'єднання окремий процес і має жорсткий `max_connections` (для малих інстансів — кілька десятків/сотень).
Кожен **інстанс** Lambda — це окреме середовище виконання зі своїм з'єднанням, і при піку навантаження їх можуть бути сотні й тисячі
(Lambda масштабується «вшир», а не «вглиб»). Крім того, при кожному холодному старті відкривається нове з'єднання, а завершені інстанси
не завжди закривають старі. Результат: `too many connections`, відмови й лавина повторів.

Рішення:

1. **Data API** (використано) — з'єднання належать сервісу, а не функції.
2. **Connection pooler** між функціями і БД: RDS Proxy або PgBouncer — мультиплексує тисячі клієнтських з'єднань на невелику кількість серверних.
3. **Обмеження паралелізму** — тут додатково `maximum_concurrency = 5` на обробнику і `max_capacity` Aurora.
4. Нереляційна БД (DynamoDB) — HTTP-доступ, без з'єднань (див. [NOSQL.md](NOSQL.md)).

Обмеження Data API: трохи вища затримка на запит порівняно з відкритим з'єднанням, ліміт на розмір відповіді (~1 МБ) і частоту запитів, оплата за запит.
Для потоку цієї лабораторної це прийнятно.
