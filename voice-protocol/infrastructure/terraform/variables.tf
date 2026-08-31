variable "region" {
  description = "AWS region"
  type        = string
  default     = "eu-central-1"
}

variable "environment" {
  description = "Environment name, used in resource names and tags"
  type        = string
  default     = "production"
}

variable "name_prefix" {
  description = "Prefix for every created resource"
  type        = string
  default     = "voice-protocol"
}

# --- networking (assumed to exist) -------------------------------------------

variable "vpc_id" {
  description = "VPC that hosts the EKS cluster"
  type        = string
}

variable "private_subnet_ids" {
  description = "Private subnets for RDS and ElastiCache"
  type        = list(string)
}

variable "eks_node_security_group_id" {
  description = "Security group attached to the EKS worker nodes; allowed to reach the database and cache"
  type        = string
}

variable "eks_oidc_provider_arn" {
  description = "ARN of the cluster's IAM OIDC provider, for IRSA"
  type        = string
}

variable "eks_oidc_provider_url" {
  description = "Issuer URL of the cluster's IAM OIDC provider, without the https:// scheme"
  type        = string
}

variable "kubernetes_namespace" {
  description = "Namespace the workloads run in"
  type        = string
  default     = "voice-protocol"
}

variable "kubernetes_service_account" {
  description = "Service account the API and workers run as"
  type        = string
  default     = "voice-protocol-api"
}

# --- storage ------------------------------------------------------------------

variable "bucket_name" {
  description = "Recordings bucket; must be globally unique"
  type        = string
}

variable "web_origins" {
  description = "Origins allowed to upload directly to the bucket from a browser"
  type        = list(string)
  default     = ["https://app.example.com"]
}

variable "abandoned_upload_expiry_days" {
  description = "Days before an incomplete multipart upload is cleaned up. Not a retention policy: it only reclaims parts from uploads the user abandoned."
  type        = number
  default     = 7
}

variable "noncurrent_version_expiry_days" {
  description = "Days a superseded object version is kept after being overwritten"
  type        = number
  default     = 30
}

# --- database -----------------------------------------------------------------

variable "db_instance_class" {
  type    = string
  default = "db.t4g.medium"
}

variable "db_allocated_storage_gb" {
  type    = number
  default = 50
}

variable "db_max_allocated_storage_gb" {
  description = "Upper bound for storage autoscaling"
  type        = number
  default     = 500
}

variable "db_name" {
  type    = string
  default = "voice_protocol"
}

variable "db_username" {
  type    = string
  default = "voice"
}

variable "db_password" {
  description = "Set through TF_VAR_db_password or a secrets manager data source; never commit it"
  type        = string
  sensitive   = true
}

variable "db_backup_retention_days" {
  type    = number
  default = 14
}

variable "db_deletion_protection" {
  type    = bool
  default = true
}

# --- cache / broker -----------------------------------------------------------

variable "redis_node_type" {
  type    = string
  default = "cache.t4g.small"
}

variable "redis_replica_count" {
  description = "Read replicas. Celery needs the primary; replicas exist for failover."
  type        = number
  default     = 1
}
