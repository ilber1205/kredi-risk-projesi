# Kredi Riski Sınıflandırma Sistemi (PostgreSQL + ML + Docker)

Veritabanı Yönetim Sistemleri dersi dönem projesi. PostgreSQL 16 üzerinde 3NF olarak tutulan kredi başvuru verilerini SQL `JOIN` ile çekip Logistic Regression ve Random Forest modellerini eğitir, tahmin ve metrikleri tekrar veritabanına kaydeder.

## Klasör Yapısı

- `sql/init.sql` : 5 tablo, 4 indeks, trigger (`trg_karar_ozeti`) ve stored procedure (`sp_basvuru_durum_guncelle`)
- `data/kredi_verisi.csv` : 1000 kayıtlık başlangıç veri seti
- `veriyi_yukle.py` : Başlangıç verisini PostgreSQL'e aktaran betik
- `model_egit.py` : Veritabanından `INNER JOIN` ile veriyi çekip modelleri eğiten ve sonuçları DB'ye yazan kod
- `app.py` & `templates/index.html` : Flask web arayüzü ve REST API uç noktaları
- `Dockerfile` & `docker-compose.yml` : PostgreSQL ve Flask container yapılandırması
- `diyagramlar/` : Sistem mimarisi ve ER diyagramı

## Çalıştırma

Docker Desktop açıkken proje klasöründe:

```bash
docker compose up -d --build
```

Tarayıcıdan `http://localhost:5000` adresine girilebilir.

## API Uç Noktaları

- `GET /api/metrikler`
- `GET /api/tahminler`
- `POST /api/tahmin-et`
- `POST /api/durum-guncelle`
- `POST /api/model-egit`

## Proje Bağlantıları

- **Medium Yazısı (Docker Kurulumu ve Detaylar):** https://medium.com/@ilberturkyilmaz/docker-postgresql-ve-scikit-learn-ile-kredi-riski-tahmin-projesi-9b96e4744fea
- **YouTube Demo Videosu:** https://youtu.be/aazEwMlkBp4
