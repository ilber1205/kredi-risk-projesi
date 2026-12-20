import os
import joblib
import pandas as pd
import psycopg2
from flask import Flask, jsonify, redirect, render_template, request, url_for

from model_egit import modelleri_egit_ve_kaydet
from veriyi_yukle import veriyi_yukle

app = Flask(__name__)
MODEL_DOSYASI = "kredi_modeli.pkl"


def baglan():
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=os.getenv("DB_PORT", "5432"),
        dbname=os.getenv("DB_NAME", "kredi_db"),
        user=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASSWORD", "123456"),
    )


def modeli_getir():
    if not os.path.exists(MODEL_DOSYASI):
        modelleri_egit_ve_kaydet(MODEL_DOSYASI)
    return joblib.load(MODEL_DOSYASI)


def baslangic_hazirligi():
    veriyi_yukle()
    if not os.path.exists(MODEL_DOSYASI):
        modelleri_egit_ve_kaydet(MODEL_DOSYASI)


def yeni_basvuru_ve_tahmin(veri):
    paket = modeli_getir()
    pipeline = paket["pipeline"]
    model_id = paket["model_id"]

    conn = baglan()
    with conn.cursor() as cur:
        cur.execute(
            "SELECT meslek_id, risk_grubu FROM meslekler WHERE meslek_adi = %s;",
            (veri["meslek_adi"],),
        )
        satir = cur.fetchone()
        if satir is None:
            conn.close()
            raise ValueError("Gecersiz meslek adi.")
        meslek_id, risk_grubu = satir

        cur.execute(
            """
            INSERT INTO musteriler (ad_soyad, yas, aylik_gelir, calisma_yili, ev_durumu, meslek_id)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING musteri_id;
            """,
            (
                veri["ad_soyad"],
                int(veri["yas"]),
                float(veri["aylik_gelir"]),
                int(veri["calisma_yili"]),
                veri["ev_durumu"],
                meslek_id,
            ),
        )
        musteri_id = cur.fetchone()[0]

        cur.execute(
            """
            INSERT INTO kredi_basvurulari (
                musteri_id, kredi_tutari, vade_ay, kredi_amaci, gecmis_gecikme, gercek_durum
            )
            VALUES (%s, %s, %s, %s, %s, NULL)
            RETURNING basvuru_id;
            """,
            (
                musteri_id,
                float(veri["kredi_tutari"]),
                int(veri["vade_ay"]),
                veri["kredi_amaci"],
                int(veri["gecmis_gecikme"]),
            ),
        )
        basvuru_id = cur.fetchone()[0]

        girdi = pd.DataFrame(
            [
                {
                    "yas": float(veri["yas"]),
                    "aylik_gelir": float(veri["aylik_gelir"]),
                    "calisma_yili": float(veri["calisma_yili"]),
                    "kredi_tutari": float(veri["kredi_tutari"]),
                    "vade_ay": float(veri["vade_ay"]),
                    "gecmis_gecikme": float(veri["gecmis_gecikme"]),
                    "ev_durumu": veri["ev_durumu"],
                    "meslek_adi": veri["meslek_adi"],
                    "risk_grubu": risk_grubu,
                    "kredi_amaci": veri["kredi_amaci"],
                }
            ]
        )

        tahmin_sinifi = int(pipeline.predict(girdi)[0])
        risk_olasiligi = round(float(pipeline.predict_proba(girdi)[0, 1]), 4)

        cur.execute(
            """
            INSERT INTO tahmin_sonuclari (basvuru_id, model_id, tahmin_sinifi, risk_olasiligi)
            VALUES (%s, %s, %s, %s)
            RETURNING tahmin_id, karar_ozeti;
            """,
            (basvuru_id, model_id, tahmin_sinifi, risk_olasiligi),
        )
        tahmin_id, karar_ozeti = cur.fetchone()

    conn.commit()
    conn.close()

    return {
        "basvuru_id": basvuru_id,
        "tahmin_id": tahmin_id,
        "algoritma": paket["algoritma"],
        "tahmin_sinifi": tahmin_sinifi,
        "risk_olasiligi": risk_olasiligi,
        "karar_ozeti": karar_ozeti,
    }


@app.route("/", methods=["GET"])
def ana_sayfa():
    conn = baglan()
    with conn.cursor() as cur:
        cur.execute("SELECT meslek_adi FROM meslekler ORDER BY meslek_adi;")
        meslekler = [r[0] for r in cur.fetchall()]

        cur.execute(
            """
            SELECT model_id, algoritma, egitim_kayit_sayisi, test_kayit_sayisi,
                   accuracy, precision_degeri, recall_degeri, f1_skoru, egitim_suresi_ms
            FROM model_metrikleri
            ORDER BY model_id DESC
            LIMIT 6;
            """
        )
        metrikler = cur.fetchall()

        cur.execute(
            """
            SELECT t.tahmin_id, b.basvuru_id, m.ad_soyad, ms.meslek_adi,
                   b.kredi_tutari, t.risk_olasiligi, t.karar_ozeti, b.gercek_durum
            FROM tahmin_sonuclari t
            INNER JOIN kredi_basvurulari b ON t.basvuru_id = b.basvuru_id
            INNER JOIN musteriler m ON b.musteri_id = m.musteri_id
            INNER JOIN meslekler ms ON m.meslek_id = ms.meslek_id
            ORDER BY t.tahmin_id DESC
            LIMIT 15;
            """
        )
        tahminler = cur.fetchall()
    conn.close()

    mesaj = request.args.get("mesaj")
    return render_template(
        "index.html",
        meslekler=meslekler,
        metrikler=metrikler,
        tahminler=tahminler,
        mesaj=mesaj,
    )


@app.route("/tahmin-form", methods=["POST"])
def tahmin_form():
    sonuc = yeni_basvuru_ve_tahmin(request.form)
    mesaj = (
        f"Basvuru #{sonuc['basvuru_id']} kaydedildi | "
        f"Risk Olasiligi: %{sonuc['risk_olasiligi'] * 100:.1f} | "
        f"Karar (Trigger): {sonuc['karar_ozeti']}"
    )
    return redirect(url_for("ana_sayfa", mesaj=mesaj))


@app.route("/durum-form", methods=["POST"])
def durum_form():
    basvuru_id = int(request.form["basvuru_id"])
    yeni_durum = int(request.form["yeni_durum"])
    conn = baglan()
    with conn.cursor() as cur:
        cur.execute("CALL sp_basvuru_durum_guncelle(%s, %s);", (basvuru_id, yeni_durum))
    conn.commit()
    conn.close()
    return redirect(
        url_for(
            "ana_sayfa",
            mesaj=f"Basvuru #{basvuru_id} gercek durumu Stored Procedure ile {yeni_durum} yapildi.",
        )
    )


@app.route("/api/metrikler", methods=["GET"])
def api_metrikler():
    conn = baglan()
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT model_id, algoritma, egitim_kayit_sayisi, test_kayit_sayisi,
                   accuracy, precision_degeri, recall_degeri, f1_skoru, egitim_suresi_ms
            FROM model_metrikleri
            ORDER BY model_id DESC;
            """
        )
        satirlar = cur.fetchall()
    conn.close()

    sonuc = [
        {
            "model_id": r[0],
            "algoritma": r[1],
            "egitim_kayit_sayisi": r[2],
            "test_kayit_sayisi": r[3],
            "accuracy": float(r[4]),
            "precision": float(r[5]),
            "recall": float(r[6]),
            "f1_skoru": float(r[7]),
            "egitim_suresi_ms": float(r[8]),
        }
        for r in satirlar
    ]
    return jsonify(sonuc)


@app.route("/api/tahminler", methods=["GET"])
def api_tahminler():
    conn = baglan()
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT t.tahmin_id, b.basvuru_id, m.ad_soyad, ms.meslek_adi,
                   b.kredi_tutari, t.tahmin_sinifi, t.risk_olasiligi, t.karar_ozeti, b.gercek_durum
            FROM tahmin_sonuclari t
            INNER JOIN kredi_basvurulari b ON t.basvuru_id = b.basvuru_id
            INNER JOIN musteriler m ON b.musteri_id = m.musteri_id
            INNER JOIN meslekler ms ON m.meslek_id = ms.meslek_id
            ORDER BY t.tahmin_id DESC
            LIMIT 20;
            """
        )
        satirlar = cur.fetchall()
    conn.close()

    sonuc = [
        {
            "tahmin_id": r[0],
            "basvuru_id": r[1],
            "ad_soyad": r[2],
            "meslek_adi": r[3],
            "kredi_tutari": float(r[4]),
            "tahmin_sinifi": r[5],
            "risk_olasiligi": float(r[6]),
            "karar_ozeti": r[7],
            "gercek_durum": r[8],
        }
        for r in satirlar
    ]
    return jsonify(sonuc)


@app.route("/api/tahmin-et", methods=["POST"])
def api_tahmin_et():
    veri = request.get_json(force=True)
    try:
        sonuc = yeni_basvuru_ve_tahmin(veri)
        return jsonify(sonuc), 201
    except Exception as hata:
        return jsonify({"hata": str(hata)}), 400


@app.route("/api/durum-guncelle", methods=["POST"])
def api_durum_guncelle():
    veri = request.get_json(force=True)
    basvuru_id = int(veri["basvuru_id"])
    yeni_durum = int(veri["yeni_durum"])
    conn = baglan()
    with conn.cursor() as cur:
        cur.execute("CALL sp_basvuru_durum_guncelle(%s, %s);", (basvuru_id, yeni_durum))
    conn.commit()
    conn.close()
    return jsonify({"mesaj": "Guncellendi", "basvuru_id": basvuru_id, "yeni_durum": yeni_durum})


@app.route("/api/model-egit", methods=["POST"])
def api_model_egit():
    sonuclar, en_iyi, sorgu_ms = modelleri_egit_ve_kaydet(MODEL_DOSYASI)
    return jsonify(
        {
            "sorgu_suresi_ms": round(sorgu_ms, 2),
            "secilen_model": en_iyi["algoritma"],
            "modeller": [
                {
                    "model_id": s["model_id"],
                    "algoritma": s["algoritma"],
                    "accuracy": s["accuracy"],
                    "precision": s["precision"],
                    "recall": s["recall"],
                    "f1": s["f1"],
                    "egitim_ms": s["egitim_ms"],
                }
                for s in sonuclar
            ],
        }
    )


if __name__ == "__main__":
    baslangic_hazirligi()
    app.run(host="0.0.0.0", port=5000, debug=False)
