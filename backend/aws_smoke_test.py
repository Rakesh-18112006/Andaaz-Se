"""One-command AWS readiness check for S3, Amazon Transcribe, and Strands/Bedrock."""

from __future__ import annotations

import os
import boto3
from botocore.exceptions import ClientError

REGION = os.getenv("AWS_REGION", "ap-south-1")
MODEL_ID = os.getenv("BEDROCK_MODEL_ID", "apac.amazon.nova-pro-v1:0")


def main() -> None:
    print(f"=== Andaaz Se AWS Smoke Test ({REGION}) ===")

    sts = boto3.client("sts", region_name=REGION)
    ident = sts.get_caller_identity()
    print(f"[OK] IAM Identity: {ident['Arn']}")

    s3 = boto3.client("s3", region_name=REGION)
    try:
        buckets = s3.list_buckets().get("Buckets", [])
        print(f"[OK] S3 access active ({len(buckets)} buckets visible)")
    except ClientError as e:
        print(f"[BLOCKED] S3: {e.response['Error']['Message']}")

    transcribe = boto3.client("transcribe", region_name=REGION)
    try:
        transcribe.list_transcription_jobs(MaxResults=1)
        print("[OK] Amazon Transcribe access active")
    except ClientError as e:
        print(f"[BLOCKED] Transcribe: {e.response['Error']['Message']}")

    try:
        from strands import Agent
        from strands.models.bedrock import BedrockModel

        agent = Agent(model=BedrockModel(model_id=MODEL_ID, region_name=REGION))
        resp = agent("Reply with exactly: BEDROCK_READY")
        print(f"[OK] Strands + Bedrock ({MODEL_ID}): {str(resp).strip()}")
    except Exception as e:
        print(f"[BLOCKED] Strands + Bedrock: {e}")


if __name__ == "__main__":
    main()
