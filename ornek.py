# -*- coding: utf-8 -*-
"""İlk açılışta uydurma örnek veri ve deneme hesapları oluşturur. Buradaki kişilerin hiçbiri gerçek değildir."""
import os
import random
from datetime import date, timedelta

import bb12
from sema import DEVAM, EKRAN, GUNLER


def doldur(db):
    r = random.Random(12)
    b = date.today()
    y0 = b.year if b.month >= 7 else b.year - 1
    yil = "%d-%d" % (y0, y0 + 1)
    db.execute("INSERT INTO yillar VALUES(?,1)", (yil,))
    adlar = "Ada Efe Defne Mert Elif Can Zeynep Kerem Duru Arda Ela Emir Nehir Kaan Mira Alp Derin Ege İpek Deniz".split()
    soy = "Örnekçi Denemeoğlu Numuneci Testkaya Taslakçı Provacı Kurgusal Uydurmaz".split()

    def ekle(t, **d):
        ks = list(d)
        return db.execute('INSERT INTO "%s"(yil,%s) VALUES(?,%s)' % (t, ",".join('"%s"' % k for k in ks), ",".join("?" * len(ks))), [yil if EKRAN[t].yillik else None] + list(d.values())).lastrowid

    def g(n):
        return (b + timedelta(n)).isoformat()

    dersler = [ekle("ders", ad=a, kisa=k) for a, k in (("Türkçe", "TÜR"), ("Matematik", "MAT"), ("Hayat Bilgisi", "HAY"), ("İngilizce", "İNG"), ("Görsel Sanatlar", "GÖR"))]
    pers = [ekle("personel", ad=a, soyad="Örnek", gorev=gv, brans=br, durum="Aktif", baslama="2024-09-01") for a, gv, br in (
        ("Aylin", "Öğretmen", "Sınıf"), ("Barış", "Öğretmen", "Sınıf"), ("Ceren", "Öğretmen", "Sınıf"), ("Doruk", "Öğretmen", "Sınıf"), ("Esin", "Öğretmen", "İngilizce"), ("Fulya", "Müdür Yardımcısı", ""), ("Gökhan", "Rehber Öğretmen", "Rehberlik"))]
    no, ilkveli = 100, None
    siniflar = []
    for i, (ad, sv, kd) in enumerate((("Ana-A", 0, "Anaokulu"), ("1/A", 1, "İlkokul"), ("2/A", 2, "İlkokul"), ("3/A", 3, "İlkokul"))):
        s = ekle("sinif", ad=ad, seviye=sv, kademe=kd, ogretmen_id=pers[i])
        ekle("atama", ogretmen_id=pers[4], sinif_id=s, ders_id=dersler[3], saat=4)
        ogr = []
        for _ in range(12):
            no += 1
            sy = r.choice(soy)
            v = ekle("veli", ad=r.choice(["Veli Ayşe", "Veli Mehmet", "Veli Selin", "Veli Okan"]), soyad=sy, yakinlik=r.choice(["Anne", "Baba"]), telefon="0500 000 00 00")
            o = ekle("ogrenci", no=no, ad=r.choice(adlar), soyad=sy, sinif_id=s, veli_id=v, giris="%d-09-01" % y0, giris_turu="Yeni Kayıt", durum="Aktif")
            ogr.append(o)
            ilkveli = ilkveli or v
        for o in r.sample(ogr, 3):
            ekle("gunluk", tarih=g(-r.randint(0, 10)), ogrenci_id=o, tur=r.choice(DEVAM[:4]))
        od = ekle("odev", baslik="Hafta sonu okuma ödevi", sinif_id=s, ders_id=dersler[0], ogretmen_id=pers[i], aciklama="20 sayfa kitap okuma", baslama=g(-1), bitis=g(3))
        for o in ogr[:5]:
            db.execute("INSERT INTO odev_durum VALUES(?,?,'Yaptı','')", (od, o))
        for d in dersler[:2]:
            sn = ekle("sinav", ad="1. Değerlendirme", sinif_id=s, ders_id=d, tarih=g(-20), tur="Quiz", tam_puan=100.0)
            for o in ogr:
                db.execute("INSERT INTO sinav_sonuc VALUES(?,?,?)", (sn, o, float(r.randint(55, 100))))
        ekle("gozlem", tarih=g(-2), ogrenci_id=ogr[0], tur="Olumlu", puan=5, aciklama="Arkadaşına yardım etti", paylas="Evet")
        for gi, gn in enumerate(GUNLER):
            for saat in range(1, 6):
                ing = saat == i + 1 and gi < 4
                ekle("program", sinif_id=s, gun=gn, saat=saat, ders_id=dersler[3] if ing else dersler[(saat + gi) % 3], ogretmen_id=pers[4] if ing else pers[i])
        siniflar.append(s)
    ekle("duyuru", baslik="BB12 deneme sürümüne hoş geldiniz", metin="Ekrandaki tüm kişiler uydurmadır. Dilediğiniz gibi deneyebilirsiniz.", hedef="Herkes", baslama=g(0), bitis=g(60))
    ekle("etkinlik", baslik="Örnek veli toplantısı", tarih=g(4), saat="17:00", yer="Konferans Salonu", hedef="Herkes")
    k = ekle("kulup", ad="Satranç Kulübü", ogretmen_id=pers[1], gun="Cuma", kontenjan=15)
    ekle("kulup_uye", kulup_id=k, ogrenci_id=1)
    u = ekle("urun", ad="Okul Tişörtü", yer="Mağaza", fiyat=350.0, alt_sinir=5)
    ekle("hareket", tarih=g(-5), urun_id=u, tur="Giriş", adet=40)
    sz = ekle("sozlesme", ogrenci_id=1, tarih=g(-90), tutar=100000.0, indirim=10000.0)
    ekle("taksit", sozlesme_id=sz, vade=g(-60), tutar=45000.0, odeme=g(-60), yontem="Havale")
    ekle("taksit", sozlesme_id=sz, vade=g(-10), tutar=45000.0)
    satir = []
    for kadi, rol, ad, bag in (("mudur", "mudur", "Okul Müdürü", (None, None, None)), ("yardimci", "yardimci", "Fulya Örnek", (pers[5], None, None)),
                               ("ogretmen", "ogretmen", "Barış Örnek", (pers[1], None, None)), ("veli", "veli", "Örnek Veli", (None, ilkveli, None)), ("ogrenci", "ogrenci", "Örnek Öğrenci", (None, None, 1))):
        s = bb12.yeni_sifre()
        db.execute("INSERT INTO kullanici(kadi,ozet,rol,gorunen,personel_id,veli_id,ogrenci_id,degistir) VALUES(?,?,?,?,?,?,?,0)", (kadi, bb12.sifrele(s), rol, ad) + bag)
        satir.append("%-10s  %s" % (kadi, s))
    yol = os.path.join(bb12.VERI if os.environ.get("BB12_VERI") else bb12.KOK, "GIRIS-BILGILERI.txt")
    with open(yol, "w", encoding="utf-8") as f:
        f.write("BB12 DENEME HESAPLARI (uydurma)\n\nKullanıcı   Şifre\n" + "\n".join(satir) + "\n\nGirdikten sonra sağ üstten Şifremi değiştir deyin, sonra bu dosyayı silin.\n")
    os.chmod(yol, 0o600)
    db.commit()
