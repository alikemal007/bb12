# -*- coding: utf-8 -*-
"""BB12 bölüm ve ekran tanımları. Yeni bir liste ekranı eklemek için buraya kayıt eklemek yeterlidir."""


class Alan:
    def __init__(self, ad, etiket, tur="text", zorunlu=False, secenek=None, ref=None, liste=True):
        self.ad, self.etiket, self.tur = ad, etiket, tur
        self.zorunlu, self.secenek, self.ref, self.liste = zorunlu, secenek, ref, liste


class Ekran:
    """ogretmen: öğretmenin bu ekrandaki en yüksek yetkisi (0 yok, 1 görür, 2 düzenler)
    kapsam: öğretmenin göreceği kayıtları sınırlar. yillik: kayıt eğitim yılına bağlıdır."""
    def __init__(self, ad, baslik, alanlar, etiket="ad", ogretmen=0, kapsam=None, yillik=False, sira="id DESC"):
        self.ad, self.baslik, self.alanlar, self.etiket = ad, baslik, alanlar, etiket
        self.ogretmen, self.kapsam, self.yillik, self.sira = ogretmen, kapsam, yillik, sira
        self.bolum = None


A = Alan
GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma"]
KADEME = ["Anaokulu", "İlkokul", "Ortaokul", "Lise"]
DEVAM = ["Gelmedi İzinsiz", "Gelmedi İzinli", "Raporlu", "Geç Geldi", "Erken Ayrıldı", "Geldi Diğer"]
HEDEF = ["Herkes", "Personel", "Veliler", "Öğrenciler"]


def ogr(z=True):
    return A("ogrenci_id", "Öğrenci", "ref", z, ref="ogrenci")


def per(etiket="Personel", z=True):
    return A("personel_id", etiket, "ref", z, ref="personel")


def ogt(z=True):
    return A("ogretmen_id", "Öğretmen", "ref", z, ref="personel")


def snf(z=True):
    return A("sinif_id", "Şube", "ref", z, ref="sinif")


def drs(z=True):
    return A("ders_id", "Ders", "ref", z, ref="ders")


def tar(etiket="Tarih", ad="tarih", z=True):
    return A(ad, etiket, "date", z)


def acik(etiket="Açıklama", ad="aciklama", liste=False):
    return A(ad, etiket, "textarea", liste=liste)


AD, SOYAD = A("ad", "Ad", zorunlu=True), A("soyad", "Soyad", zorunlu=True)
ADSOYAD = "ad||' '||soyad"

# (anahtar, başlık, özel yetki ister mi, ekranlar, ek bağlantılar[(adres, başlık, öğretmen görür mü)])
BOLUMLER = [
    ("ogrenci", "Öğrenci İşlemleri", False, [
        Ekran("ogrenci", "Öğrenciler", [
            A("no", "Numara", "int", True), AD, SOYAD, snf(False), A("dogum", "Doğum Tarihi", "date", liste=False),
            A("cinsiyet", "Cinsiyet", "select", secenek=["Kız", "Erkek"], liste=False),
            A("veli_id", "1. Veli", "ref", ref="veli"), A("veli2_id", "2. Veli", "ref", ref="veli", liste=False),
            A("giris", "Giriş Tarihi", "date"),
            A("giris_turu", "Giriş Türü", "select", secenek=["Yeni Kayıt", "Kayıt Yenileme", "Nakil"]),
            A("durum", "Durum", "select", True, ["Aktif", "Ayrıldı", "Mezun"]),
            A("ayrilma", "Ayrılma Tarihi", "date", liste=False), acik("Not", "notu")],
            "no||' - '||ad||' '||soyad", 1, "ogrenci_kendi", sira="ad, soyad"),
        Ekran("veli", "Veliler", [AD, SOYAD, A("yakinlik", "Yakınlık", "select", secenek=["Anne", "Baba", "Diğer"]),
            A("telefon", "Telefon"), A("eposta", "E-posta"), A("meslek", "Meslek", liste=False)],
            ADSOYAD, 1, "veli_kendi", sira="ad, soyad"),
        Ekran("sinif", "Şubeler", [A("ad", "Şube Adı", zorunlu=True), A("seviye", "Sınıf Seviyesi", "int"),
            A("kademe", "Kademe", "select", True, KADEME), A("ogretmen_id", "Sınıf Öğretmeni", "ref", ref="personel")],
            "ad", 1, "sinif_kendi", True, "seviye, ad"),
        Ekran("topluluk", "Topluluklar", [A("ad", "Topluluk Adı", zorunlu=True), acik(liste=True)], yillik=True),
        Ekran("topluluk_uye", "Topluluk Üyeleri", [A("topluluk_id", "Topluluk", "ref", True, ref="topluluk"), ogr()], "id", yillik=True),
        Ekran("onkayit", "Ön Kayıt", [AD, SOYAD, A("seviye", "Başvurulan Seviye"), A("veli_ad", "Veli Adı"), A("telefon", "Telefon"),
            tar("Başvuru Tarihi"), A("durum", "Durum", "select", True, ["Yeni", "Görüşülüyor", "Randevu Verildi", "Kayıt Oldu", "Vazgeçti"]),
            acik("Not", "notu")], ADSOYAD, yillik=True),
        Ekran("kayit_takip", "Kayıt Takibi", [A("onkayit_id", "Aday", "ref", True, ref="onkayit"), tar("Görüşme Tarihi"),
            per("Görüşen"), A("sonuc", "Sonuç", "textarea")], "id", yillik=True),
        Ekran("mezun", "Mezunlar", [ogr(), A("mezun_yili", "Mezuniyet Yılı", "int"), A("okul", "Gittiği Okul"), A("telefon", "Telefon"), acik()], "id"),
    ], []),
    ("devamsizlik", "Devamsızlık", False, [
        Ekran("gunluk", "Günlük Devamsızlık", [tar(), ogr(), A("tur", "Devamsızlık Türü", "select", True, DEVAM),
            A("giris", "Giriş", "time"), A("cikis", "Çıkış", "time"), A("notu", "Not")], "id", 2, "ogrenci", True, "tarih DESC, id DESC"),
        Ekran("dersdev", "Ders Devamsızlığı", [tar(), A("saat", "Ders Saati", "int", True), ogr(), drs(False),
            A("tur", "Devamsızlık Türü", "select", True, DEVAM), A("notu", "Not")], "id", 2, "ogrenci", True, "tarih DESC, id DESC"),
    ], [("/yoklama", "Yoklama Al", True)]),
    ("olcme", "Ölçme Değerlendirme", False, [
        Ekran("odev", "Ödevler", [A("baslik", "Başlık", zorunlu=True), snf(), drs(False), ogt(), acik(),
            tar("Başlama", "baslama"), tar("Bitiş", "bitis")], "baslik", 2, "sinif", True, "bitis DESC, id DESC"),
        Ekran("sinav", "Sınavlar", [A("ad", "Sınav Adı", zorunlu=True), snf(), drs(), tar(),
            A("tur", "Tür", "select", secenek=["Yazılı", "Deneme", "Quiz", "Sözlü", "Proje"]), A("tam_puan", "Tam Puan", "num", True)],
            "ad", 2, "sinif", True, "tarih DESC"),
        Ekran("sinav_oturum", "Sınav Oturumları", [A("sinav_id", "Sınav", "ref", True, ref="sinav"), tar(), A("saat", "Saat", "time"),
            A("salon", "Salon"), per("Gözetmen", False), A("kontenjan", "Kontenjan", "int")], "id", yillik=True),
        Ekran("bursluluk", "Bursluluk Sınavı", [AD, SOYAD, A("seviye", "Sınıf"), A("okul", "Okulu"), A("veli_ad", "Veli Adı"),
            A("telefon", "Telefon"), tar("Sınav Tarihi"), A("salon", "Salon"), A("sira", "Sıra No", "int"), A("puan", "Puan", "num"),
            A("oran", "Burs %", "num")], ADSOYAD, yillik=True),
        Ekran("kazanim", "Kazanımlar", [A("kod", "Kod"), A("ad", "Kazanım", zorunlu=True), drs(), A("seviye", "Sınıf Seviyesi", "int")], "ad", 1, sira="kod"),
        Ekran("soru", "Soru Bankası", [drs(), A("seviye", "Sınıf Seviyesi", "int"), A("kazanim_id", "Kazanım", "ref", ref="kazanim"),
            A("soru", "Soru", "textarea", True), A("a", "A", liste=False), A("b", "B", liste=False), A("c", "C", liste=False), A("d", "D", liste=False),
            A("dogru", "Doğru Cevap", "select", secenek=["A", "B", "C", "D"])], "id", 2),
        Ekran("anket", "Anketler", [A("baslik", "Soru", zorunlu=True), A("s1", "1. Seçenek", zorunlu=True, liste=False), A("s2", "2. Seçenek", zorunlu=True, liste=False),
            A("s3", "3. Seçenek", liste=False), A("s4", "4. Seçenek", liste=False), A("hedef", "Hedef", "select", True, HEDEF),
            tar("Başlama", "baslama"), tar("Bitiş", "bitis")], "baslik", yillik=True),
    ], [("/notdefteri", "Not Defteri", True), ("/karne", "Karne", True), ("", "Online Sınav", True), ("", "Optik Okuma", True)]),
    ("program", "Ders Programı", False, [
        Ekran("ders", "Dersler", [A("ad", "Ders Adı", zorunlu=True), A("kisa", "Kısaltma")], "ad", 1, sira="ad"),
        Ekran("atama", "Öğretmen Atamaları", [ogt(), snf(), drs(), A("saat", "Haftalık Saat", "int")], "id", 1, "sinif", True),
        Ekran("program", "Program Kayıtları", [snf(), A("gun", "Gün", "select", True, GUNLER), A("saat", "Ders Saati", "int", True), drs(), ogt()],
            "id", 1, "sinif", True),
        Ekran("konu", "İşlenen Konular", [tar(), snf(), drs(), ogt(), A("konu", "Konu", "textarea", True)], "id", 2, "sinif", True, "tarih DESC"),
        Ekran("etut", "Etütler", [tar(), A("saat", "Saat", "time"), ogr(), drs(), ogt(), A("durum", "Durum", "select", secenek=["Planlandı", "Yapıldı", "İptal"])],
            "id", 2, "ogrenci", True, "tarih DESC"),
        Ekran("kurs", "Kurslar", [A("ad", "Kurs Adı", zorunlu=True), ogt(False), A("gun", "Gün"), A("saat", "Saat", "time"), A("kontenjan", "Kontenjan", "int")],
            "ad", 1, yillik=True),
    ], [("/tablo", "Haftalık Tablo", True)]),
    ("personel", "Personel İşlemleri", False, [
        Ekran("personel", "Personel", [AD, SOYAD, A("gorev", "Görev", "select", True, ["Müdür", "Müdür Yardımcısı", "Öğretmen", "Rehber Öğretmen", "Memur", "Hizmetli", "Diğer"]),
            A("brans", "Branş"), A("telefon", "Telefon"), A("eposta", "E-posta"), A("baslama", "Başlama", "date"),
            A("durum", "Durum", "select", True, ["Aktif", "Ayrıldı"])], ADSOYAD, sira="ad, soyad"),
        Ekran("personel_dev", "Personel Devamsızlığı", [tar(), per(), A("tur", "Tür", "select", True, ["İzinli", "Raporlu", "İzinsiz", "Geç Geldi", "Görevli"]),
            A("giris", "Giriş", "time"), A("cikis", "Çıkış", "time"), A("notu", "Not")], "id", yillik=True, sira="tarih DESC"),
        Ekran("gorevlendirme", "Görevlendirme", [per(), A("gorev", "Görev", zorunlu=True), tar("Başlama", "baslama"), A("bitis", "Bitiş", "date"), acik()], "id", 1, "personel", True),
        Ekran("nobet", "Nöbet", [tar(), per(), A("yer", "Nöbet Yeri", zorunlu=True), A("notu", "Not")], "id", 1, yillik=True, sira="tarih DESC"),
        Ekran("gorev", "Görevler", [A("baslik", "Görev", zorunlu=True), per("Sorumlu"), tar("Son Tarih"), A("durum", "Durum", "select", True, ["Bekliyor", "Yapılıyor", "Tamamlandı"]), acik()],
            "baslik", 2, "personel", True),
    ], []),
    ("iletisim", "İletişim", False, [
        Ekran("duyuru", "Duyurular", [A("baslik", "Başlık", zorunlu=True), A("metin", "Metin", "textarea", True, liste=False), A("hedef", "Hedef", "select", True, HEDEF),
            tar("Yayın", "baslama"), tar("Bitiş", "bitis")], "baslik", yillik=True),
    ], [("/mesajlar", "Gelen Kutusu", True), ("/mesajyaz", "Mesaj Gönder", True), ("", "SMS", False)]),
    ("ajanda", "Ajanda", False, [
        Ekran("etkinlik", "Etkinlik Listesi", [A("baslik", "Etkinlik", zorunlu=True), tar(), A("saat", "Saat", "time"), A("yer", "Yer"), A("hedef", "Hedef", "select", True, HEDEF), acik()],
            "baslik", 1, yillik=True, sira="tarih DESC"),
        Ekran("randevu", "Veli Randevuları", [ogt(), A("veli_id", "Veli", "ref", True, ref="veli"), tar(), A("saat", "Saat", "time", True), A("konu", "Konu"),
            A("durum", "Durum", "select", True, ["Talep", "Onaylandı", "Yapıldı", "İptal"])], "id", 2, "ogretmen", True, "tarih DESC, saat"),
    ], [("/takvim", "Takvim Görünümü", True)]),
    ("davranis", "Gözlem - Davranış", False, [
        Ekran("gozlem_form", "Gözlem Formları", [A("ad", "Form Adı", zorunlu=True), acik("Ölçütler", "olcut", True)], "ad", 1),
        Ekran("gozlem_uyg", "Gözlem Uygulamaları", [A("form_id", "Form", "ref", True, ref="gozlem_form"), snf(), tar(), acik("Sonuç", "sonuc", True)], "id", 2, "sinif", True),
        Ekran("gozlem", "Öğrenci Gözlemleri", [tar(), ogr(), A("tur", "Tür", "select", True, ["Olumlu", "Olumsuz", "Nötr"]), A("puan", "Puan", "int"),
            A("aciklama", "Açıklama", "textarea", True), A("paylas", "Veli Görsün", "select", True, ["Hayır", "Evet"])], "id", 2, "ogrenci", True, "tarih DESC"),
        Ekran("personel_gozlem", "Personel Gözlemleri", [tar(), per(), A("aciklama", "Açıklama", "textarea", True)], "id", yillik=True),
        Ekran("rozet", "Başarı Rozetleri", [ogr(), A("rozet", "Rozet", "select", True, ["Yıldız Öğrenci", "Kitap Kurdu", "Yardımsever", "Temiz Sınıf", "Bilim İnsanı", "Sporcu"]),
            tar(), A("aciklama", "Açıklama")], "id", 2, "ogrenci", True),
    ], []),
    ("rehberlik", "Rehberlik", True, [
        Ekran("reh_uyg", "Rehberlik Uygulamaları", [A("ad", "Uygulama", zorunlu=True), snf(False), tar(), acik("Sonuç", "sonuc")], "ad", 2, yillik=True),
        Ekran("reh_olay", "Olay Takibi", [tar(), ogr(), A("konu", "Konu", zorunlu=True), A("gorusme", "Görüşme Notu", "textarea", liste=False),
            A("durum", "Durum", "select", True, ["Açık", "İzleniyor", "Kapandı"])], "konu", 2, yillik=True, sira="tarih DESC"),
    ], []),
    ("saglik", "Sağlık", True, [
        Ekran("vaka", "Tıbbi Vakalar", [tar(), A("saat", "Saat", "time"), ogr(), A("sikayet", "Şikâyet", zorunlu=True), A("islem", "Yapılan İşlem", "textarea"),
            A("veli_arandi", "Veli Arandı", "select", secenek=["Evet", "Hayır"])], "sikayet", 2, yillik=True, sira="tarih DESC"),
        Ekran("tarama", "Taramalar", [tar(), ogr(), A("tur", "Tarama", "select", True, ["Boy-Kilo", "Göz", "Diş", "İşitme"]), A("sonuc", "Sonuç")], "tur", 2, yillik=True),
    ], []),
    ("kulup", "Kulüpler", False, [
        Ekran("kulup", "Öğrenci Kulüpleri", [A("ad", "Kulüp Adı", zorunlu=True), A("ogretmen_id", "Danışman", "ref", ref="personel"), A("gun", "Gün", "select", secenek=GUNLER),
            A("kontenjan", "Kontenjan", "int")], "ad", 1, yillik=True, sira="ad"),
        Ekran("kulup_uye", "Kulüp Katılımları", [A("kulup_id", "Kulüp", "ref", True, ref="kulup"), ogr()], "id", 1, "ogrenci", True),
        Ekran("kulup_dev", "Kulüp Devamsızlığı", [tar(), A("kulup_id", "Kulüp", "ref", True, ref="kulup"), ogr(), A("tur", "Tür", "select", True, DEVAM)], "id", 2, "ogrenci", True),
    ], []),
    ("finans", "Finans Yönetimi", True, [
        Ekran("sozlesme", "Satış Sözleşmeleri", [ogr(), tar("Sözleşme Tarihi"), A("tutar", "Tutar (TL)", "num", True), A("indirim", "İndirim (TL)", "num"), acik()],
            "(SELECT o.ad||' '||o.soyad FROM ogrenci o WHERE o.id=ogrenci_id)||' #'||id", 2, yillik=True),
        Ekran("taksit", "Taksit ve Tahsilat", [A("sozlesme_id", "Sözleşme", "ref", True, ref="sozlesme"), tar("Vade", "vade"), A("tutar", "Tutar (TL)", "num", True),
            A("odeme", "Ödeme Tarihi", "date"), A("yontem", "Yöntem", "select", secenek=["Nakit", "Havale", "Kart", "Senet"])], "id", 2, yillik=True, sira="vade"),
        Ekran("per_sozlesme", "Personel Sözleşmeleri", [per(), tar("Başlama", "baslama"), A("bitis", "Bitiş", "date"), A("ucret", "Aylık Ücret (TL)", "num", True)], "id", 2, yillik=True),
        Ekran("maas", "Maaş Ödemeleri", [per(), tar("Ödeme Tarihi"), A("tutar", "Tutar (TL)", "num", True), A("notu", "Not")], "id", 2, yillik=True),
        Ekran("gider", "Gider İşlemleri", [tar(), A("kalem", "Kalem", zorunlu=True), A("kategori", "Kategori", "select", secenek=["Kira", "Fatura", "Kırtasiye", "Yemek", "Bakım", "Diğer"]),
            A("tutar", "Tutar (TL)", "num", True), A("belge", "Belge No")], "kalem", 2, yillik=True),
    ], [("/finans", "Finansal Analiz", True), ("", "Online Ödeme", True)]),
    ("stok", "Stok Takip", False, [
        Ekran("urun", "Ürünler", [A("ad", "Ürün", zorunlu=True), A("yer", "Birim", "select", secenek=["Depo", "Kantin", "Mağaza"]), A("fiyat", "Satış Fiyatı (TL)", "num"), A("alt_sinir", "Alt Sınır", "int")], "ad", sira="ad"),
        Ekran("hareket", "Stok Hareketleri", [tar(), A("urun_id", "Ürün", "ref", True, ref="urun"), A("tur", "Tür", "select", True, ["Giriş", "Çıkış", "Satış"]), A("adet", "Adet", "int", True), A("notu", "Not")], "id"),
        Ekran("demirbas", "Demirbaş ve Zimmet", [A("ad", "Demirbaş", zorunlu=True), A("kod", "Kod"), per("Zimmetli", False), A("yer", "Yer"), A("tarih", "Zimmet Tarihi", "date")], "ad"),
    ], [("/stok", "Stok Durumu", False)]),
    ("destek", "Destek Hizmetleri", False, [
        Ekran("servis", "Servisler", [A("ad", "Güzergâh", zorunlu=True), A("plaka", "Plaka"), A("sofor", "Şoför"), A("telefon", "Telefon"), A("kapasite", "Kapasite", "int")], "ad", yillik=True),
        Ekran("servis_ogr", "Servis Öğrencileri", [A("servis_id", "Servis", "ref", True, ref="servis"), ogr(), A("durak", "Durak")], "id", yillik=True),
        Ekran("yemek", "Yemekhane Menüsü", [tar(), A("ogun", "Öğün", "select", True, ["Kahvaltı", "Öğle", "İkindi"]), A("menu", "Menü", "textarea", True)], "id", 1, sira="tarih DESC"),
        Ekran("kitap", "Kütüphane", [A("ad", "Kitap", zorunlu=True), A("yazar", "Yazar"), A("raf", "Raf"), A("adet", "Adet", "int")], "ad", 1, sira="ad"),
        Ekran("odunc", "Ödünç Kitaplar", [A("kitap_id", "Kitap", "ref", True, ref="kitap"), ogr(), tar("Veriliş"), A("iade", "İade", "date")], "id"),
        Ekran("ziyaretci", "Ziyaretçiler", [tar(), A("ad", "Ad Soyad", zorunlu=True), A("giris", "Giriş", "time"), A("cikis", "Çıkış", "time"), per("Görüşülen", False), A("konu", "Konu")], "ad", sira="tarih DESC"),
        Ekran("dokuman", "Dokümanlar", [A("ad", "Doküman", zorunlu=True), A("tur", "Tür"), A("yer", "Dosya Yeri"), tar()], "ad"),
        Ekran("belge", "Belge Talepleri", [tar(), ogr(), A("belge", "Belge", "select", True, ["Öğrenci Belgesi", "Transkript", "Nakil Belgesi", "Diğer"]),
            A("durum", "Durum", "select", True, ["Bekliyor", "Hazır", "Teslim Edildi"])], "belge", yillik=True),
    ], []),
    ("yonetim", "Yönetim", True, [], [
        ("/kullanicilar", "Kullanıcılar", True), ("/bolumler", "Bölümleri Aç-Kapat", True), ("/aktar", "Excel'den Yükle", True),
        ("/yillar", "Eğitim Yılları", True), ("/yedek", "Yedekleme", True), ("/kayitlar", "İşlem Kaydı", True)]),
]

EKRAN = {}
for _b in BOLUMLER:
    for _e in _b[3]:
        _e.bolum = _b[0]
        EKRAN[_e.ad] = _e
BOLUM = {b[0]: b for b in BOLUMLER}
OZEL = {b[0] for b in BOLUMLER if b[2]}
ROL = {"mudur": "Müdür", "yardimci": "Müdür Yardımcısı", "ogretmen": "Öğretmen", "veli": "Veli", "ogrenci": "Öğrenci"}


def varsayilan_yetki(rol, bolum):
    if rol == "mudur":
        return 2
    if bolum in OZEL:
        return 0
    if rol == "yardimci":
        return 2
    if rol == "ogretmen":
        return {"stok": 0, "destek": 1}.get(bolum, 2)
    return 0
