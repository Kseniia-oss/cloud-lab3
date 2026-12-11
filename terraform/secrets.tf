resource "random_password" "api_key" {
  length  = 40
  special = false
}

resource "aws_ssm_parameter" "api_key" {
  name  = "/${var.project}/api_key"
  type  = "SecureString"
  value = random_password.api_key.result
}
