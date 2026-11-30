#!/usr/bin/env bash
# One-time: bucket for the private feed. Objects are publicly readable ONLY under the secret
# token prefix (/podcast/feed_token in SSM); listing the bucket stays private, so the token
# can't be discovered. Also lets the box's IAM role upload there.
set -euo pipefail
REGION=${REGION:-ap-northeast-1}
BUCKET=${BUCKET:?set BUCKET=podcast-xxxx}
export AWS_REGION=$REGION
TOKEN=$(aws ssm get-parameter --name /podcast/feed_token --with-decryption --query Parameter.Value --output text)

aws s3api head-bucket --bucket "$BUCKET" 2>/dev/null || \
  aws s3api create-bucket --bucket "$BUCKET" --create-bucket-configuration LocationConstraint=$REGION >/dev/null
aws s3api put-public-access-block --bucket "$BUCKET" --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=false,RestrictPublicBuckets=false
aws s3api put-bucket-policy --bucket "$BUCKET" --policy "{
  \"Version\": \"2012-10-17\",
  \"Statement\": [{\"Sid\": \"PublicReadUnderSecretPrefix\", \"Effect\": \"Allow\",
    \"Principal\": \"*\", \"Action\": \"s3:GetObject\",
    \"Resource\": \"arn:aws:s3:::$BUCKET/$TOKEN/*\"}]}"
aws iam put-role-policy --role-name podcast --policy-name s3-publish --policy-document "{
  \"Version\": \"2012-10-17\",
  \"Statement\": [{\"Effect\": \"Allow\", \"Action\": [\"s3:PutObject\", \"s3:DeleteObject\"],
    \"Resource\": \"arn:aws:s3:::$BUCKET/$TOKEN/*\"}]}"
echo "bucket ready: https://$BUCKET.s3.$REGION.amazonaws.com"
