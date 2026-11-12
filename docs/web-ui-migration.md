# Web UI Migration — tkinter → веб

**Статус:** Етап 0 виконано (13.11.2026). Робоча гілка: `web-ui`.
**Точка відкату:** тег `pre-web-ui-2026-11-13` = коміт `54b055b`.

Цей документ — єдина джерело правди для міграції. Кожен етап має гейт приймання;
етап без пройденого гейта не вважається зробленим.

---

## 0. Точка відкату (Етап 0 — ВИКОНАНО 13.11.2026)

| Що | Значення |
|---|---|
| Тег | `pre-web-ui-2026-11-13` (annotated, на `54b055b`) |
| Гілка роботи | `web-ui` (від того самого коміту) |
| Повернення | `git checkout pre-web-ui-2026-11-13` або `git checkout v2` — **коду програми на Етапі 0 не змінено** |
| Бекапи схем (`.bak_pre_web`) | `map_drawings.json`, `saved_schemes.json`, `group_schemes_cache.json` (AppData) + `base_schemes.json` (бандл) |

### Baseline: sha256 схемних файлів на точці відкату

```
map_drawings.json         F3BE6674D3FA18AE99F8910DC745D468667F466FDE00EAFBBEED12F01966A055
saved_schemes.json        221D8A3A459B2A087E4C3535036C07DFB80DF2C1AF4FB9D695C91D4B02E7600B
group_schemes_cache.json  21E88CDD2519B8D53C69493C6902E81FD943D1BD60E6C9D4C20677FAE6A05C5E
base_schemes.json         5629239D7DA9904771E4934918A4FA2C5804A94D089E7C4AE4200CA425377A9F
```

---

## 1. Затверджені рішення

| # | Рішення | Обґрунтування | Статус |
|---|---|---|---|
| **D1** | Оболонка (рантайм) веб-UI — вибір після **Етапу 1 (спайк)**: `pywebview 6.1 + WebView2` / `Edge --app= + Win32 HWND` / `звичайний браузер` | Головне вікно зараз `overrideredirect(True)` + `-topmost` (`window_manager.py:90-91`), його не вміє звичайна вкладка. pywebview має негативний прецедент `acbb720` (падіння при WebView2 async-init + фонові потоки/трей). `window_manager.py` уже працює з Win32 (SetWindowPos/FindWindowW/EnumWindows). | ⏳ гейт Етапу 1 |
| **D2** | **Python — джерело істини логіки малювання; JS — термінал** (pointer-події → `painter.py`, display-list → canvas) | `painter.py` (1877 рядків) містить десятки недокументованих правил, які вже викликали регресії: undo-LIFO, хіт-тести 14/8/10px, автосейв-гейт #2014, save-mode #2006, closed-palette #2021, draw-vs-select #2023, read-only групи, force-new для base #1999. Порт у JS = гарантовані регресії. Мінус — ~1ms локального round-trip на подію: виміряти в спайку (FPS drag). | ✅ |
| **D3** | **Жодної конвертації схем.** Ті самі JSON-и, той самий код-письмо | Мод AS3 читає ті самі файли (контракт #2033: image-фракції 0..1, `norm:"img"`). JS **ніколи** не пише в схемні файли — тільки через `painter.save_drawings()` / `tactics_manager._save_db()`. | ✅ інваріант |
| **D4** | 9 етапів, кожен — окремий коміт + гейт; tkinter-UI лишається під флагом щонайменше один реліз | Запасний відкат на рівні поведінки, не лише git. | ✅ |

---

## 2. Інвентаризація UI (що мігруємо)

tkinter: **13 файлів / 20 імпорт-сайтів / 12 `tk.Canvas` / 10 `ImageTk.PhotoImage`**.

| Файл | Рядків | Що мігрує |
|---|---|---|
| `stats_ai.py` | 3123 | SETUP: Canvas+Frame плиткова сітка, фільтри tier/class/nation, деталь, PIL-іконки |
| `main.py` | 3324 | splash, діалоги, hotkeys, оверлей `_po_win`, view routing (UI-частина) |
| `painting_palette.py` | 2770 | Toplevel 580×520, 19 кнопок тулбару, 82 методи, всі секції |
| `painter.py` | 1877 | рендер усіх типів через `_render_elements` (:1582), хіт-тести, undo, event-и |
| `ui_manager.py` | 904 | 3 в'юхи (pack/unpack), топбар, фільтри, identity bar |
| `map_renderer.py` | 356 | letterbox, сітка 10×10, бази, рамка, splash |
| `help_system.py` | 223 | F1 оверлей (grid з Label) |
| `dialog_utils.py` | 197 | dark-діалоги (`make_custom_dialog`, `dark_*`) |
| `tactics_manager.py` | 648 | filedialog імпорт/експорт |
| `window_manager.py` | 362 | drag/resize/topmost — **залишається нативним** (працює з HWND вікна оболонки) |
| `map_manager.py` | 733 | 1 діалог (лінивий імпорт tkinter :585) |
| `launcher.py` | 420 | окремий splash — поза обсягом першої черги |
| `admin_app.py` | 3213 | **поза обсягом** (окремий застосунок) |

Не tkinter: `tray_icon.py`, `tray_watcher.py`, `ui_translator.py`, `translations.py`.

---

## 3. Інвентаризація схем (baseline безвтратності, 13.11.2026)

| Джерело | Обсяг | Стан |
|---|---|---|
| `AppData\...\map_drawings.json` (`config.DRAWINGS_FILE`) | 43 мапи, **2803 елементи** (arrow 422, brush 184, marker 1, text 2196), усі `Standard` | 100% `norm` + `coords` |
| `AppData\...\saved_schemes.json` (`config.SCHEMES_FILE`) | 43 схеми, усі `is_base=true`, ті самі 2803 елементи | 100% `norm` + `coords` |
| `base_schemes.json` (бандл, `config.BASE_SCHEMES_FILE`) | 43 схеми, 1 457 608 B | мердж при старті `main.py:395` |
| `group_schemes_cache.json` | 108 B (порожній) | — |
| RTDB `schemes/` + `groups/*/schemes` | download → ті самі локальні файли | `firebase_groups` |
| `Tactik_Shemi/` (7 файлів) | ручний імпорт `import_unified`; авто-міграція вимкнена (#1941) | лишається ручним |

Два головні файли = два подання тих самих даних (43/2803 збігаються до гістограми типів).

---

## 4. Етапи і гейти

### Етап 0 — Точка відкату ✅ (13.11.2026)
Тег, гілка, бекапи, цей документ.
**Гейт пройдено:** `git tag` існує, шахи baseline зафіксовані.

### Етап 1 — Спайк: вибір оболонки ⏳
Три прототипи (1–2 екрани), **окремим кодом, без правок існуючого**:
- **A.** pywebview 6.1 + WebView2 (є в `.venv-1`, official PyInstaller hook, runtime 125.0.2535.79 у реєстрі)
- **B.** Edge `--app=` + HWND-контроль (0 нових залежностей; наші ж SetWindowPos/EnumWindows)
- **C.** звичайний браузер + локальний сервер (прецедент `admin_web/`, але **немає** `overrideredirect`/`topmost`)

Чек-лист оцінки (складено з коду, не з голови):
1. Безрамковість + `-topmost` (`window_manager.py:90-91`)
2. Збереження/відновлення позиції з `settings.json` + clamp до екрана (`initialize_window`)
3. Drag по topbar (`_bind_topbar_drag`) + пропорційний grip-resize (`_create_resize_grip`) + Ctrl+↑/↓ (`resize_up/down_hotkey`)
4. Ховання/відновлення: F10 трей (`toggle_visibility`), ховання на countdown, restore
5. Глобальні hotkeys F1/F10/Ctrl+Z/Ctrl+A через `keyboard` (незалежні від оболонки) + локальні клавіші (V/Del/Esc/Alt) у сторінці
6. Віддача ассетів: `extracted_maps/*.png`, `extracted_icons/**`, `xvmsymbol.ttf` + `fontawesome-webfont.ttf` (@font-face)
7. Стабільність із фоновими потоками (урок `acbb720`) — тест із запущеним трей і LogWatcher
8. PyInstaller onedir: hook, розмір, `verify_*`-етапи білду
9. Порт 127.0.0.1, мьютекс, конфлікт із зайнятим портом
10. **FPS перетягування** елемента (вирішує, чи потрібен гібрид D2-альтернативи)

**Гейт 1:** твоє рішення за чек-листом → фіксується тут, D1 закривається.

### Етап 2 — Міст (bridge) без зміни UI
Flask на `127.0.0.1` + WebSocket поверх `WotAssistantHQ`; флаг `--web` вмикає сервер, tkinter лишається активним.
API: `/api/state`, `/api/maps`, `/api/map_image`, `/api/schemes`, `/api/paint/*`, `/api/icons/*`, `/events` (перемикання в'юхи при бойових подіях).
**Гейт 2:** curl-тести на всі ендпоінти + ast-аудит + існуючі smoke (#1471) + лічильники схем ідентичні baseline.

### Етап 3 — Каркас нової структури (HTML/CSS, моковані дані)
- **Топбар:** `SETUP | MAPS` · комбо мапи · комбо схем · **[NEW] [SAVE] [LOAD] [COMMUNITY]** · група · identity · ⚙ · ▫ ✕
- **Справа — вертикальна палітра-акордеон** (секції розкриваються): Інструменти (select, move, marker, arrow, brush, POI-гліфи XVMSymbol, tree FontAwesome) → Класи LT/MT/HT/TD/SPG → Текст → Стрілки початок/кінець → Товщина + ALL → Розмір → Колір (13 + історія) → Дії (DELETE/CLEAR) → Групи + пов'язані схеми → Статус
- **Знизу:** фільтри режиму бою + класи + статус-бар
- В'юхи: **MAPS** (карта), **SETUP** (плитки)

**Гейт 3:** твоє візуальне «так» на макеті (зміни на цьому етапі дешеві).

### Етап 4 — Мапа + малювання
JS рендерить листку (letterbox, сітка 10×10, бази, рамка) і display-list схем;
pointer-події → `painter.py` через тонкий event-shim; **жодної зміни бойової логіки**.
Зберігається: `_dash_runs` `2.6*lw / 1.5*lw`, хіт-тести 14/8/10 px, snap 15 px, поріг 4 px (клік vs створення), 5 px (рух vs клік), 10 px (brush-точки), undo-LIFO, norm="img".
**Гейт 4:** golden-тести (ті самі елементи → ідентичний display-list), паритет із AS3-рендером мода, ручний тест на ≥5 мапах, лічильники схем = baseline.

### Етап 5 — Схеми: save / load / import / export / community / base / groups
Ті самі функції, винесені в API. Гейт = **протокол безвтратності (розділ 5)** на реальних даних.

### Етап 6 — SETUP view (`stats_ai.py`)
Плиткова сітка, фільтри tier/class/nation, пошук із debounce 500ms, популярні танки tier 8–11, детальна картка з TTH/екіпіруванням/екіпажем; іконки віддає сервер із `extracted_icons/**`.

### Етап 7 — Решта
Діалоги (`dialog_utils`), F1-довідка, identity bar + реєстрація, групи + 60с синк, налаштування, splash, auto-update.

### Етап 8 — Веб за замовчуванням
tkinter-UI лишається під зворотнім флагом щонайменше один реліз.
**Гейт 8:** повний цикл на реальних 43 схемах (див. розділ 5).

### Етап 9 — Прибирання tkinter-UI → білд → Release Cleanup Protocol → docs/changelog
Тільки після стабільного релізу під Етапом 8.

---

## 5. Протокол безвтратності схем (4 обов'язкові гейти)

1. **Гейт 0 (виконано):** знімок sha256 + лічильників + `.bak_pre_web` (розділ 0).
2. **Гейти 2–7:** після кожного етапу — лічильники ідентичні baseline
   (`map_drawings`: 43 мапи / 2803 елементи; `saved_schemes`: 43 схеми / 2803 елементи;
   `noNorm=0`, `noCoords=0`; гістограма типів arrow 422 / brush 184 / marker 1 / text 2196) **і** deep-equality JSON.
3. **Гейт 4 (рендер-паритет):** ті самі 2803 елементи → ідентичний display-list у JS і в `_render_elements` (`painter.py:1582`).
4. **Гейт 8 (повний цикл):** відкрити всі 43 схеми, відредагувати, зберегти, імпортувати/експортувати, завантажити community-схему → файли змінилися **лише** очікувано; відкат `git checkout pre-web-ui-2026-11-13` перевірено хоча б один раз.

**Структурна гарантія (D2+D3):** JS не має шляху запису в схемні файли; усі записі — існуючим Python-кодом.

---

## 6. Baseline-чек-лист поведінки (перевіряти ПІСЛЯ КОЖНОГО етапу)

**Старт**
- Перший запуск після встановлення → в'юха `ai_stats` (SETUP); подальші → остання секція (`_saved_view`).
- 4-фазна верифікація, single-instance мьютекс, трей F10, `close_with_game`.

**Вікно**
- Безрамкове, topmost, позиція зі збереження + clamp; drag по порожній частині topbar; grip-resize з top-left якір і висота = ширина + `get_edit_extra_height`; Ctrl+↑/↓.

**Гарячі клавіші**
- F1 — довідка, F10 — трей, Ctrl+Z — undo, Ctrl+A — select-all, V — select, Del — видалити, Esc — пріоритети (скасування → select-all off → multi-sel → exit edit), Alt — spring-move, Ctrl+C/V — буфер.

**Мапи**
- Список із `map_dictionary.json` (лічильник `_EVENT_MAP_IDS` відфільтровано), перша мапа автозавантажується; letterbox-карта, сітка 10×10 (A–K / 1–0), рамка 20px, бази/spawns з `map_data.json`, `{id}_comp7.png` для Натиску.

**Малювання**
- select/move/marker/arrow/brush/text/POI/tree; інструмент НЕ вимикається сам (#2012); `_active_tool_code` і `_sel_code` — окремі стани (#2017); малювання може початися ПОВЕРХ наявного елемента (#2023); клік <4px = виділення; палітра закрита → ЛКМ нічого не створює (#2021); dashed = `2.6*lw/1.5*lw`; стрілки масштабуються із лінією (#2020).

**Схеми**
- Комбо фільтрується за мапою **і** режимом (#1942); автосейв лише коли є `_editing_scheme` (#2014) і за власним режимом схеми (#2006); base-схеми — forced save-as-new для недвійних (#1999); порожній комбо = disabled + сірий placeholder (#2008); легасі-міграція norm — one-shot (#2032).

**Бій**
- Детект → синхрізація мапи + режиму (unconditional); `selected_scheme.json` пишеться **тільки** на старті бою і не чиститься в кінці (#1957); countdown → ховання вікна; кінець → редактор з останньою мапою; при `use_mod` у бою малює мод (#2024), оверлей ховається.

**SETUP**
- Плитки popular (tier 8–11) за замовчуванням, пошук debounce 500ms, фільтри tier/class/nation, деталь із TTH/екіпірування/екіпаж/поле-моди, іконки з `extracted_icons`.

**Групи та ідентичність**
- Group-синк 60с з Update/Later; read-only групові схеми поверх (не хіт-тестяться); identity bar, реєстрація з перевіркою ніку.

---

## 7. Заборони і запобіжники

1. **Ніколи не чіпати AppData `settings.json` (#1219)** — усі зміни налаштувань лише кодом.
2. **JS не пише в схемні/драйвінг-файли** — тільки Python (D3).
3. **Перед зміною коду — ast-parse + ізольовані smoke-тести (#1471).**
4. **Дані тільки з клієнта / JSON / відповідей ШІ** — жодних вигаданих значень.
5. **LogWatcher Tk-інваріант (#2005):** колбеки бою — лише через `root.after(0, ...)`.
6. **Координатний контракт (#2033):** image-фракції 0..1, `norm:"img"`, без трансформацій coords.
7. **Не міксувати pack/grid в одному батьку (#1327)** — у вебі неактуально, але поки tkinter живий — чинне.
8. **Тести/дампи не комітити;** спайк-код — у `web_ui/spike/`, прибрати після Етапу 1.
9. **Новий `.py` без імпортерів → `_archive/scripts/` (#1497).**
10. Білд: `python build.py X.Y.Z` тільки на чистому git; web-ассети додати в `wot_assistant.spec` datas і `build.py:copy_data_files()`.

---

## 8. Цільова архітектура (після Етапу 9)

```
main.py  ── WotAssistantHQ (без змін: менеджери, LogWatcher, Firebase, трей)
   │
   ├─ web_bridge.py     Flask + WebSocket на 127.0.0.1 (тільки при --web)
   │     └─ адаптує state/команди WotAssistantHQ ↔ JSON API
   ├─ web_ui/
   │     ├─ index.html  топбар + права акордеон-палітра + в'юхи
   │     ├─ css/        темна тема
   │     └─ js/         state-store, canvas renderer, pointer → bridge
   ├─ window_manager.py Win32-контроль HWND вікна оболонки (D1)
   └─ tkinter UI         флагований, до Етапу 9
```

---

## Історія

| Дата | Етап | Що |
|---|---|---|
| 13.11.2026 | 0 | Тег `pre-web-ui-2026-11-13` (54b055b), гілка `web-ui`, бекапи `.bak_pre_web`, baseline sha256/лічильники, документ. D2/D3/D4 затверджені, D1 — відкритий до Етапу 1. |
