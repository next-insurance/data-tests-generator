#--------------------------------------------------------------
# IAM Role for Bedrock Knowledge Base (Redshift access)
#--------------------------------------------------------------

resource "aws_iam_role" "bedrock_knowledge_base_role" {
  name                 = "bedrock_knowledge_base_redshift_qg_role"
  max_session_duration = 3600

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Principal = {
          Service = "bedrock.amazonaws.com"
        }
        Action = "sts:AssumeRole"
        Condition = {
          StringEquals = {
            "aws:SourceAccount" = var.account_id
          }
          ArnLike = {
            "aws:SourceArn" = "arn:aws:bedrock:${var.region}:${var.account_id}:knowledge-base/*"
          }
        }
      }
    ]
  })

  tags = var.tags
}

#--------------------------------------------------------------
# IAM Policy for Bedrock Knowledge Base - Redshift & Secrets Manager Access
#--------------------------------------------------------------

resource "aws_iam_role_policy" "bedrock_knowledge_base_policy" {
  name = "bedrock_knowledge_base_redshift_qg_policy"
  role = aws_iam_role.bedrock_knowledge_base_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "KBpolicy"
        Effect = "Allow"
        Action = [
          "redshift-data:*",
          "sqlworkbench:*",
          "secretsmanager:*",
          "sqlworkbench:*",
          "bedrock:*",
          "redshift-serverless:*"
        ]
        Resource = "*"
      }
    ]
  })
}
