#!/usr/bin/env bash
# One-time: create the EC2 box (default region ap-northeast-1). Run from your laptop with AWS creds.
# Creates: key pair, security group (SSH from your current IP only), IAM role that can read
# /podcast/* SSM parameters, and a t3.small Ubuntu 24.04 instance with a 30 GB gp3 root.
# S3 write access is added by deploy/s3-setup.sh.
set -euo pipefail
REGION=${REGION:-ap-northeast-1}
NAME=${NAME:-podcast}
TYPE=${TYPE:-t3.small}
export AWS_REGION=$REGION

ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
MYIP=$(curl -s https://checkip.amazonaws.com)/32

if [ ! -s ~/.ssh/$NAME.pem ]; then
  (umask 077; aws ec2 create-key-pair --key-name $NAME --key-type ed25519 \
    --query KeyMaterial --output text > ~/.ssh/$NAME.pem)
  [ -s ~/.ssh/$NAME.pem ] || { echo "key pair creation failed"; rm -f ~/.ssh/$NAME.pem; exit 1; }
fi

VPC=$(aws ec2 describe-vpcs --filters Name=is-default,Values=true --query 'Vpcs[0].VpcId' --output text)
SG=$(aws ec2 describe-security-groups --filters Name=group-name,Values=$NAME Name=vpc-id,Values=$VPC \
      --query 'SecurityGroups[0].GroupId' --output text 2>/dev/null || true)
if [ "$SG" = "None" ] || [ -z "$SG" ]; then
  SG=$(aws ec2 create-security-group --group-name $NAME --description "podcast box" \
        --vpc-id $VPC --query GroupId --output text)
fi
aws ec2 authorize-security-group-ingress --group-id $SG --protocol tcp --port 22 --cidr $MYIP 2>/dev/null || true

if ! aws iam get-role --role-name $NAME >/dev/null 2>&1; then
  aws iam create-role --role-name $NAME --assume-role-policy-document '{
    "Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"ec2.amazonaws.com"},"Action":"sts:AssumeRole"}]}'
  aws iam put-role-policy --role-name $NAME --policy-name ssm-read --policy-document "{
    \"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",
    \"Action\":[\"ssm:GetParameter\",\"ssm:GetParameters\"],
    \"Resource\":\"arn:aws:ssm:$REGION:$ACCOUNT:parameter/podcast/*\"}]}"
  aws iam create-instance-profile --instance-profile-name $NAME
  aws iam add-role-to-instance-profile --instance-profile-name $NAME --role-name $NAME
  sleep 10  # instance profile propagation
fi

AMI=$(aws ssm get-parameter \
  --name /aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id \
  --query Parameter.Value --output text)

ID=$(aws ec2 run-instances --image-id $AMI --instance-type $TYPE --key-name $NAME \
  --security-group-ids $SG --iam-instance-profile Name=$NAME \
  --block-device-mappings '[{"DeviceName":"/dev/sda1","Ebs":{"VolumeSize":30,"VolumeType":"gp3"}}]' \
  --metadata-options HttpTokens=required \
  --tag-specifications "ResourceType=instance,Tags=[{Key=Name,Value=$NAME}]" \
  --query 'Instances[0].InstanceId' --output text)
aws ec2 wait instance-running --instance-ids $ID
IP=$(aws ec2 describe-instances --instance-ids $ID --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)
echo "instance $ID at $IP"
echo "next: deploy/s3-setup.sh, then PODCAST_HOST=$IP make sync && ssh -i ~/.ssh/$NAME.pem ubuntu@$IP podcast/deploy/bootstrap.sh"
