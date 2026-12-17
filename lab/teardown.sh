#!/bin/bash
# teardown.sh — 銷毀 hwyuan RKE2 資源（terminate 4 台 + 刪 SG）。請勿自動執行。
set -euo pipefail
export AWS_PROFILE=hwyuan AWS_DEFAULT_REGION=us-west-2 AWS_PAGER=""

IDS=$(aws ec2 describe-instances \
  --filters "Name=tag:project,Values=hwyuan" "Name=instance-state-name,Values=running,stopped,pending" \
  --query 'Reservations[].Instances[].InstanceId' --output text)

if [ -n "$IDS" ]; then
  echo "Terminating: $IDS"
  aws ec2 terminate-instances --instance-ids $IDS --query 'TerminatingInstances[].InstanceId' --output text
  aws ec2 wait instance-terminated --instance-ids $IDS
fi

SG=$(aws ec2 describe-security-groups --group-names hwyuan-lab-sg \
  --query 'SecurityGroups[].GroupId' --output text)
if [ -n "$SG" ] && [ "$SG" != "None" ]; then
  echo "Deleting SG: $SG"
  aws ec2 delete-security-group --group-id "$SG"
fi
echo "Teardown done."