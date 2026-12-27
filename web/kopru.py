# BB12'yi sunucu olmadan, tarayıcının içinde çalıştıran köprü.
import hashlib, hmac, io, json, os, secrets, sys, time
if not hasattr(hashlib, "pbkdf2_hmac"):  # tarayıcı Python'unda yok; burada şifre kullanılmıyor
    hashlib.pbkdf2_hmac = lambda ad, s, tuz, n: hmac.new(tuz, s, ad).digest()
os.environ["BB12_VERI"] = "/veri"
os.makedirs("/veri", exist_ok=True)
import bb12
from email.message import Message

CEREZ = {"v": ""}


def basla():
    ilk = not os.path.exists(bb12.DB)
    db = bb12.baglan()
    bb12.kur(db)
    if ilk:
        import ornek
        ornek.doldur(db)
    db.execute("DELETE FROM oturum")
    db.commit()
    db.close()


class Kopru(bb12.Sunucu):
    def __init__(self, yol, govde, tur):
        self.path, self.sonuc, self.close_connection = yol, None, True
        self.headers = Message()
        self.headers["Host"] = "127.0.0.1:%d" % bb12.PORT
        self.headers["Cookie"] = "bb12=" + CEREZ["v"]
        self.headers["Content-Length"] = str(len(govde or b""))
        if tur:
            self.headers["Content-Type"] = tur
        self.rfile = io.BytesIO(govde or b"")

    def cevap(self, kod, govde, tur="text/html; charset=utf-8", ek=()):
        self.sonuc = (kod, govde if isinstance(govde, bytes) else govde.encode(), tur, dict(ek))


def istek(yol, govde=None, tur=""):
    """(adres, içerik türü, içerik, dosya adı) döndürür; yönlendirmeleri izler."""
    post = govde is not None
    if post:
        govde = bytes(govde.to_py()) if hasattr(govde, "to_py") else bytes(govde)
    for _ in range(6):
        k = Kopru(yol, govde, tur)
        k.isle(post)
        kod, b, t, ek = k.sonuc
        if kod == 303:
            yol, govde, tur, post = ek["Location"], None, "", False
            continue
        ad = ek.get("Content-Disposition", "").partition('filename="')[2].rstrip('"')
        return yol, t, b, ad
    raise RuntimeError("yönlendirme")


def kisiler():
    db = bb12.baglan()
    r = [[x["id"], x["gorunen"], bb12.ROL[x["rol"]], x["rol"]] for x in db.execute("SELECT * FROM kullanici WHERE aktif=1 ORDER BY id LIMIT 300")]
    db.close()
    return json.dumps(r)


def gir(kid):
    db = bb12.baglan()
    an = secrets.token_urlsafe(24)
    yil = db.execute("SELECT yil FROM yillar ORDER BY aktif DESC, yil DESC").fetchone()[0]
    db.execute("UPDATE kullanici SET degistir=0 WHERE id=?", (kid,))
    db.execute("INSERT INTO oturum VALUES(?,?,?,?,?)", (hashlib.sha256(an.encode()).hexdigest(), kid, secrets.token_hex(16), time.time() + 86400, yil))
    db.commit()
    db.close()
    CEREZ["v"] = an
