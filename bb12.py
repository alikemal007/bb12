# -*- coding: utf-8 -*-
"""BB12 Okul Yönetim Programı. Yalnız Python ile çalışır, ek kurulum istemez.
Güvenlik: program yalnız bu bilgisayardan açılır (127.0.0.1). Okula açmadan önce HTTPS'li sunucu gerekir."""
import calendar
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
import traceback
import webbrowser
from datetime import date, datetime, timedelta
from email import message_from_bytes
from html import escape
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlencode, urlparse

import excel
from sema import BOLUM, BOLUMLER, DEVAM, EKRAN, GUNLER, OZEL, ROL, varsayilan_yetki

KOK = os.path.dirname(os.path.abspath(__file__))
VERI = os.environ.get("BB12_VERI") or os.path.join(KOK, "veri")
DB = os.path.join(VERI, "bb12.db")
PORT = int(os.environ.get("BB12_PORT", "8712"))
OTURUM_SURE = 8 * 3600
ADRESLER = {"127.0.0.1:%d" % PORT, "localhost:%d" % PORT}
if os.environ.get("CODESPACE_NAME"):  # GitHub Codespaces: yalnız depo sahibinin açabildiği özel adres
    ADRESLER.add("%s-%d.%s" % (os.environ["CODESPACE_NAME"], PORT, os.environ.get("GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN", "app.github.dev")))
AYLAR = "Ocak Şubat Mart Nisan Mayıs Haziran Temmuz Ağustos Eylül Ekim Kasım Aralık".split()
DENEME, KILIT = {}, threading.Lock()


class Hata(Exception):
    def __init__(self, kod, mesaj):
        self.kod, self.mesaj = kod, mesaj


def kucuk(s):
    return str(s if s is not None else "").replace("İ", "i").replace("I", "ı").lower()


# ---------------------------------------------------------------- veritabanı
def baglan():
    db = sqlite3.connect(DB, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.create_function("kucuk", 1, kucuk)
    return db


def kur(db):
    db.execute("PRAGMA journal_mode=WAL")
    tip = {"int": "INTEGER", "num": "REAL", "ref": "INTEGER"}
    for e in EKRAN.values():
        db.execute('CREATE TABLE IF NOT EXISTS "%s"(id INTEGER PRIMARY KEY, yil TEXT)' % e.ad)
        var = {r[1] for r in db.execute('PRAGMA table_info("%s")' % e.ad)}
        for a in e.alanlar:
            if a.ad not in var:
                db.execute('ALTER TABLE "%s" ADD COLUMN "%s" %s' % (e.ad, a.ad, tip.get(a.tur, "TEXT")))
            if a.tur == "ref":
                db.execute('CREATE INDEX IF NOT EXISTS "ix_%s_%s" ON "%s"("%s")' % (e.ad, a.ad, e.ad, a.ad))
    db.executescript("""
    CREATE TABLE IF NOT EXISTS kullanici(id INTEGER PRIMARY KEY, kadi TEXT UNIQUE NOT NULL, ozet TEXT NOT NULL, rol TEXT NOT NULL,
      gorunen TEXT NOT NULL, personel_id INTEGER, veli_id INTEGER, ogrenci_id INTEGER, aktif INTEGER DEFAULT 1, degistir INTEGER DEFAULT 1);
    CREATE TABLE IF NOT EXISTS oturum(anahtar TEXT PRIMARY KEY, kullanici_id INTEGER, csrf TEXT, bitis REAL, yil TEXT);
    CREATE TABLE IF NOT EXISTS yetki(kullanici_id INTEGER, bolum TEXT, duzey INTEGER, PRIMARY KEY(kullanici_id, bolum));
    CREATE TABLE IF NOT EXISTS kapali(bolum TEXT PRIMARY KEY);
    CREATE TABLE IF NOT EXISTS yillar(yil TEXT PRIMARY KEY, aktif INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS islem(id INTEGER PRIMARY KEY, zaman TEXT, kim TEXT, islem TEXT, ekran TEXT, kayit INTEGER, ayrinti TEXT);
    CREATE TABLE IF NOT EXISTS odev_durum(odev_id INTEGER, ogrenci_id INTEGER, durum TEXT, notu TEXT, PRIMARY KEY(odev_id, ogrenci_id));
    CREATE TABLE IF NOT EXISTS sinav_sonuc(sinav_id INTEGER, ogrenci_id INTEGER, puan REAL, PRIMARY KEY(sinav_id, ogrenci_id));
    CREATE TABLE IF NOT EXISTS anket_cevap(anket_id INTEGER, kullanici_id INTEGER, secim INTEGER, PRIMARY KEY(anket_id, kullanici_id));
    CREATE TABLE IF NOT EXISTS mesaj(id INTEGER PRIMARY KEY, gonderen INTEGER, konu TEXT, metin TEXT, zaman TEXT);
    CREATE TABLE IF NOT EXISTS mesaj_alici(mesaj_id INTEGER, kullanici_id INTEGER, okundu TEXT, PRIMARY KEY(mesaj_id, kullanici_id));
    """)
    db.commit()


def sifrele(s):
    tuz = secrets.token_hex(16)
    return tuz + "$" + hashlib.pbkdf2_hmac("sha256", s.encode(), bytes.fromhex(tuz), 310000).hex()


def sifre_dogru(s, kayit):
    tuz, h = kayit.split("$")
    return hmac.compare_digest(h, hashlib.pbkdf2_hmac("sha256", s.encode(), bytes.fromhex(tuz), 310000).hex())


SAHTE = sifrele(secrets.token_hex(8))


def yeni_sifre():
    return "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(10))


def kadi_uret(db, metin):
    t = kucuk(metin).translate(str.maketrans("çğıöşüâî", "cgiosuai"))
    kok = re.sub(r"[^a-z0-9]+", ".", t).strip(".") or "kullanici"
    ad, n = kok, 2
    while db.execute("SELECT 1 FROM kullanici WHERE kadi=?", (ad,)).fetchone():
        ad, n = kok + str(n), n + 1
    return ad


def yedekle():
    k = os.path.join(VERI, "yedek")
    os.makedirs(k, exist_ok=True)
    ad = os.path.join(k, "bb12-%s.db" % datetime.now().strftime("%Y%m%d-%H%M%S"))
    a, b = sqlite3.connect(DB), sqlite3.connect(ad)
    with b:
        a.backup(b)
    a.close()
    b.close()
    os.chmod(ad, 0o600)
    for eski in sorted(f for f in os.listdir(k) if f.startswith("bb12-"))[:-30]:
        os.remove(os.path.join(k, eski))
    return ad


# ---------------------------------------------------------------- yardımcılar
def h(s):
    return escape(str(s if s is not None else ""), quote=True)


def gun(s):
    return "%s.%s.%s" % (s[8:10], s[5:7], s[:4]) if s and re.match(r"^\d{4}-\d\d-\d\d", s) else (s or "")


def para(n):
    return "{:,.2f}".format(n or 0).replace(",", "x").replace(".", ",").replace("x", ".")


def sayi(n):
    return "" if n is None else ("%g" % round(n, 2)).replace(".", ",")


def tablo(bas, satirlar, bos="Kayıt yok."):
    if not satirlar:
        return '<p class="bos">%s</p>' % bos
    return '<div class="kaydir"><table><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>' % (
        "".join("<th>%s</th>" % b for b in bas), "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % x for x in s) for s in satirlar))


def sec(ad, secenek, secili, bos=None, ek=""):
    o = '<option value="">%s</option>' % h(bos) if bos is not None else ""
    for v, e in secenek:
        o += '<option value="%s"%s>%s</option>' % (h(v), " selected" if str(v) == str(secili if secili is not None else "") else "", h(e))
    return '<select name="%s" %s>%s</select>' % (h(ad), ek, o)


class Istek:
    """Tek bir sayfa isteğinin bilgileri."""
    def __init__(self, db, k, ot, q, form, dosya):
        self.db, self.k, self.ot, self.q, self.form, self.dosya = db, k, ot, q, form, dosya
        self.kapali = {r[0] for r in db.execute("SELECT bolum FROM kapali")}
        self.ozel = {r[0]: r[1] for r in db.execute("SELECT bolum,duzey FROM yetki WHERE kullanici_id=?", (k["id"],))}
        self.yil = ot["yil"]
        self.portal = k["rol"] in ("veli", "ogrenci")

    def tek(self, sql, *p):
        return self.db.execute(sql, p).fetchone()

    def hep(self, sql, *p):
        return self.db.execute(sql, p).fetchall()

    def bolum(self, b):
        if self.portal:
            return 0
        if self.k["rol"] == "mudur":
            return 2 if b == "yonetim" or b not in self.kapali else 0
        if b == "yonetim" or b in self.kapali:
            return 0
        return self.ozel.get(b, varsayilan_yetki(self.k["rol"], b))

    def duzey(self, e):
        d = self.bolum(e.bolum)
        return min(d, e.ogretmen) if self.k["rol"] == "ogretmen" else d

    def gerek(self, d, istenen=1):
        if d < istenen:
            raise Hata(403, "Bu işlem için yetkiniz yok.")

    SINIFLARIM = ("(SELECT id FROM sinif WHERE ogretmen_id=:pid UNION SELECT sinif_id FROM atama WHERE ogretmen_id=:pid)")

    def kapsam(self, tur):
        """Öğretmen için SQL sınırı; diğer personel için sınır yok."""
        if self.k["rol"] != "ogretmen" or not tur:
            return "1", {}
        s = self.SINIFLARIM
        o = "(SELECT id FROM ogrenci WHERE sinif_id IN %s)" % s
        return {
            "sinif": "sinif_id IN " + s, "sinif_kendi": "id IN " + s, "ogrenci_kendi": "sinif_id IN " + s, "ogrenci": "ogrenci_id IN " + o,
            "veli_kendi": "id IN (SELECT veli_id FROM ogrenci WHERE id IN %s UNION SELECT veli2_id FROM ogrenci WHERE id IN %s)" % (o, o),
            "personel": "personel_id=:pid", "ogretmen": "ogretmen_id=:pid"}[tur], {"pid": self.k["personel_id"] or -1}

    def siniflar(self):
        k, p = self.kapsam("sinif_kendi")
        p["y"] = self.yil
        return [(r["id"], r["ad"]) for r in self.db.execute("SELECT id,ad FROM sinif WHERE yil=:y AND %s ORDER BY seviye,ad" % k, p)]

    def sinif_gerek(self, sid):
        if str(sid) not in {str(s[0]) for s in self.siniflar()}:
            raise Hata(403, "Bu şube için yetkiniz yok.")
        return int(sid)

    def ogrenciler(self, sid):
        return self.hep("SELECT * FROM ogrenci WHERE sinif_id=? AND durum='Aktif' ORDER BY ad,soyad", sid)

    def secenek(self, ref, bolum):
        e = EKRAN[ref]
        k, p = self.kapsam(e.kapsam if bolum not in OZEL else None)
        if e.yillik:
            k += " AND yil=:y"
            p["y"] = self.yil
        return [(r[0], r[1]) for r in self.db.execute('SELECT id,%s FROM "%s" WHERE %s ORDER BY 2' % (e.etiket, ref, k), p)]

    def etiket(self, ref, idler):
        idler = [i for i in set(idler) if i]
        son = {}
        for i in range(0, len(idler), 500):
            p = idler[i:i + 500]
            son.update((r[0], r[1]) for r in self.db.execute('SELECT id,%s FROM "%s" WHERE id IN (%s)' % (EKRAN[ref].etiket, ref, ",".join("?" * len(p))), p))
        return son

    def yaz(self, islem, ekran, kayit=None, ayrinti=""):
        self.db.execute("INSERT INTO islem(zaman,kim,islem,ekran,kayit,ayrinti) VALUES(?,?,?,?,?,?)",
                        (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), self.k["kadi"], islem, ekran, kayit, ayrinti[:1000]))

    def gizli(self):
        return '<input type="hidden" name="csrf" value="%s">' % self.ot["csrf"]


class Yonlen(Exception):
    def __init__(self, adres, mesaj=""):
        self.adres = adres + (("&" if "?" in adres else "?") + "m=" + quote(mesaj) if mesaj else "")


class Dosya(Exception):
    def __init__(self, ad, veri, tur="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"):
        self.ad, self.veri, self.tur = ad, veri, tur


# ---------------------------------------------------------------- sayfa kabuğu
def iskelet(baslik, govde, sinif=""):
    return ('<!doctype html><html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>%s · BB12</title><link rel="stylesheet" href="/stil.css"><script src="/bb12.js" defer></script></head><body class="%s">%s</body></html>') % (h(baslik), sinif, govde)


def baglantilar(c, b):
    ogretmen = c.k["rol"] == "ogretmen"
    son = [("/liste/" + e.ad, e.baslik) for e in b[3] if c.duzey(e)]
    for adres, ad, gorur in b[4]:
        if gorur or not ogretmen:
            son.append((adres, ad))
    return son


def sayfa(c, baslik, govde, yol=""):
    okunmamis = c.tek("SELECT COUNT(*) FROM mesaj_alici WHERE kullanici_id=? AND okundu IS NULL", c.k["id"])[0]
    menu = ""
    for b in BOLUMLER:
        if not c.bolum(b[0]):
            continue
        ic, acik = "", ""
        for adres, ad in baglantilar(c, b):
            if not adres:
                ic += '<span class="yakin">%s <i>Yakında</i></span>' % h(ad)
            else:
                su = yol == adres or yol.startswith(adres + "/")
                acik = " open" if su else acik
                ic += '<a href="%s"%s>%s</a>' % (adres, ' class="su"' if su else "", h(ad))
        menu += "<details%s><summary>%s</summary>%s</details>" % (acik, h(b[1]), ic)
    if c.portal:
        menu = '<a href="/">Genel Bakış</a><a href="/mesajlar">Gelen Kutusu</a><a href="/mesajyaz">Mesaj Gönder</a>'
    yillar = [(r[0], r[0]) for r in c.hep("SELECT yil FROM yillar ORDER BY yil DESC")]
    m = c.q.get("m", "")
    return iskelet(baslik, """
<div class="uyari">DENEME SÜRÜMÜ: Gerçek öğrenci bilgisi yüklemeyin.</div>
<header><button id="menuac" type="button" aria-label="Menü">☰</button><a class="logo" href="/">BB<b>12</b></a>
%s
<form method="post" action="/yil">%s%s</form>
<a class="zil" href="/mesajlar">Mesajlar%s</a>
<details class="kisi"><summary>%s</summary><div><small>%s</small><a href="/sifre">Şifremi değiştir</a><form method="post" action="/cikis">%s<button class="duz">Çıkış</button></form></div></details></header>
<div class="govde"><nav id="menu"><a href="/">Ana Sayfa</a>%s</nav><main><h1>%s</h1>%s%s</main></div>""" % (
        "" if c.portal or not c.bolum("ogrenci") else '<form action="/liste/ogrenci" class="ara"><input name="q" placeholder="Öğrenci ara" aria-label="Öğrenci ara"></form>',
        c.gizli(), sec("yil", yillar, c.yil, ek='class="oto" aria-label="Eğitim yılı"'),
        " <b>%d</b>" % okunmamis if okunmamis else "", h(c.k["gorunen"]), ROL[c.k["rol"]], c.gizli(), menu, h(baslik),
        '<p class="mesaj" role="status">%s</p>' % h(m) if m else "", govde))


# ---------------------------------------------------------------- genel liste ekranları
def suz(c, e):
    k, p = c.kapsam(e.kapsam)
    kos = [k]
    if e.yillik:
        kos.append("yil=:y")
        p["y"] = c.yil
    q = c.q.get("q", "").strip()
    for n, kelime in enumerate(q.split()[:6]):
        p["q%d" % n] = "%" + kucuk(kelime) + "%"
        ks = []
        for a in e.alanlar:
            if a.tur == "ref":
                ks.append('"%s" IN (SELECT id FROM "%s" WHERE kucuk(%s) LIKE :q%d)' % (a.ad, a.ref, EKRAN[a.ref].etiket, n))
            elif a.liste:
                ks.append('kucuk("%s") LIKE :q%d' % (a.ad, n))
        kos.append("(" + " OR ".join(ks) + ")")
    for a in e.alanlar:
        v = c.q.get("f_" + a.ad)
        if v and a.tur in ("select", "ref"):
            kos.append('"%s"=:f_%s' % (a.ad, a.ad))
            p["f_" + a.ad] = v
        if a.ad == "tarih":
            for on, isl in (("bas", ">="), ("son", "<=")):
                if c.q.get(on):
                    kos.append("tarih%s:%s" % (isl, on))
                    p[on] = c.q[on]
    return " AND ".join(kos), p


def goster(a, v, et):
    if v is None or v == "":
        return ""
    if a.tur == "ref":
        return et[a.ad].get(v, "—")
    if a.tur == "date":
        return gun(v)
    if a.tur == "num":
        return para(v) if "TL" in a.etiket else sayi(v)
    return str(v)


def liste(c, ad):
    e = EKRAN[ad]
    d = c.duzey(e)
    c.gerek(d)
    kos, p = suz(c, e)
    toplam = c.db.execute('SELECT COUNT(*) FROM "%s" WHERE %s' % (ad, kos), p).fetchone()[0]
    excel_mi = c.q.get("excel") == "1"
    alanlar = e.alanlar if excel_mi else [a for a in e.alanlar if a.liste]
    try:
        s = max(1, int(c.q.get("s", 1)))
    except ValueError:
        s = 1
    lim = "" if excel_mi else " LIMIT 50 OFFSET %d" % ((s - 1) * 50)
    sat = c.db.execute('SELECT * FROM "%s" WHERE %s ORDER BY %s%s' % (ad, kos, e.sira, lim), p).fetchall()
    et = {a.ad: c.etiket(a.ref, [r[a.ad] for r in sat]) for a in alanlar if a.tur == "ref"}
    if excel_mi:
        c.yaz("Excel'e aktardı", e.baslik, None, "%d kayıt" % len(sat))
        raise Dosya(ad + ".xlsx", excel.yaz([[a.etiket for a in alanlar]] + [[r[a.ad] if a.tur in ("int", "num") else goster(a, r[a.ad], et) for a in alanlar] for r in sat]))
    suzgec = ""
    for a in e.alanlar:
        if a.tur == "select":
            suzgec += sec("f_" + a.ad, [(x, x) for x in a.secenek], c.q.get("f_" + a.ad), a.etiket + ": tümü")
        elif a.tur == "ref" and a.ref not in ("ogrenci", "veli", "sozlesme"):
            suzgec += sec("f_" + a.ad, c.secenek(a.ref, e.bolum), c.q.get("f_" + a.ad), a.etiket + ": tümü")
    if any(a.ad == "tarih" for a in e.alanlar):
        suzgec += '<input type="date" name="bas" value="%s" aria-label="İlk tarih"><input type="date" name="son" value="%s" aria-label="Son tarih">' % (h(c.q.get("bas")), h(c.q.get("son")))
    ekb = {"odev": ("/odev/", "Teslim"), "sinav": ("/sinav/", "Puanlar"), "ogrenci": ("/dosya/", "Dosya"), "anket": ("/anket/", "Sonuç")}.get(ad)
    ts = []
    for r in sat:
        hucre = [h(goster(a, r[a.ad], et)) for a in alanlar]
        if ad == "odev":
            n = c.tek("SELECT COUNT(*) FROM ogrenci WHERE sinif_id=? AND durum='Aktif'", r["sinif_id"])[0]
            t = c.tek("SELECT COUNT(*) FROM odev_durum d JOIN ogrenci o ON o.id=d.ogrenci_id WHERE odev_id=? AND d.durum='Yaptı' AND o.sinif_id=? AND o.durum='Aktif'", r["id"], r["sinif_id"])[0]
            hucre.append('<progress max="%d" value="%d"></progress> %d/%d' % (n or 1, t, t, n))
        isl = '<a class="dg" href="%s%d">%s</a>' % (ekb[0], r["id"], ekb[1]) if ekb else ""
        if d == 2:
            isl += '<a class="dg" href="/kayit/%s/%d">Düzenle</a><form method="post" action="/sil/%s/%d" data-onay="Bu kayıt silinsin mi?">%s<button class="dg sil">Sil</button></form>' % (ad, r["id"], ad, r["id"], c.gizli())
        ts.append(hucre + ['<div class="isl">%s</div>' % isl])
    qs = {k: v for k, v in c.q.items() if k not in ("s", "m", "excel") and v}
    gez = ""
    if toplam > 50:
        son = (toplam + 49) // 50
        gez = '<p class="gez">%s <span>Sayfa %d / %d</span> %s</p>' % (
            '<a class="dg" href="?%s">Önceki</a>' % h(urlencode(dict(qs, s=s - 1))) if s > 1 else "", s, son,
            '<a class="dg" href="?%s">Sonraki</a>' % h(urlencode(dict(qs, s=s + 1))) if s < son else "")
    ust = '<form class="suz"><input name="q" value="%s" placeholder="Bu listede ara" aria-label="Bu listede ara">%s<button>Filtrele</button><a href="/liste/%s">Temizle</a></form>' % (h(c.q.get("q")), suzgec, ad)
    dgm = ('<a class="ana" href="/kayit/%s/yeni">+ Yeni Ekle</a>' % ad if d == 2 else "") + '<a class="dg" href="?%s">Excel\'e aktar</a>' % h(urlencode(dict(qs, excel=1)))
    return sayfa(c, e.baslik, '<div class="ust">%s<span>%d kayıt</span></div>%s%s%s' % (dgm, toplam, ust,
        tablo([h(a.etiket) for a in alanlar] + (["Tamamlanma"] if ad == "odev" else []) + [""], ts), gez), "/liste/" + ad)


def kayit_bul(c, e, kid):
    k, p = c.kapsam(e.kapsam)
    p["kid"] = kid
    r = c.db.execute('SELECT * FROM "%s" WHERE id=:kid AND (%s)' % (e.ad, k), p).fetchone()
    if not r:
        raise Hata(404, "Kayıt bulunamadı.")
    return r


def girdi(c, e, a, v):
    z = " required" if a.zorunlu else ""
    if a.tur == "select":
        return sec(a.ad, [(x, x) for x in a.secenek], v, "Seçin", z)
    if a.tur == "ref":
        s = c.secenek(a.ref, e.bolum)
        if v and str(v) not in {str(x[0]) for x in s}:
            s += list(c.etiket(a.ref, [int(v)]).items()) if str(v).isdigit() else []
        return sec(a.ad, s, v, "Seçin", z)
    if a.tur == "textarea":
        return '<textarea name="%s" rows="4"%s>%s</textarea>' % (a.ad, z, h(v))
    t = {"int": 'type="number" step="1"', "num": 'type="text" inputmode="decimal"', "date": 'type="date"', "time": 'type="time"'}.get(a.tur, 'type="text" maxlength="300"')
    return '<input name="%s" %s value="%s"%s>' % (a.ad, t, h(sayi(v) if a.tur == "num" and isinstance(v, float) else v), z)


def form(c, ad, kid, deger=None, hata=""):
    e = EKRAN[ad]
    c.gerek(c.duzey(e), 2)
    if deger is None:
        deger = dict(kayit_bul(c, e, kid)) if kid != "yeni" else {a.ad: c.q.get(a.ad) or (date.today().isoformat() if a.tur == "date" and a.zorunlu else "Aktif" if a.ad == "durum" and "Aktif" in (a.secenek or []) else None) for a in e.alanlar}
    ic = ""
    for a in e.alanlar:
        if a.ad == "ogretmen_id" and c.k["rol"] == "ogretmen":
            continue
        ic += '<label class="%s"><span>%s%s</span>%s</label>' % ("genis" if a.tur == "textarea" else "", h(a.etiket), " *" if a.zorunlu else "", girdi(c, e, a, deger.get(a.ad)))
    return sayfa(c, e.baslik + (": Yeni" if kid == "yeni" else ": Düzenle"), '%s<form method="post" class="form" action="/kayit/%s/%s">%s%s<div class="genis"><button class="ana">Kaydet</button> <a href="/liste/%s">Vazgeç</a></div></form>' % (
        '<p class="hata" role="alert">%s</p>' % h(hata) if hata else "", ad, kid, c.gizli(), ic, ad), "/liste/" + ad)


def cevir(a, v):
    v = (v or "").strip()
    if not v:
        if a.zorunlu:
            raise ValueError("%s boş bırakılamaz." % a.etiket)
        return None
    if a.tur in ("int", "ref"):
        if not re.match(r"^-?\d{1,12}$", v):
            raise ValueError("%s sayı olmalı." % a.etiket)
        return int(v)
    if a.tur == "num":
        t = v.replace(" ", "")
        if "," in t:
            t = t.replace(".", "").replace(",", ".")
        elif re.match(r"^\d{1,3}(\.\d{3})+$", t):
            t = t.replace(".", "")
        if not re.match(r"^-?\d{1,12}(\.\d+)?$", t):
            raise ValueError("%s sayı olmalı." % a.etiket)
        return float(t)
    if a.tur == "date":
        try:
            return excel.tarih(v)
        except ValueError:
            raise ValueError("%s geçerli bir tarih olmalı." % a.etiket)
    if a.tur == "time" and not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", v):
        raise ValueError("%s saat olmalı (09:30 gibi)." % a.etiket)
    if a.tur == "select" and v not in a.secenek:
        raise ValueError("%s listede yok: %s" % (a.etiket, v))
    return v[:5000]


def denetle(c, e, d, kid):
    """Ekranlara özel kurallar."""
    y = kid if kid != "yeni" else -1
    if d.get("baslama") and d.get("bitis") and d["bitis"] < d["baslama"]:
        raise ValueError("Bitiş tarihi başlamadan önce olamaz.")
    if e.ad == "ogrenci" and c.tek("SELECT 1 FROM ogrenci WHERE no=? AND id<>?", d["no"], y):
        raise ValueError("%s numaralı öğrenci zaten var." % d["no"])
    if e.ad == "program":
        x = c.tek("SELECT sinif_id FROM program WHERE yil=? AND gun=? AND saat=? AND id<>? AND (sinif_id=? OR ogretmen_id=?)", c.yil, d["gun"], d["saat"], y, d["sinif_id"], d["ogretmen_id"])
        if x:
            raise ValueError("Çakışma: %s %d. saatte bu %s dolu." % (d["gun"], d["saat"], "şube" if x[0] == d["sinif_id"] else "öğretmen"))
    if e.ad == "randevu" and d["durum"] != "İptal" and c.tek("SELECT 1 FROM randevu WHERE ogretmen_id=? AND tarih=? AND saat=? AND durum<>'İptal' AND id<>?", d["ogretmen_id"], d["tarih"], d["saat"], y):
        raise ValueError("Öğretmenin bu saatte başka randevusu var.")
    if e.ad == "kulup_uye":
        if c.tek("SELECT 1 FROM kulup_uye WHERE kulup_id=? AND ogrenci_id=? AND id<>?", d["kulup_id"], d["ogrenci_id"], y):
            raise ValueError("Öğrenci bu kulüpte zaten var.")
        kon = c.tek("SELECT kontenjan FROM kulup WHERE id=?", d["kulup_id"])[0]
        if kon and c.tek("SELECT COUNT(*) FROM kulup_uye WHERE kulup_id=? AND id<>?", d["kulup_id"], y)[0] >= kon:
            raise ValueError("Kulüp kontenjanı dolu.")
    if e.ad == "gunluk" and c.tek("SELECT 1 FROM gunluk WHERE ogrenci_id=? AND tarih=? AND id<>?", d["ogrenci_id"], d["tarih"], y):
        raise ValueError("Öğrencinin bu gün için devamsızlık kaydı zaten var.")
    if e.ad == "hareket":
        if d["adet"] <= 0:
            raise ValueError("Adet sıfırdan büyük olmalı.")
        kalan = c.tek("SELECT COALESCE(SUM(CASE WHEN tur='Giriş' THEN adet ELSE -adet END),0) FROM hareket WHERE urun_id=? AND id<>?", d["urun_id"], y)[0]
        if d["tur"] != "Giriş" and d["adet"] > kalan:
            raise ValueError("Stokta %d adet var." % kalan)
    if e.ad == "sinav" and d["tam_puan"] <= 0:
        raise ValueError("Tam puan sıfırdan büyük olmalı.")


def kaydet(c, ad, kid):
    e = EKRAN[ad]
    c.gerek(c.duzey(e), 2)
    eski = dict(kayit_bul(c, e, kid)) if kid != "yeni" else {}
    d = {}
    try:
        for a in e.alanlar:
            if a.ad == "ogretmen_id" and c.k["rol"] == "ogretmen":
                d[a.ad] = eski.get(a.ad) or c.k["personel_id"]
                continue
            d[a.ad] = cevir(a, c.form.get(a.ad))
            if a.tur == "ref" and d[a.ad] and d[a.ad] != eski.get(a.ad) and str(d[a.ad]) not in {str(x[0]) for x in c.secenek(a.ref, e.bolum)}:
                raise ValueError("%s seçimi geçersiz." % a.etiket)
        denetle(c, e, d, kid)
        yeni = kayit_yaz(c, e, d, kid)
        kayit_bul(c, e, yeni)
    except (ValueError, Hata) as x:
        c.db.rollback()
        return form(c, ad, kid, dict(c.form), x.mesaj if isinstance(x, Hata) else str(x))
    fark = [a.etiket if e.bolum in OZEL else "%s: %s → %s" % (a.etiket, eski.get(a.ad), d[a.ad]) for a in e.alanlar if kid != "yeni" and eski.get(a.ad) != d[a.ad]]
    c.yaz("Ekledi" if kid == "yeni" else "Değiştirdi", e.baslik, yeni, "; ".join(fark))
    raise Yonlen("/liste/" + ad, "Kaydedildi.")


def kayit_yaz(c, e, d, kid="yeni"):
    ks = list(d)
    if kid == "yeni":
        return c.db.execute('INSERT INTO "%s"(yil,%s) VALUES(?,%s)' % (e.ad, ",".join('"%s"' % k for k in ks), ",".join("?" * len(ks))),
                            [c.yil if e.yillik else None] + [d[k] for k in ks]).lastrowid
    c.db.execute('UPDATE "%s" SET %s WHERE id=?' % (e.ad, ",".join('"%s"=?' % k for k in ks)), [d[k] for k in ks] + [kid])
    return kid


def sil(c, ad, kid):
    e = EKRAN[ad]
    c.gerek(c.duzey(e), 2)
    r = kayit_bul(c, e, kid)
    bagli = [x.baslik for x in EKRAN.values() for a in x.alanlar if a.ref == ad and c.tek('SELECT 1 FROM "%s" WHERE "%s"=? LIMIT 1' % (x.ad, a.ad), kid)]
    if ad == "ogrenci":
        bagli += [b for b, t in (("Ödev teslimleri", "odev_durum"), ("Sınav puanları", "sinav_sonuc")) if c.tek("SELECT 1 FROM %s WHERE ogrenci_id=? LIMIT 1" % t, kid)]
    if ad in ("personel", "veli", "ogrenci") and c.tek("SELECT 1 FROM kullanici WHERE %s_id=?" % ad, kid):
        bagli.append("Kullanıcılar")
    if bagli:
        raise Yonlen("/liste/" + ad, "Silinemedi. Bu kaydı kullanan yerler var: " + ", ".join(sorted(set(bagli))))
    if ad == "odev":
        c.db.execute("DELETE FROM odev_durum WHERE odev_id=?", (kid,))
    if ad == "sinav":
        c.db.execute("DELETE FROM sinav_sonuc WHERE sinav_id=?", (kid,))
    if ad == "anket":
        c.db.execute("DELETE FROM anket_cevap WHERE anket_id=?", (kid,))
    c.db.execute('DELETE FROM "%s" WHERE id=?' % ad, (kid,))
    c.yaz("Sildi", e.baslik, kid, "" if e.bolum in OZEL else "; ".join("%s: %s" % (a.etiket, r[a.ad]) for a in e.alanlar if r[a.ad] is not None))
    raise Yonlen("/liste/" + ad, "Silindi.")


# ---------------------------------------------------------------- özel ekranlar
def hedefler(c):
    return ["Herkes", {"veli": "Veliler", "ogrenci": "Öğrenciler"}.get(c.k["rol"], "Personel")]


def duyuru_kutu(c):
    b = date.today().isoformat()
    s = c.hep("SELECT * FROM duyuru WHERE baslama<=? AND bitis>=? AND hedef IN (?,?) ORDER BY baslama DESC LIMIT 8", b, b, *hedefler(c)) if c.portal or c.bolum("iletisim") else []
    a = c.hep("SELECT * FROM anket a WHERE baslama<=? AND bitis>=? AND hedef IN (?,?) AND NOT EXISTS(SELECT 1 FROM anket_cevap x WHERE x.anket_id=a.id AND x.kullanici_id=?)", b, b, *(hedefler(c) + [c.k["id"]]))
    o = '<section class="kutu"><h2>Duyurular</h2>%s</section>' % ("".join("<article><b>%s</b> <small>%s</small><p>%s</p></article>" % (h(r["baslik"]), gun(r["baslama"]), h(r["metin"])) for r in s) or '<p class="bos">Güncel duyuru yok.</p>')
    for r in a:
        o += '<section class="kutu"><h2>Anket</h2><form method="post" action="/oy/%d">%s<p>%s</p>%s<button>Gönder</button></form></section>' % (r["id"], c.gizli(), h(r["baslik"]),
            "".join('<label class="sec"><input type="radio" name="secim" value="%d" required> %s</label>' % (i, h(r["s%d" % i])) for i in range(1, 5) if r["s%d" % i]))
    return o


def anasayfa(c):
    if c.portal:
        return portal(c)
    b = date.today().isoformat()
    k, p = c.kapsam("ogrenci")
    k2, p2 = c.kapsam("ogrenci_kendi")
    k3, p3 = c.kapsam("sinif")
    kart = []
    if c.bolum("ogrenci"):
        kart.append(("Aktif öğrenci", c.db.execute("SELECT COUNT(*) FROM ogrenci WHERE durum='Aktif' AND " + k2, p2).fetchone()[0], "/liste/ogrenci?f_durum=Aktif"))
    if c.bolum("devamsizlik"):
        kart.append(("Bugünkü devamsızlık", c.db.execute("SELECT COUNT(*) FROM gunluk WHERE tarih=:b AND " + k, dict(p, b=b)).fetchone()[0], "/liste/gunluk?bas=%s&son=%s" % (b, b)))
    if c.bolum("olcme"):
        kart.append(("Süren ödev", c.db.execute("SELECT COUNT(*) FROM odev WHERE baslama<=:b AND bitis>=:b AND " + k3, dict(p3, b=b)).fetchone()[0], "/liste/odev"))
    if c.bolum("ajanda"):
        kart.append(("Gelecek 7 gün etkinlik", c.tek("SELECT COUNT(*) FROM etkinlik WHERE tarih BETWEEN ? AND ?", b, (date.today() + timedelta(7)).isoformat())[0], "/takvim"))
    ust = '<div class="sayilar">%s</div>' % "".join('<a href="%s"><b>%s</b>%s</a>' % (h(a), n, h(t)) for t, n, a in kart)
    kutu = ""
    for bl in BOLUMLER:
        if c.bolum(bl[0]):
            ic = "".join('<li><a href="%s">%s</a></li>' % (a, h(t)) if a else '<li class="yakin">%s <i>Yakında</i></li>' % h(t) for a, t in baglantilar(c, bl))
            kutu += '<section class="kutu bolum"><h2>%s</h2><ul>%s</ul></section>' % (h(bl[1]), ic)
    return sayfa(c, "Ana Sayfa", ust + duyuru_kutu(c) + '<input id="menuara" placeholder="Menüde ara" aria-label="Menüde ara"><div class="izgara">%s</div>' % kutu, "/")


def tarih_al(s):
    try:
        return date.fromisoformat(s or "").isoformat()
    except ValueError:
        return date.today().isoformat()


def yoklama(c, post=False):
    c.gerek(c.duzey(EKRAN["gunluk"]), 2)
    v = c.form if post else c.q
    t, saat, siniflar = tarih_al(v.get("tarih")), v.get("saat") or "", c.siniflar()
    sid = v.get("sinif") or (siniflar[0][0] if siniflar else "")
    if saat and not re.match(r"^\d{1,2}$", saat):
        raise Hata(400, "Ders saati geçersiz.")
    if not sid:
        return sayfa(c, "Yoklama Al", '<p class="bos">Size bağlı şube yok. Önce şube ve öğretmen ataması ekleyin.</p>', "/yoklama")
    sid = c.sinif_gerek(sid)
    tb, ek, ep = ("dersdev", " AND saat=?", [int(saat)]) if saat else ("gunluk", "", [])
    var = {r["ogrenci_id"]: r for r in c.db.execute("SELECT * FROM %s WHERE tarih=?%s" % (tb, ek), [t] + ep)}
    ogr = c.ogrenciler(sid)
    if post:
        n = 0
        for o in ogr:
            tur, notu = c.form.get("t%d" % o["id"], ""), (c.form.get("n%d" % o["id"]) or "")[:300] or None
            if tur and tur not in DEVAM:
                raise Hata(400, "Geçersiz seçim.")
            r = var.get(o["id"])
            if r and not tur:
                c.db.execute("DELETE FROM %s WHERE id=?" % tb, (r["id"],))
            elif r and (r["tur"], r["notu"]) != (tur, notu):
                c.db.execute("UPDATE %s SET tur=?,notu=? WHERE id=?" % tb, (tur, notu, r["id"]))
            elif tur and not r:
                kayit_yaz(c, EKRAN[tb], dict({"tarih": t, "ogrenci_id": o["id"], "tur": tur, "notu": notu}, **({"saat": int(saat)} if saat else {})))
            n += bool(tur)
        c.yaz("Yoklama aldı", EKRAN[tb].baslik, sid, "%s, %d kayıt" % (t, n))
        raise Yonlen("/yoklama?" + urlencode({"sinif": sid, "tarih": t, "saat": saat}), "Yoklama kaydedildi. İşaretli öğrenci: %d" % n)
    sat = []
    for o in ogr:
        r = var.get(o["id"])
        sat.append([o["no"], h(o["ad"] + " " + o["soyad"]), sec("t%d" % o["id"], [(x, x) for x in DEVAM], r["tur"] if r else "", "Geldi"), '<input name="n%d" maxlength="300" value="%s" aria-label="Not">' % (o["id"], h(r["notu"]) if r else "")])
    ust = '<form class="suz">%s<input type="date" name="tarih" value="%s">%s<button>Göster</button></form>' % (sec("sinif", siniflar, sid), t, sec("saat", [(i, "%d. ders" % i) for i in range(1, 11)], saat, "Günlük yoklama"))
    return sayfa(c, "Yoklama Al", ust + '<form method="post" action="/yoklama">%s<input type="hidden" name="sinif" value="%d"><input type="hidden" name="tarih" value="%s"><input type="hidden" name="saat" value="%s">%s<button class="ana">Yoklamayı Kaydet</button></form>' % (
        c.gizli(), sid, t, h(saat), tablo(["No", "Öğrenci", "Durum", "Not"], sat, "Bu şubede öğrenci yok.")), "/yoklama")


TESLIM = ["Yaptı", "Eksik", "Yapmadı"]


def odev(c, kid, post=False):
    e = EKRAN["odev"]
    d = c.duzey(e)
    c.gerek(d, 2 if post else 1)
    r = kayit_bul(c, e, kid)
    ogr = c.ogrenciler(r["sinif_id"])
    if post:
        for o in ogr:
            s, n = c.form.get("t%d" % o["id"], ""), (c.form.get("n%d" % o["id"]) or "")[:300]
            if s and s not in TESLIM:
                raise Hata(400, "Geçersiz seçim.")
            if s or n:
                c.db.execute("INSERT OR REPLACE INTO odev_durum VALUES(?,?,?,?)", (kid, o["id"], s, n))
            else:
                c.db.execute("DELETE FROM odev_durum WHERE odev_id=? AND ogrenci_id=?", (kid, o["id"]))
        c.yaz("Ödev teslimi işledi", e.baslik, kid)
        raise Yonlen("/odev/%d" % kid, "Kaydedildi.")
    var = {x["ogrenci_id"]: x for x in c.hep("SELECT * FROM odev_durum WHERE odev_id=?", kid)}
    sat = [[o["no"], h(o["ad"] + " " + o["soyad"]), sec("t%d" % o["id"], [(x, x) for x in TESLIM], var[o["id"]]["durum"] if o["id"] in var else "", "Bekliyor"),
            '<input name="n%d" value="%s" aria-label="Not">' % (o["id"], h(var[o["id"]]["notu"]) if o["id"] in var else "")] for o in ogr]
    return sayfa(c, "Ödev: " + r["baslik"], '<p>%s</p><p>Teslim: %s</p><form method="post">%s%s%s</form>' % (h(r["aciklama"]), gun(r["bitis"]), c.gizli(), tablo(["No", "Öğrenci", "Durum", "Not"], sat), '<button class="ana">Kaydet</button>' if d == 2 else ""), "/liste/odev")


def sinav(c, kid, post=False):
    e = EKRAN["sinav"]
    d = c.duzey(e)
    c.gerek(d, 2 if post else 1)
    r = kayit_bul(c, e, kid)
    ogr = c.ogrenciler(r["sinif_id"])
    hata = ""
    var = {x["ogrenci_id"]: x["puan"] for x in c.hep("SELECT * FROM sinav_sonuc WHERE sinav_id=?", kid)}
    if post:
        try:
            yeni = {}
            for o in ogr:
                s = (c.form.get("p%d" % o["id"]) or "").strip().replace(",", ".")
                if s and (not re.match(r"^\d+(\.\d+)?$", s) or float(s) > r["tam_puan"]):
                    raise ValueError("%s %s: puan 0 ile %s arasında olmalı." % (o["ad"], o["soyad"], sayi(r["tam_puan"])))
                yeni[o["id"]] = float(s) if s else None
            for oid, p in yeni.items():
                if p is None:
                    c.db.execute("DELETE FROM sinav_sonuc WHERE sinav_id=? AND ogrenci_id=?", (kid, oid))
                else:
                    c.db.execute("INSERT OR REPLACE INTO sinav_sonuc VALUES(?,?,?)", (kid, oid, p))
            fark = ["%d: %s → %s" % (i, sayi(var.get(i)), sayi(p)) for i, p in yeni.items() if var.get(i) != p]
            c.yaz("Puan girdi", e.baslik, kid, "; ".join(fark))
            raise Yonlen("/sinav/%d" % kid, "Puanlar kaydedildi.")
        except ValueError as x:
            hata = '<p class="hata" role="alert">%s</p>' % h(x)
    sat = [[o["no"], h(o["ad"] + " " + o["soyad"]), '<input class="kisa" inputmode="decimal" name="p%d" value="%s" aria-label="Puan">' % (o["id"], h(c.form.get("p%d" % o["id"]) if hata else sayi(var.get(o["id"]))))] for o in ogr]
    ps = [var[o["id"]] for o in ogr if o["id"] in var]
    oz = "<p>Girilen: %d / %d. Ortalama: %s, en yüksek: %s, en düşük: %s</p>" % (len(ps), len(ogr), sayi(sum(ps) / len(ps)), sayi(max(ps)), sayi(min(ps))) if ps else ""
    return sayfa(c, "Puanlar: " + r["ad"], '%s<p>%s, tam puan %s</p>%s<form method="post">%s%s%s</form>' % (hata, gun(r["tarih"]), sayi(r["tam_puan"]), oz, c.gizli(), tablo(["No", "Öğrenci", "Puan"], sat), '<button class="ana">Kaydet</button>' if d == 2 else ""), "/liste/sinav")


def notdefteri(c):
    c.gerek(c.duzey(EKRAN["sinav"]))
    ss = c.siniflar()
    if not ss:
        return sayfa(c, "Not Defteri", '<p class="bos">Size bağlı şube yok.</p>', "/notdefteri")
    sid = c.sinif_gerek(c.q.get("sinif") or ss[0][0])
    dersler = [(r[0], r[1]) for r in c.hep("SELECT DISTINCT d.id,d.ad FROM ders d JOIN sinav s ON s.ders_id=d.id WHERE s.sinif_id=? ORDER BY d.ad", sid)]
    did = c.q.get("ders") or (dersler[0][0] if dersler else 0)
    sn = c.hep("SELECT * FROM sinav WHERE sinif_id=? AND ders_id=? ORDER BY tarih", sid, did)
    puan = {(r["sinav_id"], r["ogrenci_id"]): r["puan"] for r in c.hep("SELECT ss.* FROM sinav_sonuc ss JOIN sinav s ON s.id=ss.sinav_id WHERE s.sinif_id=?", sid)}
    sat = []
    for o in c.ogrenciler(sid):
        yuz = [puan[(s["id"], o["id"])] / s["tam_puan"] * 100 for s in sn if (s["id"], o["id"]) in puan]
        sat.append([o["no"], h(o["ad"] + " " + o["soyad"])] + [sayi(puan.get((s["id"], o["id"]))) for s in sn] + ["<b>%s</b>" % sayi(sum(yuz) / len(yuz)) if yuz else ""])
    ust = '<form class="suz">%s%s<button>Göster</button></form>' % (sec("sinif", ss, sid), sec("ders", dersler, did))
    return sayfa(c, "Not Defteri", ust + (tablo(["No", "Öğrenci"] + ['<a href="/sinav/%d">%s</a>' % (s["id"], h(s["ad"])) for s in sn] + ["Ortalama (100)"], sat) if sn else '<p class="bos">Bu şubede sınav yok.</p>'), "/notdefteri")


def ogrenci_ozet(c, o, veli=False):
    """Bir öğrencinin devamsızlık, ödev, sınav, program ve gözlem özeti."""
    oid = o["id"]
    s = '<section class="kutu"><h2>Devamsızlık</h2>%s</section>' % tablo(["Tarih", "Tür", "Not"], [[gun(r["tarih"]), h(r["tur"]), h(r["notu"])] for r in c.hep("SELECT * FROM gunluk WHERE ogrenci_id=? AND yil=? ORDER BY tarih DESC LIMIT 40", oid, c.yil)], "Devamsızlık yok.")
    s += '<section class="kutu"><h2>Ödevler</h2>%s</section>' % tablo(["Ödev", "Ders", "Bitiş", "Durum", "Not"], [["<b>%s</b><br><small>%s</small>" % (h(r["baslik"]), h(r["aciklama"])), h(r["ders"]), gun(r["bitis"]), h(r["d"] or "Bekliyor"), h(r["n"])] for r in c.hep(
        "SELECT w.*,d.ad ders,x.durum d,x.notu n FROM odev w LEFT JOIN ders d ON d.id=w.ders_id LEFT JOIN odev_durum x ON x.odev_id=w.id AND x.ogrenci_id=? WHERE w.sinif_id=? AND w.yil=? AND w.baslama<=? ORDER BY w.bitis DESC LIMIT 25", oid, o["sinif_id"], c.yil, date.today().isoformat())], "Ödev yok.")
    s += '<section class="kutu"><h2>Sınavlar</h2>%s</section>' % tablo(["Sınav", "Ders", "Tarih", "Puan"], [[h(r["ad"]), h(r["ders"]), gun(r["tarih"]), "%s / %s" % (sayi(r["puan"]), sayi(r["tam_puan"]))] for r in c.hep(
        "SELECT s.*,d.ad ders,x.puan FROM sinav_sonuc x JOIN sinav s ON s.id=x.sinav_id LEFT JOIN ders d ON d.id=s.ders_id WHERE x.ogrenci_id=? AND s.yil=? ORDER BY s.tarih DESC", oid, c.yil)], "Sınav sonucu yok.")
    if veli or c.bolum("davranis"):
        s += '<section class="kutu"><h2>Gözlem ve Rozetler</h2>%s</section>' % tablo(["Tarih", "Tür", "Açıklama"], [[gun(r[0]), h(r[1]), h(r[2])] for r in c.hep(
            "SELECT tarih,tur,aciklama FROM gozlem WHERE ogrenci_id=? AND yil=?" + (" AND paylas='Evet'" if veli else "") + " UNION ALL SELECT tarih,'Rozet: '||rozet,aciklama FROM rozet WHERE ogrenci_id=? AND yil=? ORDER BY 1 DESC", oid, c.yil, oid, c.yil)], "Kayıt yok.")
    if o["sinif_id"]:
        s += '<section class="kutu"><h2>Haftalık Program</h2>%s</section>' % program_tablo(c, "sinif_id", o["sinif_id"])
    return s


def dosya(c, kid):
    c.gerek(c.duzey(EKRAN["ogrenci"]))
    o = kayit_bul(c, EKRAN["ogrenci"], kid)
    v = c.etiket("veli", [o["veli_id"], o["veli2_id"]])
    s = c.etiket("sinif", [o["sinif_id"]])
    bilgi = '<p>No: <b>%s</b> · Şube: <b>%s</b> · Durum: <b>%s</b> · Veli: <b>%s</b></p><p><a class="dg" href="/karne?ogrenci=%d">Karne</a></p>' % (o["no"], h(s.get(o["sinif_id"], "yok")), h(o["durum"]), h(", ".join(v.values()) or "yok"), kid)
    return sayfa(c, "%s %s" % (o["ad"], o["soyad"]), bilgi + ogrenci_ozet(c, o), "/liste/ogrenci")


def karne(c):
    c.gerek(c.duzey(EKRAN["sinav"]))
    ss = c.siniflar()
    if c.q.get("ogrenci", "").isdigit():
        ogr = [kayit_bul(c, EKRAN["ogrenci"], int(c.q["ogrenci"]))]
        sid = ogr[0]["sinif_id"]
    else:
        sid = c.sinif_gerek(c.q["sinif"]) if c.q.get("sinif") else None
        ogr = c.ogrenciler(sid) if sid else []
    out = ""
    sn = c.etiket("sinif", [sid])
    for o in ogr:
        d = {}
        for r in c.hep("SELECT COALESCE(d.ad,'Diğer') ders,x.puan*100.0/s.tam_puan p FROM sinav_sonuc x JOIN sinav s ON s.id=x.sinav_id LEFT JOIN ders d ON d.id=s.ders_id WHERE x.ogrenci_id=? AND s.yil=? ORDER BY 1", o["id"], c.yil):
            d.setdefault(r["ders"], []).append(r["p"])
        dev = c.tek("SELECT COUNT(*) FROM gunluk WHERE ogrenci_id=? AND yil=? AND tur IN ('Gelmedi İzinsiz','Gelmedi İzinli','Raporlu')", o["id"], c.yil)[0]
        out += '<section class="kutu karne"><h2>%s Gelişim Raporu</h2><p><b>%s %s</b> · No %s · %s</p>%s<p>Gelmediği gün: <b>%d</b></p><p class="imza">Sınıf Öğretmeni<span>Müdür</span></p></section>' % (
            h(c.yil), h(o["ad"]), h(o["soyad"]), o["no"], h(sn.get(sid)), tablo(["Ders", "Sınav Sayısı", "Ortalama (100)"], [[h(k), len(v), sayi(sum(v) / len(v))] for k, v in d.items()], "Sınav sonucu yok."), dev)
    ust = '<form class="suz yazma">%s<button>Hazırla</button><button type="button" id="yazdir">Yazdır</button></form><p class="yazma"><small>Okul içi rapordur; resmî e-Okul karnesinin yerine geçmez.</small></p>' % sec("sinif", ss, sid, "Şube seçin")
    return sayfa(c, "Karne", ust + out, "/karne")


def program_tablo(c, alan, deger):
    r = c.hep("SELECT p.gun,p.saat,d.ad ders,s.ad sinif,o.ad||' '||o.soyad ogretmen FROM program p JOIN ders d ON d.id=p.ders_id JOIN sinif s ON s.id=p.sinif_id JOIN personel o ON o.id=p.ogretmen_id WHERE p.yil=? AND p.%s=?" % alan, c.yil, deger)
    m = {(x["gun"], x["saat"]): x for x in r}
    son = max([x["saat"] for x in r] or [0])
    return tablo(["Saat"] + GUNLER, [["%d. ders" % s] + ["<b>%s</b><br><small>%s</small>" % (h(m[(g, s)]["ders"]), h(m[(g, s)]["ogretmen" if alan == "sinif_id" else "sinif"])) if (g, s) in m else "" for g in GUNLER] for s in range(1, son + 1)], "Program girilmemiş.")


def haftalik(c):
    c.gerek(c.duzey(EKRAN["program"]))
    ss = c.siniflar()
    pers = [(r[0], r[1]) for r in c.hep("SELECT DISTINCT o.id,o.ad||' '||o.soyad FROM program p JOIN personel o ON o.id=p.ogretmen_id WHERE p.yil=? ORDER BY 2", c.yil)]
    if c.k["rol"] == "ogretmen":
        pers = [x for x in pers if x[0] == c.k["personel_id"]]
    o, s = c.q.get("ogretmen"), c.q.get("sinif")
    if o and o in {str(x[0]) for x in pers}:
        t = program_tablo(c, "ogretmen_id", int(o))
        s = None
    elif ss or s:
        o, s = None, c.sinif_gerek(s or ss[0][0])
        t = program_tablo(c, "sinif_id", s)
    else:
        t = '<p class="bos">Şube yok.</p>'
    return sayfa(c, "Haftalık Tablo", '<form class="suz yazma">%s<button>Şubeyi göster</button></form><form class="suz yazma">%s<button>Öğretmeni göster</button><button type="button" id="yazdir">Yazdır</button></form>%s' % (sec("sinif", ss, s), sec("ogretmen", pers, o), t), "/tablo")


def takvim(c):
    c.gerek(c.duzey(EKRAN["etkinlik"]))
    m = re.match(r"^(20\d\d)-(0[1-9]|1[0-2])$", c.q.get("ay", ""))
    y, a = (int(m.group(1)), int(m.group(2))) if m else (date.today().year, date.today().month)
    on = "%d-%02d" % (y, a)
    olay = {}
    for r in c.hep("SELECT * FROM etkinlik WHERE tarih LIKE ?", on + "%"):
        olay.setdefault(int(r["tarih"][8:10]), []).append((r["saat"] or "") + " " + r["baslik"])
    if c.duzey(EKRAN["randevu"]):
        k, p = c.kapsam("ogretmen")
        for r in c.db.execute("SELECT * FROM randevu WHERE durum<>'İptal' AND tarih LIKE :t AND " + k, dict(p, t=on + "%")):
            olay.setdefault(int(r["tarih"][8:10]), []).append(r["saat"] + " Randevu: " + (r["konu"] or ""))
    sat = [["<b>%d</b>%s" % (g, "".join('<span class="olay">%s</span>' % h(x) for x in sorted(olay.get(g, [])))) if g else "" for g in hf] for hf in calendar.monthcalendar(y, a)]
    once, sonra = (date(y, a, 1) - timedelta(1)).strftime("%Y-%m"), (date(y, a, 28) + timedelta(5)).strftime("%Y-%m")
    return sayfa(c, "%s %d" % (AYLAR[a - 1], y), '<p class="gez"><a class="dg" href="?ay=%s">Önceki ay</a> <a class="dg" href="?ay=%s">Sonraki ay</a></p><div class="takvim">%s</div>' % (once, sonra, tablo(GUNLER + ["Cumartesi", "Pazar"], sat)), "/takvim")


def finans(c):
    c.gerek(c.bolum("finans"))
    b = date.today().isoformat()

    def t(sql, *p):
        return c.tek(sql, *p)[0] or 0
    soz = t("SELECT SUM(tutar-COALESCE(indirim,0)) FROM sozlesme WHERE yil=?", c.yil)
    tah = t("SELECT SUM(tutar) FROM taksit WHERE yil=? AND odeme IS NOT NULL", c.yil)
    gec = t("SELECT SUM(tutar) FROM taksit WHERE yil=? AND odeme IS NULL AND vade<?", c.yil, b)
    mas, gid = t("SELECT SUM(tutar) FROM maas WHERE yil=?", c.yil), t("SELECT SUM(tutar) FROM gider WHERE yil=?", c.yil)
    kart = [("Sözleşme toplamı", soz), ("Tahsil edilen", tah), ("Vadesi geçen", gec), ("Maaş", mas), ("Gider", gid), ("Kasa (tahsilat − maaş − gider)", tah - mas - gid)]
    gl = tablo(["Öğrenci", "Vade", "Tutar (TL)"], [[h(r[0]), gun(r[1]), para(r[2])] for r in c.hep("SELECT o.ad||' '||o.soyad,x.vade,x.tutar FROM taksit x JOIN sozlesme s ON s.id=x.sozlesme_id JOIN ogrenci o ON o.id=s.ogrenci_id WHERE x.yil=? AND x.odeme IS NULL AND x.vade<? ORDER BY x.vade", c.yil, b)], "Geciken taksit yok.")
    kt = tablo(["Kategori", "Toplam (TL)"], [[h(r[0] or "Diğer"), para(r[1])] for r in c.hep("SELECT kategori,SUM(tutar) FROM gider WHERE yil=? GROUP BY kategori ORDER BY 2 DESC", c.yil)])
    return sayfa(c, "Finansal Analiz", '<div class="sayilar">%s</div><section class="kutu"><h2>Geciken Taksitler</h2>%s</section><section class="kutu"><h2>Giderler</h2>%s</section>' % ("".join("<div><b>%s</b>%s (TL)</div>" % (para(v), h(k)) for k, v in kart), gl, kt), "/finans")


def stok(c):
    c.gerek(c.duzey(EKRAN["urun"]))
    r = c.hep("SELECT u.*,COALESCE((SELECT SUM(CASE WHEN tur='Giriş' THEN adet ELSE -adet END) FROM hareket WHERE urun_id=u.id),0) kalan FROM urun u ORDER BY ad")
    return sayfa(c, "Stok Durumu", tablo(["Ürün", "Birim", "Kalan", "Durum"], [[h(x["ad"]), h(x["yer"]), x["kalan"], '<b class="kirmizi">Azaldı</b>' if x["alt_sinir"] and x["kalan"] <= x["alt_sinir"] else "Yeterli"] for x in r]), "/stok")


def anket(c, kid):
    c.gerek(c.duzey(EKRAN["anket"]))
    r = kayit_bul(c, EKRAN["anket"], kid)
    s = {x[0]: x[1] for x in c.hep("SELECT secim,COUNT(*) FROM anket_cevap WHERE anket_id=? GROUP BY secim", kid)}
    t = sum(s.values())
    return sayfa(c, r["baslik"], "<p>%d kişi yanıtladı.</p>" % t + tablo(["Seçenek", "Oy", "Oran"], [[h(r["s%d" % i]), s.get(i, 0), '<progress max="100" value="%d"></progress> %%%d' % ((round(100 * s.get(i, 0) / t),) * 2 if t else (0, 0))] for i in range(1, 5) if r["s%d" % i]]), "/liste/anket")


def oy(c, kid):
    b = date.today().isoformat()
    r = c.tek("SELECT * FROM anket WHERE id=? AND baslama<=? AND bitis>=? AND hedef IN (?,?)", kid, b, b, *hedefler(c))
    s = c.form.get("secim", "")
    if not r or s not in "1234" or not s or not r["s" + s]:
        raise Hata(400, "Anket yanıtı geçersiz.")
    c.db.execute("INSERT OR IGNORE INTO anket_cevap VALUES(?,?,?)", (kid, c.k["id"], int(s)))
    raise Yonlen("/", "Yanıtınız alındı.")


# ---------------------------------------------------------------- mesajlar
def cocuklar(c):
    if c.k["rol"] == "ogrenci":
        return c.hep("SELECT * FROM ogrenci WHERE id=?", c.k["ogrenci_id"])
    return c.hep("SELECT * FROM ogrenci WHERE (veli_id=? OR veli2_id=?) AND durum='Aktif' ORDER BY ad", c.k["veli_id"], c.k["veli_id"])


def alicilar(c):
    """Kullanıcının mesaj gönderebileceği kişiler ve gruplar."""
    k = {}
    grup = []
    if c.portal:
        for o in cocuklar(c):
            for r in c.hep("SELECT id,gorunen FROM kullanici WHERE aktif=1 AND rol='ogretmen' AND personel_id IN (SELECT ogretmen_id FROM sinif WHERE id=? UNION SELECT ogretmen_id FROM atama WHERE sinif_id=?)", o["sinif_id"], o["sinif_id"]):
                k[r[0]] = r[1]
        for r in c.hep("SELECT id,gorunen FROM kullanici WHERE aktif=1 AND rol IN ('mudur','yardimci')"):
            k[r[0]] = r[1] + " (İdare)"
        return k, grup
    for r in c.hep("SELECT id,gorunen,rol FROM kullanici WHERE aktif=1 AND rol IN ('mudur','yardimci','ogretmen') AND id<>?", c.k["id"]):
        k[r[0]] = "%s (%s)" % (r[1], ROL[r[2]])
    if c.k["rol"] != "ogretmen":
        grup.append(("ogretmen", "Tüm öğretmenler", [r[0] for r in c.hep("SELECT id FROM kullanici WHERE aktif=1 AND rol='ogretmen'")]))
    for sid, ad in c.siniflar():
        v = c.hep("SELECT DISTINCT k.id,k.gorunen FROM kullanici k JOIN ogrenci o ON k.veli_id IN (o.veli_id,o.veli2_id) WHERE k.aktif=1 AND k.rol='veli' AND o.sinif_id=?", sid)
        for r in v:
            k[r[0]] = r[1] + " (Veli)"
        if v:
            grup.append(("s%d" % sid, ad + " velileri", [r[0] for r in v]))
    return k, grup


def iletisim_gerek(c):
    if not c.portal:
        c.gerek(c.bolum("iletisim"))
    elif "iletisim" in c.kapali:
        raise Hata(403, "Mesajlaşma kapalı.")


def mesajlar(c):
    iletisim_gerek(c)
    gelen = c.hep("SELECT m.*,k.gorunen,a.okundu FROM mesaj_alici a JOIN mesaj m ON m.id=a.mesaj_id JOIN kullanici k ON k.id=m.gonderen WHERE a.kullanici_id=? ORDER BY m.id DESC LIMIT 200", c.k["id"])
    giden = c.hep("SELECT m.*,COUNT(*) n,COUNT(a.okundu) o FROM mesaj m JOIN mesaj_alici a ON a.mesaj_id=m.id WHERE m.gonderen=? GROUP BY m.id ORDER BY m.id DESC LIMIT 100", c.k["id"])
    return sayfa(c, "Mesajlar", '<p><a class="ana" href="/mesajyaz">+ Mesaj Yaz</a></p><section class="kutu"><h2>Gelen</h2>%s</section><section class="kutu"><h2>Gönderilen</h2>%s</section>' % (
        tablo(["Kimden", "Konu", "Zaman"], [[h(r["gorunen"]), '<a href="/mesaj/%d">%s</a>' % (r["id"], h(r["konu"]) if r["okundu"] else "<b>%s</b>" % h(r["konu"])), h(r["zaman"])] for r in gelen], "Mesaj yok."),
        tablo(["Konu", "Zaman", "Okuyan"], [['<a href="/mesaj/%d">%s</a>' % (r["id"], h(r["konu"])), h(r["zaman"]), "%d / %d" % (r["o"], r["n"])] for r in giden], "Mesaj yok.")), "/mesajlar")


def mesaj(c, kid):
    iletisim_gerek(c)
    r = c.tek("SELECT m.*,k.gorunen FROM mesaj m JOIN kullanici k ON k.id=m.gonderen WHERE m.id=? AND (m.gonderen=? OR EXISTS(SELECT 1 FROM mesaj_alici a WHERE a.mesaj_id=m.id AND a.kullanici_id=?))", kid, c.k["id"], c.k["id"])
    if not r:
        raise Hata(404, "Mesaj bulunamadı.")
    c.db.execute("UPDATE mesaj_alici SET okundu=? WHERE mesaj_id=? AND kullanici_id=? AND okundu IS NULL", (datetime.now().strftime("%Y-%m-%d %H:%M"), kid, c.k["id"]))
    yn = '<a class="dg" href="/mesajyaz?%s">Yanıtla</a>' % h(urlencode({"kime": r["gonderen"], "konu": "Yanıt: " + r["konu"]})) if r["gonderen"] != c.k["id"] else ""
    return sayfa(c, r["konu"], '<p><b>%s</b> · %s</p><p class="metin">%s</p>%s' % (h(r["gorunen"]), h(r["zaman"]), h(r["metin"]), yn), "/mesajlar")


def mesajyaz(c, post=False):
    iletisim_gerek(c)
    k, g = alicilar(c)
    if post:
        kime = c.form.get("kime", "")
        idler = next((x[2] for x in g if x[0] == kime), [int(kime)] if kime.isdigit() and int(kime) in k else [])
        konu, metin = (c.form.get("konu") or "").strip()[:200], (c.form.get("metin") or "").strip()[:5000]
        if not idler or not konu or not metin:
            raise Hata(400, "Alıcı, konu ve mesaj gerekli.")
        mid = c.db.execute("INSERT INTO mesaj(gonderen,konu,metin,zaman) VALUES(?,?,?,?)", (c.k["id"], konu, metin, datetime.now().strftime("%Y-%m-%d %H:%M"))).lastrowid
        c.db.executemany("INSERT INTO mesaj_alici(mesaj_id,kullanici_id) VALUES(?,?)", [(mid, i) for i in set(idler)])
        raise Yonlen("/mesajlar", "Mesaj %d kişiye gönderildi." % len(set(idler)))
    s = [(x[0], x[1]) for x in g] + sorted(k.items(), key=lambda x: kucuk(x[1]))
    return sayfa(c, "Mesaj Gönder", '<form method="post" class="form">%s<label class="genis"><span>Kime</span>%s</label><label class="genis"><span>Konu</span><input name="konu" maxlength="200" required value="%s"></label><label class="genis"><span>Mesaj</span><textarea name="metin" rows="8" required></textarea></label><div class="genis"><button class="ana">Gönder</button></div></form>' % (
        c.gizli(), sec("kime", s, c.q.get("kime"), "Seçin", "required"), h(c.q.get("konu"))), "/mesajyaz")


# ---------------------------------------------------------------- veli / öğrenci portalı
def portal(c):
    o = ""
    cs = cocuklar(c)
    if c.k["rol"] == "veli" and cs and "ajanda" not in c.kapali:
        ogt = sorted({(r[0], r[1]) for x in cs for r in c.hep("SELECT id,ad||' '||soyad FROM personel WHERE id IN (SELECT ogretmen_id FROM sinif WHERE id=? UNION SELECT ogretmen_id FROM atama WHERE sinif_id=?)", x["sinif_id"], x["sinif_id"])}, key=lambda x: x[1])
        rs = c.hep("SELECT r.*,p.ad||' '||p.soyad ogt FROM randevu r JOIN personel p ON p.id=r.ogretmen_id WHERE veli_id=? ORDER BY tarih DESC LIMIT 10", c.k["veli_id"])
        o = '<section class="kutu"><h2>Randevu Talebi</h2>%s<form method="post" action="/randevu" class="suz">%s%s<input type="date" name="tarih" required min="%s"><input type="time" name="saat" required><input name="konu" placeholder="Konu" maxlength="200"><button>Talep Et</button></form></section>' % (
            tablo(["Öğretmen", "Tarih", "Saat", "Durum"], [[h(r["ogt"]), gun(r["tarih"]), h(r["saat"]), h(r["durum"])] for r in rs], "Randevunuz yok."), c.gizli(), sec("ogretmen", ogt, "", "Öğretmen", "required"), date.today().isoformat())
    sn = c.etiket("sinif", [x["sinif_id"] for x in cs])
    return sayfa(c, "Genel Bakış", duyuru_kutu(c) + o + "".join('<h2 class="cocuk">%s %s · %s</h2>%s' % (h(x["ad"]), h(x["soyad"]), h(sn.get(x["sinif_id"], "")), ogrenci_ozet(c, x, True)) for x in cs), "/")


def randevu(c):
    if c.k["rol"] != "veli" or "ajanda" in c.kapali:
        raise Hata(403, "Yetkiniz yok.")
    izin = {str(r[0]) for x in cocuklar(c) for r in c.hep("SELECT ogretmen_id FROM sinif WHERE id=? UNION SELECT ogretmen_id FROM atama WHERE sinif_id=?", x["sinif_id"], x["sinif_id"])}
    f = c.form
    if f.get("ogretmen") not in izin:
        raise Hata(403, "Bu öğretmenden randevu alınamaz.")
    d = {"ogretmen_id": int(f["ogretmen"]), "veli_id": c.k["veli_id"], "tarih": tarih_al(f.get("tarih")), "saat": f.get("saat", ""), "konu": f.get("konu", "")[:200], "durum": "Talep"}
    if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", d["saat"]) or d["tarih"] < date.today().isoformat():
        raise Hata(400, "Tarih veya saat geçersiz.")
    try:
        denetle(c, EKRAN["randevu"], d, "yeni")
    except ValueError as x:
        raise Yonlen("/", str(x))
    c.yaz("Randevu istedi", "Veli Randevuları", kayit_yaz(c, EKRAN["randevu"], d))
    raise Yonlen("/", "Randevu talebiniz iletildi.")


# ---------------------------------------------------------------- yönetim
def kullanicilar(c, mesaj_html=""):
    c.gerek(c.bolum("yonetim"))
    sat = []
    q = kucuk(c.q.get("q", ""))
    for r in c.hep("SELECT * FROM kullanici ORDER BY CASE rol WHEN 'mudur' THEN 0 WHEN 'yardimci' THEN 1 WHEN 'ogretmen' THEN 2 ELSE 3 END, gorunen"):
        if q and q not in kucuk(r["gorunen"] + r["kadi"]):
            continue
        f = '<form method="post" action="/kullanici/%d" data-onay="%s">' + c.gizli() + '<button class="dg" name="ne" value="%s">%s</button></form>'
        isl = f % (r["id"], "Yeni şifre oluşturulsun mu?", "sifre", "Yeni şifre")
        if r["id"] != c.k["id"]:
            isl += f % (r["id"], "Emin misiniz?", "aktif", "Kapat" if r["aktif"] else "Aç")
        if r["rol"] in ("yardimci", "ogretmen"):
            isl = '<a class="dg" href="/yetki/%d">Yetkiler</a>' % r["id"] + isl
        sat.append([h(r["gorunen"]), h(r["kadi"]), ROL[r["rol"]], "Açık" if r["aktif"] else "Kapalı", '<div class="isl">%s</div>' % isl])
    bos = [(r[0], r[1]) for r in c.hep("SELECT id,ad||' '||soyad||' ('||gorev||')' FROM personel WHERE durum='Aktif' AND id NOT IN (SELECT personel_id FROM kullanici WHERE personel_id IS NOT NULL) ORDER BY 2")]
    yeni = '<section class="kutu yazma"><h2>Personele kullanıcı aç</h2><form method="post" action="/kullaniciac" class="suz">%s%s%s<button>Kullanıcı Aç</button></form></section>' % (c.gizli(), sec("personel", bos, "", "Personel", "required"), sec("rol", [(x, ROL[x]) for x in ("ogretmen", "yardimci", "mudur")], "ogretmen"))
    toplu = '<section class="kutu yazma"><h2>Toplu hesap aç</h2><form method="post" action="/toplu" class="suz" data-onay="Hesabı olmayanlara hesap açılsın mı?">%s%s<button>Eksik hesapları aç</button></form></section>' % (c.gizli(), sec("rol", [("ogretmen", "Öğretmenler"), ("veli", "Veliler"), ("ogrenci", "Öğrenciler")], "ogretmen"))
    return sayfa(c, "Kullanıcılar", mesaj_html + yeni + toplu + '<form class="suz yazma"><input name="q" placeholder="Kullanıcı ara" value="%s"><button>Ara</button></form><div class="yazma">%s</div>' % (h(c.q.get("q")), tablo(["Ad", "Kullanıcı Adı", "Rol", "Durum", ""], sat)), "/kullanicilar")


def sifre_goster(c, ls):
    if not ls:
        return kullanicilar(c, '<p class="mesaj">Hesabı eksik kimse yok.</p>')
    return kullanicilar(c, '<section class="kutu"><h2>Yeni giriş bilgileri</h2><p>Bu liste bir kez gösterilir. Şimdi yazdırın. Herkes ilk girişte şifresini değiştirir.</p>%s<button type="button" id="yazdir" class="yazma">Yazdır</button></section>' % tablo(["Ad", "Kullanıcı Adı", "İlk Şifre"], [[h(a), h(b), "<code>%s</code>" % h(s)] for a, b, s in ls]))


def hesap_ac(c, rol, gorunen, **bag):
    s, k = yeni_sifre(), kadi_uret(c.db, gorunen)
    i = c.db.execute("INSERT INTO kullanici(kadi,ozet,rol,gorunen,personel_id,veli_id,ogrenci_id) VALUES(?,?,?,?,?,?,?)", (k, sifrele(s), rol, gorunen, bag.get("personel"), bag.get("veli"), bag.get("ogrenci"))).lastrowid
    c.yaz("Hesap açtı", "Kullanıcılar", i, k)
    return gorunen, k, s


def kullanici_ac(c):
    c.gerek(c.bolum("yonetim"), 2)
    r = c.tek("SELECT * FROM personel WHERE id=? AND id NOT IN (SELECT personel_id FROM kullanici WHERE personel_id IS NOT NULL)", c.form.get("personel"))
    if not r or c.form.get("rol") not in ("ogretmen", "yardimci", "mudur"):
        raise Hata(400, "Seçim geçersiz.")
    return sifre_goster(c, [hesap_ac(c, c.form["rol"], r["ad"] + " " + r["soyad"], personel=r["id"])])


def toplu(c):
    c.gerek(c.bolum("yonetim"), 2)
    rol = c.form.get("rol")
    if rol not in ("ogretmen", "veli", "ogrenci"):
        raise Hata(400, "Seçim geçersiz.")
    tb = "personel" if rol == "ogretmen" else rol
    kos = {"ogretmen": "t.gorev IN ('Öğretmen','Rehber Öğretmen') AND t.durum='Aktif'", "ogrenci": "t.durum='Aktif'", "veli": "1"}[rol]
    rs = c.hep("SELECT id,ad||' '||soyad FROM %s t WHERE %s AND NOT EXISTS(SELECT 1 FROM kullanici k WHERE k.%s_id=t.id) ORDER BY 2 LIMIT 100" % (tb, kos, tb))
    return sifre_goster(c, [hesap_ac(c, rol, r[1], **{tb: r[0]}) for r in rs])


def kullanici_islem(c, kid):
    c.gerek(c.bolum("yonetim"), 2)
    r = c.tek("SELECT * FROM kullanici WHERE id=?", kid)
    if not r:
        raise Hata(404, "Kullanıcı yok.")
    if c.form.get("ne") == "sifre":
        s = yeni_sifre()
        c.db.execute("UPDATE kullanici SET ozet=?,degistir=1 WHERE id=?", (sifrele(s), kid))
        c.db.execute("DELETE FROM oturum WHERE kullanici_id=? AND anahtar<>?", (kid, c.ot["anahtar"]))
        c.yaz("Şifre yeniledi", "Kullanıcılar", kid, r["kadi"])
        return sifre_goster(c, [(r["gorunen"], r["kadi"], s)])
    if kid == c.k["id"]:
        raise Hata(400, "Kendi hesabınızı kapatamazsınız.")
    c.db.execute("UPDATE kullanici SET aktif=1-aktif WHERE id=?", (kid,))
    c.db.execute("DELETE FROM oturum WHERE kullanici_id=?", (kid,))
    c.yaz("Hesabı kapattı" if r["aktif"] else "Hesabı açtı", "Kullanıcılar", kid, r["kadi"])
    raise Yonlen("/kullanicilar", "Güncellendi.")


def yetki(c, kid, post=False):
    c.gerek(c.bolum("yonetim"), 2)
    r = c.tek("SELECT * FROM kullanici WHERE id=? AND rol IN ('yardimci','ogretmen')", kid)
    if not r:
        raise Hata(404, "Kullanıcı yok.")
    bs = [b for b in BOLUMLER if b[0] != "yonetim"]
    if post:
        for b in bs:
            v = c.form.get(b[0])
            if v in ("0", "1", "2"):
                c.db.execute("INSERT OR REPLACE INTO yetki VALUES(?,?,?)", (kid, b[0], int(v)))
        c.yaz("Yetki değiştirdi", "Kullanıcılar", kid, "; ".join("%s=%s" % (b[0], c.form.get(b[0])) for b in bs))
        raise Yonlen("/yetki/%d" % kid, "Yetkiler kaydedildi.")
    var = {x[0]: x[1] for x in c.hep("SELECT bolum,duzey FROM yetki WHERE kullanici_id=?", kid)}
    sat = [[h(b[1]) + (" <small>(özel yetki)</small>" if b[2] else ""), sec(b[0], [(0, "Göremez"), (1, "Yalnız görür"), (2, "Düzenler")], var.get(b[0], varsayilan_yetki(r["rol"], b[0])))] for b in bs]
    return sayfa(c, "Yetkiler: " + r["gorunen"], '<p>Öğretmenler genel bölümlerde yalnız kendi şubelerini görür. Özel yetkili bölümlerde (Rehberlik, Sağlık, Finans) tüm okulu görür.</p><form method="post">%s%s<button class="ana">Kaydet</button></form>' % (c.gizli(), tablo(["Bölüm", "Yetki"], sat)), "/kullanicilar")


def bolumler(c, post=False):
    c.gerek(c.bolum("yonetim"), 2)
    bs = [b for b in BOLUMLER if b[0] != "yonetim"]
    if post:
        c.db.execute("DELETE FROM kapali")
        kp = [b[0] for b in bs if not c.form.get(b[0])]
        c.db.executemany("INSERT INTO kapali VALUES(?)", [(x,) for x in kp])
        c.yaz("Bölümleri değiştirdi", "Yönetim", None, "Kapalı: " + ", ".join(kp))
        raise Yonlen("/bolumler", "Kaydedildi.")
    return sayfa(c, "Bölümleri Aç-Kapat", '<p>İşareti kaldırılan bölüm herkeste gizlenir, kayıtları silinmez.</p><form method="post">%s%s<button class="ana">Kaydet</button></form>' % (
        c.gizli(), "".join('<label class="sec"><input type="checkbox" name="%s" value="1"%s> %s</label>' % (b[0], "" if b[0] in c.kapali else " checked", h(b[1])) for b in bs)), "/bolumler")


def yillar(c, post=False):
    c.gerek(c.bolum("yonetim"), 2)
    if post:
        y = (c.form.get("yeni") or "").strip()
        m = re.match(r"^(20\d\d)-(20\d\d)$", y)
        if not m or int(m.group(2)) != int(m.group(1)) + 1:
            raise Yonlen("/yillar", "Yıl 2027-2028 biçiminde olmalı.")
        c.db.execute("INSERT OR IGNORE INTO yillar(yil) VALUES(?)", (y,))
        if c.form.get("aktif"):
            c.db.execute("UPDATE yillar SET aktif=(yil=?)", (y,))
        c.yaz("Eğitim yılı kaydetti", "Yönetim", None, y)
        raise Yonlen("/yillar", "Kaydedildi.")
    return sayfa(c, "Eğitim Yılları", tablo(["Yıl", "Durum"], [[h(r[0]), "Girişte açılan yıl" if r[1] else ""] for r in c.hep("SELECT yil,aktif FROM yillar ORDER BY yil DESC")]) +
                 '<form method="post" class="suz">%s<input name="yeni" placeholder="2027-2028" required><label class="sec"><input type="checkbox" name="aktif" value="1"> Girişte bu yıl açılsın</label><button>Kaydet</button></form>' % c.gizli(), "/yillar")


def yedek(c, post=False):
    c.gerek(c.bolum("yonetim"), 2)
    if post:
        c.yaz("Yedek aldı", "Yönetim")
        c.db.commit()
        raise Yonlen("/yedek", "Yedek alındı: " + os.path.basename(yedekle()))
    k = os.path.join(VERI, "yedek")
    fs = sorted(os.listdir(k), reverse=True) if os.path.isdir(k) else []
    return sayfa(c, "Yedekleme", '<p>Program her gün ilk açılışta kendiliğinden yedek alır ve son 30 yedeği <b>BB12/veri/yedek</b> klasöründe tutar.</p><form method="post">%s<button class="ana">Şimdi Yedek Al</button></form>%s' % (c.gizli(), tablo(["Yedek", "Boyut"], [[h(f), "%d KB" % (os.path.getsize(os.path.join(k, f)) // 1024)] for f in fs])), "/yedek")


def kayitlar(c):
    c.gerek(c.bolum("yonetim"))
    q = "%" + kucuk(c.q.get("q", "")) + "%"
    r = c.hep("SELECT * FROM islem WHERE kucuk(kim||' '||islem||' '||COALESCE(ekran,'')||' '||COALESCE(ayrinti,'')) LIKE ? ORDER BY id DESC LIMIT 300", q)
    return sayfa(c, "İşlem Kaydı", '<form class="suz"><input name="q" value="%s" placeholder="Kişi, ekran veya işlem ara"><button>Ara</button></form><p>Son 300 kayıt</p>%s' % (h(c.q.get("q")), tablo(["Zaman", "Kim", "İşlem", "Ekran", "Ayrıntı"], [[h(x[k]) for k in ("zaman", "kim", "islem", "ekran", "ayrinti")] for x in r])), "/kayitlar")


AKTAR = ["ogrenci", "veli", "personel", "sinif", "ders", "bursluluk", "onkayit", "urun", "kitap"]


def aktar(c, post=False):
    c.gerek(c.bolum("yonetim"), 2)
    if c.q.get("sablon") in AKTAR:
        raise Dosya(c.q["sablon"] + "-sablon.xlsx", excel.yaz([[a.etiket for a in EKRAN[c.q["sablon"]].alanlar]]))
    sonuc = ""
    if post:
        ad = c.form.get("ekran")
        if ad not in AKTAR or not c.dosya:
            raise Yonlen("/aktar", "Liste türü ve dosya seçin.")
        e, hatalar, n = EKRAN[ad], [], 0
        try:
            sat = [s for s in excel.oku(c.dosya) if any(s)]
            if not sat:
                raise ValueError("Dosya boş.")
            bas = {kucuk(x).strip(" *"): i for i, x in enumerate(sat[0])}
            al = [(a, bas[kucuk(a.etiket)]) for a in e.alanlar if kucuk(a.etiket) in bas]
            eksik = [a.etiket for a in e.alanlar if a.zorunlu and kucuk(a.etiket) not in bas and a.ad != "durum"]
            if eksik:
                raise ValueError("Eksik sütun: " + ", ".join(eksik) + ". Şablonu indirip kullanın.")
            ref = {}
            for a, _ in al:
                if a.tur == "ref":
                    ref[a.ad] = {}
                    for i, x in c.secenek(a.ref, e.bolum):
                        ref[a.ad].setdefault(kucuk(x), []).append(i)
            for no, s in enumerate(sat[1:], 2):
                try:
                    d = {}
                    for a, i in al:
                        v = s[i] if i < len(s) else ""
                        if a.tur == "ref" and v:
                            b = ref[a.ad].get(kucuk(v), [])
                            if len(b) != 1:
                                raise ValueError("%s %s: %s" % (a.etiket, "bulunamadı" if not b else "birden çok kişiyle eşleşti", v))
                            v = str(b[0])
                        elif a.ad == "durum" and not v and "Aktif" in a.secenek:
                            v = "Aktif"
                        d[a.ad] = cevir(a, v)
                    if any(a.ad == "durum" and "Aktif" in (a.secenek or []) for a in e.alanlar):
                        d.setdefault("durum", "Aktif")
                    denetle(c, e, d, "yeni")
                    kayit_yaz(c, e, d)
                    n += 1
                except ValueError as x:
                    hatalar.append("%d. satır: %s" % (no, x))
        except ValueError as x:
            hatalar.append(str(x))
        if hatalar:
            c.db.rollback()
            sonuc = '<div class="hata" role="alert"><b>Hiçbir kayıt yüklenmedi.</b> Düzeltip tekrar yükleyin:<ul>%s</ul></div>' % "".join("<li>%s</li>" % h(x) for x in hatalar[:30])
        else:
            c.yaz("Excel'den yükledi", e.baslik, None, "%d kayıt" % n)
            raise Yonlen("/liste/" + ad, "%d kayıt yüklendi." % n)
    return sayfa(c, "Excel'den Yükle", sonuc + '<ol><li>Listenin şablonunu indirin: %s</li><li>Şablonu Excel\'de doldurun. Sıra: önce Personel ve Veliler, sonra Şubeler, en son Öğrenciler.</li><li>Dosyayı seçip yükleyin. Tek satırda bile hata varsa hiçbir kayıt eklenmez.</li></ol><form method="post" enctype="multipart/form-data" class="suz">%s%s<input type="file" name="dosya" accept=".xlsx" required><button>Yükle</button></form>' % (
        " · ".join('<a href="/aktar?sablon=%s">%s</a>' % (x, h(EKRAN[x].baslik)) for x in AKTAR), c.gizli(), sec("ekran", [(x, EKRAN[x].baslik) for x in AKTAR], c.form.get("ekran"), "Liste türü", "required")), "/aktar")


def sifre(c, post=False):
    hata = "İlk girişiniz. Lütfen kendi şifrenizi belirleyin." if c.k["degistir"] else ""
    if post:
        f = c.form
        if not sifre_dogru(f.get("eski", ""), c.k["ozet"]):
            hata = "Mevcut şifre yanlış."
        elif len(f.get("yeni", "")) < 8:
            hata = "Yeni şifre en az 8 karakter olmalı."
        elif f["yeni"] != f.get("tekrar"):
            hata = "Yeni şifreler aynı değil."
        elif f["yeni"] == f["eski"]:
            hata = "Yeni şifre eskisinden farklı olmalı."
        else:
            c.db.execute("UPDATE kullanici SET ozet=?,degistir=0 WHERE id=?", (sifrele(f["yeni"]), c.k["id"]))
            c.db.execute("DELETE FROM oturum WHERE kullanici_id=? AND anahtar<>?", (c.k["id"], c.ot["anahtar"]))
            c.yaz("Şifresini değiştirdi", "Kullanıcılar", c.k["id"])
            raise Yonlen("/", "Şifreniz değişti.")
    return iskelet("Şifre", '<form method="post" action="/sifre" class="giris"><div class="logo">BB<b>12</b></div><h1>Şifre Değiştir</h1>%s%s<label>Mevcut şifre<input type="password" name="eski" required autocomplete="current-password"></label><label>Yeni şifre (en az 8 karakter)<input type="password" name="yeni" minlength="8" required autocomplete="new-password"></label><label>Yeni şifre tekrar<input type="password" name="tekrar" required autocomplete="new-password"></label><button class="ana">Kaydet</button></form>' % (
        '<p class="hata" role="alert">%s</p>' % h(hata) if hata else "", c.gizli()), "girisekran")


def giris_sayfa(hata=""):
    return iskelet("Giriş", '<form method="post" action="/giris" class="giris"><div class="logo">BB<b>12</b></div><h1>Okul Yönetim Programı</h1>%s<label>Kullanıcı adı<input name="kadi" required autofocus autocomplete="username" autocapitalize="none"></label><label>Şifre<input type="password" name="sifre" required autocomplete="current-password"></label><button class="ana">Giriş</button></form>' % (
        '<p class="hata" role="alert">%s</p>' % h(hata) if hata else ""), "girisekran")


# ---------------------------------------------------------------- adresler
GET = {"/": anasayfa, "/yoklama": yoklama, "/notdefteri": notdefteri, "/karne": karne, "/tablo": haftalik, "/takvim": takvim, "/finans": finans, "/stok": stok,
       "/mesajlar": mesajlar, "/mesajyaz": mesajyaz, "/kullanicilar": kullanicilar, "/bolumler": bolumler, "/yillar": yillar, "/yedek": yedek, "/kayitlar": kayitlar, "/aktar": aktar, "/sifre": sifre}
POST = {"/yoklama": yoklama, "/mesajyaz": mesajyaz, "/bolumler": bolumler, "/yillar": yillar, "/yedek": yedek, "/aktar": aktar, "/sifre": sifre}
POST1 = {"/randevu": randevu, "/kullaniciac": kullanici_ac, "/toplu": toplu}
PORTAL = {"/", "/mesajlar", "/mesajyaz", "/randevu", "/sifre"}


def calistir(c, yol, post):
    p = yol.strip("/").split("/")
    if c.portal and yol not in PORTAL and p[0] not in ("mesaj", "oy"):
        raise Hata(403, "Bu sayfaya yetkiniz yok.")
    if post and yol in POST:
        return POST[yol](c, True)
    if post and yol in POST1:
        return POST1[yol](c)
    if not post and yol in GET:
        return GET[yol](c)
    if len(p) == 2 and p[1].isdigit() and len(p[1]) < 12:
        n = int(p[1])
        if p[0] in ("odev", "sinav", "yetki"):
            return {"odev": odev, "sinav": sinav, "yetki": yetki}[p[0]](c, n, post)
        if not post and p[0] in ("dosya", "mesaj", "anket"):
            return {"dosya": dosya, "mesaj": mesaj, "anket": anket}[p[0]](c, n)
        if post and p[0] in ("oy", "kullanici"):
            return {"oy": oy, "kullanici": kullanici_islem}[p[0]](c, n)
    if len(p) == 2 and p[0] == "liste" and p[1] in EKRAN and not post:
        return liste(c, p[1])
    if len(p) == 3 and p[1] in EKRAN and (p[2] == "yeni" or (p[2].isdigit() and len(p[2]) < 12)):
        kid = p[2] if p[2] == "yeni" else int(p[2])
        if p[0] == "kayit":
            return kaydet(c, p[1], kid) if post else form(c, p[1], kid)
        if p[0] == "sil" and post and kid != "yeni":
            return sil(c, p[1], kid)
    raise Hata(404, "Sayfa bulunamadı.")


class Sunucu(BaseHTTPRequestHandler):
    server_version, sys_version, timeout = "BB12", "", 30

    def log_message(self, *a):
        pass

    def cevap(self, kod, govde, tur="text/html; charset=utf-8", ek=()):
        b = govde if isinstance(govde, bytes) else govde.encode()
        self.send_response(kod)
        for k, v in [("Content-Type", tur), ("Content-Length", str(len(b))), ("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "DENY"), ("Referrer-Policy", "same-origin"),
                     ("Cache-Control", "no-store"), ("Content-Security-Policy", "default-src 'none'; style-src 'self'; script-src 'self'; img-src 'self' data:; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")] + list(ek):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(b)

    def git(self, adres, ek=()):
        self.cevap(303, "", ek=[("Location", adres)] + list(ek))

    def do_GET(self):
        self.isle(False)

    def do_POST(self):
        self.isle(True)

    def isle(self, post):
        db = None
        try:
            if self.headers.get("Host") not in ADRESLER:
                return self.cevap(403, "Geçersiz adres", "text/plain; charset=utf-8")
            u = urlparse(self.path)
            yol = "/" + u.path.strip("/")
            if yol in ("/stil.css", "/bb12.js"):
                with open(os.path.join(KOK, "arayuz", yol[1:]), "rb") as f:
                    return self.cevap(200, f.read(), "text/css" if yol.endswith("css") else "text/javascript")
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            f, dosya_v = {}, None
            if post:
                try:
                    n = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    n = -1
                if n < 0 or n > 8000000:
                    self.close_connection = True
                    return self.cevap(413, "Dosya çok büyük (en çok 8 MB).", "text/plain; charset=utf-8")
                ham, ct = self.rfile.read(n), self.headers.get("Content-Type", "")
                if ct.startswith("multipart/form-data"):
                    for p in message_from_bytes(b"Content-Type: " + ct.encode() + b"\r\n\r\n" + ham).get_payload():
                        ad = p.get_param("name", header="content-disposition") if not isinstance(p, str) else None
                        if ad and p.get_filename() is not None:
                            dosya_v = p.get_payload(decode=True)
                        elif ad:
                            f[ad] = (p.get_payload(decode=True) or b"").decode("utf-8", "replace")
                else:
                    f = {k: v[0] for k, v in parse_qs(ham.decode("utf-8", "replace"), max_num_fields=5000).items()}
            db = baglan()
            ck = SimpleCookie(self.headers.get("Cookie", ""))
            anh = hashlib.sha256((ck["bb12"].value if "bb12" in ck else "").encode()).hexdigest()
            ot = db.execute("SELECT * FROM oturum WHERE anahtar=? AND bitis>?", (anh, time.time())).fetchone()
            k = db.execute("SELECT * FROM kullanici WHERE id=? AND aktif=1", (ot["kullanici_id"],)).fetchone() if ot else None
            if post and yol == "/giris":
                return self.giris(db, f)
            if not k:
                return self.git("/giris") if yol != "/giris" else self.cevap(200, giris_sayfa())
            if post and not hmac.compare_digest(f.get("csrf", "").encode(), ot["csrf"].encode()):
                raise Hata(403, "Sayfa eskimiş. Geri dönüp sayfayı yenileyin.")
            c = Istek(db, k, ot, q, f, dosya_v)
            try:
                if post and yol == "/cikis":
                    db.execute("DELETE FROM oturum WHERE anahtar=?", (anh,))
                    raise Yonlen("/giris")
                if k["degistir"] and yol != "/sifre":
                    raise Yonlen("/sifre")
                if yol == "/giris":
                    raise Yonlen("/")
                if post and yol == "/yil":
                    if c.tek("SELECT 1 FROM yillar WHERE yil=?", f.get("yil")):
                        db.execute("UPDATE oturum SET yil=? WHERE anahtar=?", (f["yil"], anh))
                    raise Yonlen("/")
                son = calistir(c, yol, post)
                db.commit()
                self.cevap(200, son)
            except Yonlen as x:
                db.commit()
                self.git(x.adres)
            except Dosya as x:
                db.commit()
                self.cevap(200, x.veri, x.tur, [("Content-Disposition", 'attachment; filename="%s"' % x.ad)])
        except Hata as x:
            if db:
                db.rollback()
            self.cevap(x.kod, iskelet("Uyarı", '<div class="giris"><h1>%s</h1><a class="ana" href="/">Ana sayfaya dön</a></div>' % h(x.mesaj), "girisekran"))
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            if db:
                db.rollback()
            with open(os.path.join(VERI, "hata.log"), "a", encoding="utf-8") as g:
                g.write("%s %s\n%s\n" % (datetime.now(), self.path.split("?")[0], traceback.format_exc()))
            self.cevap(500, iskelet("Hata", '<div class="giris"><h1>Beklenmeyen bir hata oldu</h1><p>Ayrıntı veri/hata.log dosyasında.</p><a class="ana" href="/">Ana sayfaya dön</a></div>', "girisekran"))
        finally:
            if db:
                db.close()

    def giris(self, db, f):
        kadi, simdi = kucuk(f.get("kadi", "")).strip()[:100], time.time()
        with KILIT:
            for x in [x for x, v in DENEME.items() if not v or v[-1] < simdi - 600]:
                del DENEME[x]
            if len([t for t in DENEME.get(kadi, []) if t > simdi - 600]) >= 6:
                return self.cevap(429, giris_sayfa("Çok fazla deneme yapıldı. 10 dakika sonra tekrar deneyin."))
        k = db.execute("SELECT * FROM kullanici WHERE kadi=? AND aktif=1", (kadi,)).fetchone()
        if not sifre_dogru(f.get("sifre", "")[:200], k["ozet"] if k else SAHTE) or not k:
            with KILIT:
                DENEME.setdefault(kadi, []).append(simdi)
            return self.cevap(401, giris_sayfa("Kullanıcı adı veya şifre yanlış."))
        with KILIT:
            DENEME.pop(kadi, None)
        an = secrets.token_urlsafe(32)
        yil = db.execute("SELECT yil FROM yillar ORDER BY aktif DESC, yil DESC").fetchone()[0]
        db.execute("DELETE FROM oturum WHERE bitis<?", (simdi,))
        db.execute("INSERT INTO oturum VALUES(?,?,?,?,?)", (hashlib.sha256(an.encode()).hexdigest(), k["id"], secrets.token_hex(16), simdi + OTURUM_SURE, yil))
        db.execute("INSERT INTO islem(zaman,kim,islem) VALUES(?,?,'Giriş yaptı')", (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), kadi))
        db.commit()
        self.git("/", [("Set-Cookie", "bb12=%s; HttpOnly; SameSite=Strict; Path=/; Max-Age=%d" % (an, OTURUM_SURE))])


def main():
    os.makedirs(VERI, mode=0o700, exist_ok=True)
    adres = "http://127.0.0.1:%d/" % PORT
    try:
        s = ThreadingHTTPServer(("127.0.0.1", PORT), Sunucu)
    except OSError:
        print("BB12 zaten açık görünüyor. Tarayıcıda açılıyor: " + adres)
        webbrowser.open(adres)
        return
    ilk = not os.path.exists(DB)
    db = baglan()
    kur(db)
    if ilk:
        import ornek
        ornek.doldur(db)
    db.close()
    os.chmod(DB, 0o600)
    k = os.path.join(VERI, "yedek")
    if not os.path.isdir(k) or not any(date.today().strftime("%Y%m%d") in x for x in os.listdir(k)):
        yedekle()
    print("BB12 çalışıyor: %s\nBu pencereyi kapatırsanız program durur." % adres)
    if "--sessiz" not in sys.argv:
        threading.Timer(0.8, webbrowser.open, [adres]).start()
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
