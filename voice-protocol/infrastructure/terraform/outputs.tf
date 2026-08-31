output "bucket_name" {
  description = "Value for S3_BUCKET"
  value       = aws_s3_bucket.recordings.id
}

output "bucket_region" {
  description = "Value for S3_REGION"
  value       = var.region
}

output "app_role_arn" {
  description = "Annotate the voice-protocol-api service account with this (eks.amazonaws.com/role-arn)"
  value       = aws_iam_role.app.arn
}

output "database_url" {
  description = "Value for DATABASE_URL"
  value       = "postgresql+psycopg://${var.db_username}:${urlencode(var.db_password)}@${aws_db_instance.main.address}:${aws_db_instance.main.port}/${var.db_name}"
  sensitive   = true
}

output "redis_url" {
  description = "Value for REDIS_URL. rediss:// because transit encryption is on."
  value       = "rediss://${aws_elasticache_replication_group.main.primary_endpoint_address}:6379/0"
}

output "redis_host_port" {
  description = "Value for KEDA's REDIS_HOST_PORT"
  value       = "${aws_elasticache_replication_group.main.primary_endpoint_address}:6379"
}
