import csv
import os
import psycopg2


def baglan():
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=os.getenv("DB_PORT", "5432"),
        dbname=os.getenv("DB_NAME", "kredi_db"),
        user=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASSWORD", "123456"),
    )


def veriyi_yukle(csv_yolu="data/kredi_verisi.csv"):
    conn = baglan()
    cur = conn.cursor()

    # Daha once yuklendiyse tekrar ekleme yapma
    cur.execute("SELECT COUNT(*) FROM kredi_basvurulari;")
    mevcut = cur.fetchone()[0]
    if mevcut > 0:
        print(f"Veritabaninda zaten {mevcut} kayit var, yukleme atlandi.")
        cur.close()
        conn.close()
        return

    # Meslek adlarini id ile eslestir
    cur.execute("SELECT meslek_id, meslek_adi FROM meslekler;")
    meslek_sozluk = {adi: mid for mid, adi in cur.fetchall()}

    eklenen = 0
    with open(csv_yolu, mode="r", encoding="utf-8") as f:
        okuyucu = csv.DictReader(f)
        for satir in okuyucu:
            meslek_id = meslek_sozluk.get(satir["meslek_adi"])
            if meslek_id is None:
                continue

            cur.execute(
                """
                INSERT INTO musteriler (ad_soyad, yas, aylik_gelir, calisma_yili, ev_durumu, meslek_id)
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING musteri_id;
                """,
                (
                    satir["ad_soyad"],
                    int(satir["yas"]),
                    float(satir["aylik_gelir"]),
                    int(satir["calisma_yili"]),
                    satir["ev_durumu"],
                    meslek_id,
                ),
            )
            musteri_id = cur.fetchone()[0]

            cur.execute(
                """
                INSERT INTO kredi_basvurulari (
                    musteri_id, kredi_tutari, vade_ay, kredi_amaci, gecmis_gecikme, gercek_durum
                )
                VALUES (%s, %s, %s, %s, %s, %s);
                """,
                (
                    musteri_id,
                    float(satir["kredi_tutari"]),
                    int(satir["vade_ay"]),
                    satir["kredi_amaci"],
                    int(satir["gecmis_gecikme"]),
                    int(satir["gercek_durum"]),
                ),
            )
            eklenen += 1

    conn.commit()
    cur.close()
    conn.close()
    print(f"Toplam {eklenen} musteri ve kredi basvurusu veritabanina yuklendi.")


if __name__ == "__main__":
    veriyi_yukle()
