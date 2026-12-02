# Tasarım turu raporu (2026-12-02)

İbrahim siteyi yerelde gördükten sonra şunları istedi: ortadaki burç işaretleri yerine o anın gökyüzü haritası;
daha kozmik bir mor-mavi tema; hiç ses yok; metin göz yoruyor, bölüm başına kısa bir açıklama ve ayrıntılar için
açılır bölümler; her yöntemin ne iş yaptığını biraz göstermek. Sonradan iki ek geldi: anlamı belirsiz yerlerin
düzeltilmesi ("The rule ne demek?") ve her perdenin başında büyülü bir anlatıcı sesi. Hepsi yapıldı. Hiçbir şey
push edilmedi; test dönemi mühürlü kaldı; `rules/astrologer.yaml` değişmedi; README.md ve `docs/readme/`'ye
dokunulmadı.

Siteyi yerelde açmak için:

```bash
cd ~/Projects/astral-autopsy && npm --prefix web ci && npm --prefix web run dev
```

Sonra http://localhost:5173/ adresini açın. Ses kapalı başlar; sağ üstteki "Sound off" düğmesiyle açılır.

## Ne yapıldı (sırayla)

| Adım | Commit | Ne değişti |
|---|---|---|
| 1. Tema | d980f5c, d83c0dd | Kahverengi-umber paletten koyu çivit/mor geceye. Arka plan `#0b0a1a`, yükseltilmiş paneller `#17152e`, soğuk açık metin `#dcdcf0`. Astrologer'ın sıcak altını (`#c9a86c`, gözlemevinde bir mum), hükümler için kan kırmızısı (`#d6725e`) ve Machine için soğuk yeşil-mavi korundu. Hafif bir nebula ve yalnızca CSS ile çizilmiş, düzensiz bir yıldız alanı eklendi. Kazınmış çizgiler, kare plakalar, serif yazı ve mühür aynen kaldı, yani hazır bir astroloji uygulaması görüntüsünden kaçınıldı. |
| 2. Az metin | d83c0dd | Her bölüm ve her adım bir iki düz cümleyle açılıyor (bir test görünür adım metnini 45 kelimeyle sınırlıyor). Yöntem ayrıntıları, sayılar, kaynaklar ve tanımlar klavyeyle açılan `details` bölümlerine taşındı, yani hiçbir içerik silinmedi. Ölüm sertifikaları artık yalnızca nedeni, Sharpe'ı, Chance'in ortancasını ve tek bir satırı gösteriyor; gerisi sertifikanın içinde açılıyor. Act 5 başlığı: "düzeltmeden önce bile en küçük p 0.1429". |
| 3. Yöntem levhaları | 2ab0951 | Gerçek veriyle çalışan dört küçük animasyon. (a) Astrologer gökyüzünü bir LONG/SHORT penceresine nasıl çeviriyor. (b) Chance aynı pozisyonları takvimde nasıl kaydırıyor (gerçek bir kaydırma miktarıyla). (c) Holm, 12 p-değerini basamaklı eşiklere karşı nasıl sıralıyor ve ilk ıskada nasıl duruyor. (d) Tespit sınırı. Hepsi görünür olunca bir kez oynuyor, "Play again" düğmesi var; hareket azaltıldığında son hali gösteriliyor. |
| 4. Açıklık geçişi | 3d8b521 | Her grafik düz dilde bir başlık aldı ("Your money if you had followed the Astrologer's "New Moon long, Full Moon short" rule (Bitcoin, 2020–2023)"). Çizgiler kendi adını taşıyor ("Astrologer: New Moon long…", "Just holding Bitcoin (reference)"). Eksenler "×1 = what you started with" diye okunuyor. Sharpe, p, Holm, futures ve kaldıraç ilk geçtikleri yerde birkaç kelimeyle açıklanıyor. Hüküm metinleri Python'daki şablonlardan değişti; sayılar aynı kaldı. Kiro değişen her metni eski ve yeni haliyle listeledi (`docs/kiro-usage.md`, s04). |
| 5. Anlatıcı | 3d8b521 (metin), e18b6a3 (ses) | Yedi bölüm için 28–33 saniyelik anlatım. Metin `web/narration/script.md` dosyasında, sizin düzenlemeniz için; içinde sonuç sayısı yok, Act 5 de mühür açıldıktan sonra da doğru kalacak şekilde yazıldı. Ses yerelde Kokoro-82M ile üretildi (Apache-2.0). |
| 6. Ses | b5f56e1 | Web Audio ile sentezlenen alçak bir uğultu: rengi perdeye göre biraz değişiyor, Chance'te daha soğuk, Autopsy'de daha alçak. Seyrek ipuçları da var: sertifikada çan, oynatırken işlemde ince bir tını, tasfiyede boğuk bir vuruş, levhada bir parıltı. Ses varsayılan olarak kapalı ve ilk etkileşimden önce hiçbir şey çalmıyor. Anlatıcı her perdede bir kez konuşuyor; Skip/Replay düğmeleri ve senkron altyazı var, anlatıcı konuşurken uğultu yaklaşık 10 dB kısılıyor. |
| 7. Canlı gökyüzü haritası | bca8fbf (katalog), 61fb1c1, b5eced3 | Burç çarkının yerinde artık gerçek bir yıldız haritası (planisfer) var: kuzey ekliptik kutbu merkezde, 4.5 kadire kadar yıldızlar, takımyıldız çizgileri, ekliptik halkası, parıltısıyla Güneş, doğru evresinde Ay, gerçek boylam ve enlemlerinde gezegenler ve retro işareti. Konumları Python Skyfield ile hesaplıyor; tarayıcı yalnızca günlük kareler arasında ara değer üretiyor. Harita Act 1'de, Act 2'de fiyatın yanında 12rem'lik bir panel olarak ve "Why did the bot trade?" panelinde kullanılıyor. |

## Aradan sonra: Act 5 line-up ve anlatıcı kutusu (40e179e)

İbrahim'in iki maddesi düzeltildi.

- **Act 5'te dağınık sertifika kartları yerine tek bir "line-up" grafiği var.**
  - 12 satır: Astrologer'ın kural × coin satırları ve iki Machine satırı.
  - Her satırda Chance'in orta %90'ı soluk bir bant, ortancası bir çizgi; gerçek skor bir nokta. Astrologer altın,
    Machine yeşil-mavi.
  - "Hepsi kalabalığın içinde" ilk bakışta okunuyor.
  - Bir satıra tıklayınca ya da Enter'a basınca sertifika sağdan açılıyor; telefonda alttan açılıyor. Kapanınca odak
    satıra dönüyor.
  - Bant yüzdelikleri export'tan geliyor, tarayıcı hesaplamıyor.
- **Anlatıcı kutusu:** telefonda artık başlığın ikinci satırı. Ekran görüntüsü betiği, kutu herhangi bir adımın,
  levhanın, sertifikanın, line-up'ın, panelin ya da sahnenin üstüne binerse başarısız oluyor (genişlik başına 33
  kaydırma konumu).

![](screenshots/design/05-autopsy-headline-1440.jpg)

## Önce / sonra

"Önce" görüntüleri bir önceki turdan (`docs/screenshots/`), "sonra" görüntüleri bu turdan (`docs/screenshots/design/`).
Her görüntünün 1440 ve 375 piksel genişlikte iki sürümü var.

| Görünüm | Önce | Sonra |
|---|---|---|
| Açılış | ![](screenshots/00-opening-1440.jpg) | ![](screenshots/design/00-opening-1440.jpg) |
| Act 1: çark → gökyüzü haritası | ![](screenshots/01-summoning-wheel-1440.jpg) | ![](screenshots/design/01-summoning-sky-map-1440.jpg) |
| Act 1: gökyüzü ve fiyat | ![](screenshots/01-summoning-sky-over-price-1440.jpg) | ![](screenshots/design/01-summoning-sky-over-price-1440.jpg) |
| Act 2: pencereler ve hesap | ![](screenshots/02-astrologer-windows-1440.jpg) | ![](screenshots/design/02-astrologer-windows-1440.jpg) |
| Act 2: anlatıcı açık, gökyüzü paneli | (yoktu) | ![](screenshots/design/02-narrator-sound-on-1440.jpg) |
| Act 2: yöntem levhası | (yoktu) | ![](screenshots/design/02-plate-astrologer-1440.jpg) |
| Act 2: "Why did the bot trade?" | ![](screenshots/02-why-did-the-bot-trade-1440.jpg) | ![](screenshots/design/02-trace-panel-1440.jpg) |
| Act 3: yer tutucu → Machine'in horoskobu | ![](screenshots/03-machine-placeholder-1440.jpg) | ![](screenshots/design/03-machine-horoscope-1440.jpg) |
| Act 3: üç kitap, hangisi gerçek? | (yoktu) | ![](screenshots/design/03-machine-books-reveal-1440.jpg) |
| Act 3: Machine'in parası | (yoktu) | ![](screenshots/design/03-machine-money-1440.jpg) |
| Act 4: Chance bulutu | ![](screenshots/04-chance-cloud-1440.jpg) | ![](screenshots/design/04-chance-cloud-1440.jpg) |
| Act 4: Machine'in kendi sahteleri | (yoktu) | ![](screenshots/design/04-chance-machine-1440.jpg) |
| Act 4: histogram | ![](screenshots/04-chance-histogram-1440.jpg) | ![](screenshots/design/04-chance-histogram-1440.jpg) |
| Act 5: sertifikalar | ![](screenshots/05-autopsy-certificates-1440.jpg) | ![](screenshots/design/05-autopsy-certificates-1440.jpg) |
| Act 5: Holm levhası | (yoktu) | ![](screenshots/design/05-plate-holm-1440.jpg) |
| Kapanış | ![](screenshots/06-closing-method-1440.jpg) | ![](screenshots/design/06-closing-1440.jpg) |

Telefon görüntüleri aynı adlarla `-375.jpg` sonekiyle kayıtlı.

## Kontrol sonuçları (son durum)

- Web: 174 birim testi geçiyor. `npm --prefix web run build`, bütçe, manifest ve statik kontrolleri geçiyor.
  Kontrast kontrolü (`run check`) de geçiyor.
- axe-core: 1440 ve 375 piksel genişlikte 0 ihlal. Tarayıcı ses açılamadığı için bu tarama ses kapalı durumu kapsıyor.
- Ekran görüntüsü betiği:
  - konsol hatası, dış istek ve yatay taşma yok;
  - levha metni 14 pikselden küçük değil ve hiçbir levha yapışkan sahnenin altında kalmıyor;
  - ses açıkken anlatıcı çubuğu yerine oturmuş bir sahneyi kapatmıyor;
  - iz paneli açılıyor.
- Python: tam test paketi 894 test geçiyor (2 kalibrasyon testi ayrıca çalıştırıldı ve geçti, 212 s). Export'un referans kapısı her
  yeniden oluşturmada geçti.
- Kontrast tablosu: her metin rengi her arka planda WCAG AA'yı geçiyor.

  | Metin | Arka plan `#0b0a1a` | Koyu `#06050f` | Panel `#17152e` |
  |---|---|---|---|
  | metin `#dcdcf0` | 14.49 | 14.99 | 13.13 |
  | parlak metin `#f4f2ff` | 17.71 | 18.33 | 16.05 |
  | soluk `#8f8cb8` | 6.16 | 6.38 | 5.59 (panelde yalnızca büyük metin) |
  | altın `#c9a86c` | 8.67 | 8.97 | 7.86 |
  | parlak altın `#e0c278` | 11.33 | 11.73 | 10.28 |
  | kan kırmızısı `#d6725e` | 5.99 | 6.20 | 5.43 (panelde yalnızca büyük metin) |
  | yeşil-mavi `#7fb2b4` | 8.33 | 8.62 | 7.55 |
  | mor `#a98ae6` | 6.96 | 7.20 | 6.31 |
  | adaçayı `#9caa77` | 7.86 | 8.13 | 7.12 |

  Katmanlı arka planlarda en kötü durum (mum ışığı nebulanın tepesinde): soluk 5.43, kan kırmızısı 5.31; ikisi de
  4.5'in üzerinde.

## Verdiğim teknik kararlar (sahibin kuralıyla)

1. **Palet:** yukarıdaki tablodaki değerler. Altın önce pembemsi okunduğu için gerçek bir mum altınına çevrildi.
   Kan kırmızısı, en kötü katmanlı durumda 4.5'i geçsin diye biraz açıldı.
2. **Yıldız alanı:** yalnızca CSS, statik, 24 geniş katman; görüntü indirilmedi. İlk denemede düzenli bir ızgara
   oluştu, ekran görüntüsünde yakalanıp düzeltildi.
3. **Gökyüzü haritası:**
   - kuzey ekliptik kutbu merkezli eşit uzaklık izdüşümü, ekliptik enlemi −40°'a kadar;
   - boylam eski çarktaki gibi solda 0° ve saat yönünün tersine artıyor, böylece önceki konumlar yerinde kaldı;
   - yıldızlar 2022-01-01 tarihli ekliptiğe çevrildi (öz hareket yok sayıldı);
   - gezegen enlemleri yalnızca 2020–2023 için var. Bugünün tarihinde gezegenler ekliptik üzerinde çiziliyor ve
     altyazı bunu söylüyor.
4. **Yıldız kataloğu:** d3-celestial (Olaf Frohn, BSD-3-Clause), commit 7e720a3'te sabitlendi; kaynağı XHIP
   (Hipparcos). `data/catalogue/d3-celestial/` klasöründe sağlama toplamları ve `SOURCE.md` var. Stellarium
   (GPL) kullanılmadı. Lisans metni sitenin kapanış bölümünde ve veri klasöründe duruyor.
5. **Anlatıcı sesi:**
   - Kokoro-82M v1.0, ONNX sürümü; ağırlıklar Apache-2.0.
   - Varsayılan ses `bm_george` (İngiliz erkek), "candle" işlemiyle: sesi biraz kalınlaştırma, iki yumuşak erken yankı
     ve sıcak bir alçak geçiren süzgeç.
   - MP3, 40 kbps mono. Yedi bölüm toplam 1.1 MB (bütçe 1.5 MB).
   - Ses tek bir komutla değiştirilebiliyor (`web/narration/VOICE.md`).
   - Tarayıcının `speechSynthesis`'i kullanılmadı.
6. **Ses düzeyleri:** sentezlenen ses en fazla yaklaşık −24 dBFS. Anlatıcı daha yüksek (tepeleri −12 dBFS
   civarında) ki dizüstü hoparlörde anlaşılsın.
7. **Anlatıcı çubuğunun yeri:** masaüstünde başlık satırında, metni ve grafikleri örtmüyor; telefonda altta.

## Bağımlılıklar ve lisanslar

- **Web:** yeni npm paketi yok. Ses Web Audio ile sentezleniyor; harita SVG ve Canvas ile çiziliyor.
- **Veri:** d3-celestial yıldız ve takımyıldız verisi, BSD-3-Clause, depoda sağlama toplamlarıyla.
- **Anlatıcı (yalnızca çevrimdışı, proje bağımlılığı değil):** `uv run --no-project` ile açılan geçici bir ortamda
  çalıştı.
  - Model: Kokoro-82M, Apache-2.0.
  - Paketler: kokoro-onnx 0.6.1 (MIT), onnxruntime 1.32.0 (MIT), soundfile 0.13.1 (BSD-3), numpy (BSD-3).
  - **phonemizer 3.6.0 ve espeakng-loader, yani eSpeak NG, GPL-3.0.** Yalnızca metni fonemlere çeviren
    çevrimdışı araç olarak kullanıldı; siteyle ya da paketle dağıtılmıyor. Ses dosyaları projenin kendi üretimi.
    Bunu bilmeniz için yazıyorum (açık soru 2).
  - Model dosyaları `data/cache/tts/` altında, git dışında; indirme komutu ve sağlama toplamları `VOICE.md`'de.
- **Machine hattı (ayrıntılar `docs/MACHINE-REPORT.md`):** scikit-learn 1.9.1 (BSD-3) ve geçişli bağımlılıkları scipy, joblib, threadpoolctl, cloudpickle
  (BSD-3) ile narwhals (MIT). Ayrıntılar `docs/MACHINE-REPORT.md`'de.

## Kiro kullanımı ve kredi

Ayrıntılı günlük `docs/kiro-usage.md` dosyasında (Round 3). Kiro'nun yanıldığı ya da kendi yakaladığı noktalar:

- **Tema (s01):** dev sunucusu kapalıydı. Kiro ekran görüntüsü alamadı ve bunu açıkça söyledi. Pembemsi altını,
  kahverengi dokuyu ve ızgara gibi duran yıldızları benim incelemem yakaladı.
- **Yöntem levhaları (s03):** Kiro prompt'taki bir yanlışı veriden düzeltti. Ön kayıtlı kural Yeni Ay'da değil son
  dördünde LONG'a geçiyor.
- **Ses (s05):** Kiro duyamadığını söyledi. Ses dengesi ve tıklama olmaması doğrulanmadı.
- **Gökyüzü haritası (s06):** gökyüzü çerçevesini bağımsız referanslarla kontrol etti (Regulus, Spica, Polaris,
  2021 tutulması). Açıklayamadığı, ara sıra görülen bir build hatası bildirdi (aşağıda).

Kredi (oturum dosyalarından, yaklaşık):

| Hat | Çalıştırma | Kredi | Bütçe |
|---|---|---|---|
| Tasarım | 8 | ≈ 834 (s01 40, s02 95, s03 126, s04 112, s05 94, s06 246, s07 43, d01 77) | 15 / 900 (+ Machine'den ödünç) |
| Machine | 6 | ≈ 424 (m01 80, m02 11, m03 57, m04 29, m05 187, m06 59) | 10 / 600 |
| Vigil | 4 | ≈ 246 (ayrıntılar `docs/VIGIL-REPORT.md`) | 6 / 400 |
| Toplam | 18 | ≈ 1504 | tavan ≈ 2400 |

## Açık sorular ve bilinen sınırlar

1. **Ses seçimi (karar verildi):** İbrahim `bm_george` / candle sesini seçti; bu zaten varsayılandı, yeniden üretim gerekmedi.
2. **GPL araçları:** anlatıcı üretiminde eSpeak NG ve phonemizer (GPL-3) çevrimdışı kullanıldı, hiçbir şey
   dağıtılmıyor. Kabul edilebilir mi, yoksa başka bir fonemleyici mi aranalım?
3. **Ara sıra görülen hata:** iki kez, ikisi de ağır eşzamanlı yük altında oldu.
   - Gökyüzü çalıştırmasının ilk üç build'inden ikisi rapor yolunda, her seferinde farklı bir kontrolde durdu.
     Hiçbir şey yazılmadı; kapılar işini yaptı.
   - Machine'in ilk kalibrasyon koşusunda bir yaprak uyuşmazlığı görüldü.
   - Sonradan ben build'i üç kez art arda ve altı kez eşzamanlı çalıştırdım. Hepsi `web/data` ile bayt bayt aynı çıktı
     ve geçti. Machine hesabı yeni bir süreçte birebir aynı sonucu verdi.
   - Kök neden bulunamadı. Her yayın kapılarla korunduğu için yanlış bir sayının siteye geçmesi mümkün görünmüyor,
     ama açık madde olarak kalıyor.
4. **Ses dengesi:** kimse dinlemedi. Bir kez dizüstü hoparlörde ve kulaklıkla dinlemek gerekiyor.
5. **Küçük görsel kusurlar:**
   - Act 1'in fiyat görünümünde fiyat çizgisi solda 10,000 ve 5,000 etiketlerinin üzerinden geçiyor.
   - Telefonda, sahne yapışkan yerine otururken alt kenarı bir an anlatıcı çubuğunun altından geçiyor.
6. **Gökyüzü haritası:** takımyıldız adları ekliptik halkasına yakın yerlerde (Orion, Scorpius ve burç
   takımyıldızları) etiketlerle çakışmasın diye gizlendi; çizgileri görünüyor.

## Vigil (Act 6, canlı nöbet)

**Adım 0, erişilebilirlik.** Bu makineden ölçüldü (ABD adresi değil). Ayrıntılar `docs/vigil-step0.md`'de.

- Günlük spot mumlar sağlama toplamlarıyla birlikte, UTC gün kapandıktan yaklaşık 2 saat sonra
  data.binance.vision'da yayımlanıyor.
- Funding (fonlama) orada **yalnızca aylık** yayımlanıyor; günlük dosya yok.
- Açık `fapi` funding uç noktası ve `data-api.binance.vision` buradan çalışıyor. ABD adresli bir GitHub runner'dan
  ölçülmedi, çünkü bunun için push gerekiyor.
- Bunun için `.github/workflows/vigil-reachability.yml` yazıldı: yalnızca elle başlatılıyor, salt okunur, secret
  kullanmıyor, sadece açık piyasa verisi URL'lerine gidiyor.

**Spec:** Kiro `.kiro/specs/vigil/` spec'ini yazdı (v01, 5e2f208). Henüz kod yok. Teknik varsayılanları ben
seçip `docs/decisions-2026-12-02-vigil.md` dosyasına kaydettim. Bunlar ancak go-live günü `rules/vigil.yaml`
commit edilince bağlayıcı olacak; o güne kadar hepsini değiştirebilirsiniz.

- **Chance:** her kural ve Machine için ayrı bir "ikiz" hesap. İkiz, kâhinin piyasada olduğu günlerde piyasada;
  kâhin her yeni pozisyon açtığında yönünü açık bir yazı-tura belirliyor.
  - Günlük taze yazı-tura neredeyse gün aşırı pozisyon çeviriyor ve yalnızca maliyetten yılda yaklaşık −%42
    kaybettiriyor. Bu da her kuralı gökyüzüyle ilgisiz bir nedenle Chance'ten iyi gösterirdi.
  - Önerdiğiniz iki seçenek yerine bu üçüncüsünü seçtim; gerekçesi kayıtlı.
- **Yazı-tura tuzu:** `astral-autopsy-vigil-2026` dizgesi.
- **Funding:** gün, aylık funding dosyası ve sağlama toplamı gelince kesinleşiyor (1 ile ~32 gün arası). Daha yeni
  günler kesik çizgili "geçici" bir kuyruk olarak gösteriliyor ve deftere asla yazılmıyor.
- **Machine model devri:** 0 gün gecikme, yani ön kayıt değişmiyor.
- **Süre:** bitiş tarihi yok.
- **Literatürdeki etki büyüklükleri:** cömert okuma. Böylece "en az N gün" gerçek bir alt sınır oluyor.
- **Defter:** `web/data/live/ledger/` altında herkese açık.

Spec'te sizin kararınızı bekleyenler:

- `main` dalında force push'u engellemek.
- `structure.md` / `tech.md` steering değişiklikleri: üç yeni modül ve `vigil_fetch`'in tek ağ kodu olması.
- Final değerlendirmesinin kanıt dosyasının yolu.
- Act 6 web sahnesi, Vigil kodu yazıldıktan sonra yapılacak (bu turda yapılmadı).

**İbrahim'in yapması gerekenler:**

1. Push etmek.
2. Actions'ı açmak ve `vigil-reachability` iş akışını bir kez elle çalıştırmak.
3. Pages'ı açmak.
4. Runner veriye erişemiyorsa: ev sunucusunda bir cron işi kurmak ve yalnızca bu depoya yazabilen bir deploy key'i
   kendisi oluşturmak. Bu kurulmadı, yalnızca belgelendi.
