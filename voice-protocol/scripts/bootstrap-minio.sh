#!/bin/sh
# Prepare the local MinIO instance: create the bucket and allow the browser to
# PUT directly to it. Runs as a one-shot Compose service before the API starts.
#
# The bucket stays private — every object is reached through a presigned URL.
set -eu

ENDPOINT="${S3_ENDPOINT:-http://minio:9000}"
BUCKET="${S3_BUCKET:-voice-protocol}"
ACCESS_KEY="${S3_ACCESS_KEY:-minioadmin}"
SECRET_KEY="${S3_SECRET_KEY:-minioadmin}"
WEB_ORIGIN="${WEB_ORIGIN:-http://localhost:3000}"

echo "[minio] configuring alias for ${ENDPOINT}"
mc alias set vp "${ENDPOINT}" "${ACCESS_KEY}" "${SECRET_KEY}" >/dev/null

if mc ls "vp/${BUCKET}" >/dev/null 2>&1; then
  echo "[minio] bucket ${BUCKET} already exists"
else
  echo "[minio] creating bucket ${BUCKET}"
  mc mb "vp/${BUCKET}"
fi

# Direct-to-storage uploads are cross-origin (localhost:3000 -> localhost:9000),
# so the browser preflights them and needs ETag exposed to complete a multipart
# upload. AWS S3 needs the equivalent rule; see infrastructure/terraform.
cat >/tmp/cors.json <<JSON
{
  "CORSRules": [
    {
      "AllowedOrigins": ["${WEB_ORIGIN}"],
      "AllowedMethods": ["GET", "PUT", "HEAD"],
      "AllowedHeaders": ["*"],
      "ExposeHeaders": ["ETag", "Content-Range", "Accept-Ranges"],
      "MaxAgeSeconds": 3000
    }
  ]
}
JSON

if mc cors set "vp/${BUCKET}" /tmp/cors.json >/dev/null 2>&1; then
  echo "[minio] CORS rules applied for ${WEB_ORIGIN}"
else
  # `mc cors` landed in mc RELEASE.2024-05; older clients simply skip it and
  # the default MinIO policy already permits cross-origin PUTs.
  echo "[minio] CORS rules skipped (client does not support 'mc cors')"
fi

echo "[minio] ready"
