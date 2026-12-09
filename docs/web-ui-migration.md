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
| **D1** | Оболонка (рантайм) веб-UI — **A: `pywebview 6.1 + WebView2`** ✅ | Головне вікно зараз `overrideredirect(True)` + `-topmost` (`window_manager.py:90-91`), його не вміє звичайна вкладка. pywebview мав негативний прецедент `acbb720` — спайк спростував для нашого патерну: SetWindowPos із фонового потоку **PASS ×3 прогони**. `window_manager.py` уже працює з Win32 (SetWindowPos/FindWindowW/EnumWindows). | ✅ закрито 15.11.2026: користувач бачив вікно A вживу, структура схвалена («все ок»); verify-режим ×8 PASS, FPS 56.4 |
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

**Гейт 1 — ЗАКРИТО (15.11.2026): D1 = A (pywebview 6.1 + WebView2).**
Користувач бачив вікно оболонки A вживу (двічі), структуру схвалює («все ок»);
verify-режим автоматизує всі пункти чек-листа (8/8 PASS).

### Етап 1 — Результати вимірювань (13.11.2026, спайк виконано)

Код спайка: `web_ui/spike/` (сервер + сторінка + тести; жоден файл існуючого UI не змінений).
Команди (усі в `.venv-1\Scripts\python.exe`):
```
web_ui\spike\measure_latency.py      # серверні заміри: наїв vs дельта
web_ui\spike\page_test.py            # headless Chrome: структура сторінки + FPS
web_ui\spike\shells.py a|b|c [auto]  # оболонки; shells.py report — зведена таблиця
```

#### 10. FPS перетягування → D2 **ПІДТВЕРДЖЕНО** з дельта-протоколом

Реальний браузер (headless Chrome, page_test), 300 елементів, 3 с на режим:
| режим | fps | avg | p95 |
|---|---|---|---|
| **LOCAL** (JS сам малює сцену) | 51.7 | — | — |
| **ROUND-TRIP D2-дельта** (сцена = 1 раз, за кадр лише `idx,u,v`, назад — тільки рухомий елемент, статичний шар композується локальним canvas) | **58.3** | **3.42 мс** | **4.3 мс** |
| NAIVE (повна сцена + повний display-list за кадр) | 15.6 | 45.95 мс | 56.5 мс |

Одноразовий сетап дельти (upload сцени + статичний шар): **59 мс**.
Серверні заміри (`measure_latency.py`, localhost):
- наївний шлях: 50→5.7 мс, 300→36 мс, 1500→176 мс p50 (p95 до 204 мс) — **не використовувати**;
- дельта: **0.61 мс p50 / 0.99 мс p95 при будь-якій кількості елементів**, відповідь 120–3700 Б;
- розміри відповіді за типами (65 елементів): text 131 Б, arrow 500–3500 Б, brush 1100–3700 Б, marker 1316 Б;
- груповий рух усіх 65: ~79 КБ → оцінка ~7–10 мс (межа бюджету, але рідкісна операція);
- статичний повний шар (65 ел, 75 КБ): **7.36 мс — один раз** на зміну сцени/режиму/фільтра.

**Висновок D2:** Python лишається джерелом правди, JS — лише події + відображення. Умова —
шаровий рендер (статичний шар + дельта за кадр). Наївний «повна сцена за кадр» відкинуто замірами.

#### Оболонки (A/B/C), автоматизовані пункти чек-листа

| перевірка | A pywebview 6.1 | B Edge `--app` | B+strip | C браузер |
|---|---|---|---|---|
| безрамковість | **PASS** | FAIL (є рамка) | **PASS** | FAIL (структурно) |
| `-topmost` | **PASS** | PASS | PASS | FAIL (структурно) |
| переміщення (SetWindowPos) | PASS | PASS | PASS | FAIL (структурно) |
| зміна розміру | PASS | PASS | PASS | FAIL (структурно) |
| ховання/відновлення (F10) | PASS | PASS+closed | PASS+closed | FAIL (структурно) |
| Win32 з фонового потоку (урок `acbb720`) | **PASS ×3 прогони** | PASS | PASS | N/A |
| сторінка живе (JS виконується) | PASS (`evaluate_js` → canvas+топбар) | ручний | ручний | ручний |
| V/Del/Esc у сторінці | ручний | ручний | ручний | ручний |

- A: `shells.py a auto` — 3 послідовні прогони без крашу, вікно самозакривальне; тест включав
  SetWindowPos із фонового потоку (саме тут `acbb720` свого часу падав).
- B: той самий чек-лист, крім рамки; зняття `WS_CAPTION` (`shells.py b auto strip`) успішне,
  після нього всі пункти PASS. Керування тільки НАШИМ Edge-профілем (`%TEMP%\sm_wot_spike_profile_b`),
  вікна користувача не чіпаються.
- C: усі пункти рамки/позиції структурно неможливі (прецедент `admin_web/` — тільки якщо б
  погодились на звичайне вікно браузера).

**Гейт 1 закрито (15.11.2026):** пункт 1 — користувач бачив оболонку A вживу;
пункт 2 — **D1 = A (pywebview 6.1 + WebView2)**, B(+strip) залишається резервним варіантом.

#### Verify-режим (`shells.py a verify`) — гейт-пункти автоматизовано (14.11.2026)

`a verify` сам відкриває вікно, проганяє всі перевірки і закривається — людина не потрібна:

| пункт | результат |
|---|---|
| frameless / topmost / move / resize / hide_show / bg_win32(acbb720) / js_alive | **PASS ×7** |
| клавіші в сторінці (SendInput → page keylog) | **PASS** — `['KeyV', 'Delete', 'Escape']` |
| **FPS у реальній оболонці A** | **rt 56.4 fps / p95 7.8 мс / setup 71.5 мс → VIABLE** (headless: 58.3/4.3) |

Три знайдені під час автоматизації технічні факти (всі виправлено в спайку):
1. `SendInput` вимагає `sizeof(INPUT)==40` на x64 — юніон без `MOUSEINPUT` дає 32 → код помилки 87, `sent=0`.
2. `wScan=0` → Chromium не будує `e.code` (порожній) → падав на layout-залежний `e.key` (`'м'` замість `V`); фікс — явний `MapVirtualKeyW(vk, 0)`; у спайку перевірка йде по `e.code` (#1671: фізична клавіша, не рядок).
3. `VK_DELETE` = скан 0x53 = `NumpadDecimal` без `KEYEVENTF_EXTENDEDKEY` → для розширених клавіш (Del/Ins/Home/стрелки) виставляється розширений біт.

Примітка щодо порівняння з B: A і B — обидва Chromium (WebView2 проти Edge `--app`), тож FPS-різниця оболонок відсутня за визначенням рушія; різниця лише в оболонці (рамка/HWND-механіка). Це інженерна оцінка, не замір B.

### Етап 2 — Міст (bridge) без зміни UI ✅ ВИКОНАНО 15.11.2026

**Що зроблено** (усі файли нові або з мінімальними правками, tkinter-поведінка без змін):
- **`web_bridge.py`** (новий): Flask на `127.0.0.1:8789`, вмикається ТІЛЬКИ флагом
  `--web` (`main.py:__main__`; порт `--web-port=N`); імпорт модуля — лише stdlib + config
  (Flask/project-модулі — лениво в маршрутах), тому `main.py` та `ui_manager.py` імпортують
  його безпечно на верхньому рівні. Tk-стан читається через `run_on_main()` →
  `app.safe_execute()` (thread_queue, #2005); `emit()` — thread-safe, no-op коли міст
  вимкнено; `stop()` іде в перший рядок `quit_app()`.
- **Гачки подій:** `ui_manager.show_view` → `emit("view")`; `main.py` бойові колбеки →
  `emit("battle_start"/"battle_countdown"/"battle_end")`.
- **Екстракції (вербатні рухи, одне джерело правди):**
  `map_manager.build_map_list(ui_mode)` — датапарт `load_map_list` без віджетів;
  `painter.collect_visible(map_id)` — фільтр видимості з `redraw()` (local + group read-only).
- **Протокол — відхилення від плану:** замість WebSocket — **SSE (`/events`) + HTTP GET**
  (15.11.2026): у `.venv-1` немає ws-бібліотеки, а спайк Етапу 1 виміряв HTTP round-trip
  0.47 мс / 58.3 fps — WS не потрібен; `EventSource` нативний у браузері.

**API (read-only, запису в схемні файли немає — D3):**
`GET /api/state` (view/map/mode/group/identity/battle_mode/classes),
`/api/maps` (той самий фільтр `build_map_list`), `/api/map_image/<map_id>?variant=comp7`
(+ трас-гвард шляху), `/api/map_data/<map_id>`, `/api/schemes?map_id=&mode=`
(метадані + `elements_count`), `/api/paint/display_list?map_id=` (local/group —
вербатний фільтр `collect_visible`), `/api/icons/<path>` (extracted_icons, трас-гвард),
`/api/font/<name>` (whitelist: xvmsymbol/fontawesome), `/events` (SSE hello/ping).

**Гейт 2 — ПРОЙДЕНО (15.11.2026): `test_web_bridge.py` → 63/63 PASS +
`test_scheme_coords.py` 14/14 PASS.** Складові: ast+19 статичних асертів гачків →
базлайн лічильників → изольований SSE (hello + emit-доставка + state на fake-app,
відмова повторного start, звільнення порту) → живий запуск `python -u main.py --web`
(усі ендпоінти, traversal/absolute-path блокуються 404, шрифти whitelist, API схем
≡ прямий read файлу, display_list ≡ raw-фільтр) → kill дерева (точний тайтл + #2145
очищення `dev_pid.txt`) → D3: `map_drawings` **sha256 ідентичний** до/після,
`saved_schemes` elements deep-identical → git-статус без нових забруднень.
Спостереження (підтверджено з даних): старт застосунку **перезаписує** `saved_schemes.json`
двічі (bundle + RTDB merge, `main.py:414 changed=True` безумовно) — вміст при цьому
дентичний; coords-контракт: text = `[x,y]` (2), arrow/marker = 4, brush = парний ≥8.

### Етап 3 — Каркас нової структури (HTML/CSS, моковані дані)
- **Топбар:** `SETUP | MAPS` · комбо мапи · комбо схем · **[NEW] [SAVE] [LOAD] [COMMUNITY]** · група · identity · ⚙ · ▫ ✕
- **Справа — вертикальна палітра-акордеон** (секції розкриваються): Інструменти (select, move, marker, arrow, brush, POI-гліфи XVMSymbol, tree FontAwesome) → Класи LT/MT/HT/TD/SPG → Текст → Стрілки початок/кінець → Товщина + ALL → Розмір → Колір (13 + історія) → Дії (DELETE/CLEAR) → Групи + пов'язані схеми → Статус
- **Знизу:** фільтри режиму бою + класи + статус-бар
- В'юхи: **MAPS** (карта), **SETUP** (плитки)

**Гейт 3:** твоє візуальне «так» на макеті (зміни на цьому етапі дешеві).

### Етап 4 — Мапа + малювання
**4a. Рендер (read-only) — ВИКОНАНО 19.11.2026:** `web_ui/js/mapview.js` —
вертає порт усієї render-ланцюжка з Python: `imageRect` (letterbox, `border =
max(5, int(20*sc))`, центрування при cw>ch — рекон із `map_renderer.py`),
`gridPrims` (рамка `#333333`, сітка `#777777` w1, Arial 9, літери A–K без J,
числа top/bottom `(i+1)%10`), `basesPrims` (XVMSymbol 0x73/0x44 `#cccccc`,
rightmost лише при len>1, кут 180°, assault2-fallback, mode-mapping
Standard/Encounter/Storm/Onslaught/OnslaughtLight ≡ Python), `buildDisplayList`
(letterbox-мапінг coords→px, `_dash_runs` 2.6/1.5·lw, `_arrow_shape`
(16,20,6)·k з хвостом min(alen,d), marker-хвост, POI-гліф `sz*0.8` fallback,
`scale` scEff 0.3–3.0). Дані: `/api/map_image/<id>` + `/api/map_data/<id>` +
`/api/paint/display_list` — читання, **жодних pointer-подій** (event-shim =
4b).
**Фікс етапу:** ендпоінт `/api/map_data` віддає entry **без обгортки**
(`jsonify(entry)`) — glue робив `js[id]` → null → сітки не було; виправлено в
mapview.js (`st.data = js`). Симптом помічений на live-знімку (є мапа+елементи,
немає сітки), корінь — форма відповіді, не рендер.
**Гейт 4a:** `test_render_parity.py` (headless Chromium) — **ALL PASS**:
елементи 2803 × 3 геометрії (18590/21563/23775 примітивів py≡js), units
(dashRuns ×4, arrowShape lw1..12), **map-layer ×9** (2 мапи × 2 режими × 3
геометрії: grid 66/66, bases 4/0/2 — Storm без assault → порожній правильний);
референс — реальні `MapRenderer.draw_grid/draw_arena_bases` на stub-app +
RecordingCanvas. Live-візуал: мапа Берлін + сітка + 73 елементи, статус-бар
`elements: 73`, поруч Tk-вікно. D3: `map_drawings` mtime/sha без змін.
**4b. Event-shim — ВИКОНАНО 20.11.2026:** pointer/keyboard/palette з web
йдуть у той самий `painter.py` (жодної зміни бойової логіки). Архітектура:
1. **Палітра — «логічний хост» у Tk, схована в off-screen** (`geometry(-32000,-32000)`
   → `state() == 'normal'` → усі `palette.state()`-гейти painter/palette
   проходять **без зміни `painter.py`/`painting_palette.py` (диф = 0)**).
   HTML-палітра дзеркалить стан через `POST /api/paint/palette`.
2. **Proxy-канва:** міняє `painter.canvas` на об'єкт-делегат (усі методи →
   реальний Tk canvas; `winfo_width/height` → логічний розмір web-канви) →
   координати JS↔painter 1:1; resize через `POST /api/paint/resize`.
3. **Ендпоінти** `web_bridge.py`: `POST /api/paint/event` (press/drag/release/rclick
   через `_FakeEvent` + hit-test rclick), `/api/paint/key` (Del/V/Esc/Alt —
   виклик методів палітри напряму), `/api/paint/palette`, `/api/paint/resize` —
   усе через `run_on_main` (головний потік). **Однаковий payload** у відповіді
   HTTP і в SSE: `{elements{local,group}, palette, preview, last_seq}` —
   JS застосовує одним `applyPaint`.
4. **`web_ui/js/paint.js`:** pointerdown/move/up з rAF-агрегацією та
   `opQueue`-сереалізацією, keys (`e.code` #1671), контекстне меню
   Edit/Delete → hit-test + `_edit_object_at`/`_delete_object_at`
   (HTML-confirm замість `dark_confirmbox`), палітра-віджети → методи
   палітри. **Ctrl+Z/Ctrl+A НЕ перехоплюються в JS** — глобальні
   `keyboard`-гарячі клавіші вже працюють у web-режимі (без подвійного undo).
5. **glue mapview.js:** відкриті `st/render/loadMap` + preview-шар.
**Знайдені і виправлені під час гейту баги (реальні, не шум):**
- **seq/idempotency:** нова вкладка/reload сторінки стартує seq=0 → усі
  події падали в duplicate → сервер додає `last_seq` у кожен payload,
  клієнт адаптує лічильник (web_bridge `_paint_payload` + dup-відповідь,
  paint.js `applyPaint`).
- **seq рахувався на виклику, а не в черзі:** відповідь на press піднімала
  seq ДО того, як drag/release встигли його прочитати → вони надсилали
  застаріле значення → dup. Фікс: `seq += 1` усередині enqueue-замикання.
- **Обмеження Tk-диспетчинга (не продукт):** `event_generate -state 4`
  (Ctrl) доставляється лише в pristine-віконці й вмирає після event-трафіку;
  для motion Tk взагалі перевизначає `-state` (приходить Button1Mask=0x100).
  ctrl+move у гарнесі: pristine-вікно + попередньо заповнений елемент +
  state=260 (4|0x100) для motion. Прод-шлях (FakeEvent напряму) покритий
  повністю.
- **pywebview `evaluate_js` не чекає Promise** (поверта `{}`) і не приймає
  top-level `return` (Illegal return statement) → async-кроки E2E через
  kick (кладе результат у глобал) + sync-опитування.
**Гейт 4b:** `test_paint_events.py` — **61/61 PASS**: статика (duplicated
geometry заборонена в paint.js), **паритет** Tk-диспетчинг vs FakeEvent
(6 кроків: marker/arrow/brush/text/undo/delete ×2 шляхи deep-equal +
pristine ctrl+move ×2 + delta exact), **live HTTP** 15/15 (тимчасовий
APPDATA, без торкань D3-файлів), **live JS E2E** (shell A: click → tool →
pointer-події через paint.js → створення на сервері). Регресії: **Gate 2
65/65**, **Gate 4a ALL PASS**, `test_scheme_coords` 14/14, D3 sha без змін.

**Живий тест користувача → фікси 24.11.2026** (симптоми: «малює з затримкою
в іншому місці», «решта не працює»):
- **B-1 — зсув координат (корінь):** клік приходить з web stage (CSS px), а
  `painter._img_rect()` нормалізує через `app._map_img_rect` — letterbox
  **Tk**-канваса; JS рендерить через `imageRect` web-стаду. Різні розміри
  вікон → елемент лягав не туди. Фікс — конвертація на межі мосту
  (`web_bridge._web_letterbox/_tk_letterbox/_web_to_tk/_tk_to_web`, та сама
  формула `imageRect`): input web→Tk перед `_FakeEvent`, preview Tk→web у
  `_paint_preview`. `painter.py`/`mapview.js` — диф 0 (D2). Roundtrip ×6
  точок + center→center; демо: 17.1% зсув фракції (900×700 web vs 1160×800 Tk).
- **A1 — затримка:** `main.py:process_queue` `after(50)` → `after(5)` (кожен
  `run_on_main` чекав до 50мс на злив черги). `GET /api/state` p50 **64 → 33.6ms**.
- **A2 — подвійний applyPaint:** прибрано `_broadcast_paint` з HTTP
  paint-хендлерів (кожна подія = 2× rebuild+render: HTTP + SSE); server-initiated
  (undo/select-all/бойовий синк) лишається в `_emit_paint`.
- **A3 — важкий drag:** drag відповідає slim `{preview, last_seq, map_id, mode}`;
  `applyPaint` має гілку partial (тільки preview+render).
- **C1 — фільтр мап:** `/api/maps` читався лише при старті сторінки → після
  зміни battle-mode web-комбо лишалось зі старим списком. `refreshMapSel()`
  після вдалої `battle_mode`-зміни (збереження вибору; мапа випала → перша + change).
- **C2:** `postJSON` логує HTTP≠200 / fetch-fail у console (раніше мовчки → null).
- **Гейти 24.11:** B-1 unit ALL PASS; **Gate 2 65/65, Gate 4b 61/61, Gate 4a
  ALL PASS, coords 14/14**; D3 `map_drawings` sha ідентичний, `saved_schemes`
  deep-identical. Гейти — тільки послідовно (паралельний прогін дає хибний
  FAIL через конфлікт мутексу).

**Живий тест 01–03.12.2026 → фікси (SSE/Ctrl+Z, drag-прев'ю, виділення):**
- **Ctrl+Z — корінь у SSE-протоколі:** серверний undo працював (доведено
  77→76), але браузер не оновлювався: `broadcast()` віддавав кадр
  `data: {"event": ...}` **без рядка `event:`** → EventSource доставляє його
  як тип `message`, тому `addEventListener("paint"/"view"/"battle_*")` не
  спрацьовував НІКОЛИ (та сама хвороба вбивала view/battle події та
  «bridge: connected»). Фікс — стандартний SSE-кадр `event: <name>` +
  `data: <голий payload>` (`web_bridge.broadcast` і hello у `/events`);
  Gate 2 `_sse_next` читає назву події з `event:`-рядка (дані — без конверта).
- **Drag-прев'ю — корінь «ставиться точка, лінія аж на release»:**
  `_paint_preview` читав `canvas.coords("temp_line")`, але `temp_item` для
  marker/arrow/brush — це ТЕГ, під яким `_draw_temp_line` створює БАГАТО
  пунктирних сегментів; Tk `coords(tag)` повертає лише ПЕРШИЙ елемент теґу.
  Фікс — прев'ю зі СТАНУ painter: marker/arrow = `start_x/start_y` + остання
  drag-точка (`Bridge._last_drag_tk`, пишеться в `/api/paint/event` перед
  диспетчем), brush = вся `_brush_points`. `painter.py` diff=0 (інваріант
  Stage 4b).
- **Рух елемента під drag:** drag-відповідь при `move_drag_active` тепер
  повний payload (а не slim) — елемент слідує за курсором до release.
- **Маркер виділення** (замість рамки — «щось більш елегантне»): payload несе
  `sel` {type, coords} виділеного елемента (`_editing_idx` + identity-перевірка
  проти `collect_visible`); `mapview.js:drawSelection()` малює
  точки-маніпулятори (біле ядро + бурштинове кільце + м'яке світло) на
  опорних точках: marker/arrow — обидва кінці, brush — перша й остання
  точка, text/POI — одна. Escape → `sel=null`.
- **Верифікація 03.12:** **Gate 4b 74/74** (нові: SSE-wire офлайн, live SSE
  `event: paint` на undo, повна лінія прев'ю marker+brush, `sel`/Escape),
  **Gate 2 65/65**, Gate 4a ALL PASS, `test_scheme_coords` 14/14; D3 sha
  `map_drawings` без змін.

**Ітерація 04.12.2026 (живий тест 3 → друга серія):** «Виділити все» —
`st.selAll` малює біло-сірі крапки на ВСІХ елементах (під ними), кнопка ALL
переїхала в сітку інструментів (4 ряди × 5, `.tbtn.on`). Крапки виділення —
під елементами, біло-сірі без кольорів. Перетягування однієї опорної точки:
`sel.i` + `st.handles` у mapview; paint.js — `epDrag` (select/без
інструмента, ≤9px): локальний рух без мережі + commit одним `ep_up`;
web_bridge `_apply_endpoint` (undo формату "move", `painter.py` diff=0;
інші точки — байт-у-байт). Гейти: **4b 92/92**, 2 65/65, 4a PASS, coords 14/14.

**Ітерація 04.12.2026 (вечір/ніч): Ctrl+Z товщини + ghost-крапки + лаг руху.**
- Ctrl+Z товщини: op `("update", {"thickness"})` з коалесингом +
  `("thickness_all")`; раніше undo знімав ПОПЕРЕДНЮ дію (могла зникнути лінія).
- Ghost-крапки: `applyPaint` присвоював `st.sel` ПІСЛЯ `g.render()` —
  видалення малювало крапки зі старого sel; тепер `sel`/`selAll` ДО рендера
  (+fallback-рендер, якщо змінився лише sel).
- Лаг руху: клієнтський коалесинг (рівно один drag у польоті), серверний slim
  `moved` (лише переміщені coords+sel; клієнт патчить `st.els`), пропуск
  Tk-redraw у web move-drag (`painter._web_skip_redraw`). Заміри: p50
  **76.5→6.6 мс**, p95 120→17.8, payload **23.8 КБ→234 Б**.
- Гейти: **4b 112/112** (JS E2E: після Delete `st.sel=null`, `st.handles=0`),
  2 65/65, 4a PASS, coords 14/14.

**Гейт 4 (залишок):** паритет із AS3-рендером мода, ручний тест на ≥5 мапах,
лічильники схем = baseline.

### Етап 5 — Схеми: save / load / import / export / community / base / groups
Ті самі функції, винесені в API. Гейт = **протокол безвтратності (розділ 5)** на реальних даних.

**5a (виконано 05.12.2026) — SAVE / LOAD / NEW на topbar.**
- **Python-ядра (поведінка Tk без змін):** `painting_palette._validate_scheme_name_desc`
  (обидва поля обов'язкові; ім'я унікальне user-wide, крім `exclude_id`; base —
  no-overwrite), `_save_scheme_named` (persist + статус + refresh),
  `WotAssistantHQ._new_scheme_named` (canvas лишається на своїй схемі → нова
  схема = копія канваса → canvas очищується → прив'язка `_editing_scheme`),
  `WotAssistantHQ._scheme_load_core(scheme, ask_confirm)` з усіма Tk-гвардами
  (autosave за `_editing_scheme`/coords-match, base-edit guard) і поверненням
  True/False; Tk-обгортки `_choose_save_action` / `_on_new_scheme_clicked` /
  `_on_saved_scheme_select_impl` викликають ядра (alias
  `_last_valid_scheme_display` збережено в обгортці).
- **Bridge:** дії `scheme_defaults` (дефолтні імена save/new/load_guard +
  exclude_id), `scheme_save`, `scheme_new`, `scheme_load`
  (`decision: "" | "discard" | "save_as" | "cancel"`; перший виклик, що впирається
  в гвард, повертає `scheme_confirm`). Усі відповіді — paint-payload + `scheme_*`
  ключі (та сама шина, один `applyPaint`).
- **HTML/JS:** модалка (name+desc, помилки повторно), 3-кнопкова load-guard
  (Cancel / Don't save / Save as), btnSave/btnNew/btnLoad + `schemeSel` change →
  `scheme_load`; список схем фільтрується мапа×режим (#1942), групується
  optgroup (My / Downloaded / Base), вибір зберігається після операцій.
- **Гейт:** `test_scheme_ops.py` **35/35** (temp APPDATA: defaults, валідація,
  save +1/deep-count, дублікат імені, load own/base, guard→discard,
  guard→save_as, new = копія канваса + clear, лічильники, unknown id, D3 sha
  реальних файлів). Регресії: 4b 112/112, 2 65/65, 4a PASS, coords 14/14.
  `painter.py` / `painting_palette.py` змінені ЛИШЕ додаванням ядер (без змін
  існуючої логіки).
- Далі: 5b import/export, 5c community download, 5d base/groups/publish.

**5b (виконано 05.12.2026) — IMPORT / EXPORT схем.**
- **Ядра (поведінка Tk без змін):** `tactics_manager.build_export_current` /
  `build_export_all` (ті самі JSON-структури), `parse_import_unified`
  (тип single/all_maps + лічильники src/dst + помилки формату, БЕЗ мутацій),
  `apply_import_unified(parsed, drawings, map_id, replace)`; Tk `export_tactic` /
  `export_all_tactics` / `import_unified` тепер викликають ці ядра (діалоги,
  тексти, Replace/Merge-семантика — ідентичні; coords НЕ трансформуються).
- **Bridge:** `GET /api/tactics/export_current|export_all` → `{filename, data}`;
  `POST /api/tactics/import` `{content, decision}` → прев'ю
  (`import_preview`: kind/лічильники/mismatch) або застосування
  (`replace|merge`, `import_result`), `cancel` → no-op; застосування робить
  save_drawings+redraw і повертає paint-payload.
- **UI:** секція «Import / Export» у палітрі: IMPORT JSON (прихований
  `<input type=file>` → прев'ю-модалка Cancel/Merge/Replace), EXPORT CURRENT /
  EXPORT ALL (браузерний download через Blob; імена файлів серверні).
- **Гейт:** `test_tactics_import_export.py` **53/53** (API: експорти ≡ live-стан,
  preview без запису, replace/merge/cancel, single+mismatch, битий JSON/формат,
  404; UI E2E: File через DataTransfer → модалка → Merge → +1 елемент,
  export-статуси; D3 sha). Регресії: 5a 68/68, 4b 112/112, 2 65/65, 4a PASS,
  coords 14/14.
- Далі: 5c community download, 5d base/groups/publish.

**5c (виконано 05.12.2026) — COMMUNITY DOWNLOAD (кнопка COMMUNITY на topbar).**
- **Ядра:** `painting_palette.build_community_items(public, groups, names)` —
  той самий набір полів, що Tk-діалог (map/author/created/comment/el_count/
  source/source_name; group-ключі `gid__sid`; сортування за created desc);
  `DrawingPalette.apply_download_choice(item, action)` — `replace` / `add` /
  `link` (save_pc лишається в Tk через filedialog / у web — браузерний
  download). Tk `_handle_download_result` викликає це ядро (поведінка та сама).
  Побічно виправлено латентний Tk-баг: `elements`-dict (all_maps-схеми)
  згортався в `[]` ДО перевірки `is_all_maps` — тепер dict зберігається.
- **Bridge:** `GET /api/community/schemes` (метадані БЕЗ elements — список
  легкий), `POST /api/community/download {scheme_id, action}` — `replace|add`
  застосовуються на головному потоці + paint-payload; `save_pc` повертає
  `download_file {filename, data}` (браузерний download). Мережа (requests)
  виконується у Flask-потоці — Tk не блокується; `_cached_groups` лише читається.
- **UI:** COMMUNITY → широка модалка: 3 фільтри (map/author/source), список з
  чекбоксами, лічильник shown/selected; Download → на кожну вибрану схему
  модалка **Cancel / Save to PC / Add / Replace** (Cancel пропускає лише цю).
- **Гейт:** `test_community_download.py` **41 PASS / 0 FAIL / 1 SKIP**:
  офлайн-ядра (merge+fields+sort; apply replace/add/all_maps/link на
  stub-палітрі), живий HTTP (404/400, D3); живий UI E2E з детермінованими
  fetch-стабами community-ендпоінтів (модалка, 3 фільтри, чекбокс, choice
  modal, Add → «downloaded 1»). SKIP: реальний RTDB-download — вузол
  `schemes` зараз `null` (порожній), тест пропускає цю частину gracefully.
  Регресії: 5b 53/53, 5a 68/68, 4b 112/112, 2 65/65, 4a PASS, coords 14/14.
- Далі: 5d base/groups/publish.

**5d (виконано 07.12.2026) — PUBLISH MAP / PUBLISH ALL (публічна + групова).**
- **Ядра (поведінка Tk без змін):** `painting_palette.build_public_publish`
  (гварди: не зареєстровано / немає мапи / немає малюнків; payload
  map_name з `config.MAP_NAMES_EN`, title=map_name, elements_data=list-копія;
  all_maps-бандл `{type:"all_maps", drawings, map_names, total_maps,
  total_elements, version}` — схема all_maps як у Tk),
  `publish_public_scope(..., wait=False|True, on_done)` — веб-виклик із
  `wait=True` чекає `on_done` (threading.Event, 30с; `publish_drawing`
  викликає on_done напряму зі свого потоку — deadlock неможливий), Tk-потік
  лишається асинхронним; `publish_group_scope` — дзеркало Tk-гілки групи:
  гварди register/officer/group/map/drawings, create через
  `publish_to_group`, upsert через `update_group_scheme` для схем, чия map_id
  вже є в групі; `_group_schemes` оновлюється + `_save_group_schemes_to_cache`;
  результат `{ok, published, errors, total, mode: created|updated|mixed,
  error}`; тексти опису (comment/comment_en) з `_translate_comment`.
  Публічні Tk-обробники лишились у палітрі (не переносились) — ядро
  використовується лише web-гілкою.
- **Bridge:** `GET /api/paint/publish_info` (registered, map_id/map_name,
  count_map/count_all, group {name, role}) + `POST /api/paint/publish
  {scope: "map"|"all", description}` → 400 bad_scope/desc_required,
  403 register_first (гвард ДО мережі), далі `{publish_ok, publish_msg,
  publish_error}`; переклад опису — у Flask-потоці, Tk не блокується;
  publish_public_scope(wait=True) виконується через run_on_main під
  `_paint_lock` (камінь на весь час публікації — модалка все одно відкрита).
- **UI:** секція «Publish» у палітрі (collapsed): PUBLISH MAP / PUBLISH ALL →
  модалка з textarea опису (обов'язковий; Enter у textarea = перенос рядка,
  не submit) → Publish → статус `publish: Published!` / мапа помилок
  (`duplicate description for this map`, `only officer can publish`, ...);
  помилка публікації закриває модалку (як Tk-повідомлення), порожній опис —
  ні (валідація на місці). `openModal` отримав хук `onButton` (валідація ДО
  закриття + під час async-кнопки кнопки disabled).
- **Гейт:** `test_publish_flow.py` **49 PASS / 0 FAIL / 0 SKIP**:
  офлайн-ядра (обidва scope, усі гварди, wait=True/False, create/upsert/mixed,
  network failure), живий HTTP (publish_info поля, 400/403; реальна публікація
  НЕ робиться — temp APPDATA без identity), живий UI E2E зі fetch-стабами
  (модалка, порожній опис, успіх, duplicate-помилка, scope=all). Регресії:
  5c 41/0/1 SKIP, 5b 53/53, 5a 68/68, 4b 112/112, 2 65/65, 4a PASS,
  coords 14/14.
- Далі: 5e base-схеми (Make/Restore/Delete base), групи в UI
  (create/join/manage, invite token), linked schemes hide/show, далі Етап 6.

**5e (виконано 08.12.2026) — BASE SCHEMES + GROUPS + LINKED.**
- **Ядра (поведінка Tk без змін):** `WotAssistantHQ._scheme_delete_core(drawing_id)`
  — widget-free тіло видалення (гвард `base_admin_required` для base-схем
  не-адміном, `not_found`, cleanup `_editing_scheme`/`last_selected_scheme`,
  admin+base → RTDB delete-потік); Tk `_delete_scheme_from_context` загортає
  це ядро з confirm-діалогом. `main._toggle_scheme_base` (admin-only +
  RTDB sync) вже існував — bridge викликає його напряму. Автозавантаження
  base-схем лишилось у Tk-обгортці (ядро без діалогів — невидимий Tk-діалог
  не блокує web-потік, #2274).
- **Bridge:** `GET /api/paint/base_info?drawing_id=` (200 `{found: False}`
  для невідомого id — UI-дружній формат, 400 без id, прапорець `admin`);
  `POST /api/paint/base {action: toggle|delete}` — toggle → 403
  `admin_required` для не-адміна (дзеркало `main._toggle_scheme_base`),
  delete через `_scheme_delete_core`; `GET/POST /api/groups` — state
  (active_id/groups/token, кеш без мережі; label публічної групи через
  `app.t` на головному потоці), `select` → 404 `unknown_group`, усі мутації
  (create/join/manage_info/kick/delete_group/delete_scheme/token) → 403
  `register_first` без identity; дія `linked_hide` у palette-whitelist;
  `linked` додано у paint-payload.
- **UI:** секція Base у палітрі — `baseInfo` (інфо-рядок «base scheme: …» /
  «admin only») + MAKE BASE + DELETE з confirm-модалкою; кнопка toggle
  disabled коли не адмін. Секція Group — `btnGroupCreate` / `btnGroupJoin` /
  `btnGroupManage` → модалки (create: name+desc; join: invite-код з
  клієнтською валідацією ≥3 символів; manage: ролі/інвіт-токен/leave через
  `renderManageBody`). `groupSel` (Public + твої групи) change → select;
  token-кнопка ховається на Public (`btn.hidden`, як Tk); linked-список
  рендериться з `linked` та перемикає hide/show через `linked_hide`;
  `refreshBaseInfo` після `loadSchemes`, `loadGroups` при boot.
- **Гейт:** `test_stage5e.py` **68 PASS / 0 FAIL / 0 SKIP** — статика
  (AST 3 py + node --check 3 js), живий HTTP на temp APPDATA (groups
  state/select/403-гварди ×7 + base round-trip: dummy `admin_settings.json`
  → admin=True → make → delete; D3 sha реальних файлів), живий JS UI E2E
  через pywebview (селектор/Public/token, base info + confirm-cancel,
  create/join валідація в модалці, manage → `group:` без модалки, linked).
  Регресії: 5d 49/49, 5c 41/0/1 SKIP, 5b 53/53, 5a 68/68, 4b 112/112,
  2 65/65, 4a PASS, coords 14/14.
- Далі: Етап 6 (SETUP view) — **виконано 08.12.2026** (див. секцію 6 нижче).

**6 (виконано 08.12.2026) — SETUP view: плитки + фільтри + детальна картка.**
- **Ядра `stats_ai` (D2):** резолвери `_resolve_tank_icon_rel` (6 кандидатів,
  bare-файл від `extracted_icons/` — паритет з Tk-join у `get_composite_icon`),
  `_resolve_flag_rel` (clean_nations → nations fallback; повертає forward-slash
  rel, бо бекслеш `os.path.join` ламав CSS `url()` — іконка прапорця),
  `_resolve_tth_icon_rel` (`tth/<name>` forward-slash; спільний для Tk
  `get_tth_icon` і web). `_build_tth_rows` — спільне ядро рядків ТТХ
  (Tk-деталка і `/api/setup/tank`). `_build_setup_data` — повна картка
  (roman/cls/nation/prem/icon/flag/tth_rows + equipment×2 + consumables×2 +
  ammo + crew + field_mods + sections-метки з `.mo`). `_compute_crew_slots` /
  `_compute_field_mods` — widget-free тіла Tk-рендеру (Tk-обгортки викликають
  їх). `_get_tile_display_name` — спільна обрізка назви плитки. Додаткові
  параметри `_collect_filtered_items(search_q, tier, cls, nation)` — Tk-виклик
  без аргументів незмінний. Константи `ROMAN_TIERS`/`NATION_FILTERS`/
  `CLASS_FILTERS`/`TILE_GLYPH` + `collect_filters_json`/`collect_tiles_json`/
  `collect_tank_detail_json` — усі тексти фільтрів з `.mo`.
- **Bridge:** `POST /api/view {view}` (виділено з патерну show_view, 400
  `unknown_view`), `GET /api/setup/tiles` (пошук за tag+назвою casefold,
  tier int 1..11, cls/нормалізація; порожній пошук → `empty_msg`),
  `GET /api/setup/tank/<tag>` (повна деталка), `/api/icons/<path>` розширено
  на корінь `extrated_icons/` (історичний корінь танкових іконок, #2276).
- **UI:** `#setupView data-view="ai_stats"` — пошук (Enter і кнопка —
  сервер-драйвер, debounce 500ms НЕ використовується), фільтри-кнопки tier
  (римські) / class (XVM-гліфи XVMSymbol, `TILE_GLYPH`) / nation (прапорці
  через `/api/icons`), плитки-плитки (CSS-композит: іконка + римський tier +
  прапор + гліф + назва, прем золотом, `onerror` → fallback-гліф), детальна
  картка (⌂ назад, плитка, ТТХ-грид, секції Екіпірування/Боєкомплект/Екіпаж/
  Field mods). `activateView()` перемикає `.view` по `data-view` + ховає
  `#palette`/`#bottom` у ai_stats (паритет з Tk), vbtn-перемикачі шлють
  `/api/view` через SSE-подію `view`. Танкові іконки — `<img onerror>` фолбек.
- **Гейт:** `test_stage6_setup.py` **94 PASS / 0 FAIL / 0 SKIP** — статика
  (AST + node --check), живий HTTP temp APPDATA (фільтри 11/5/11, плитки +
  тайлові фільтри + пошук, повна деталка, icons 200 + traversal×2, view
  switch + D3 sha), живий JS E2E (фільтри/пошук/порожній стан/клік → деталка
  → back → перемикання видів + D3), Tk-смоук на temp APPDATA (`disable_
  startup_splash=true` — синхронний `setup_ui` замість `after(120)`; реальна
  `_finish_tank_detail` після `active_tank=tag`; JSON-ядра рівні web-відповіді).
  Регресії: 5d 49/49, 5c 41/0/1 SKIP, 5b 53/53, 5a 68/68, 4b 112/112,
  2 65/65, 4a PASS, coords 14/14.
- Далі: Етап 7 — **виконано 08.12.2026** (див. секцію 7 нижче; auto-update/splash → Етап 8).

### Етап 6 — SETUP view (`stats_ai.py`)
(виконано — див. секцію 6 вище; цей блок лишено як якір для індексу)

### Етап 7 — Решта (виконано 08.12.2026)
Реалізовано: **налаштування** (`GET/POST /api/settings` + `pick_wot_path`,
web-модалка: 5 чекбоксів з персистом у settings.json, шлях WoT, посилання,
версія), **identity** (`GET /api/identity`, `nick_available`,
`POST {connect|disconnect|register|login|change|clear_register}` — дзеркало
Tk-діалогів, модалки auth/connect-error/confirm/edit), **F1-довідка**
(`help_system.web_help_data` — ті самі `app.t`-ключі, що й Tk-оверлей;
`/api/help` → web-оверлей по F1/кнопці), **group sync 60с** (у web-режимі
Tk-діалоги замінені SSE `groups_sync`/`groups_deleted`; логіка Update/Keep/
Remove — core-методи `main._apply_group_sync/_apply_group_deleted`, спільні
з Tk; ендпоінти `/api/groups/sync_apply|sync_deleted`), **topbar-кнопки**
(btnMin → Win32 minimize shell-вікна, btnClose → WM_CLOSE → штатний
`/api/web/closed` restore Tk, btnIdent/btnIdentEdit → identity-модалки).
**Auto-update і splash — свідомо відкладено в Етап 8**: Tk-модалка оновлення
працює як окреме вікно навіть у web-режимі; splash інтегрується з launcher.
Гейт 7 (`test_stage7.py`): **56 PASS / 0 FAIL**. Регресії: 6 109/109,
5d 49/49, 5c 41/0/1 SKIP, 5b 53/53, 5a 68/68, 4b 112/112, 2 65/65,
4a PASS, coords 14/14.

### Етап 8 — Веб за замовчуванням (виконано 09.12.2026)
Реалізовано (рішення користувача: одне видиме вікно, F10 вимкнено,
WebView2-без Tk-фолбеку): дефолтний запуск = web-режим (`--tk` = legacy
dev-флаг); `web_shell.py` + `build.py:build_web_shell()` → onefile
`SM_WoT_Assistant_WebShell.exe` (pywebview, HWND-реєстрація через
`/api/web/shell_hwnd`); `web_ui/**` додано у spec.datas + `copy_data_files`
(walk, як icons); WebView2-гард `_webview2_available()` → MessageBox +
вихід; ✕ → трей + Quit у налаштуваннях (`/api/app/quit`); бойове
hide/show на shell-вікні; F10 off у web. Auto-update: Tk-модалка (як і
було вирішено); Tk-сплеш у web-режимі не показується (одне вікно —
сторінка сама показує стан). **Гейт 8 (`test_stage8.py`): 43 PASS / 0
FAIL** — повний цикл на копії реальних 43 схем (усі 43 load через
set_map+scheme_load, edit+save на диск, export/import, D3 sha, worktree
відкат до `pre-web-ui-2026-11-13`, JS E2E SAVE-модалка).
Регресії: 7 56/56, 6 109/109, 5d 49/49, 5c 41/0/1 SKIP, 5b 53/53,
5a 68/68, 4b 112/112, 2 65/65, 4a PASS, coords 14/14.

### Етап 9 — Прибирання tkinter-UI → білд → Release Cleanup Protocol → docs/changelog
Тільки після стабільного релізу під Етапом 8. Включно: білд
(`build_web_shell` у повний пайплайн + installer NSIS → WebShell.exe),
прибирання Tk-сплеша/legacy-`--tk`, повний релізний цикл.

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
   ├─ web_bridge.py     Flask + SSE на 127.0.0.1 (тільки при --web; Етап 2 ✅)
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
| 14.11.2026 | 1 | Спайк оболонок A/B/C: A all-PASS ×3 (у т.ч. bg-thread Win32), B+strip PASS, C — структурно ні; delta-протокол 58.3 fps; коміти e7f1346, 4fed006. Користувач бачив вікно A. |
| 15.11.2026 | 1→2 | Гейт 1 закрито: **D1 = A (pywebview 6.1 + WebView2)**; авто-проба 8/8 PASS (f75aed5). Структура макета схвалена («все ок»); зауваження щодо іконок/картинок — очікувані на Етапах 3–4 (мок). |
| 15.11.2026 | 2 | **Міст реалізовано:** `web_bridge.py` (Flask+SSE+`--web`), гачки в `main.py`/`ui_manager.py`, екстракції `build_map_list`/`collect_visible`, тест `test_web_bridge.py`. **Гейт 2: 63/63 PASS** + scheme-coords smoke 14/14; D3 (sha/deep) витримано. Відхилення: SSE замість WebSocket (див. Етап 2). |
