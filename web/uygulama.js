// BB12'yi tarayıcıda açar: Python'u yükler, bağlantıları ve formları programa iletir, kayıtları bu tarayıcıda saklar.
// Python'un tarayıcı sürümü (Pyodide 314.0.8, MPL-2.0) bu sayfanın kendi dosyalarındadır.
const ADRES = new URL("./", import.meta.url).href;
const app = document.getElementById("app"), $ = (i) => document.getElementById(i);
let py, kopru, simdiki = "/", mesgul = false;
if (!window.claude) document.documentElement.classList.add("web");
const kac = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const adim = (m, n) => { if ($("durum")) { $("durum").textContent = m; $("ilerle").value = n; } };

// Python kitaplığını, Python'un beklediği sıkıştırılmamış paket biçimine getirir.
function paketle(dosyalar) {
  const tablo = Uint32Array.from({ length: 256 }, (_, n) => { for (let k = 0; k < 8; k++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1; return n; });
  const crc = (b) => { let c = ~0; for (const x of b) c = tablo[(c ^ x) & 255] ^ (c >>> 8); return ~c >>> 0; };
  const kod = new TextEncoder(), govde = [], dizin = []; let yer = 0, boy = 0, adet = 0;
  for (const [ad, metin] of Object.entries(dosyalar)) {
    const a = kod.encode(ad), v = kod.encode(metin), c = crc(v), b = new DataView(new ArrayBuffer(30)), d = new DataView(new ArrayBuffer(46));
    b.setUint32(0, 0x04034b50, true); b.setUint16(4, 20, true); b.setUint16(12, 33, true); b.setUint32(14, c, true); b.setUint32(18, v.length, true); b.setUint32(22, v.length, true); b.setUint16(26, a.length, true);
    d.setUint32(0, 0x02014b50, true); d.setUint16(4, 20, true); d.setUint16(6, 20, true); d.setUint16(14, 33, true); d.setUint32(16, c, true); d.setUint32(20, v.length, true); d.setUint32(24, v.length, true); d.setUint16(28, a.length, true); d.setUint32(42, yer, true);
    govde.push(b, a, v); dizin.push(d, a); yer += 30 + a.length + v.length; boy += 46 + a.length; adet++;
  }
  const s = new DataView(new ArrayBuffer(22));
  s.setUint32(0, 0x06054b50, true); s.setUint16(8, adet, true); s.setUint16(10, adet, true); s.setUint32(12, boy, true); s.setUint32(16, yer, true);
  return new Blob([...govde, ...dizin, s]);
}

// --- kayıtlar (IndexedDB)
const depo = () => new Promise((ok, no) => { const r = indexedDB.open("bb12", 1); r.onupgradeneeded = () => r.result.createObjectStore("d"); r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error); });
const islem = async (tur, f) => { const d = await depo(); return new Promise((ok, no) => { const t = d.transaction("d", tur), r = f(t.objectStore("d")); t.oncomplete = () => { d.close(); ok(r.result); }; t.onerror = t.onabort = () => { d.close(); no(t.error); }; }); };
let saklanir = true;
const sakla = async () => { try { const v = py.FS.readFile("/veri/bb12.db"); await islem("readwrite", (s) => s.put(v, "db")); } catch { saklanir = false; } };
const oku = async () => { try { return await islem("readonly", (s) => s.get("db")); } catch { saklanir = false; return null; } };

function sor(metin) {
  const d = $("sor"); $("soru").textContent = metin; d.showModal();
  return new Promise((ok) => { const bit = (v) => { d.onclose = null; if (d.open) d.close(); ok(v); }; $("evet").onclick = () => bit(true); $("hayir").onclick = () => bit(false); d.onclose = () => bit(false); });
}

function secim(mesaj = "") {
  simdiki = "/giris";
  const k = JSON.parse(kopru.kisiler()), ilk = k.filter((x) => x[0] <= 5), son = k.filter((x) => x[0] > 5);
  app.className = "girisekran";
  app.innerHTML = `<div class="giris sec-kisi"><div class="logo">BB<b>12</b></div><h1>Kim olarak gireceksiniz?</h1>${mesaj ? `<p class="mesaj">${kac(mesaj)}</p>` : ""}
    <div class="kisiler">${ilk.map((x) => `<button data-gir="${x[0]}"><b>${kac(x[2])}</b>${kac(x[1])}</button>`).join("")}</div>
    ${son.length ? `<label>Açtığınız diğer hesaplar<select id="diger"><option value="">Seçin</option>${son.map((x) => `<option value="${x[0]}">${kac(x[1])} (${kac(x[2])})</option>`).join("")}</select></label>` : ""}
    <p class="bos">Deneme sürümüdür, şifre istemez. Kişiler uydurmadır. Yaptığınız değişiklikler yalnız bu tarayıcıda kalır; başkaları görmez.</p>
    <button data-sifirla>Baştan başlat</button></div>`;
}

async function goster(yol, govde, tur) {
  if (mesgul) return;
  mesgul = true; app.setAttribute("aria-busy", "true");
  await new Promise((r) => setTimeout(r));
  try {
    if (yol.split("?")[0] === "/sifre") { const m = "Web denemesinde şifre kullanılmıyor."; yol = "/?m=" + encodeURIComponent(m); govde = undefined; }
    const s = govde === undefined ? kopru.istek(yol) : kopru.istek(yol, govde, tur);
    const [adres, t, b, ad] = s.toJs(); s.destroy();
    if (govde !== undefined) await sakla();
    if (ad) { await indir(b, ad, t); return; }
    if (adres.split("?")[0] === "/giris") { secim(); return; }
    const d = new DOMParser().parseFromString(new TextDecoder().decode(b), "text/html");
    simdiki = adres; app.className = d.body.className; app.replaceChildren(...d.body.childNodes);
    const u = app.querySelector(".uyari");
    if (u) u.innerHTML = `DENEME SÜRÜMÜ: Gerçek öğrenci bilgisi girmeyin. ${saklanir ? "Kayıtlar yalnız bu tarayıcıda durur." : "Bu tarayıcı kayıtları saklamıyor; sayfa kapanınca silinir."} <button data-degis>Kişi değiştir</button>`;
    scrollTo(0, 0);
  } catch (x) {
    console.error(x);
    let p = app.querySelector("main") || app; p.insertAdjacentHTML("afterbegin", '<p class="hata" role="alert">İşlem yapılamadı. Sayfayı yenileyip tekrar deneyin.</p>');
  } finally { mesgul = false; app.removeAttribute("aria-busy"); }
}

async function indir(b, ad, tur) {
  if (!window.claude) { const a = document.createElement("a"), u = URL.createObjectURL(new Blob([b], { type: tur })); a.href = u; a.download = ad; a.click(); setTimeout(() => URL.revokeObjectURL(u), 10000); return; }
  let m = "Bu görünümde dosya indirilemiyor.";
  try {
    const d = await window.claude?.use?.("downloads");
    if (d) { await d.save({ filename: ad, data: new Blob([b], { type: tur }) }); m = ""; }
  } catch (x) { console.warn(x); m = "Dosya indirilmedi."; }
  if (m) (app.querySelector("main h1") || app).insertAdjacentHTML("afterend", `<p class="mesaj" role="status">${m}</p>`);
}

document.addEventListener("click", async (e) => {
  const h = e.target.closest("a[href],button");
  if (!h) return;
  if (h.id === "yazdir") { print(); return; }
  if (h.id === "menuac") { $("menu").classList.toggle("acik"); return; }
  if (h.dataset.gir) { kopru.gir(Number(h.dataset.gir)); goster("/"); return; }
  if ("degis" in h.dataset) { secim(); return; }
  if ("sifirla" in h.dataset) {
    if (await sor("Yaptığınız tüm değişiklikler silinip örnek veriler baştan yüklensin mi?")) { try { await islem("readwrite", (s) => s.delete("db")); } catch {} for (const f of py.FS.readdir("/veri")) if (f.startsWith("bb12.db")) py.FS.unlink("/veri/" + f); kopru.basla(); await sakla(); secim("Örnek veriler yeniden yüklendi."); }
    return;
  }
  if (h.tagName === "A" && app.contains(h)) {
    e.preventDefault();
    const u = new URL(h.getAttribute("href"), "http://bb12" + simdiki);
    goster(u.pathname + u.search);
  }
});

document.addEventListener("submit", async (e) => {
  if (!app.contains(e.target)) return;
  e.preventDefault();
  const f = e.target;
  if (f.dataset.onay && !(await sor(f.dataset.onay))) return;
  const v = new FormData(f, e.submitter), u = new URL(f.getAttribute("action") || simdiki.split("?")[0], "http://bb12" + simdiki);
  if ((f.getAttribute("method") || "get").toLowerCase() === "get") { goster(u.pathname + "?" + new URLSearchParams(v)); return; }
  if (f.enctype === "multipart/form-data") { const r = new Response(v); goster(u.pathname, new Uint8Array(await r.arrayBuffer()), r.headers.get("content-type")); return; }
  goster(u.pathname, new TextEncoder().encode(new URLSearchParams(v).toString()), "application/x-www-form-urlencoded");
});

document.addEventListener("change", (e) => {
  if (e.target.matches(".oto")) e.target.form.requestSubmit();
  if (e.target.id === "diger" && e.target.value) { kopru.gir(Number(e.target.value)); goster("/"); }
});

document.addEventListener("input", (e) => {
  if (e.target.id !== "menuara") return;
  const k = (s) => s.toLocaleLowerCase("tr"), q = k(e.target.value);
  document.querySelectorAll(".bolum").forEach((b) => { const t = k(b.querySelector("h2").textContent).includes(q); let n = 0; b.querySelectorAll("li").forEach((l) => { l.hidden = !(t || k(l.textContent).includes(q)); n += !l.hidden; }); b.hidden = !n; });
});

try {
  adim("Program dosyaları indiriliyor…", 15);
  const [{ loadPyodide }, kitaplik] = await Promise.all([import("./pyodide.mjs"), fetch("kitaplik.json").then((r) => { if (!r.ok) throw new Error("kitaplik " + r.status); return r.json(); })]);
  adim("Program hazırlanıyor…", 45);
  const stdLibURL = URL.createObjectURL(paketle(kitaplik));
  py = await loadPyodide({ indexURL: ADRES, stdLibURL });
  URL.revokeObjectURL(stdLibURL);
  adim("Okul verileri hazırlanıyor…", 85);
  for (const [ad, metin] of Object.entries(window.KOD)) py.FS.writeFile("/home/pyodide/" + ad, metin);
  const eski = await oku();
  if (eski) { py.FS.mkdirTree("/veri"); py.FS.writeFile("/veri/bb12.db", eski); }
  kopru = py.pyimport("kopru");
  kopru.basla();
  secim();
} catch (x) {
  console.error(x);
  app.innerHTML = '<div class="giris"><div class="logo">BB<b>12</b></div><h1>Program açılamadı</h1><p>İnternet bağlantınızı kontrol edip sayfayı yenileyin. Sorun sürerse Chrome ile deneyin.</p></div>';
}
