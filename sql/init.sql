
CREATE TABLE IF NOT EXISTS meslekler (
    meslek_id SERIAL PRIMARY KEY,
    meslek_adi VARCHAR(60) NOT NULL UNIQUE,
    risk_grubu VARCHAR(20) NOT NULL
);

CREATE TABLE IF NOT EXISTS musteriler (
    musteri_id SERIAL PRIMARY KEY,
    ad_soyad VARCHAR(80) NOT NULL,
    yas INT NOT NULL CHECK (yas >= 18 AND yas <= 100),
    aylik_gelir NUMERIC(12, 2) NOT NULL CHECK (aylik_gelir > 0),
    calisma_yili INT NOT NULL CHECK (calisma_yili >= 0),
    ev_durumu VARCHAR(20) NOT NULL,
    meslek_id INT NOT NULL REFERENCES meslekler(meslek_id),
    kayit_tarihi TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS kredi_basvurulari (
    basvuru_id SERIAL PRIMARY KEY,
    musteri_id INT NOT NULL REFERENCES musteriler(musteri_id) ON DELETE CASCADE,
    kredi_tutari NUMERIC(12, 2) NOT NULL CHECK (kredi_tutari > 0),
    vade_ay INT NOT NULL CHECK (vade_ay > 0),
    kredi_amaci VARCHAR(40) NOT NULL,
    gecmis_gecikme INT NOT NULL DEFAULT 0 CHECK (gecmis_gecikme >= 0),
    gercek_durum INT NULL CHECK (gercek_durum IN (0, 1)),
    basvuru_tarihi TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS model_metrikleri (
    model_id SERIAL PRIMARY KEY,
    algoritma VARCHAR(50) NOT NULL,
    egitim_kayit_sayisi INT NOT NULL,
    test_kayit_sayisi INT NOT NULL,
    accuracy NUMERIC(5, 4) NOT NULL,
    precision_degeri NUMERIC(5, 4) NOT NULL,
    recall_degeri NUMERIC(5, 4) NOT NULL,
    f1_skoru NUMERIC(5, 4) NOT NULL,
    egitim_suresi_ms NUMERIC(10, 2) NOT NULL,
    egitim_tarihi TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS tahmin_sonuclari (
    tahmin_id SERIAL PRIMARY KEY,
    basvuru_id INT NOT NULL REFERENCES kredi_basvurulari(basvuru_id) ON DELETE CASCADE,
    model_id INT NOT NULL REFERENCES model_metrikleri(model_id),
    tahmin_sinifi INT NOT NULL CHECK (tahmin_sinifi IN (0, 1)),
    risk_olasiligi NUMERIC(5, 4) NOT NULL,
    karar_ozeti VARCHAR(40),
    tahmin_tarihi TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Sik sorgulanan sutunlar icin indeksler
CREATE INDEX IF NOT EXISTS idx_musteriler_meslek_id ON musteriler(meslek_id);
CREATE INDEX IF NOT EXISTS idx_basvurular_musteri_id ON kredi_basvurulari(musteri_id);
CREATE INDEX IF NOT EXISTS idx_basvurular_gercek_durum ON kredi_basvurulari(gercek_durum);
CREATE INDEX IF NOT EXISTS idx_tahmin_basvuru_id ON tahmin_sonuclari(basvuru_id);

-- Trigger: Tahmin kaydedilirken risk olasiligina gore karar ozetini otomatik yazar
CREATE OR REPLACE FUNCTION fn_karar_ozeti_belirle()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.risk_olasiligi >= 0.70 THEN
        NEW.karar_ozeti := 'Yuksek Risk - Red';
    ELSIF NEW.risk_olasiligi >= 0.40 THEN
        NEW.karar_ozeti := 'Orta Risk - Inceleme';
    ELSE
        NEW.karar_ozeti := 'Dusuk Risk - Onay';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_karar_ozeti ON tahmin_sonuclari;
CREATE TRIGGER trg_karar_ozeti
BEFORE INSERT ON tahmin_sonuclari
FOR EACH ROW
EXECUTE FUNCTION fn_karar_ozeti_belirle();

-- Stored Procedure: Basvurunun gercek odeme sonucunu guncellemek icin
CREATE OR REPLACE PROCEDURE sp_basvuru_durum_guncelle(
    p_basvuru_id INT,
    p_yeni_durum INT
)
LANGUAGE plpgsql
AS $$
BEGIN
    UPDATE kredi_basvurulari
    SET gercek_durum = p_yeni_durum
    WHERE basvuru_id = p_basvuru_id;
END;
$$;

-- Meslek referans verileri
INSERT INTO meslekler (meslek_adi, risk_grubu) VALUES
    ('Muhendis', 'Dusuk'),
    ('Doktor', 'Dusuk'),
    ('Ogretmen', 'Dusuk'),
    ('Memur', 'Dusuk'),
    ('Teknisyen', 'Orta'),
    ('Satis Temsilcisi', 'Orta'),
    ('Esnaf', 'Orta'),
    ('Serbest Calisan', 'Yuksek'),
    ('Ogrenci', 'Yuksek')
ON CONFLICT (meslek_adi) DO NOTHING;
