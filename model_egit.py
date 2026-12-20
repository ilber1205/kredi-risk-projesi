import os
import time
import joblib
import pandas as pd
import psycopg2
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


SAYISAL_SUTUNLAR = [
    "yas",
    "aylik_gelir",
    "calisma_yili",
    "kredi_tutari",
    "vade_ay",
    "gecmis_gecikme",
]

KATEGORIK_SUTUNLAR = [
    "ev_durumu",
    "meslek_adi",
    "risk_grubu",
    "kredi_amaci",
]

VERI_SORGUSU = """
SELECT
    b.basvuru_id,
    m.yas,
    m.aylik_gelir,
    m.calisma_yili,
    m.ev_durumu,
    ms.meslek_adi,
    ms.risk_grubu,
    b.kredi_tutari,
    b.vade_ay,
    b.kredi_amaci,
    b.gecmis_gecikme,
    b.gercek_durum
FROM kredi_basvurulari b
INNER JOIN musteriler m ON b.musteri_id = m.musteri_id
INNER JOIN meslekler ms ON m.meslek_id = ms.meslek_id
WHERE b.gercek_durum IS NOT NULL
ORDER BY b.basvuru_id;
"""


def baglan():
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=os.getenv("DB_PORT", "5432"),
        dbname=os.getenv("DB_NAME", "kredi_db"),
        user=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASSWORD", "123456"),
    )


def veriyi_cek(conn):
    baslangic = time.perf_counter()
    with conn.cursor() as cur:
        cur.execute(VERI_SORGUSU)
        sutunlar = [desc[0] for desc in cur.description]
        satirlar = cur.fetchall()
    sorgu_ms = (time.perf_counter() - baslangic) * 1000
    df = pd.DataFrame(satirlar, columns=sutunlar)
    for col in SAYISAL_SUTUNLAR:
        df[col] = df[col].astype(float)
    df["gercek_durum"] = df["gercek_durum"].astype(int)
    print(f"PostgreSQL'den {len(df)} kayit {sorgu_ms:.2f} ms icinde cekildi.")
    return df, sorgu_ms


def pipeline_kur(siniflandirici):
    on_isleme = ColumnTransformer(
        transformers=[
            ("sayisal", StandardScaler(), SAYISAL_SUTUNLAR),
            ("kategorik", OneHotEncoder(handle_unknown="ignore"), KATEGORIK_SUTUNLAR),
        ]
    )
    return Pipeline(
        steps=[
            ("on_isleme", on_isleme),
            ("model", siniflandirici),
        ]
    )


def modelleri_egit_ve_kaydet(model_dosyasi="kredi_modeli.pkl"):
    conn = baglan()
    df, sorgu_ms = veriyi_cek(conn)
    df = df.dropna()

    X = df[SAYISAL_SUTUNLAR + KATEGORIK_SUTUNLAR]
    y = df["gercek_durum"]
    basvuru_idler = df["basvuru_id"]

    X_train, X_test, y_train, y_test, _, id_test = train_test_split(
        X, y, basvuru_idler, test_size=0.20, random_state=42, stratify=y
    )

    adaylar = [
        ("Logistic Regression", LogisticRegression(max_iter=1000, random_state=42)),
        ("Random Forest", RandomForestClassifier(n_estimators=100, random_state=42)),
    ]

    en_iyi = None
    sonuclar = []

    with conn.cursor() as cur:
        for ad, siniflandirici in adaylar:
            boru_hatti = pipeline_kur(siniflandirici)

            baslangic = time.perf_counter()
            boru_hatti.fit(X_train, y_train)
            egitim_ms = (time.perf_counter() - baslangic) * 1000

            tahminler = boru_hatti.predict(X_test)
            olasiliklar = boru_hatti.predict_proba(X_test)[:, 1]

            acc = accuracy_score(y_test, tahminler)
            prec = precision_score(y_test, tahminler, zero_division=0)
            rec = recall_score(y_test, tahminler, zero_division=0)
            f1 = f1_score(y_test, tahminler, zero_division=0)

            cur.execute(
                """
                INSERT INTO model_metrikleri (
                    algoritma, egitim_kayit_sayisi, test_kayit_sayisi,
                    accuracy, precision_degeri, recall_degeri, f1_skoru, egitim_suresi_ms
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING model_id;
                """,
                (
                    ad,
                    len(X_train),
                    len(X_test),
                    round(float(acc), 4),
                    round(float(prec), 4),
                    round(float(rec), 4),
                    round(float(f1), 4),
                    round(float(egitim_ms), 2),
                ),
            )
            model_id = cur.fetchone()[0]

            kayit = {
                "model_id": model_id,
                "algoritma": ad,
                "accuracy": round(float(acc), 4),
                "precision": round(float(prec), 4),
                "recall": round(float(rec), 4),
                "f1": round(float(f1), 4),
                "egitim_ms": round(float(egitim_ms), 2),
                "pipeline": boru_hatti,
                "tahminler": tahminler,
                "olasiliklar": olasiliklar,
            }
            sonuclar.append(kayit)
            print(
                f"[{ad}] model_id={model_id} | Accuracy={acc:.4f} | "
                f"Precision={prec:.4f} | Recall={rec:.4f} | F1={f1:.4f} | Sure={egitim_ms:.1f} ms"
            )

            if en_iyi is None or kayit["f1"] > en_iyi["f1"]:
                en_iyi = kayit

        # En iyi modelin test tahminlerini tahmin_sonuclari tablosuna yaz
        # karar_ozeti sutunu gonderilmiyor -> trg_karar_ozeti trigger'i otomatik dolduruyor
        for bid, sinif, olasilik in zip(
            id_test, en_iyi["tahminler"], en_iyi["olasiliklar"]
        ):
            cur.execute(
                """
                INSERT INTO tahmin_sonuclari (basvuru_id, model_id, tahmin_sinifi, risk_olasiligi)
                VALUES (%s, %s, %s, %s);
                """,
                (int(bid), int(en_iyi["model_id"]), int(sinif), round(float(olasilik), 4)),
            )

    conn.commit()
    conn.close()

    # Flask tarafinda canli tahmin icin en iyi modeli ve model_id bilgisini kaydet
    paket = {
        "model_id": en_iyi["model_id"],
        "algoritma": en_iyi["algoritma"],
        "pipeline": en_iyi["pipeline"],
    }
    joblib.dump(paket, model_dosyasi)
    print(
        f"\nEn iyi model: {en_iyi['algoritma']} (F1={en_iyi['f1']}) -> '{model_dosyasi}' kaydedildi."
    )
    print(f"Test setindeki {len(id_test)} tahmin veritabanina yazildi.")
    return sonuclar, en_iyi, sorgu_ms


if __name__ == "__main__":
    modelleri_egit_ve_kaydet()
