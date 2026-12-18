// Arayüzdeki saf yardımcı fonksiyonların testleri. Çalıştırma: node tests/arayuz_test.mjs static/js/app.js
import fs from "fs";
const src = fs.readFileSync(process.argv[2], "utf8");
const grab = (name) => { const i = src.indexOf(name); return src.slice(i, src.indexOf("\n};", i) + 3); };
const code = grab("const isRealDate") + "\n" + grab("const firstSentences") + "\n" +
  src.slice(src.indexOf("function findMonthlyRent"), src.indexOf("function prefillCalculators")) + "\n" +
  src.slice(src.indexOf("function shortTitle"), src.indexOf("function showView"));
const f = new Function(code + "; return {isRealDate, firstSentences, findMonthlyRent, shortTitle};")();
const eq = (a, b, msg) => { if (JSON.stringify(a) !== JSON.stringify(b)) { console.log("FAIL", msg, a, b); process.exitCode = 1; } else console.log("ok", msg); };
eq(f.firstSentences("Aylık kira 20.000 TL olarak belirlenmiş. Depozito 3 aylık kiradır. Üçüncü.", 2), "Aylık kira 20.000 TL olarak belirlenmiş. Depozito 3 aylık kiradır.", "binlik ayırıcı");
eq(f.firstSentences("TBK m. 344 uyarınca artış sınırlıdır. İkinci cümle.", 1), "TBK m. 344 uyarınca artış sınırlıdır.", "kısaltma");
eq(f.firstSentences("Tek cümle", 2), "Tek cümle", "tek");
eq(f.findMonthlyRent("Kiracı depozito olarak 3 aylık kira bedeli 60.000 TL öder. Aylık kira bedeli 20.000 TL dir."), 20000, "depozito tutarı kira sayılmaz");
eq(f.findMonthlyRent("AYLIK KİRA BEDELİ: 20.000 TL"), 20000, "büyük harf");
eq(f.findMonthlyRent("Aylık kira bedeli 20.000 (yirmibin) TL"), 20000, "parantez");
eq(f.isRealDate("2026-02-30"), false, "geçersiz tarih");
eq(f.isRealDate("2028-02-29"), true, "artık yıl");
eq(f.shortTitle("15- Takip eden yıllarda kira artışı"), "Madde 15", "tireli madde numarası");
eq(f.shortTitle("MADDE 5 - Kiralananda"), "Madde 5", "MADDE başlığı");
eq(f.shortTitle("3) Kira bedeli"), "Madde 3", "parantezli numara");
eq(f.shortTitle("ÖZEL KOŞULLAR"), "ÖZEL KOŞULLAR", "numarasız başlık");
