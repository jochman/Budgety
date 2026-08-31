# Terraform

Provisions the AWS resources Voice Protocol needs that a Kubernetes manifest
cannot express: the recordings bucket (with the CORS rules direct browser
uploads depend on and the lifecycle rules retention depends on), the Postgres
and Redis instances, and the IAM role the API and workers assume through IRSA.

This is a starting point, not a turnkey landing zone. It assumes a VPC and an
EKS cluster already exist and takes their identifiers as inputs.

```bash
cd infrastructure/terraform
terraform init
terraform plan  -var-file=environments/production.tfvars
terraform apply -var-file=environments/production.tfvars
```

Then wire the outputs into the cluster:

```bash
kubectl -n voice-protocol create secret generic voice-protocol-secrets \
  --from-literal=DATABASE_URL="$(terraform output -raw database_url)" \
  --from-literal=REDIS_URL="$(terraform output -raw redis_url)" \
  ...
```

## What is deliberately not here

- **Static S3 keys.** The bucket policy grants access to an IAM role that the
  service account assumes; there are no long-lived credentials to leak.
- **Secret values.** `terraform output` prints connection strings assembled from
  a password you supply out of band (Secrets Manager, SSM, `TF_VAR_db_password`).
  Nothing sensitive is written to the state by this module beyond what AWS
  itself stores.
- **GPU node groups.** Cluster capacity is cluster-owned; see
  `docs/deployment.md` for the labels and taints the GPU workers expect.
