# hisba-crawler

Berilgan saytlardan har kuni ochiq mahsulot ma'lumotlarini yig'ib, **bitta umumiy formatga**
(`ProductDTO`) keltiradi, **o'z bazasiga** (faqat `products` jadvaliga) saqlaydi va **Kafka'ga** chiqaradi.

## Mas'uliyatlar taqsimoti

| Servis | Vazifasi |
|--------|----------|
| **hisba-crawler** (shu servis, producer) | Saytdan mahsulotni olish, `ProductDTO`'ga keltirish, `products` jadvalida joriy holatini saqlash, Kafka'ga chiqarish |
| **hisba-main** (Java, consumer) | Kafka'dan o'qish. Mahsulotni o'z bazasidan qidiradi: yo'q bo'lsa yaratadi, bor bo'lsa uning id'si bilan `product-price-history` jadvaliga xabardagi `scrapedAt` (Instant) bo'yicha narxni yozadi. Klientga ko'rsatishda mahalliy vaqtga o'giradi |

Ya'ni **narx tarixi bu servisda saqlanmaydi**, uni hisba-main shakllantiradi.

## Arxitektura

```
                 ┌──────────── har bir sayt uchun alohida ────────────┐
 Scheduler ──┐   SiteCrawler ──► Raw (saytga xos) ──► Mapper ──► ProductDTO ──┬──► PostgreSQL: products (joriy holat)
 API (POST)──┴►  (navigatsiya)                        (tozalash)  (umumiy)    └──► Kafka product-crawler ──► hisba-main
```

Hammasi bitta jarayonda ishlaydi: `hisba-crawler serve`. Bu jarayon:

- **FastAPI + Swagger** (`/docs`) bilan qo'lda crawl ishga tushirish va ma'lumotlarni ko'rish imkonini beradi;
- **Scheduler** bilan har kuni cron bo'yicha (standart 03:00, Toshkent vaqti) barcha saytlarni crawl qiladi.

Har bir mahsulot partiyasi (batch) **avval bazaga** yoziladi (asosiy manba shu), keyin Kafka'ga
chiqariladi. Kafka o'chirilgan bo'lsa (`HISBA_KAFKA__ENABLED=false`), ma'lumot faqat bazaga yoziladi.

### Qatlamlar

```
src/hisba_crawler/
├── domain/            # Toza biznes: ProductDTO, CrawlReport, portlar (interfeyslar)
├── application/       # Use case'lar: CrawlSite (bitta sayt), CrawlSites (bir nechta, parallel)
├── sites/             # Sayt adapterlari
│   ├── base.py        #   SiteCrawler / ProductMapper / SiteSpec kontraktlari
│   ├── registry.py    #   Saytlar ro'yxati
│   ├── _common/       #   Umumiy yordamchilar (parse_price ...)
│   ├── alifshop/      #   Haqiqiy sayt: alifshop.uz (ichki JSON API, kategoriya daraxti)
│   ├── idea/          #   Haqiqiy sayt: idea.uz (ochiq JSON API)
│   ├── openshop/      #   Haqiqiy sayt: openshop.uz (POST JSON API)
│   ├── books_toscrape/#   Namuna: HTML sayt
│   └── dummyjson/     #   Namuna: JSON API
├── infrastructure/    # Texnik amalga oshirish: httpx, aiokafka, SQLAlchemy
└── entrypoints/       # CLI, FastAPI, scheduler, container (hamma narsa shu yerda bog'lanadi)
```

Bog'liqliklar faqat ichkariga qarab yo'naladi: `entrypoints → infrastructure/sites → application → domain`.

### ProductDTO va Kafka xabari

Har qanday sayt, ma'lumoti qanday ko'rinishda bo'lishidan qat'i nazar, mapper orqali
[`ProductDTO`](src/hisba_crawler/domain/product.py)'ga o'tkaziladi. Bazaga shu yoziladi. Kafka'ga
esa u [`ProductEvent`](src/hisba_crawler/infrastructure/kafka/message.py) ko'rinishida, 4 ta
blokka guruhlangan holda chiqadi: **sana, sayt, mahsulot, narx**.

### Kafka kontrakti (hisba-main uchun)

Topic: `product-crawler`, key: `site.code:product.externalId` (masalan `uzum:12345`).

```json
{
  "schemaVersion": 1,
  "scrapedAt": "2026-11-26T22:00:00Z",
  "site": {
    "code": "uzum",
    "name": "Uzum Market",
    "url": "https://uzum.uz/"
  },
  "product": {
    "externalId": "12345",
    "name": "Samsung Galaxy S24 8/256",
    "model": "Galaxy S24",
    "brand": "Samsung",
    "category": "Smartfonlar",
    "url": "https://uzum.uz/product/12345",
    "imageUrl": "https://images.uzum.uz/12345.jpg",
    "attributes": {"color": "black"}
  },
  "price": {
    "amount": "12500000.00",
    "oldAmount": "13000000.00",
    "discountPercent": "3.85",
    "currency": "UZS",
    "availability": "in_stock"
  }
}
```

| Maydon | Turi | Majburiy | Izoh |
|--------|------|:---:|------|
| `schemaVersion` | int | ✔ | Hozir `1` |
| **`scrapedAt`** | string, ISO-8601 UTC (`...Z`) | ✔ | **Narx tarixining vaqti.** Crawl'ning aniq vaqti (Instant). Bitta crawl'dagi barcha mahsulotlarda bir xil. Java'da `Instant` |
| `site.code` | string | ✔ | Saytning o'zgarmas kodi (`uzum`) |
| `site.name`, `site.url` | string | ✔ | Sayt nomi va manzili |
| `product.externalId` | string | ✔ | Mahsulotning saytdagi id'si. **`site.code` + `externalId` = unikal identifikator** |
| `product.name`, `product.url` | string | ✔ | |
| `product.model` | string | — | Mahsulot modeli (`Galaxy S24`). Turli saytlardagi bir xil mahsulotni topish uchun |
| `product.brand`, `product.category`, `product.imageUrl` | string | — | |
| `product.attributes` | map&lt;string,string&gt; | ✔ (bo'sh bo'lishi mumkin) | Qo'shimcha xususiyatlar (rang, xotira, ...) |
| `price.amount` | string (decimal) | ✔ | Joriy narx, `"12500000.00"`. Java'da `BigDecimal` |
| `price.oldAmount` | string (decimal) | — | Chegirmagacha bo'lgan narx |
| `price.discountPercent` | string (decimal) | — | Chegirma foizi, `(oldAmount - amount) / oldAmount * 100`, 2 xona. Hamma saytda bir xil hisoblanadi. Chegirma bo'lmasa `null` |
| `price.currency` | string | ✔ | ISO 4217 (`UZS`, `USD`) |
| `price.availability` | string | ✔ | `in_stock` / `out_of_stock` / `unknown` |

"—" bilan belgilangan maydonlar `null` bo'lishi mumkin, lekin JSON'da doim bo'ladi.

**Vaqt qoidasi: hamma joyda Instant (UTC).** Saytlar sana va vaqtni mahalliy ko'rinishda
ko'rsatadi. Mapper uni `local_to_instant(qiymat, saytning_tz)` bilan Instant'ga o'giradi.
Bazada ham (`timestamptz`), Kafka'da ham vaqt faqat UTC'da (`2026-11-26T22:00:00Z`) turadi.
Mahalliy vaqtga o'girish faqat hisba-main'da, klientga ko'rsatish paytida bo'ladi.
Masalan, Toshkent vaqti bilan 03:00 dagi crawl xabarda `2026-11-26T22:00:00Z` bo'lib keladi.

Consumer (hisba-main) uchun eslatmalar:
- Mahsulotni **`site.code` + `product.externalId`** bo'yicha qidiradi: yo'q bo'lsa yaratadi, bor bo'lsa id'sini oladi.
- Narx tarixini `(product_id, scrapedAt)` bo'yicha yozadi. Bitta xabar **ikki marta kelishi mumkin**
  (at-least-once), shuning uchun shu juftlikka unique constraint qo'ying.
- Kontraktni buzadigan o'zgarish bo'lsa, `schemaVersion` va topic nomi (`.v2`) oshiriladi.
  Yangi ixtiyoriy maydon qo'shish buzuvchi o'zgarish hisoblanmaydi, shuning uchun Jackson'da
  noma'lum maydonlarni e'tiborsiz qoldiring (`FAIL_ON_UNKNOWN_PROPERTIES=false`).

### Baza

| Jadval | Mazmuni |
|--------|---------|
| `products` | Har mahsulotning **joriy holati** (oxirgi narx bilan). `(site, external_id)` unique, `first_seen_at` / `last_seen_at`. Tarix saqlanmaydi |
| `crawl_runs` | Har crawl haqida: holat, nechta olindi, saqlandi, chiqarildi, xato bo'ldi (monitoring) |

Yozish idempotent: qayta crawl dublikat yaratmaydi, mavjud qatorni yangilaydi.

## API (Swagger)

`hisba-crawler serve` ishga tushgach: **http://localhost:8081/docs** (ReDoc: `/redoc`).

| Metod | Yo'l | Vazifasi |
|-------|------|----------|
| GET | `/health` | Servis va baza holati |
| GET | `/sites` | Saytlar ro'yxati va qaysilari hozir crawl qilinyapti |
| POST | `/crawls` | Crawl'ni fonda boshlash. Body: `{"sites": ["dummyjson"]}`, bo'sh body bo'lsa hamma sayt. Sayt allaqachon ishlayotgan bo'lsa `409` |
| GET | `/crawls?site=&limit=` | Crawl tarixi |
| GET | `/products?site=&q=&limit=&offset=` | Mahsulotlar (nom bo'yicha qidiruv bilan) |
| GET | `/products/{id}` | Bitta mahsulot |

## Mahalliy ishga tushirish

Talablar: [uv](https://docs.astral.sh/uv/) va PostgreSQL. Kafka ixtiyoriy.

```powershell
uv sync                                  # bog'liqliklar
copy .env.example .env                   # keyin .env ni tahrirlang (DB, Kafka)
uv run alembic upgrade head              # jadvallarni yaratish
uv run hisba-crawler serve               # API + scheduler → http://localhost:8081/docs
```

Boshqa buyruqlar:

```powershell
uv run hisba-crawler sites               # saytlar ro'yxati
uv run hisba-crawler crawl               # bir martalik crawl (hamma sayt), API'siz
uv run hisba-crawler crawl -s dummyjson  # bitta sayt
```

Sozlamalar env orqali beriladi (`HISBA_` prefiksi, ichki maydonlar `__` bilan). To'liq ro'yxat
[.env.example](.env.example) faylida.

## Deploy

Bu servisda `docker-compose` yo'q: umumiy compose hamma servislar birlashtirilganda alohida yoziladi.
[Dockerfile](Dockerfile) bitta image yig'adi, standart buyrug'i `serve` (8081-port).
Migratsiya uchun shu image entrypoint'i `alembic upgrade head` qilib ishga tushiriladi.
Bu servis `product-crawler` topic'ining **egasi (producer)**. Ishga tushganda topic yo'q bo'lsa,
uni o'zi yaratadi: standart 6 partition, replication 1, retention 7 kun (`HISBA_KAFKA__TOPIC_*`).
Production'da `HISBA_KAFKA__TOPIC_REPLICATION_FACTOR=3` qiling. Mavjud topic o'zgartirilmaydi.

## Yangi sayt qo'shish

1. `src/hisba_crawler/sites/<sayt_nomi>/` papkasini yarating:
   - `raw.py`: sayt qaytaradigan xom ma'lumot shakli (dataclass yoki pydantic)
   - `crawler.py`: `SiteCrawler[Raw]`, ya'ni sahifalash, kategoriyalar, API chaqiruvlari. **Biznes logika yozilmaydi.**
   - `parser.py`: HTML sayt bo'lsa, toza parse funksiyalari (I/O'siz, fixture bilan test qilinadi)
   - `mapper.py`: `ProductMapper[Raw]`, ya'ni Raw'ni `ProductDTO`'ga aylantiradi (narx, valyuta, mavjudlik)
   - `__init__.py`: `SPEC = SiteSpec(...)` (base_url, `requests_per_second`)
   - `details.py`: ro'yxatda model bo'lmasa, `DetailFetcher` modelni va brendni mahsulot sahifasidan oladi.
     Bu har bir **yangi** mahsulot uchun bitta so'rov: keyin bazadan qayta ishlatiladi va 30–40 kunda bir yangilanadi (yangilanish kunlarga yoyilgan).
     Model majburiy: hisba-main va AI-service mahsulotlarni saytlararo shu orqali moslaydi.
2. [sites/registry.py](src/hisba_crawler/sites/registry.py) ga `SPEC`ni qo'shing.
3. `tests/unit/sites/` ga mapper testini yozing (HTML'ni `tests/fixtures/` ga saqlang).

Maslahat: sayt ichki JSON API'ga ega bo'lsa (brauzer DevTools → Network), HTML o'rniga shuni ishlating.
API ancha barqaror ishlaydi.

## Sifat

```bash
uv run pytest
uv run ruff check . && uv run ruff format --check .
uv run mypy src tests
```

## Keyingi qadamlar

- Alerting (Telegram): sayt 0 ta mahsulot qaytarsa yoki xato bilan tugasa xabar yuborish
- Kafka'ga yuborib bo'lmagan xabarlarni keyinroq qayta yuborish (outbox pattern)
- JS bilan chiziladigan saytlar uchun Playwright asosidagi `Fetcher`
- API uchun autentifikatsiya
- Metrikalar (Prometheus)
