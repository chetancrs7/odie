# Raw odds ticks written by the ingestion Lambda.
# tick_key is "<timestamp_iso>#<market>#<bookmaker>", so a match's ticks sort by time.
resource "aws_dynamodb_table" "odds_ticks" {
  name         = var.odds_table_name
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "match_id"
  range_key    = "tick_key"

  attribute {
    name = "match_id"
    type = "S"
  }

  attribute {
    name = "tick_key"
    type = "S"
  }

  attribute {
    name = "market"
    type = "S"
  }

  attribute {
    name = "timestamp_iso"
    type = "S"
  }

  # Items carrying an epoch-seconds expires_at are deleted after that time.
  ttl {
    attribute_name = "expires_at"
    enabled        = true
  }

  # All ticks for one market across matches, in time order.
  global_secondary_index {
    name            = "market_time_idx"
    hash_key        = "market"
    range_key       = "timestamp_iso"
    projection_type = "ALL"
  }

  tags = local.tags
}
