#!/bin/sh
# Cài hoặc cập nhật bot lái xe trên một server: Catalog API + trang chat (proxy Dify Cloud, có khung chọn tiêu chí).
# Chạy trên server, trong bản clone của repo BookingCare/dify. Cần Docker (có docker compose).
#
# Lần đầu:
#   sudo DOMAIN=laixe.bookingcare.vn EMAIL=<email nhận thông báo SSL> sh he_thong/deploy_lai_xe/setup.sh
# Cập nhật code / dữ liệu (dùng lại cấu hình đã lưu ở <DIR>/.env):
#   git pull && sudo sh he_thong/deploy_lai_xe/setup.sh
#
# Biến (lưu vào <DIR>/.env sau lần chạy đầu, lần sau chỉ cần truyền cái muốn đổi):
#   DOMAIN      tên miền                               (bắt buộc lần đầu)
#   EMAIL       email đăng ký Let's Encrypt            (bắt buộc khi SSL=1 và chưa có chứng chỉ)
#   SSL         1 = tự xin chứng chỉ Let's Encrypt;    0 = chỉ http (sau load balancer / thử nghiệm)   [1]
#   APP_CODE    mã app Dify Cloud mở ở trang chủ                                          [2SRQSFcWYtvqzkT8]
#   DIR         thư mục cài đặt                                                           [/srv/laixe]
#   HTTP_PORT, HTTPS_PORT  cổng trên máy                                                  [80, 443]
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
DIR=${DIR:-/srv/laixe}

say() { printf '\n==> %s\n' "$*"; }
die() { printf '\nLỖI: %s\n' "$*" >&2; exit 1; }

# ---- cấu hình: biến môi trường > <DIR>/.env > mặc định
_env() { [ -f "$DIR/.env" ] && sed -n "s/^$1=//p" "$DIR/.env" | tail -1 || true; }
DOMAIN=${DOMAIN:-$(_env DOMAIN)}
EMAIL=${EMAIL:-$(_env EMAIL)}
SSL=${SSL:-$(_env SSL)};                SSL=${SSL:-1}
APP_CODE=${APP_CODE:-$(_env APP_CODE)}; APP_CODE=${APP_CODE:-2SRQSFcWYtvqzkT8}
HTTP_PORT=${HTTP_PORT:-$(_env HTTP_PORT)};   HTTP_PORT=${HTTP_PORT:-80}
HTTPS_PORT=${HTTPS_PORT:-$(_env HTTPS_PORT)}; HTTPS_PORT=${HTTPS_PORT:-443}
if [ "$SSL" = 1 ]; then BASE="https://$DOMAIN/catalog"; else BASE="http://$DOMAIN/catalog"; fi

[ -n "$DOMAIN" ] || die "chưa có DOMAIN (ví dụ DOMAIN=laixe.bookingcare.vn)"
command -v docker >/dev/null || die "chưa cài Docker"
docker compose version >/dev/null 2>&1 || die "Docker chưa có plugin compose (docker compose)"
for f in he_thong/catalog/app.py du_lieu chat_frontend/an_avatar.conf he_thong/catalog/openapi_cloud.json; do
  [ -e "$REPO/$f" ] || die "không thấy $REPO/$f – chạy script từ bản clone đầy đủ của repo"
done
CERT="$DIR/certbot/conf/live/$DOMAIN/fullchain.pem"
if [ "$SSL" = 1 ] && [ ! -f "$CERT" ] && [ -z "$EMAIL" ]; then
  die "lần đầu xin SSL cần EMAIL (email nhận thông báo hết hạn của Let's Encrypt)"
fi

# ---- chép code, dữ liệu, giao diện
say "Chép code và dữ liệu vào $DIR"
mkdir -p "$DIR/app" "$DIR/frontend/html" "$DIR/nginx" "$DIR/nhat_ky" "$DIR/certbot/conf" "$DIR/certbot/www"
rm -rf "$DIR/app/catalog" "$DIR/app/du_lieu"
cp -R "$REPO/he_thong/catalog" "$DIR/app/catalog"
cp -R "$REPO/du_lieu" "$DIR/app/du_lieu"
cp "$REPO/chat_frontend/an_avatar.conf" "$DIR/frontend/"
cp "$REPO/chat_frontend/logo_bookingcare.svg" "$REPO/chat_frontend/logo_bookingcare.png" "$DIR/frontend/html/"
cp "$REPO/chat_frontend/favicon_32.png" "$DIR/frontend/html/favicon.ico"
cp "$HERE/docker-compose.yml" "$DIR/"
sed "s/__APP_CODE__/$APP_CODE/g" "$HERE/locations.conf" > "$DIR/nginx/locations.conf"

cat > "$DIR/.env" <<EOF
DOMAIN=$DOMAIN
EMAIL=$EMAIL
SSL=$SSL
APP_CODE=$APP_CODE
HTTP_PORT=$HTTP_PORT
HTTPS_PORT=$HTTPS_PORT
PUBLIC_URL=$BASE
EOF

# ---- nginx: server http (luôn có, phục vụ xác minh Let's Encrypt), server https khi đã có chứng chỉ
write_site() { # $1 = http | https
  {
    echo "# sinh bởi setup.sh – sửa locations.conf / setup.sh trong repo, không sửa file này"
    echo "server {"
    echo "  listen 80;"
    echo "  server_name $DOMAIN;"
    echo "  resolver 127.0.0.11 valid=30s;"
    echo "  client_max_body_size 50m;"
    echo "  absolute_redirect off;"
    echo "  location /.well-known/acme-challenge/ { root /var/www/certbot; }"
    if [ "$1" = https ]; then
      echo "  location / { return 301 https://\$host\$request_uri; }"
      echo "}"
      echo "server {"
      echo "  listen 443 ssl;"
      echo "  http2 on;"
      echo "  server_name $DOMAIN;"
      echo "  resolver 127.0.0.11 valid=30s;"
      echo "  client_max_body_size 50m;"
      echo "  absolute_redirect off;"
      echo "  ssl_certificate     /etc/letsencrypt/live/$DOMAIN/fullchain.pem;"
      echo "  ssl_certificate_key /etc/letsencrypt/live/$DOMAIN/privkey.pem;"
      echo "  ssl_protocols TLSv1.2 TLSv1.3;"
      echo "  ssl_session_cache shared:SSL:10m;"
    fi
    echo "  include /etc/nginx/laixe/locations.conf;"
    echo "}"
  } > "$DIR/nginx/site.conf"
}

cd "$DIR"
if [ "$SSL" = 1 ] && [ ! -f "$CERT" ]; then
  say "Xin chứng chỉ SSL cho $DOMAIN (DNS phải đã trỏ về server này, cổng 80 mở ra Internet)"
  write_site http
  docker compose up -d
  docker compose run --rm certbot certonly --webroot -w /var/www/certbot -d "$DOMAIN" \
    --email "$EMAIL" --agree-tos --no-eff-email --non-interactive
fi
[ "$SSL" = 1 ] && write_site https || write_site http

# ---- chạy / cập nhật
say "Khởi động dịch vụ"
docker compose pull -q
docker compose up -d
docker compose restart catalog   # nạp lại code .py (dữ liệu thì catalog tự nạp khi file đổi)
docker compose exec -T nginx nginx -t
docker compose exec -T nginx nginx -s reload

# ---- gia hạn SSL tự động (cron mỗi ngày, certbot chỉ gia hạn khi gần hết hạn)
if [ "$SSL" = 1 ] && [ -d /etc/cron.d ]; then
  cat > /etc/cron.d/laixe-certbot <<EOF
17 3 * * * root cd $DIR && docker compose run --rm certbot renew -q && docker compose exec -T nginx nginx -s reload
EOF
fi

# ---- schema cho custom tool trên Dify Cloud
sed "s#\"url\": \"[^\"]*\"#\"url\": \"$BASE\"#" "$REPO/he_thong/catalog/openapi_cloud.json" > "$DIR/openapi_lai_xe.json"

# ---- kiểm tra
say "Kiểm tra"
ok=0
for i in 1 2 3 4 5 6 7 8 9 10; do
  if docker compose exec -T nginx wget -qO- http://catalog:8000/health >/dev/null 2>&1; then ok=1; break; fi
  sleep 2
done
[ "$ok" = 1 ] && echo "Catalog: OK" || die "Catalog không trả lời – xem: cd $DIR && docker compose logs catalog"

cat <<EOF

Xong. Trang chat:   ${BASE%/catalog}/
       Catalog API: $BASE/health
       Lượt khách bấm "Xem số điện thoại": $BASE/xem_sdt

Việc còn lại trên Dify Cloud (chỉ làm lần đầu hoặc khi đổi domain):
  1. Tools -> Custom -> tạo tool mới (ví dụ catalog_lai_xe), dán schema:  $DIR/openapi_lai_xe.json
     KHÔNG sửa tool catalog_bookingcare: bot gói khám đang dùng nó.
  2. Ghi id tool mới vào he_thong/bot_lai_xe/.env.cloud (DIFY_TOOL_PROVIDER_ID=...), rồi chạy
     DIFY_NOI=cloud python3 he_thong/scripts/build_chatflow_lai_xe.py
     và import he_thong/bot_lai_xe/chatflow_lai_xe.cloud.yml vào app lái xe, Publish.
EOF
