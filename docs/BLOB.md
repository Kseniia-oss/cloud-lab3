# Бінарні дані в об'єктному сховищі (бонус 7)

Четвертий тип датчика — **камера**: з періодом 10–30 с надсилає знімок (JPEG ≤ 1 МБ). Знімок не проходить через чергу
і не зберігається в базі: він завантажується **напряму з емулятора в S3** за одноразовим підписаним URL.

## Послідовність дій

```mermaid
sequenceDiagram
    autonumber
    participant E as Емулятор (камера)
    participant G as API Gateway
    participant F as λ presign
    participant S as S3
    participant I as λ ingest → SQS
    participant P as λ processor
    participant H as λ history

    E->>G: POST /uploads/presign {sensor_id, content_type, size}
    G->>F: запит
    F-->>E: {upload_url (PUT, діє 5 хв), object_key}
    E->>S: PUT файл за upload_url (напряму, без функцій)
    S-->>E: 200
    E->>G: POST /measurements {sensor_type: camera, value: size, unit: bytes, object_key}
    G->>I: у чергу (як звичайне повідомлення)
    I-->>E: 202
    Note over P: SQS → processor
    P->>S: HeadObject(object_key): файл існує, розмір ≤ 1 МБ
    P->>P: INSERT у БД: object_key (не файл!)
    H->>S: generate_presigned_url(GET, 15 хв)
    H-->>E: історія камери з image_url
```

Деталі реалізації:

* [`presign.py`](../functions/src/presign.py): перевіряє `content_type` (`image/jpeg`, `image/png`) і `size` ≤ 1 МБ, формує ключ
  `images/<sensor_id>/<YYYY/MM/DD>/<uuid>.jpg`, підписує `PUT`. У підпис входять `Content-Type` і **`Content-Length`**, тож завантажити
  можна лише файл заявленого розміру (≤ 1 МБ) — інакше S3 відхилить запит (`SignatureDoesNotMatch`).
* Права: `presign` має лише `s3:PutObject` на `images/*`; `processor` — `s3:GetObject`/`ListBucket` (для `HeadObject`);
  `history` — `s3:GetObject`. Бакет закритий для публічного доступу (`block_public_access`), шифрування AES-256,
  `lifecycle` видаляє об'єкти через 7 діб.
* Повідомлення в чергу — звичайне (`sensor_type: camera`, `unit: bytes`, `value` — розмір, `object_key`).
* У БД зберігається **ключ об'єкта** (`object_key`). Запит історії камери ([`history.py`](../functions/src/history.py)) замість ключа повертає
  `image_url` — **підписаний URL для читання**, що діє 15 хв (`image_url_expires_in`).

Приклад відповіді історії для камери:

```json
[{"sensor_id": "cam-001", "sensor_type": "camera", "value": 48213.0, "unit": "bytes",
  "location": {"lat": 50.4531, "lon": 30.5264}, "measured_at": "2026-12-11T10:15:00.100000Z",
  "image_url": "https://iot-lab3-images-…s3.eu-north-1.amazonaws.com/images/cam-001/2026/12/11/….jpg?X-Amz-Signature=…",
  "image_url_expires_in": 900, "normalized_value": 48213.0, "normalized_unit": "bytes", "is_anomaly": false}]
```

Запуск камери: `camera.enabled: true` в `config.yaml` емулятора ([emulator/README.md](../emulator/README.md)).

## Чому бінарні дані не передають через чергу і не зберігають у базі

**Через чергу:**
* жорсткий ліміт розміру повідомлення SQS — 256 КБ (знімок до 1 МБ не влізе); обхідні шляхи (розбиття, extended client) ускладнюють систему;
* платиш за запити і трафік черги за кожен байт, а функції витрачають час і пам'ять на пересилання, не виконуючи корисної роботи;
* розмір повідомлень впливає на пропускну здатність черги й на повторні спроби (повторно «ганяється» вся картинка).

**У базі:**
* BLOB роздуває таблицю й індекси, уповільнює резервні копії, реплікацію і кеш; зберігання в БД на порядки дорожче за S3;
* БД оптимізована під запити за структурованими даними, а не під віддачу файлів;
* кожне читання проходило б через функцію і з'єднання з БД — вузьке місце, яке в serverless і так обмежене.

**S3** — створений саме для цього: практично необмежена ємність, висока довговічність (11 дев'ят), дешеве зберігання, віддача файлів
напряму клієнту, життєві цикли (автовидалення), шифрування. У черзі і базі лишаються легкі метадані.

## Що таке підписаний URL (presigned URL)

Це звичайне посилання на об'єкт S3, до якого **додано підпис** (AWS Signature V4, `X-Amz-Signature`), термін дії (`X-Amz-Expires`) і
параметри запиту, що підписані (метод, ключ, `Content-Type`, `Content-Length`). Підпис створюється **локально** функцією за
її тимчасовими IAM-креденшіалами — без звернення до S3. Хто має URL, може виконати **саме цю одну операцію** над **саме цим об'єктом** до спливу терміну,
навіть не маючи AWS-облікових даних; змінити метод, ключ чи розмір неможливо — підпис не збігатиметься.

Переваги: бакет лишається повністю приватним, файли не проходять через наші функції (економія часу/грошей, немає
обмеження в 6 МБ на payload Lambda та 10 МБ API Gateway), права видаються точково й ненадовго. Для камери — URL на `PUT` (5 хв) і на `GET` (15 хв).
Аналоги в інших хмарах: signed URL у Google Cloud Storage, SAS-токен в Azure Blob Storage.
