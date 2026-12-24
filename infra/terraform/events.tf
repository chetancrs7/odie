resource "aws_cloudwatch_event_rule" "fetch_odds" {
  name                = "${var.project_name}-fetch-odds"
  description         = "Trigger the odds ingestion Lambda every 15 minutes"
  schedule_expression = var.event_rule_schedule

  tags = local.tags
}

# The target (the Lambda) and its invoke permission are in lambda.tf.
