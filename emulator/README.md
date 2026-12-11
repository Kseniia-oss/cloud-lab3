# Емулятор датчиків

Емулює три датчики різних типів (температура `C`, вологість `%`, освітленість `lx`) і, опційно, камеру.
Кожен датчик працює у своєму потоці зі **своєю частотою** (`interval_ms`, від **20 до 100 мс**).
Кожне вимірювання — окремий `POST` на приймач із заголовком `x-api-key`.

Повідомлення (див. [docs/INGEST.md](../docs/INGEST.md)):

```json
{"sensor_id": "temp-001", "sensor_type": "temperature", "value": 21.37, "unit": "C",
 "location": {"lat": 50.4501, "lon": 30.5234}, "measured_at": "2026-12-11T10:15:00.123456Z"}
```

Кожен тип передає свій параметр: температура — °C, вологість — %, освітленість — лк, камера — розмір знімка в байтах
(+ `object_key` завантаженого в S3 файлу).

## Конфігурація

Файл `config.yaml` (шаблон — `config.example.yaml`) і/або змінні середовища (мають пріоритет):

| Параметр | Змінна | Опис |
|---|---|---|
| `ingest_url` | `INGEST_URL` | Адреса приймача (`terraform output ingest_url`) |
| `api_key` | `API_KEY` | Ключ доступу (`terraform output -raw api_key`). **Краще лише змінною, не у файлі** |
| `sensors[].interval_ms` | — | Пауза між надсиланнями датчика, **20–100 мс** (інакше емулятор не стартує) |
| `duration_seconds` | `DURATION_SECONDS` | Тривалість роботи; `0` — до Ctrl+C. Для демонстрації 300–600 |
| `anomaly_probability` | — | Частка вимірювань із навмисним викидом (щоб було що бачити в `is_anomaly`) |
| `camera.enabled` | — | Увімкнути камеру (бонус 7), `interval_seconds` 10–30 |

## Запуск

**Локально (без Docker):**

```bash
cd emulator
pip install -r requirements.txt
cp config.example.yaml config.yaml        # відредагуйте ingest_url
export API_KEY=...                         # ключ
python emulator.py --config config.yaml
```

**Docker:**

```bash
docker build -t iot-emulator emulator/
# Параметри зі змінних середовища (береться вбудований config.example.yaml з трьома датчиками):
docker run --rm -e INGEST_URL="$INGEST_URL" -e API_KEY="$API_KEY" -e DURATION_SECONDS=300 iot-emulator
# Власний файл конфігурації (наприклад, з увімкненою камерою):
docker run --rm -e API_KEY="$API_KEY" -e CONFIG_FILE=/app/config.yaml \
    -v "$PWD/emulator/config.yaml:/app/config.yaml:ro" iot-emulator
```

## Журнал

Кожні `stats_interval_seconds` (за замовчуванням 10 с) і при завершенні пишеться кількість надісланих повідомлень і помилок:

```
INFO TOTAL sent=266 errors=0 | hum-001: sent=85 errors=0 | light-001: sent=60 errors=0 | temp-001: sent=120 errors=0
```

Перші кілька помилок кожного датчика виводяться з деталями (`HTTP 401 ...`), далі — лише лічильник.
Код завершення: `0` — помилок немає, `1` — були помилки, `2` — помилка конфігурації.

## Розробка без хмари

```bash
python tools/mock_receiver.py --port 8080 --key test-key      # приймач із тією ж валідацією, що й Lambda
INGEST_URL=http://127.0.0.1:8080/measurements API_KEY=test-key python emulator.py --config config.example.yaml
curl http://127.0.0.1:8080/                                    # лічильники прийнятих повідомлень
```

Тести: `python -m pytest emulator/tests`.
