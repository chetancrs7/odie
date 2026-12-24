output "models_bucket_name" {
  description = "Name of the model artifacts bucket."
  value       = aws_s3_bucket.models.bucket
}

output "models_bucket_arn" {
  description = "ARN of the model artifacts bucket."
  value       = aws_s3_bucket.models.arn
}

output "odds_table_name" {
  description = "Name of the odds ticks table."
  value       = aws_dynamodb_table.odds_ticks.name
}

output "odds_table_arn" {
  description = "ARN of the odds ticks table."
  value       = aws_dynamodb_table.odds_ticks.arn
}

output "lambda_ingest_role_arn" {
  description = "ARN of the ingestion Lambda's execution role."
  value       = aws_iam_role.lambda_ingest.arn
}

output "odds_api_key_ssm_name" {
  description = "SSM parameter name holding the odds API key."
  value       = aws_ssm_parameter.odds_api_key.name
}

output "odds_api_key_ssm_arn" {
  description = "ARN of the odds API key parameter."
  value       = aws_ssm_parameter.odds_api_key.arn
}

output "event_rule_name" {
  description = "Name of the ingestion schedule rule."
  value       = aws_cloudwatch_event_rule.fetch_odds.name
}

output "event_rule_arn" {
  description = "ARN of the ingestion schedule rule."
  value       = aws_cloudwatch_event_rule.fetch_odds.arn
}

output "lambda_log_group_name" {
  description = "Log group for the ingestion Lambda."
  value       = aws_cloudwatch_log_group.lambda_fetch_odds.name
}

output "odds_table_gsi_name" {
  description = "Name of the market/time GSI on the odds ticks table."
  value       = "market_time_idx"
}

output "lambda_function_name" {
  description = "Name of the ingestion Lambda."
  value       = aws_lambda_function.fetch_odds.function_name
}

output "lambda_function_arn" {
  description = "ARN of the ingestion Lambda."
  value       = aws_lambda_function.fetch_odds.arn
}

output "lambda_source_hash" {
  description = "Hash of the Lambda zip; changes when the code changes."
  value       = data.archive_file.fetch_odds.output_base64sha256
}
