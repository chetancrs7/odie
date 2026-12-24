# The odds ingestion Lambda. EventBridge invokes it on the schedule in events.tf.

data "archive_file" "fetch_odds" {
  type        = "zip"
  output_path = "${path.module}/build/fetch_odds.zip"

  source {
    content  = file("${path.module}/../../backend/lambda/fetch_odds/handler.py")
    filename = "handler.py"
  }

  source {
    content  = file("${path.module}/../../backend/app/services/ingest_core.py")
    filename = "ingest_core.py"
  }
}

resource "aws_lambda_function" "fetch_odds" {
  function_name = var.lambda_function_name
  description   = "Fetches football odds and stores price changes in DynamoDB"
  role          = aws_iam_role.lambda_ingest.arn
  handler       = "handler.lambda_handler"
  runtime       = "python3.11"
  timeout       = 30
  memory_size   = 256

  filename         = data.archive_file.fetch_odds.output_path
  source_code_hash = data.archive_file.fetch_odds.output_base64sha256

  # The runtime sets AWS_DEFAULT_REGION, a reserved name that real AWS rejects here.
  # LocalStack also sets AWS_ENDPOINT_URL. Do not set it to var.localstack_endpoint:
  # inside the function's container, localhost is the container itself.
  environment {
    variables = {
      ODDS_SSM_PARAM_NAME         = aws_ssm_parameter.odds_api_key.name
      ODDS_TABLE_NAME             = aws_dynamodb_table.odds_ticks.name
      ODDS_API_BASE_URL           = var.odds_api_base_url
      ODDS_SPORT_KEYS             = join(",", var.odds_sport_keys)
      ODDS_REGIONS                = var.odds_regions
      ODDS_MARKETS                = var.odds_markets
      ODDS_USE_SYNTHETIC_FALLBACK = tostring(var.odds_use_synthetic_fallback)
      ODDS_SYNTHETIC_MATCH_COUNT  = tostring(var.odds_synthetic_match_count)
      ODDS_TTL_DAYS               = tostring(var.odds_ttl_days)
    }
  }

  # Otherwise the first invocation could create the log group without a retention period.
  depends_on = [aws_cloudwatch_log_group.lambda_fetch_odds]

  tags = local.tags
}

resource "aws_lambda_permission" "allow_eventbridge" {
  statement_id  = "AllowExecutionFromEventBridge"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.fetch_odds.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.fetch_odds.arn
}

resource "aws_cloudwatch_event_target" "fetch_odds" {
  rule = aws_cloudwatch_event_rule.fetch_odds.name
  arn  = aws_lambda_function.fetch_odds.arn

  # Scheduled runs never spend Odds API credits: every 15 minutes would use up the free
  # plan's 500 a month in about 12 hours. Remove this line to schedule live runs.
  input = jsonencode({ force_synthetic = true })
}
