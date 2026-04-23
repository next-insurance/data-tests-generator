#--------------------------------------------------------------
# SNS topic (email notifications)
#--------------------------------------------------------------

resource "aws_sns_topic" "notifications" {
  name = "bedrock-qg-notifications"

  tags = merge(
    var.tags,
    {
      Name = "bedrock-qg-notifications"
    }
  )
}

resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.notifications.arn
  protocol  = "email"
  endpoint  = var.sns_email_recipient
}

resource "aws_ssm_parameter" "sns_topic_arn" {
  name        = "/bi/dev/quality-tests-sns-topic-arn"
  description = "ARN of the Bedrock QG notifications SNS topic"
  type        = "String"
  value       = aws_sns_topic.notifications.arn
}
