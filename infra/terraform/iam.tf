# Execution role for the odds ingestion Lambda (lambda.tf).
resource "aws_iam_role" "lambda_ingest" {
  name = "${var.project_name}-lambda-ingest-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Allow"
        Principal = { Service = "lambda.amazonaws.com" }
        Action    = "sts:AssumeRole"
      },
    ]
  })

  tags = local.tags
}

# Least privilege: each statement names the one resource the Lambda needs.
resource "aws_iam_role_policy" "lambda_ingest" {
  name = "${var.project_name}-lambda-ingest-policy"
  role = aws_iam_role.lambda_ingest.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "WriteOddsTicks"
        Effect = "Allow"
        Action = [
          "dynamodb:PutItem",
          "dynamodb:UpdateItem",
          "dynamodb:BatchWriteItem",
        ]
        Resource = aws_dynamodb_table.odds_ticks.arn
      },
      {
        # Finds the latest stored price, so that unchanged prices are skipped.
        Sid    = "QueryOddsTicks"
        Effect = "Allow"
        Action = "dynamodb:Query"
        Resource = [
          aws_dynamodb_table.odds_ticks.arn,
          "${aws_dynamodb_table.odds_ticks.arn}/index/market_time_idx",
        ]
      },
      {
        Sid      = "ReadModels"
        Effect   = "Allow"
        Action   = "s3:GetObject"
        Resource = "${aws_s3_bucket.models.arn}/*"
      },
      {
        Sid      = "ReadOddsApiKey"
        Effect   = "Allow"
        Action   = "ssm:GetParameter"
        Resource = aws_ssm_parameter.odds_api_key.arn
      },
      {
        Sid    = "WriteLogs"
        Effect = "Allow"
        Action = [
          "logs:CreateLogGroup",
          "logs:CreateLogStream",
          "logs:PutLogEvents",
        ]
        # The group ARN covers CreateLogGroup; streams inside it need ":*".
        Resource = [
          aws_cloudwatch_log_group.lambda_fetch_odds.arn,
          "${aws_cloudwatch_log_group.lambda_fetch_odds.arn}:*",
        ]
      },
    ]
  })
}
