variable "region" {
  description = "Регіон AWS (Stockholm — регіон проєкту)"
  type        = string
  default     = "eu-north-1"
}

variable "project" {
  description = "Префікс імен усіх ресурсів"
  type        = string
  default     = "iot-lab3"
}

variable "owner" {
  description = "Тег Owner (для обліку витрат)"
  type        = string
  default     = "kseniia-shtohryn-ir33"
}

variable "queue_max_receive_count" {
  description = "Скільки разів SQS віддає повідомлення обробнику, перш ніж перемістити в DLQ"
  type        = number
  default     = 3
}

variable "processor_max_concurrency" {
  description = "Максимум одночасних виконань обробника з боку SQS (захист БД і бюджету). Мінімум 2."
  type        = number
  default     = 5
}

variable "api_rate_limit" {
  description = "Ліміт запитів на секунду для HTTP API (захист бюджету)"
  type        = number
  default     = 200
}

variable "api_burst_limit" {
  description = "Короткочасний пік запитів для HTTP API"
  type        = number
  default     = 400
}

variable "db_min_acu" {
  description = "Мінімум ACU Aurora Serverless v2. 0 = автопауза (платиш лише за сховище, коли БД не використовується)"
  type        = number
  default     = 0
}

variable "db_max_acu" {
  description = "Максимум ACU Aurora Serverless v2 (обмежує витрати)"
  type        = number
  default     = 1
}

variable "db_engine_version" {
  description = "Версія Aurora PostgreSQL. null = актуальна версія за замовчуванням"
  type        = string
  default     = null
}

variable "log_retention_days" {
  description = "Скільки днів зберігати журнали Lambda"
  type        = number
  default     = 7
}

variable "alarm_email" {
  description = "Email для сповіщення про повідомлення в DLQ (порожньо = лише CloudWatch-аларм без листа)"
  type        = string
  default     = ""
}

variable "queue_visibility_timeout" {
  description = "Visibility timeout основної черги, с. Рекомендація AWS: 6 × таймаут функції (60 с => 360). Для швидкої демонстрації DLQ можна тимчасово зменшити (мінімум = таймаут функції, тобто 60)."
  type        = number
  default     = 360

  validation {
    condition     = var.queue_visibility_timeout >= 60
    error_message = "visibility timeout не може бути меншим за таймаут функції-обробника (60 с)."
  }
}
