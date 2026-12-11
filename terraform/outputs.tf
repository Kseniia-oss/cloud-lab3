output "api_url" {
  description = "Публічна адреса API (база для приймача, історії і presign)"
  value       = aws_apigatewayv2_api.http.api_endpoint
}

output "ingest_url" {
  description = "Адреса приймача для емулятора (INGEST_URL)"
  value       = "${aws_apigatewayv2_api.http.api_endpoint}/measurements"
}

output "api_key" {
  description = "Ключ доступу: terraform output -raw api_key"
  value       = random_password.api_key.result
  sensitive   = true
}

output "queue_url" {
  value = aws_sqs_queue.measurements.url
}

output "dlq_url" {
  value = aws_sqs_queue.dlq.url
}

output "dlq_arn" {
  value = aws_sqs_queue.dlq.arn
}

output "queue_arn" {
  value = aws_sqs_queue.measurements.arn
}

output "dynamodb_table" {
  value = aws_dynamodb_table.raw.name
}

output "image_bucket" {
  value = aws_s3_bucket.images.bucket
}

output "db_cluster_arn" {
  value = aws_rds_cluster.db.arn
}

output "db_secret_arn" {
  value = aws_rds_cluster.db.master_user_secret[0].secret_arn
}

output "db_name" {
  value = aws_rds_cluster.db.database_name
}

output "region" {
  value = var.region
}
