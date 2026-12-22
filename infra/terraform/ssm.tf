# The Odds API key, read by the ingestion Lambda at runtime.
# Terraform sets only the first value; update it with `aws ssm put-parameter --overwrite`.
resource "aws_ssm_parameter" "odds_api_key" {
  name  = "/${var.project_name}/${var.environment}/odds_api_key"
  type  = "SecureString"
  value = var.odds_api_key

  lifecycle {
    ignore_changes = [value]
  }

  tags = local.tags
}
