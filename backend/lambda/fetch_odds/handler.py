"""AWS Lambda entry point. Terraform zips this file together with ingest_core.py."""

import json

import ingest_core


def lambda_handler(event, context):
    summary = ingest_core.run_ingest(event or {}, context)
    # One line, so CloudWatch stores the summary as a single parseable log event.
    print(json.dumps(summary))
    return summary
