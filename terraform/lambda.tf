locals {
  processor_timeout = 60

  db_env = {
    DB_CLUSTER_ARN = aws_rds_cluster.db.arn
    DB_SECRET_ARN  = aws_rds_cluster.db.master_user_secret[0].secret_arn
    DB_NAME        = aws_rds_cluster.db.database_name
  }

  functions = {
    ingest = {
      handler = "ingest.handler"
      timeout = 10
      memory  = 128
      env = {
        QUEUE_URL     = aws_sqs_queue.measurements.url
        API_KEY_PARAM = aws_ssm_parameter.api_key.name
      }
    }
    processor = {
      handler = "processor.handler"
      timeout = local.processor_timeout
      memory  = 256
      env = merge(local.db_env, {
        RAW_TABLE    = aws_dynamodb_table.raw.name
        IMAGE_BUCKET = aws_s3_bucket.images.bucket
      })
    }
    history = {
      handler = "history.handler"
      timeout = 30
      memory  = 256
      env = merge(local.db_env, {
        RAW_TABLE     = aws_dynamodb_table.raw.name
        IMAGE_BUCKET  = aws_s3_bucket.images.bucket
        API_KEY_PARAM = aws_ssm_parameter.api_key.name
        URL_TTL       = "900"
      })
    }
    presign = {
      handler = "presign.handler"
      timeout = 10
      memory  = 128
      env = {
        IMAGE_BUCKET  = aws_s3_bucket.images.bucket
        API_KEY_PARAM = aws_ssm_parameter.api_key.name
        UPLOAD_TTL    = "300"
      }
    }
    db_init = {
      handler = "db_init.handler"
      timeout = 120
      memory  = 128
      env     = local.db_env
    }
  }

  function_names = { for k, v in local.functions : k => "${var.project}-${replace(k, "_", "-")}" }
}

data "archive_file" "functions" {
  type        = "zip"
  source_dir  = "${path.module}/../functions/src"
  output_path = "${path.module}/build/functions.zip"
  excludes    = ["__pycache__", "*.pyc"]
}


data "aws_iam_policy_document" "lambda_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "fn" {
  for_each           = local.functions
  name               = "${local.function_names[each.key]}-role"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

resource "aws_iam_role_policy_attachment" "logs" {
  for_each   = local.functions
  role       = aws_iam_role.fn[each.key].name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

locals {
  ssm_param_arn = aws_ssm_parameter.api_key.arn
  data_api_statements = [
    {
      actions   = ["rds-data:ExecuteStatement"]
      resources = [aws_rds_cluster.db.arn]
    },
    {
      actions   = ["secretsmanager:GetSecretValue"]
      resources = [aws_rds_cluster.db.master_user_secret[0].secret_arn]
    },
  ]
  policies = {
    ingest = [
      { actions = ["sqs:SendMessage"], resources = [aws_sqs_queue.measurements.arn] },
      { actions = ["ssm:GetParameter"], resources = [local.ssm_param_arn] },
    ]
    processor = concat(local.data_api_statements, [
      { actions = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"], resources = [aws_sqs_queue.measurements.arn] },
      { actions = ["dynamodb:PutItem"], resources = [aws_dynamodb_table.raw.arn] },
      { actions = ["s3:GetObject", "s3:ListBucket"], resources = [aws_s3_bucket.images.arn, "${aws_s3_bucket.images.arn}/images/*"] },
    ])
    history = concat(local.data_api_statements, [
      { actions = ["dynamodb:Query"], resources = [aws_dynamodb_table.raw.arn] },
      { actions = ["s3:GetObject"], resources = ["${aws_s3_bucket.images.arn}/images/*"] },
      { actions = ["ssm:GetParameter"], resources = [local.ssm_param_arn] },
    ])
    presign = [
      { actions = ["s3:PutObject"], resources = ["${aws_s3_bucket.images.arn}/images/*"] },
      { actions = ["ssm:GetParameter"], resources = [local.ssm_param_arn] },
    ]
    db_init = local.data_api_statements
  }
}

data "aws_iam_policy_document" "fn" {
  for_each = local.policies
  dynamic "statement" {
    for_each = each.value
    content {
      actions   = statement.value.actions
      resources = statement.value.resources
    }
  }
}

resource "aws_iam_role_policy" "fn" {
  for_each = local.policies
  name     = "least-privilege"
  role     = aws_iam_role.fn[each.key].id
  policy   = data.aws_iam_policy_document.fn[each.key].json
}


resource "aws_cloudwatch_log_group" "fn" {
  for_each          = local.functions
  name              = "/aws/lambda/${local.function_names[each.key]}"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "fn" {
  for_each = local.functions

  function_name    = local.function_names[each.key]
  role             = aws_iam_role.fn[each.key].arn
  runtime          = "python3.13"
  architectures    = ["arm64"]
  handler          = each.value.handler
  filename         = data.archive_file.functions.output_path
  source_code_hash = data.archive_file.functions.output_base64sha256
  timeout          = each.value.timeout
  memory_size      = each.value.memory

  environment {
    variables = merge({ LOG_LEVEL = "INFO" }, each.value.env)
  }

  depends_on = [
    aws_cloudwatch_log_group.fn,
    aws_iam_role_policy.fn,
    aws_iam_role_policy_attachment.logs,
  ]
}


resource "aws_lambda_event_source_mapping" "processor" {
  event_source_arn = aws_sqs_queue.measurements.arn
  function_name    = aws_lambda_function.fn["processor"].arn

  batch_size                         = 10
  maximum_batching_window_in_seconds = 1
  function_response_types            = ["ReportBatchItemFailures"]

  scaling_config {
    maximum_concurrency = var.processor_max_concurrency
  }
}


resource "aws_lambda_invocation" "db_init" {
  function_name = aws_lambda_function.fn["db_init"].function_name
  input         = jsonencode({ action = "init" })

  triggers = {
    schema = filesha256("${path.module}/../functions/src/schema.sql")
  }

  depends_on = [aws_rds_cluster_instance.db]
}
