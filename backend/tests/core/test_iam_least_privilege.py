"""Checks the Terraform files as text: no wildcards for the Lambda, no public bucket."""

import re
from pathlib import Path

import pytest

TERRAFORM = Path(__file__).resolve().parents[3] / "infra" / "terraform"
EXPECTED_ACTIONS = {
    "dynamodb:PutItem",
    "dynamodb:Query",
    "s3:GetObject",
    "ssm:GetParameter",
    "logs:PutLogEvents",
}
WILDCARDS = {
    "everything": r"\*",
    # "s3:*" or "s3:Get*"
    "wildcard action": r"[a-z0-9-]+:[A-Za-z]*\*",
    # "arn:aws:s3:::*". An ARN from a resource, "${...arn}/*", stays inside that resource.
    "wildcard ARN": r"arn:[^$]*\*",
    "IAM action": r"iam:.*",
}


def read(name: str) -> str:
    return (TERRAFORM / name).read_text(encoding="utf-8")


def find_wildcards(text: str) -> list[str]:
    return [
        f"line {number}: {name}: {line.strip()}"
        for number, line in enumerate(text.splitlines(), start=1)
        if not line.lstrip().startswith(("#", "//"))
        for value in re.findall(r'"([^"]*)"', line)
        for name, pattern in WILDCARDS.items()
        if re.fullmatch(pattern, value)
    ]


def test_policies_have_no_wildcards() -> None:
    found = [
        f"{path.name} {problem}"
        for path in sorted(TERRAFORM.glob("*.tf"))
        for problem in find_wildcards(path.read_text(encoding="utf-8"))
    ]
    assert not found, "too much access:\n" + "\n".join(found)


@pytest.mark.parametrize(
    "line",
    [
        'Resource = "*"',
        'resources = ["*"]',
        'Resource = [aws_s3_bucket.models.arn, "*"]',
        'Action = "*"',
        'Action = ["s3:GetObject", "dynamodb:*"]',
        'Action = "s3:Get*"',
        'Action = "iam:PassRole"',
        'Principal = "*"',
        'Principal = { AWS = "*" }',
        'Resource = "arn:aws:s3:::*"',
    ],
)
def test_wildcards_are_found(line: str) -> None:
    assert find_wildcards(line)


def test_expected_actions_are_there() -> None:
    text = read("iam.tf")
    missing = {action for action in EXPECTED_ACTIONS if f'"{action}"' not in text}
    assert not missing, f"iam.tf lacks {missing}"


def test_bucket_is_private() -> None:
    text = read("s3.tf")
    for flag in (
        "block_public_acls",
        "block_public_policy",
        "ignore_public_acls",
        "restrict_public_buckets",
    ):
        assert re.search(rf"^\s*{flag}\s*=\s*true\s*$", text, re.MULTILINE), f"{flag} is not true"


def test_api_key_is_encrypted() -> None:
    parameter = read("ssm.tf").split('resource "aws_ssm_parameter" "odds_api_key"')[1]
    assert re.search(r'^\s*type\s*=\s*"SecureString"', parameter, re.MULTILINE)
