#!/usr/bin/env bash
set -euo pipefail

# Run this script on an Ubuntu 22.04/24.04 EC2 instance (t3.small) inside the repo root.
REPO_DIR="$(cd "$(dirname "$0")" && pwd)"
S3_BUCKET_NAME="${S3_BUCKET:-andaaz-se-media-997318700486}"
REGION="${AWS_REGION:-ap-south-1}"

echo "=== 1. Installing system packages (Python, FFmpeg, OpenCV deps, Caddy) ==="
sudo apt-get update -y
sudo apt-get install -y python3 python3-venv python3-pip ffmpeg libglib2.0-0 debian-keyring debian-archive-keyring apt-transport-https curl

if ! command -v caddy >/dev/null 2>&1; then
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list >/dev/null
  sudo apt-get update -y
  sudo apt-get install -y caddy
fi

echo "=== 2. Setting up Python virtual environment ==="
cd "$REPO_DIR/backend"
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt

cat > "$REPO_DIR/backend/.env" <<EOF
PIPELINE_MODE=auto
AWS_REGION=${REGION}
S3_BUCKET=${S3_BUCKET_NAME}
BEDROCK_MODEL_ID=apac.amazon.nova-pro-v1:0
EOF

echo "=== 2b. Syncing heavy demo videos from S3 (if present) ==="
"$REPO_DIR/backend/.venv/bin/python" - <<PY || true
import boto3
from pathlib import Path
s3 = boto3.client("s3", region_name="${REGION}")
out_dir = Path("${REPO_DIR}/test_videos")
out_dir.mkdir(parents=True, exist_ok=True)
resp = s3.list_objects_v2(Bucket="${S3_BUCKET_NAME}", Prefix="demo_videos/")
for obj in resp.get("Contents", []):
    key = obj["Key"]
    name = Path(key).name
    if name and not (out_dir / name).exists():
        print("Downloading", name, "from S3...")
        s3.download_file("${S3_BUCKET_NAME}", key, str(out_dir / name))
PY

echo "=== 2c. Fetching public YouTube test clips if missing after S3 sync ==="
YTDLP="$REPO_DIR/backend/.venv/bin/yt-dlp"
mkdir -p "$REPO_DIR/test_videos"
if [ ! -f "$REPO_DIR/test_videos/telugu_clip1.mp4" ]; then
  "$YTDLP" -f "mp4/best[height<=720]" -o "$REPO_DIR/test_videos/telugu_clip1.mp4" "https://youtube.com/shorts/t70Lct_IAw0" || true
fi
if [ ! -f "$REPO_DIR/test_videos/telugu_clip2.mp4" ]; then
  "$YTDLP" -f "mp4/best[height<=720]" -o "$REPO_DIR/test_videos/telugu_clip2.mp4" "https://youtube.com/shorts/yFoPEs18ISA" || true
fi
if [ ! -f "$REPO_DIR/test_videos/hindi_gajar_halwa.mp4" ]; then
  "$YTDLP" -f "mp4/best[height<=720]" --download-sections "*0:00-1:10" -o "$REPO_DIR/test_videos/hindi_gajar_halwa.mp4" "https://www.youtube.com/watch?v=cF4Or-EU6Ls" || true
fi

echo "=== 3. Creating systemd service for FastAPI backend ==="
sudo tee /etc/systemd/system/andaaz-se.service >/dev/null <<EOF
[Unit]
Description=Andaaz Se FastAPI Backend
After=network.target

[Service]
User=${USER}
WorkingDirectory=${REPO_DIR}/backend
ExecStart=${REPO_DIR}/backend/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now andaaz-se

echo "=== 4. Configuring Caddy automatic HTTPS via sslip.io ==="
TOKEN=$(curl -s -X PUT "http://169.254.169.254/latest/api/token" -H "X-aws-ec2-metadata-token-ttl-seconds: 21600")
PUBLIC_IP=$(curl -s -H "X-aws-ec2-metadata-token: $TOKEN" http://169.254.169.254/latest/meta-data/public-ipv4)
DOMAIN="${PUBLIC_IP}.sslip.io"

sudo tee /etc/caddy/Caddyfile >/dev/null <<EOF
${DOMAIN} {
    reverse_proxy 127.0.0.1:8000
}
EOF

sudo systemctl enable --now caddy
sudo systemctl reload caddy

echo ""
echo "=== DONE! ==="
echo "Backend HTTPS URL: https://${DOMAIN}"
echo "Test health:       curl https://${DOMAIN}/api/health"
echo "Set NEXT_PUBLIC_API_BASE=https://${DOMAIN} in AWS Amplify!"
echo "Optional (populate 5 pre-compiled demo recipes): cd ${REPO_DIR} && backend/.venv/bin/python backend/run_local_demo.py"
