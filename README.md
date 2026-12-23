# MDM — Android Multi-Device Management Platform

Kendi (veya açıkça yönetim izni verilmiş) Android cihazlarını tek panelden yönetmek için.
**İlke:** istemci uygulama gizli çalışmaz, her hassas veri/yetenek cihaz sahibinin açık izniyle çalışır,
izinler geri alınabilir ve Android güvenlik mekanizmaları atlatılmaz.

## Bileşenler
| Klasör | İçerik | Durum |
|---|---|---|
| `backend/` | FastAPI + SQLAlchemy (async) + PostgreSQL, WebSocket | Çalışıyor, testli |
| `admin-panel/` | React + TypeScript + Tailwind v4 (dark mode) | Çalışıyor |
| `android-client/` | Kotlin + Jetpack Compose istemci | Kod yazıldı, **henüz derlenmedi** (CI ile derlenecek) |
| `deploy/`, `docker-compose.yml` | Docker Compose + nginx | Yazıldı, imaj derlemesi doğrulanmadı |

## Geliştirme ortamında çalıştırma
```bash
# 1) PostgreSQL (mdm/mdm kullanıcısı ve mdm veritabanı)
# 2) Backend
cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
MDM_DATABASE_URL=postgresql+asyncpg://mdm:mdm@localhost:5432/mdm \
MDM_SECRET_KEY=$(python3 -c "import secrets;print(secrets.token_urlsafe(48))") \
.venv/bin/uvicorn app.main:app --port 8000          # API belgeleri: /api/docs (yalnız development)
# 3) Panel (API'yi /api üzerinden vekiller)
cd admin-panel && npm install && npm run dev          # http://localhost:5173
```
Şifre sıfırlama e-postası henüz gönderilmez; geliştirmede bağlantı backend log'una yazılır.

## Testler
```bash
cd backend && .venv/bin/python -m pytest -q                       # SQLite
MDM_TEST_DATABASE_URL=postgresql+asyncpg://mdm:mdm@localhost:5432/mdm_test .venv/bin/python -m pytest -q   # PostgreSQL
cd admin-panel && npm run typecheck && npm run build
```

## Docker
```bash
cp .env.example .env   # POSTGRES_PASSWORD ve MDM_SECRET_KEY değerlerini doldurun
docker compose up --build   # panel: http://localhost:8080
```
Production için HTTPS şarttır: `deploy/nginx/tls.conf.example`, `MDM_ENV=production`, `MDM_COOKIE_SECURE=true`.

Güncelleme: yeni sürümü açın, **eski `.env` dosyasını kopyalayın**, `docker compose up -d --build` çalıştırın (şema Alembic ile otomatik yükselir). Şema değişikliği yaparken `backend/app/migrations/versions/` altına yeni göç ekleyin.

Proje kararları: `ARCHITECTURE.md`; ilerleme ve sıradaki işler: `PROJECT_STATUS.md`.
