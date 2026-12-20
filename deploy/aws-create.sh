#!/bin/bash
# Creates the AWS resources for the app. Run it once in AWS CloudShell (ap-south-1):
#   curl -fsSL https://raw.githubusercontent.com/ABHISEK45/fact-check-agent/main/deploy/aws-create.sh | bash
# CloudShell uses your console sign-in, so no access keys are needed.
set -euo pipefail
export AWS_REGION=ap-south-1 AWS_PAGER=""
NAME=factcheck
TYPE=t3.micro
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)

echo "1/5 IAM role for the instance (Session Manager, CloudWatch, read /factcheck/* secrets)"
aws iam create-role --role-name $NAME-ec2-role --assume-role-policy-document '{
  "Version": "2012-10-17",
  "Statement": [{"Effect": "Allow", "Principal": {"Service": "ec2.amazonaws.com"}, "Action": "sts:AssumeRole"}]}' >/dev/null
aws iam attach-role-policy --role-name $NAME-ec2-role --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
aws iam attach-role-policy --role-name $NAME-ec2-role --policy-arn arn:aws:iam::aws:policy/CloudWatchAgentServerPolicy
aws iam put-role-policy --role-name $NAME-ec2-role --policy-name read-factcheck-secrets --policy-document "{
  \"Version\": \"2012-10-17\",
  \"Statement\": [{\"Effect\": \"Allow\", \"Action\": [\"ssm:GetParametersByPath\", \"ssm:GetParameters\"],
    \"Resource\": [\"arn:aws:ssm:$AWS_REGION:$ACCOUNT:parameter/factcheck\", \"arn:aws:ssm:$AWS_REGION:$ACCOUNT:parameter/factcheck/*\"]}]}"
aws iam create-instance-profile --instance-profile-name $NAME-ec2-profile >/dev/null
aws iam add-role-to-instance-profile --instance-profile-name $NAME-ec2-profile --role-name $NAME-ec2-role
sleep 15  # a new instance profile takes a few seconds to be usable

echo "2/5 Security group: only HTTP and HTTPS in, no SSH (we use Session Manager)"
VPC=$(aws ec2 describe-vpcs --filters Name=is-default,Values=true --query 'Vpcs[0].VpcId' --output text)
SG=$(aws ec2 create-security-group --group-name $NAME-web --description "Fact Check Agent: HTTP and HTTPS only" \
  --vpc-id "$VPC" --query GroupId --output text)
aws ec2 authorize-security-group-ingress --group-id "$SG" --ip-permissions \
  'IpProtocol=tcp,FromPort=80,ToPort=80,IpRanges=[{CidrIp=0.0.0.0/0}]' \
  'IpProtocol=tcp,FromPort=443,ToPort=443,IpRanges=[{CidrIp=0.0.0.0/0}]' >/dev/null

echo "3/5 Ubuntu 24.04 instance ($TYPE) that sets itself up on first boot"
AMI=$(aws ssm get-parameter --name /aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id \
  --query Parameter.Value --output text)
cat > /tmp/user-data.sh <<'USERDATA'
#!/bin/bash
git clone https://github.com/ABHISEK45/fact-check-agent /opt/factcheck
bash /opt/factcheck/deploy/setup.sh > /var/log/factcheck-setup.log 2>&1
USERDATA
INSTANCE=$(aws ec2 run-instances --image-id "$AMI" --instance-type $TYPE \
  --iam-instance-profile Name=$NAME-ec2-profile --security-group-ids "$SG" \
  --metadata-options HttpTokens=required,HttpEndpoint=enabled \
  --user-data file:///tmp/user-data.sh \
  --tag-specifications "ResourceType=instance,Tags=[{Key=Name,Value=$NAME}]" \
  --query 'Instances[0].InstanceId' --output text)
aws ec2 wait instance-running --instance-ids "$INSTANCE"

echo "4/5 Elastic IP, so the address survives a stop and start"
ALLOC=$(aws ec2 allocate-address --domain vpc --tag-specifications "ResourceType=elastic-ip,Tags=[{Key=Name,Value=$NAME}]" \
  --query AllocationId --output text)
aws ec2 associate-address --instance-id "$INSTANCE" --allocation-id "$ALLOC" >/dev/null
IP=$(aws ec2 describe-addresses --allocation-ids "$ALLOC" --query 'Addresses[0].PublicIp' --output text)

echo "5/5 CloudWatch alarm: average CPU above 80% for 10 minutes"
aws cloudwatch put-metric-alarm --alarm-name $NAME-high-cpu --namespace AWS/EC2 --metric-name CPUUtilization \
  --dimensions Name=InstanceId,Value="$INSTANCE" --statistic Average --period 300 --evaluation-periods 2 \
  --threshold 80 --comparison-operator GreaterThanThreshold

echo
echo "Instance: $INSTANCE   Elastic IP: $IP"
echo "App (after setup and secrets): http://$IP   HTTPS name later: https://${IP//./-}.sslip.io"
