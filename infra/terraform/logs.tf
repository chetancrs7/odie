# Created ahead of the Lambda so its retention is managed by Terraform, not left at "never expire".
resource "aws_cloudwatch_log_group" "lambda_fetch_odds" {
  name              = "/aws/lambda/${var.lambda_function_name}"
  retention_in_days = var.log_retention_days

  tags = local.tags
}
