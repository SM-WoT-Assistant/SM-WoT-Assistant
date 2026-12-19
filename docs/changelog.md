# Історія змін (changelog)

> Джерело: AGENTS.md (реорганізація документації, 04.08.2026). Секції перенесені вербатім.

## 19.12.2026

- **Web UI: прибрано подвійний рядок вікнових кнопок («вікно у вікні»), Ctrl+A/Ctrl+Z повернуто системі, трей-restore ре-спавнить shell, іконка EXE.**
  - **«Вікно у вікні»**: нативний титул Windows (— □ ✕, `web_shell.py frameless=False`) + web-шапка з власними `btnMin`/`btnClose` (index.html:35-36) = два рядки вікнових контролів. Прибрано кнопки зі шапки (`index.html`, `app.js` — `s7Minimize`/`s7CloseWindow` + слухачі; ендпоінти `/api/web/minimize|close` лишено — їх тістить `test_stage7.py:300`). Лишається один нативний рядок, як у будь-якій програмі; шапка = тільки app-кнопки.
  - **Ctrl+A/Ctrl+Z не працювали на ПК**: `main.py:2983-2984` реєстрував `keyboard.add_hotkey(..., suppress=True)` — глобальний хук ковтав комбінації **системно**, поки застосунок живе у трей (додано 25.06/28.07.2026). Фікс: Tk-режим → `root.bind_all("<Control-a>/<Control-z>")` (віконний scope) з гардом текстового поля (`_focus_in_text_field` — нативний Entry select-all); web-режим → `paint.js` шле `KeyA/KeyZ` на `/api/paint/key` (нові гілки в `web_bridge`: `_toggle_select_all` / `ctrl_z_undo`), поза полями `preventDefault`, у полях — нативна поведінка.
  - **Трей без вікна (односторонні двері)**: нативна ✕ → `WM_CLOSE` → вмирає shell-процес → трей; `_web_restore_from_tray` при `hwnd=0` був no-op. Фікс: мертвий `_shell_proc` → `_launch_web_shell()` (перезапуск; живий, але ще не зареєстрував HWND — не чіпаємо, вікно з'явиться саме).
  - **Іконка EXE**: `wot_assistant.spec` — `icon` шукався через `root = dirname(SPECPATH)` = батьківська папка репо → ніколи не знаходився → дефолтна іконка Python. Тепер шлях від `SPEC` (повний шлях до spec, `build_main.py:1187`). `root` свідомо не чіпається — його datas мертві, пробудження включило б deprecated `maps/` у бандл.
  - Верифікація: AST OK (main.py, web_bridge.py, spec) + `node --check` (app.js, paint.js).

- **#1452: завершення — 19 нових танків без збірок згенеровано (ok=19, fail=0), F36-промпт видалено, паритет prompts=builds=1047.**
  - **Черга 19 тегів** (18 нових танків оновлення + Ch74_Waffentrager_15, який мав промпт без збірки):
    жодного немає в `tank_slots_full.json` (клас G183) → прогін слухача з `--wot-path`
    самовідновив слоти з клієнтського XML (+18 записів у `tank_slots_full.json`),
    потім повний цикл промпт → Google AI → `[OK] uploaded`: **`Done: ok=19, fail=0`**.
  - **F36_AMX_AC_Mle1948_FL** (bad tag `_fl`, #1711): промпт видалено з RTDB
    (`PUT null`) і локального `prompts_cache.json` — це було джерелом warning
    `admin_ui.status: Builds (1028) ≠ Prompts (1030)`.
  - **Верифікація**: повний рескан RTDB новим валідатором — **1047/1047 good, bad=0, empty=0**;
    паритет `prompts=1047 = builds=1047` (only_prompt=0, only_build=0) — warning
    `Builds ≠ Prompts` закрито. Канонічні витратники в спот-перевірці
    (A198/Ch74/S42: `consumables_2` = largeRepairKit + largeMedkit + національна рація).
  - Версії RTDB: `builds/version` → 40, `prompts/version` → 250.
  - Дані: `prompts_cache.json` −F36 +19 нових (усі `WOT Tank:`), `tank_slots_full.json` +642 рядки.
  - Слухач відпрацював чисто (вийшов сам, copy-Chrome 0, error_reports без нових записів).

## 17.12.2026

- **#1452: двошаровий корінь `crew_bad_format` для A09/A10 — порожній пул `gunner_2` + стрип `[]` у Firebase.**
  - **Корінь 1 (промпт)**: `_role_skill_pools` містить лише базові ролі, а `crew_builds.tanks`
    має окремих членів `gunner_2`/`radioman_2` (34 танки) → рендер секції екіпажу отримував
    порожній пул → `gunner_2 (choose 6): ` без скілів → AI іноді повертав `[]`.
    Фікс: `_base_role()` fallback у `generate_prompt_v2.py:76` (застосування :549/:670/:685).
  - **Корінь 2 (Firebase)**: RTDB стрипає порожні масиви — PUT `["gunner_2", []]` →
    GET `["gunner_2"]` (доведено прямою пробою) → `validate_build_integrity` бачив
    1-елементний запис → `crew_bad_format`, тоді як локальний кеш (той самий `ts`)
    пройшував валідацію — розбіжність локал ≠ RTDB при `[OK] uploaded`.
    Фікс: `_fb_strip_empty()` у `admin_build_generator.py:1050` — перед
    `validate_build_integrity` + `_put_json` + `_save_ai_build_cache` (:1077),
    локал = Firebase.
  - **Гарди клієнта**: розпакування запису екіпажу `len < 2` у
    `stats_ai.py:2464` (`_compute_crew_slots`) та `ai_engine.py:390/:487`
    (validate crew + `_most_common`) — раніше `["gunner_2"]` крав би SETUP view.
  - **Реген промптів**: 82 теги (черга 55 ∪ 34 з `_N`-ролями) повністю перегенеровано
    поточним кодом: `prompts_cache.json` 82 записи + RTDB `prompts/tanks/*` 82/82 PUT,
    `prompts/version` 175 → 176. A09 кешований промпт: `gunner_2` = 12 скілів.
  - Верифікація: AST ×4; ізольований пробник поза репо **11/11 PASS**
    (пули A09/G184/R45, strip-поведінка == Firebase-проба, validate на стрипнутому
    записі → `crew_bad_format`, валідний запис проходить, клієнтський гард).

## 16.12.2026

- **#1452: заголовок промпта `WOT Tank:` (ручний тест Google AI Mode).**
  - Ручне тестування показало: запит, що починається `2026 year` / `WOT Tank: Windhund`,
    дає повний `Build Generated:`, тоді як варіант із `Tank:` отримував відмови.
  - `generate_prompt_v2.py`: шаблон заголовка `Tank:` → `WOT Tank:`.
  - Кешовані промпти оновлено **лише для поточної черги**: 35 локально в
    `prompts_cache.json` + G183 (був лише в RTDB) — замінено лише 2-й рядок-заголовок,
    решта тексту байт-в-байт; 35/35 PUT у RTDB `prompts/tanks/*`, `prompts/version` → v63.
    Решта ~980 — поступово при перегенерації (старі збірки мають 30-денний строк дії).
  - Верифікація: AST; `generate_prompt('G184_Windhund')` → `2026 year\nWOT Tank: Windhund`;
    diff 35 локальних записів — лише рядок 2; RTDB-проби G184/G183/A195 — `WOT Tank:`.
- **#1452: self-heal для танків у `tank_db` без запису в `tank_slots_full` (клас G183) + краш слухача на cp1251.**
  - **Self-heal**: `generate_builds` тепер лікує танк, який є в `tank_db.json`, але
    відсутній у `tank_slots_full.json` (раніше self-heal спрацьовував лише коли танка
    не було й у `tank_db`). Живий доказ (15.12, слухач з `--wot-path`):
    `Ch68_PGZ_70` і `Ch71_WZ_219` → `[BUILD] ... self-healed from client` → промпт →
    `[OK] uploaded` (RTDB: `consumables_2` канонічні). У `tank_slots_full.json`
    додано G183_Radkampfwagen + Ch68 + Ch71; у `prompts_cache.json` — 2 промпти.
  - **Краш cp1251**: `print(...)` рядка 1929 у `generate_builds` на імені `Mäuschen`
    (G110_Typ_205) → `UnicodeEncodeError: 'charmap' codec can't encode '\xe4'` —
    перенаправлений stdout у Windows типово cp1251 → виняток обірвав батч на 9/38
    (status=error, черга ціла — merge-фікс спрацював). Фікс:
    `sys.stdout/stderr.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)`
    на старті `__main__` в `admin_build_generator.py` та `admin_app.py`
    (line_buffering → прогрес у лог-файлі видно в реальному часі, а не блоками).
  - Верифікація: AST ×2 + пробник (реальний redirected stdout без PYTHONIOENCODING):
    без фіксу — UnicodeEncodeError, з фіксом — ALL PASS.
- **#1452: crew-перки — назви з клієнтського `.mo` у рантаймі (клас `crew_bad_perk`).**
  - Корінь `integrity_fail: bad crew perk names` (9 тегів: G112_KanonenJagdPanzer,
    G119_Panzer58, G147_Kunze_Panzer, G91_Pro_Ag_A, It38_Donnola, G16_PzVIB_Tiger_II,
    G187_Taschenratte, G22_Sturmpanzer_II, Pl44_Kolczatka): AI відповідав **реальними**
    назвами з клієнта (`Situational Awareness` / `Controlled Impact` / `Sound Detection`),
    а хардкод `PERK_NAME_MAP` мав застарілі (`Relayer`, `Ramming Master`,
    `Enemy Shot Predictor`) → `parse_build` не мапив у id → сира назва в збірці →
    та сама застаріла мапа відхиляла її в валідаторі.
  - Фікс (B): назви перків у рантаймі з клієнтського `localization/en/crew_perks.json`
    (id→display) для **обох** споживачів: рендеру пулів у промпті (`generate_prompt_v2`)
    та валідного набору валідатора (`admin_build_generator.validate_build_integrity`
    + `_EN_CREW_TO_ICON` у `_fill_all_builds`); `PERK_NAME_MAP` — лише фолбек.
    Дотримано #2240: джерело — файл клієнта, не хардкод.
  - Промпти оновлено масово (замість «поступово»): локально 982 → **усі 1018 =
    `WOT Tank:`**; RTDB **993/993** (запис лише через admin-токен — API-key PUT
    дає `401 Permission denied`), `prompts/version` → **115**; дорогою виправлено
    баг першої спроби — подвійне двокрапка `WOT Tank:: T1` (зсув `[4:]` → `[5:]`).
  - Верифікація: AST ×3 + ізольований пробник **21/21 PASS** (пули, parse, валідатор,
    друки відхиляються, реальний дамп Pl44 проходить) + **живий прогін слухача:
    9/9 `[OK] uploaded`, fail=0**, `builds/version` → 38, 0 integrity-фейлів в
    `error_reports`; локальні промпти всіх 9 = `WOT Tank:` (локально + RTDB).

## 15.12.2026

- **#1452: аудит каналів сповіщень — «скандал G183» (відсутній промпт не дійшов ніде).**
  Аудит показав: `no_prompt` для G183_Radkampfwagen дав **0 записів** у RTDB
  `error_reports` із 286 вибраних (Ch68/Ch71 — є, G183 — ні). Корінь:
  `generate_builds` репортив лише **перші 5 причин** (`list(reasons.items())[:5]`)
  через мовчазний `except: pass` — G183 був 6-м у черзі → проковтнутий; навіть у
  `pending summary` потрапив лише в «+N more». Headless-слухач (`--listen`) узагалі
  не мав жодного видимого каналу, крім консолі (admin_app balloon працює лише при
  генерації з GUI). Фікси в `admin_build_generator.py`:
  - **Повний звіт причин**: усі `reasons` (крім summary) йдуть у `error_reports`
    з `context=тег`; лише для патологічного force-all (>100) — один агрегований
    хвостовий запис; `except: pass` замінено на логування; summary — перші 10 + лічильник.
  - **Причина `no_prompt` з коренем**: ловиться відповідь `generate_prompt` —
    `"Tank X not found"` → `no tank_slots_full entry (self-heal needs --wot-path)`,
    виняток → `raised <Type>: <msg>`; етап промпту в try (один битий танк не вбиває батч).
  - **Guard `--wot-path`**: старт слухача без нього → console WARNING +
    `report_fallback(admin_listen/wot_path)` (13.12 я сам наступив на цю пастку:
    мовчазний `None` → self-heal вимкнено → `no_prompt` без пояснення).
  - **`listen_mode` except батчу** → тепер і `report_fallback`, а не лише status+traceback.
  - **`admin_app` AUTO-PROMPT**: гілка `else` (промпт не створився) раніше була
    повністю мовчазною → тепер `_log` + `report_fallback(admin_auto_prompt)`.
  - **Headless-балон**: при `status=error` слухач показує pure-ctypes балон
    (`tray_watcher._show_balloon`, конвенція заголовка "SM WoT Assistant") —
    канал існує навіть без запущеної адмінки; живий тест-балон ✓.
  Верифікація: AST обох файлів + ізольований пробник **16/16 PASS** (реальний
  G183-шлях → причина з коренем + report з тегом; 12 танків → 12 записів замість 5
  старого cap; exception → `raised RuntimeError`; статичні перевірки 4 фіксів;
  імпорт `_show_balloon`). Свідомо НЕ відстежується (документовано): `_put_json`
  без admin-кредів (print-only), клієнт «збірка з'явиться при синк» (кінцевий
  користувач бездіє), legacy `_fill_all_builds.py`.

## 13.12.2026

- **#1452: фікси пайплайну генерації збірок + клас «wipe queue» + детекція відмов Google.**
  `admin_build_generator.py`:
  - **`_queue_union()`** — усі 4 записи `pending_updates/builds.queue` (daily sweep,
    integrity cleanup, scripts.pkg scan, WG API trigger) тепер об'єднують чергу замість
    повної заміни вузла; `_update_pending_status` merge-а наявний `queue` замість
    replace (раніше будь-який progress-запис стирав чергу → паралельний слухач
    тлумачив відсутність як force → 36 циклів force-all, інцидент 11.12.2026;
    ретрай-черга 37 тегів зникла 12.12 через sweep). Display-вузол
    `pending_updates/queue` (сайт) не чіпається.
  - **Lock-файл слухача** `USER_DATA_DIR/build_listener.lock` (PID власника) +
    захист від PID-recycling: `_pid_is_our_listener()` (QueryFullProcessImageNameW →
    python.exe/pythonw.exe/admin_build_generator) — 13.12 stale pid від доушеного
    процесу переробився на jusched.exe і блокував легітимний старт.
  - **Валідація `validate_build_integrity`**: crew-перевірка приймає нормалізовані
    КЛЮЧІ `EN_CREW_TO_ICON` (дзеркало клієнтського `EN_CREW_TO_ICON.get` — раніше
    false-positive ~469/1028 збірок на голих назвах типу `sixthsense`);
    `consumables_1/2` перевіряються через `_AI_CONS_TO_ICON` + наявність іконки
    (клас `bad_consumable`: плейсхолдери `[item1]`, `ration_uk`, display-назви);
    `field_mods` вимагається лише для tier 6–10 (промпт не питає їх для tier ≥11 →
    танк 11 рівня ніколи не проходив).
  - **`_submit_to_ai` (гонка 30с → 60с)**: body-fallback повертав тіло за
    фіксованими 30с при `SELENIUM_TIMEOUT=60` (селектори контейнерів мертві) —
    відповіді довші за 30с зрізались посеред генерації → 35/37 `ai_parse_fail`
    13.12. Тепер: детекція відмови (`_is_ai_refusal`, маркери en/uk) → миттєвий
    fail-fast, інакше повне вікно таймауту, по таймауту — останнє тіло (а не `None`).
  - **`_dump_ai_failure()`** — сире тіло відповіді при parse-fail у
    `%TEMP%/sm_wot_ai_fail_dumps` (останні 20 файлів): перший живий дамп
    (R106_KV85) показав рядок відмови Google «Схоже, за цим пошуковим запитом
    немає відповіді» — доказ, що відмови Google-side, а не парсера.
  - **Chrome-бабл #1650**: `--disable-session-crashed-bubble` (не існує в Chromium,
    мовчки ігнорився) → `--hide-crash-restore-bubble` (реальний свіч);
    нормалізація `profile.exit_type` (вкладений шлях — top-level `data.get("exit_type")`
    ніколи не збігався → обидва поясу були мертві) викликається з
    `_copy_chrome_profile` (усі 3 шляхи копіювання) в обох застосунках.
  `generate_prompt_v2.py`: перк-політика list/dict-tolerant (`.get(str(tier))` на
  list кидав AttributeError → гинув будь-який некешований промпт); з шаблону
  прибрано суфікс ` (include nation ration)` (AI копіював його в відповідь verbatim).
  `_fill_all_builds.py`: `ci()` strip суфікса + мапа display-назв раціонів
  («Coffee with Cinnamon» → `ration_sweden`) з того самого джерела `NATION_RATIONS`.
  `admin_app.py`: той самий фікс `profile.exit_type` + реальний свіч бабла.
  **Результати регену**: 44 танки з битими consumables → черга 37 (Ch68/Ch71 —
  дата-пробіли, немає в `tank_slots_full`) → перший прогін 1/37 (Google AI Mode
  відмовляє анонімним сесіям після ~150 запитів 10-11.12 — rate-limit IP);
  живий тест-детект відмови за ~5с ✓. G183_Radkampfwagen відсутній у
  `tank_slots_full.json` (G184 є) → `no_prompt` — прогалина даних, з черги
  виключається. Діагностика Google: закрити Chrome користувача (cookies
  locked → не копіюються) або повторити після охолодження; правило «>3 хв без
  результату → планування/пошук помилки» (користувач, 13.12).

## 10.12.2026

- **Етап 9 — реліз web-редактора v2.1.1 Beta (web-режим за замовчуванням у релізі).**
  Передбілд: повний ланцюг гейтів на `8d07d22` — Stage 8 43/0, 7 56/0, 6 109/0,
  5d 49/0, 5c 41/0/1SKIP, 5b 53/0, 5a 68/0, 4b 112/0 (перший прогін — відомий
  транзієнт м'ютекса, перезапуск чистий), Gate 2 65/65 (D3), 4a ALL PASS,
  coords 14/14; NUL-скан критичних JSON CLEAN (#2261).
  Правки артефактів (`81acd07`): `build.py:verify_release_artifacts` → WebShell
  у expected (битий shell більше не пройшов би аудит); `installer.nsi` → прихований
  taskkill дерева «SM WoT Assistant*» (крім `*Admin*`) перед `File /r` — запущена
  програма не блокує перезапис onedir.
  **v2.1.0 відкликано**: смоук frozen-збірки виявив, що Quit лишав вікно WebShell
  на ~30-50с — `proc.terminate()` вбивав лише onefile-parent, дитина-процес з
  вікном жила до watchdog (~30с). Фікс (`bcae4e7`): `_terminate_web_shell` →
  `taskkill /PID <pid> /T /F` (дерево процесів). Реліз v2.1.0 видалено з GitHub
  (тег лишився), RTDB `versions/2_1_0` → null, dist-артефакти v2.1.0 видалено.
  **v2.1.1 Beta**: білд + 5-фазний аудит PASSED (GitHub release, RTDB publish
  HTTP 200, latest pointer, News); frozen-смоук: bridge 200, 43 схеми з AppData,
  рендер ✓, Quit → main + shell (parent+child) + webview вбиті за 2.2с.
  `firebase deploy --only hosting` (#2242). Release Cleanup (#1497): GitHub → 5
  (видалено ≤1.0.80), dist → 5 (+Admin), RTDB `versions/` → 5 + latest
  (latest → 2.1.1 Beta). Docs: release.md (WebShell/web_ui у складі бандлу),
  ARCHITECTURE (build_web_shell у build entry).

## 09.12.2026

- **Етап 8 web-UI: веб за замовчуванням, web_shell.exe, одне вікно.**
  `main.py`: запуск без флагів = web-режим (одне видиме вікно; Tk-рушій
  лишається прихованим); `--tk` = legacy-флаг (dev), `--web` більше не
  потрібен (дефолт). Сплеш у web-режимі не показується — сторінка сама
  показує стан, поки `/api/state` не готовий; важкі стартові перевірки
  стартують одразу після bridge. F10 у web-режимі вимкнено (вікно —
  звичайна Windows-програма: minimize → таскбар); ✕ → трей
  (`TrayIcon`, `_hidden_by_web`), клік по трею → restore shell-вікна;
  бойове hide/show (countdown/end) перемикається на shell-вікно
  (`_battle_hide/show_web_window`, HWND реєструється через
  `/api/web/shell_hwnd`). Вихід — кнопка Quit у налаштуваннях
  (`POST /api/app/quit` → `quit_app`); при виході shell-процес
  завершується (`_terminate_web_shell`). WebView2-рантайм перевіряється
  на старті (`_webview2_available`) — без нього ctypes MessageBox +
  вихід (без Tk-вікна). Новий `web_shell.py` — продакшн-оболонка
  pywebview (нормальне вікно 1200×820, HWND-реєстрація, closed →
  `/api/web/closed`); `build.py:build_web_shell()` — onefile
  `SM_WoT_Assistant_WebShell.exe` (`--collect-all webview`,
  smoke-після білда); `wot_assistant.spec` datas walk `web_ui/**` +
  `copy_data_files()` mirror (web_ui більше не відсутній у бандлі).
  `test_web_bridge.py`: статичний асерт quit_app оновлено під нову
  сигнатуру. **Гейт 8 (`test_stage8.py`): 43 PASS / 0 FAIL / 0 SKIP** —
  повний цикл на копії реальних 43 схем: set_map+scheme_load усіх 43
  (elements >= файл), marker-редагування + scheme_save (персист на
  диск, лічильник +1), export_all → import preview → cancel, D3
  (реальні sha незмінні), git worktree-відкат до тега
  `pre-web-ui-2026-11-13` (import smoke), JS E2E (схема зі списку →
  завантаження → SAVE-модалка → нова схема на сервері).
  Регресії: 7 56/56, 6 109/109, 5d 49/49, 5c 41/0/1 SKIP, 5b 53/53,
  5a 68/68, 4b 112/112, 2 65/65, 4a PASS, coords 14/14.
  Живий тест: дефолтний запуск → shell 1200×820 з рендером SETUP,
  ✕ → трей (bridge живий), Quit → всі процеси чисто; два екземпляри
  підозрювались як конфлікт — виявилось, що `.venv-1` python на цій
  машині лаунчер (портить дочірній system-python; це норма для всіх
  гейтів, не подвійний запуск).

## 08.12.2026

- **Етап 7 веб-UI: налаштування / identity / F1-довідка / group sync / кнопки topbar.**
  Bridge: `GET/POST /api/settings` (+`pick_wot_path`, 5 чекбоксів із
  персистом через наявні HQ-методи), `GET /api/identity` +
  `nick_available` + `POST` (connect/disconnect/register/login/change/
  clear_register — дзеркало Tk-діалогів), `GET /api/help`
  (`help_system.web_help_data` — спільні `app.t`-ключі з Tk-оверлеєм),
  `POST /api/groups/sync_apply|sync_deleted` (core-методи
  `main._apply_group_sync/_apply_group_deleted`, Tk-діалоги переведені на
  них), `POST /api/web/minimize|close` (Win32 через `_find_shell_hwnd`).
  Web-режим: Tk-діалоги синку груп і diamond F1 замінені SSE
  (`groups_sync`/`groups_deleted`/`help`); модалки на `openModal`
  (settings/auth/connect-error/disconnect-confirm/edit/help/sync/deleted),
  F1-оверлей, кнопки gear/min/close/ident. Auto-update і splash свідомо
  відкладено в Етап 8 (рішення користувача). Гейт 7 — **56 PASS / 0 FAIL**;
  регресії: 6 109/109, 5d 49/49, 5c 41/0/1 SKIP, 5b 53/53, 5a 68/68,
  4b 112/112 (один транзієнт mutex → ретрай), 2 65/65, 4a PASS, coords 14/14.

- **SETUP: фільтри в один рядок з роздільниками; рівень без болду;
  рівномірні відступи плитки.**
  `#setupFilters` тепер flex-row (групи tier/class/nation в одному ряду;
  при вузькому вікні — перенос); між групами роздільник
  `.frow + .frow { border-left + padding-left 10px }`. `.troman` без bold
  (normal 21px). Плитка: padding 4→6 (верх/ліво/право рівні), `.tmeta`
  без додаткового падінгу, `align-items: flex-start` + `line-height: 1`
  у гліфа (усі елементи meta притиснуті до верху на однакових 6px);
  танк-бокс 190→186 (бюджет висоти 245.5 ≤ 246), JS Wc 250→246.
  Гейт 6: + «filters one row», «group separator», «roman not bold»,
  «tile padding 6», «meta no extra padding», box 186 → **109 PASS / 0 FAIL**.

- **SETUP-плитки: прапор/tier −20%, відступи meta як зверху.**
  Прапор 52×34 → 42×27, roman 26px → 21px (гліф класу 36px без змін);
  `.tmeta { padding: 0 4px }` — лівий/правий відступ прапора й гліфа
  зрівняно з верхнім (4 tile + 4.5 центрування = 8.5px ≈ 8px). Гейт 6:
  «flag 42px», «meta inset 4px/4px», «roman 21px» → **105 PASS / 0 FAIL**.

- **SETUP: максимальний танк у плитці без обрізання (alpha-bbox), meta ×2.**
  Плитка лишається 260×260: контент 250 (padding 4), meta-рядок 36px
  (прапор 52×34, tier 26px, гліф класу 36px — ×2), напис 1 рядок 14px з
  ellipsis (повна назва у tooltip), бокс зображення **250×190**. Ядро:
  `stats_ai._tile_icon_crop(rel)` — PIL alpha-bbox → частки прозорих полів
  {l,t,r,b}, in-memory кеш; `collect_tiles_json` віддає `crop` у кожному
  item (D2, Tk не зачеплений). JS: img позиціонується absolute так, щоб
  видимий bbox танка вписався в бокс (contain) — танк максимальний
  (видима висота до 190px проти 122–157px, +25–55%), нуль обрізання самого
  танка; без crop (порожня/бита іконка) — cover-фолбек. Гейт 6: +6 асертів
  (crop-частки, бокс 190, квадратність плитки, 1-рядковий напис, прапор ×2,
  icon-in-box) → **103 PASS / 0 FAIL**. Регресії: 5d 49/49, 5c 41/0/1 SKIP,
  5b 53/53, 5a 68/68, 4b 112/112, 2 65/65, 4a PASS, coords 14/14.

- **SETUP: деталка танка замінює плитки на місці (корінь hidden-vs-display) +
  більші плитки + повноцінна сторінка танка.**
  Баг: `#tiles{display:grid}` / `#setupFilters{display:flex}` перебивали
  атрибут `hidden` (UA-стиль слабший за клас) → деталка малювалась ПІД
  плитками популярних танків (скарга користувача). Гейт пропускав, бо
  асертив властивість `.hidden`, а не computed display. Фікс:
  `[hidden]{display:none!important}` (системно закриває клас) + scroll-to-top
  при відкритті деталки. Плитки: сітка 170→215px, іконка 128×64→200×128
  (джерело 380×304), висота 150→196px, назва 13px. Деталка: hero-секція
  (образ ~340px + велика назва/tier/прапор/клас/PREM) + двоколонний макет
  (ТТХ | Екіпірування+Боєкомплект 1/2 з підписами) + Екіпаж | Field mods;
  адаптив до 1 колонки <900px; `loadout_main/alt` з JSON. Дефолт SETUP —
  популярні танки (без змін, як у Tk). Гейт 6 розширено: computed-visibility
  (tiles/filters/search), «деталка на місці» (top<250), hero-image, columns
  → **97 PASS / 0 FAIL**. Регресії: 5d 49/49, 5c 41/0/1 SKIP, 5b 53/53,
  5a 68/68 (після транзієнт-ретраю mutex), 4b 112/112, 2 65/65, 4a PASS,
  coords 14/14.

- **Web-shell: біле вікно після довгого згорнутого стану — фікс (nudge).**
  Інцидент: spike A простояв згорнутим ~3.7 год (сон/мінімізація) → після
  відновлення WebView2 показує біле вікно (PrintWindow 95.3% білого; міст і
  сторінка живі — /api/state 200, WebView2-процеси працюють). Причина:
  Windows-бекенд pywebview НЕ шле `events.restored` (є лише в cocoa/gtk), а
  WebView2 губить поверхню рендеру. Живі заміри: `evaluate_js
  location.reload()` НЕ лікує (композитор лишається білим), а resize-nudge
  на 1px і назад повертає рендер (white 0.953 → 0.002) без втрати стану.
  Фікс: у `shells.py:run_a` — стож-потік (IsIconic-поллінг 500мс, лише
  інтерактивний режим; verify/AUTO гейт-шляхи не зачеплені) на переході
  згорнуто→відновлено робить SetWindowPos-nudge (w+1 → w, 150мс).
  Верифікація: живий E2E minimize(4с)→restore → white 0.002; verify-режим
  спайка 7/8 (hotkeys — відома SendInput/фокус-флейкість, код стожа в
  verify не виконується).

- **Етап 6 веб-UI: SETUP view (плитки танків + фільтри + детальна картка).**
  Ядра `stats_ai` (D2 — логіка в Python, JS рендерить): резолвери
  `_resolve_tank_icon_rel` (6 кандидатів, bare-файл від `extracted_icons/` —
  паритет з Tk-join), `_resolve_flag_rel` (clean_nations → nations fallback,
  повертає forward-slash rel — бекслеш ламав CSS `url()`), `_resolve_tth_icon_rel`
  (`tth/<name>` forward-slash); `_build_tth_rows` (спільне ядро Tk-деталки і
  web, 22+ рядки ТТХ); `_build_setup_data` (tag/name/roman/cls/nation/prem/
  icon/flag + tth_rows + equipment×2 + consumables×2 + ammo + crew + field_mods
  + sections-метки з `.mo`); `_compute_crew_slots`/`_compute_field_mods`
  (widget-free тіла Tk-рендеру екіпажу/модів); `_get_tile_display_name` (спільна
  обрізка назви плитки); `_collect_filtered_items` отримав опціональні параметри
  `(search_q, tier, cls, nation)` (Tk-виклик без аргументів не змінений);
  константи `ROMAN_TIERS`/`NATION_FILTERS`/`CLASS_FILTERS`/`TILE_GLYPH` +
  `collect_filters_json`/`collect_tiles_json`/`collect_tank_detail_json`
  (усі фільтри з `.mo`, без хардкоду). Bridge: `POST /api/view`
  (`show_view` у кореневому потоці, 400 unknown_view),
  `GET /api/setup/tiles` (пошук за tag+назвою, tier 1..11 int, cls/нормалізація,
  `_mo_label`-порожній пошук → empty_msg), `GET /api/setup/tank/<tag>` (повна
  деталка), `/api/icons` розширено на `extrated_icons/` (історичний корінь
  танкових іконок, #2276). UI: `#setupView` (data-view=ai_stats) — пошук
  (Enter → пошук, кнопка), фільтри-кнопки tier (римські) / class (XVM-гліфи
  XVMSymbol) / nation (прапорці через `/api/icons`), плитки (CSS-композит:
  іконка + римський tier + прапор + гліф + назва, прем — золотом, onerror→fallback),
  детальна картка (⌂ назад, плитка, ТТХ-грид, секції Екіпірування/Боєкомплект/
  Екіпаж/Field mods), `activateView` перемикає `.view` по `data-view` + ховає
  `#palette`/`#bottom` у ai_stats (паритет з Tk), vbtn-перемикачі тепер шлють
  `/api/view` через SSE-подію `view`. Гейт: **test_stage6_setup.py 94 PASS /
  0 FAIL / 0 SKIP** (статика AST+node; живий HTTP temp APPDATA: фільтри,
  плитки+тайлові фільтри, повна деталка, icons 200+traversal, view-switch+D3;
  живий JS E2E: фільтри/пошук/порожній стан/клік→деталка→back→перемикання
  видів; Tk-смоук на temp APPDATA з `disable_startup_splash=true` — синхронний
  `setup_ui` замість `after(120)`, реальна `_finish_tank_detail` після
  `active_tank=tag`, JSON-ядра рівні результ-у web). Регресії: 5d 49/49,
  5c 41/0/1 SKIP, 5b 53/53, 5a 68/68, 4b 112/112, 2 65/65, 4a PASS,
  coords 14/14.

- **Етап 5e веб-UI: BASE SCHEMES (make/delete) + GROUPS (create/join/manage) + LINKED.**
  Ядра: `main._scheme_delete_core` — widget-free тіло видалення схеми
  (гвард `base_admin_required` для base не-адміном, `not_found`, cleanup
  `_editing_scheme`/`last_selected_scheme`, admin+base → RTDB delete-потік);
  Tk `_delete_scheme_from_context` загортає ядро; `main._toggle_scheme_base`
  (admin-only + RTDB sync) вже існував — bridge викликає його напряму;
  авто-завантаження base-схем лишилось у Tk-обгортці (ядро без діалогів,
  #2274). Bridge: `GET /api/paint/base_info?drawing_id=` (200 `{found:False}`
  для невідомого, 400 без id, прапорець `admin`), `POST /api/paint/base
  {action: toggle|delete}` (toggle → 403 admin_required; delete через
  `_scheme_delete_core`), `GET/POST /api/groups` (state: active_id/groups/
  token, кеш без мережі; `select` → 404 unknown_group; усі мутації → 403
  register_first без identity), дія `linked_hide` у palette-whitelist,
  `linked` у paint-payload. UI: секція Base (baseInfo + MAKE BASE + DELETE
  з confirm-модалкою; toggle disabled коли не адмін), секція Group
  (Create/Join/Manage-модалки: name+desc, invite-код ≥3, ролі/інвіт/leave),
  `groupSel` change → select, token-кнопка ховається на Public (`btn.hidden`),
  linked-список з hide/show, `refreshBaseInfo`/`loadGroups`.
  Гейт: **test_stage5e.py 68 PASS / 0 FAIL / 0 SKIP** (статика AST+node;
  живий HTTP temp APPDATA: groups-стейт/select/7×403-гварди + base round-trip
  через dummy `admin_settings.json` → admin=True → make → delete; живий JS
  UI E2E: селектор/token/base confirm/create+join валідація/manage/linked;
  D3 sha). Регресії: 5d 49/49, 5c 41/0/1 SKIP, 5b 53/53, 5a 68/68,
  4b 112/112, 2 65/65, 4a PASS, coords 14/14.

## 07.12.2026

- **Етап 5d веб-UI: PUBLISH MAP / PUBLISH ALL (публічна + групова).**
  Ядра `painting_palette`: `build_public_publish` (гварди register/no_map/
  no_drawings; payload з `config.MAP_NAMES_EN`; all_maps-бандл тієї ж схеми,
  що Tk), `publish_public_scope(..., wait=True|False, on_done)` — web чекає
  on_done через threading.Event (30с; on_done викликається з потоку
  publish_drawing напряму → без deadlock), Tk-потік лишається асинхронним;
  `publish_group_scope` — register/officer/group/map/drawings гварди,
  create через `publish_to_group`, upsert через `update_group_scheme` для схем,
  чия мапа вже в групі; `_group_schemes` + `_save_group_schemes_to_cache`
  оновлюються; `mode: created|updated|mixed`. Bridge:
  `GET /api/paint/publish_info` + `POST /api/paint/publish {scope, description}`
  (400 bad_scope/desc_required, 403 register_first ДО мережі; переклад опису
  у Flask-потоці). UI: секція «Publish» у палітрі — модалка з textarea опису
  (обов'язковий; Enter у textarea = перенос рядка), статуси
  `publish: Published!` / мапа помилок (`duplicate description for this map`,
  `only officer can publish`, ...); помилка публікації закриває модалку як Tk,
  порожній опис — ні. `openModal` отримав хук `onButton` (валідація ДО
  закриття; async-кнопки disabled під час дії).
  Гейт: **test_publish_flow.py 49 PASS / 0 FAIL / 0 SKIP** (офлайн-ядра обох
  scope + всі гварди + wait-режими + create/upsert/mixed + network failure;
  живий HTTP publish_info/400/403 + D3; живий UI E2E зі стабами: модалка,
  порожній опис, успіх, duplicate-помилка, scope=all). Регресії: 5c 41/0/1
  SKIP, 5b 53/53, 5a 68/68, 4b 112/112, 2 65/65, 4a PASS, coords 14/14.
  `painter.py` diff = 0 (Stage 4b інваріант).

## 05.12.2026

- **Етап 5c веб-UI: COMMUNITY DOWNLOAD (кнопка COMMUNITY).**
  Ядра: `painting_palette.build_community_items` (public+group merge, поля як
  у Tk-діалозі, `gid__sid`, сортування) та
  `DrawingPalette.apply_download_choice` (replace/add/link); Tk
  `_handle_download_result` викликає ядро. Побічно виправлено латентний баг:
  dict `elements` (all_maps-схеми) згортався в `[]` до перевірки все-мап —
  тепер гілки all_maps працюють. Bridge: `GET /api/community/schemes`
  (метадані без elements) + `POST /api/community/download`
  (replace|add|save_pc; save_pc → `download_file` для браузерного download);
  мережа у Flask-потоці, Tk не блокується. UI: COMMUNITY → широка модалка
  (фільтри map/author/source, список чекбоксів, лічильники) → Download →
  на кожну схему Cancel/Save to PC/Add/Replace.
  Гейт: **test_community_download.py 41 PASS / 0 FAIL / 1 SKIP** (офлайн-ядра
  replace/add/all_maps/link; живий HTTP 404/400+D3; UI E2E на fetch-стабах:
  модалка/фільтри/choice/Add). SKIP = реальний RTDB-download, вузол `schemes`
  зараз порожній. Регресії: 5b 53/53, 5a 68/68, 4b 112/112, 2 65/65,
  4a PASS, coords 14/14.

- **Етап 5b веб-UI: IMPORT / EXPORT схем.**
  Ядра `tactics_manager`: `build_export_current` / `build_export_all`
  (ті самі JSON-структури), `parse_import_unified` (тип single/all_maps,
  лічильники src/dst, помилки формату — без мутацій), `apply_import_unified`
  (replace/merge). Tk-функції export/import переведені на ядра — діалоги,
  тексти й семантика Replace/Merge ідентичні, координати не трансформуються.
  Bridge: `GET /api/tactics/export_current|export_all` (`{filename, data}`),
  `POST /api/tactics/import` (прев'ю → decision replace|merge|cancel;
  застосування = save_drawings+redraw + paint-payload). UI: секція
  «Import / Export» у палітрі (IMPORT JSON → прев'ю-модалка Cancel/Merge/
  Replace; EXPORT CURRENT/ALL → браузерний download через Blob).
  Гейт: **test_tactics_import_export.py 53/53** (API+UI E2E: File через
  DataTransfer → модалка → Merge → +1; експорти ≡ live-стан; replace/merge/
  cancel; mismatch; битий формат; D3). Регресії: 5a 68/68, 4b 112/112,
  2 65/65, 4a PASS, coords 14/14.

- **Етап 5a: UI E2E на реальній сторінці + фікс `loadSchemes(selectName)`.**
  Розширено гейт: крім HTTP-секції, pywebview-shell керує справжньою
  сторінкою (кліки btnSave/btnNew, заповнення модалки, вибір схеми,
  Don't save / Save as, Esc) → **68/68**. Цим тестом знайдено реальний баг
  у закоміченій версії: сигнатура `loadSchemes()` втратила параметр
  `selectName`, а тіло його використовувало → ReferenceError назавжди
  лишав `suppressScheme=true` → зміна схеми в комбобоксі МОВЧКИ
  ігнорувалась. Виправлено: параметр повернуто + `try/finally` навколо
  перебудови списку (виняток більше не заклинить guard). Скрін модалки
  SAVE: `%TEMP%\opencode\stage5a_save_modal.png`. Регресії після фіксу:
  4b 112/112, 2 65/65, 4a PASS, coords 14/14.

- **Етап 5a веб-UI: SAVE / LOAD / NEW схем на topbar (real behavior, не заглушки).**
  Tk-логіка винесена в ядра БЕЗ зміни поведінки: `_validate_scheme_name_desc`
  (обидва поля; ім'я унікальне user-wide крім `exclude_id`; base no-overwrite),
  `_save_scheme_named`, `_new_scheme_named` (нова схема = копія канваса, потім
  clear), `_scheme_load_core(ask_confirm)` з усіма гвардами (autosave за
  `_editing_scheme`/coords-match, base-edit guard). Tk-обгортки викликають ядра —
  поведінка діалогів/`_last_valid_scheme_display` ідентична.
  Bridge: `scheme_defaults` / `scheme_save` / `scheme_new` / `scheme_load`
  (`decision: discard|save_as|cancel`; гвард → `scheme_confirm`), відповіді =
  paint-payload + `scheme_*` (та сама шина applyPaint). HTML: модалка name+desc
  з повторною помилкою, 3-кнопкова load-guard (Cancel/Don't save/Save as),
  btnSave/btnNew/btnLoad + schemeSel; список фільтрується мапа×режим (#1942),
  optgroup My/Downloaded/Base. Гейт: **test_scheme_ops.py 35/35** (temp APPDATA;
  dup-name, guard→discard, guard→save_as, new=copy+clear, лічильники, D3 sha);
  регресії 4b 112/112, 2 65/65, 4a PASS, coords 14/14.

- **Ореол крапок виділення — від реальної «фарби» гліфа (ink-box).**
  Корінь «ореол не змінюється / завеликий»: ореол рахувався від font-size
  (poiBase), а XVM-гліфи займають різну частку em (код 45 — 34%, код 65 —
  ~80%): навколо маленьких іконок коло виглядало величезним (скрін:
  гліф 11px, коло ~80px), а зміни 5→4 були непомітні. Тепер для text/POI
  міряється реальний ink-box через ctx.measureText().actualBoundingBox*`r
  (кеш code+sz) → haloR = ink/2 + 3 (щільне кільце навколо іконки);
  лінії — фіксовані 4px; fallback — старий em-розрахунок. 
  Gate 4a ALL PASS, Gate 4b 112/112.

## 04.12.2026

- **Ореол 4px; відновлено NUL-пошкоджений map_dictionary.json.**
  Ореол: лінії `5 → 4`, іконки `poiBase/2 + 4`. Інцидент класу #2094:
  `extracted_maps/map_dictionary.json` = 4292 NUL-байтів (power-loss під
  час запису) → старт без жодної мапи (Gate 4b упав на `maps[0]`).
  Відновлено з `dist/…v2.0.1/_internal` (95 мап). Корінь закрито:
  `regenerate_map_dictionary` читає старий словник у try/except
  (ValueError/OSError → повна перебудова з arenas.mo) і пише через
  `safe_io.write_json` (atomic tmp→fsync→replace). Gate 4b **112/112**,
  dictionary після регенерації — 95 мап, 0 NUL.

- **Ореол: лінії → 5px, іконки → +5px до гліфа, виправлено ALL.**
  Лінії (marker/arrow/brush): радіус ореолу `6.3 → 5`. POI/text: ореол =
  `poiBase/2 + 5` (тонке кільце на 5px більше за гліф; множник ×0.7
  прибрано — він робив ореол МЕНШИМ за іконку). `drawSelection(sel, R,
  idxHint)` — у select-all елемент передається індексом, тому кільця
  тепер є і при «Виділити все» (раніше ореол лишався 6.3px і ховався під
  гліфом). Ядро 4.5 і світліша обводка краю — без змін. Гейти: Gate 4b
  **112/112**, Gate 4a ALL PASS.

- **Ореол крапок виділення зменшено на 30% (за скріном користувача).**
  Лінії: радіус ореолу `9 → 6.3`; POI/text: `(poiBase/2 + 5) × 0.7`
  (мін. 6.3). Ядро крапки та світліша обводка краю — без змін. Гейти:
  Gate 4b **112/112**, Gate 4a ALL PASS.

- **Крапки виділення для POI-іконок (продовження).** Крапки малюються ПІД
  елементами, а гліф іконки (`poiBase = max(12, trunc(48·R.size/800·obj.scale))`
  px, ~62px при 800px канвасі й scale 1.3) повністю закривав 9px ореол.
  Тепер для text-елементів з POI: ореол = `poiBase/2 + 5` (кільце трохи
  більше за іконку) + світліша обводка краю ореолу `rgba(255,255,255,.35)`;
  ядро крапки без змін. Лінії (marker/arrow/brush) — без змін (тонкі,
  крапки видно й так, як і просив користувач). Select-all — те саме.
  Гейти: Gate 4b **112/112**, Gate 4a ALL PASS.

- **Живий тест: лаг руху елемента + ghost-крапки після видалення.**
  - **Ghost-крапки (корінь):** `paint.js:applyPaint` присвоював `st.sel`
    ПІСЛЯ `g.render()` — відповідь на видалення малювала крапки зі СТАРОГО
    sel, а `null` застосовувався без перемальовки (крапки зникали лише на
    наступному кліку). Фікс: `sel`/`selAll` — ДО рендера + fallback-рендер,
    якщо змінився лише sel.
  - **Лаг руху (корінь):** кожен pointermove під час руху елемента робив
    повний redraw прихованого Tk-канваса (POI-вимірювання) + повний payload
    (24 КБ), а клієнт ставив КОЖЕН drag у серіалізовану чергу → черга росла,
    елемент відставав від курсора. Заміри: p50 **76.5→6.6 мс**, p95
    **120→17.8 мс**, payload **23 775→234 Б**. Фікси: (1) клієнтський
    коалесинг — рівно один drag у польоті, новіші положення замінюють
    очікуюче; (2) сервер віддає slim `moved` (лише переміщені coords + sel;
    клієнт патчить `st.els`, як у epDrag); (3) під час серії web move-drag
    пропускаємо Tk-redraw (`painter._web_skip_redraw`, фінальний — release).
  - **Верифікація:** Gate 4b **112/112** (+4: slim moved delta; JS E2E —
    після Delete `st.sel=null` і `st.handles=0` ОДРАЗУ), Gate 2 65/65,
    Gate 4a ALL PASS, coords 14/14; D3 sha без змін; перф-зонд drag p50
    6.6 мс.

- **Живий тест (вечір): Ctrl+Z товщини, ghost-виділення після видалення.**
  - **Ctrl+Z для товщини (корінь):** `_on_thickness_change` і
    `painter.apply_thickness_to_all` мутували `thickness` БЕЗ undo-запису —
    Ctrl+Z «не працював» для товщини і знімав ПОПЕРЕДНЮ дію (могла зникнути
    намальована лінія; так само поводився сайз при розсинхроненому стані).
    Фікс: `("update", …, {"thickness": старий})` з коалесингом «один запис
    на протягування»; select-all — новий op `("thickness_all", map_id,
    [(idx, старий)…])` + гілка в `ctrl_z_undo`.
  - **Крапки виділення лишалися після видалення/undo (корінь):** `sel` у
    веб-payload будувався ЛИШЕ з `painter._editing_idx`, а «режим
    редагування» — з `palette._edit_obj`; `exit_edit_mode()` починається з
    `if self._edit_obj is None: return` і не чистить індекс → ghost/зміщений
    `_editing_idx` давав крапки на «сусідньому» елементі до наступного кліку.
    Фікс: `sel` валідний лише за identity (`drawings[idx] is palette._edit_obj`
    + `is_in_edit_mode()`); `ctrl_z_undo` примусово ставить `_editing_idx=-1`;
    слайдери пишуть undo лише після identity-перевірки, інакше
    `exit_edit_mode()` без запису в ghost.
  - **Жива верифікація (реальний SendInput Ctrl+Z, 40-byte INPUT, scan-коди):**
    13/13 — size→Ctrl+Z і thickness→Ctrl+Z відновлюють значення; delete
    знімає sel; undo-of-delete повертає елемент і лишає sel=null; хоткей
    живий після всієї серії. Gate 4b **106/106** (+10: thickness single/
    select-all undo, delete/undo-delete sel).

- **Розмір елементів: Ctrl+Z, дефолт 1.3, товщина ліній незалежна від сайзу.**
  - **Ctrl+Z для сайзу (корінь):** `painting_palette._on_size_change` мутував
    `scale` (слайдер) і `painter.apply_scale_to_all` (select-all) БЕЗ запису
    в undo-стек — Ctrl+↑/↓ мав запис, тому клавіші працювали, слайдер — ні.
    Фікс: `("update", …, {"scale": старий})` з коалесингом «один запис на
    протягування» (перевірка верхівки стека); select-all — новий op
    `("scale_all", map_id, [(idx, старий)…])` + гілка в `ctrl_z_undo`.
  - **Сайз ≠ товщина:** у трьох рендерерах (`painter._render_elements`,
    `mapview.js:buildDisplayList`, AS3 `SmTacticsOverlay.drawElement`)
    `lw = thickness × sc` (без `obj.scale`). Сайз масштабує «мальовані
    елементи» (коло marker, шрифти підписів, POI-значки), товщина ліній —
    лише `thickness`; даші й наконечники стрілок похідні від `lw` (#2020).
  - **Дефолтний розмір 1.3:** fallback у палітрі + одноразова міграція
    `_size_default_13` у `main.py` (старий дефолт 1.0 → 1.3 через
    `app.save_settings`; свідомо вибрані інші значення не чіпаються).
  - **Дані:** усі елементи на всіх схемах → `scale=1.3` (2804 у
    `map_drawings.json` + `saved_schemes.json`, 2803 у `base_schemes.json`)
    + push 43 base-схем у RTDB (`publish_base_scheme`, admin token) —
    бекапи `*.bak_pre_scale13`, RTDB-дамп у AppData; скрипт
    `migrate_icons_scale_13.py` (one-shot, заархівовано в `_archive/scripts/`).
  - **Верифікація:** Gate 4b **96/96** (+4: size-undo одного елемента і
    select-all), Gate 4a (+синтетика `scale=1.3`: py≡js, `lw=4` без
    множення на сайз, коло marker r=15), Gate 2 65/65, coords 14/14;
    D3 sha без змін.

- **Web UI Етап 4b — ітерація 2 (живий тест 3): select-all, крапки під елементами, перетягування точки.**
  - **«Виділити все» (корінь «не працює»):** серверний стан перемикався і
    товщина/розмір/видалення по всіх елементах працювали, але у вебі був
    ВІДСУТНІЙ будь-який візуал select-all (Tk малював жовті рамки), а кнопка
    ALL — `.mini` без CSS-стану `.on`. Фікс: `st.selAll` з payload;
    `mapview.drawSelection` малює біло-сірі крапки на всіх елементах; ALL
    перенесено в сітку інструментів (`.tbtn` → підсвічується `.tbtn.on`).
  - **Крапки виділення — ПІД елементами, біло-сірі без кольорів** (запит
    користувача): шар виділення малюється перед шаром елементів; стиль —
    ядро `#f2f2f2`, кільце `#8f8f8f`, білий ореол `.16` (замість бурштину).
  - **Інструменти: 5 у ряд** (4 ряди × 5); ALL — остання клітинка 4-го ряду
    (id `btnAll` збережено); app.js generic-обробник більше не чіпає кнопки
    без `data-tool`.
  - **Перетягування ОДНІЄЇ опорної точки (Phase 3):** payload `sel` несе `i`
    (індекс у visible-списку); `mapview` рахує `st.handles`; `paint.js` при
    select/без інструмента ловить прес ≤9px від крапки → `epDrag` (press не
    шлеться): локальний рух однієї точки без мережі, commit одним `ep_up` на
    pointerup (Esc/pointercancel → локальний відкат). Сервер
    (`_apply_endpoint`): ціль `_editing_idx`, web→Tk→image-фракція, undo-запис
    наявного формату `("move", ...)` (Ctrl+Z повертає обидві координати),
    `norm:"img"`, debounced save. `painter.py`/`painting_palette.py` diff=0.
  - **Верифікація:** **Gate 4b 92/92** (+18: select-all toggle+товщина, ep
    marker/brush — інші точки байт-у-байт, undo точний, JS E2E drag крапки),
    Gate 2 65/65, Gate 4a ALL PASS, coords 14/14, D3 sha без змін.

## 03.12.2026

- **Web UI Етап 4b — живий тест 3: Ctrl+Z (SSE), drag-прев'ю, маркер виділення.**
  - **Ctrl+Z (корінь):** серверний undo працював (доведено 77→76), але браузер
    не оновлювався: `web_bridge.broadcast()` віддавав кадр `data: {"event":...}`
    **без рядка `event:`** → EventSource доставляв його як тип `message`, тож
    `addEventListener("paint"/"view"/"battle_*")` не спрацьовував НІКОЛИ (та
    сама хвороба вбивала view/battle-події та «bridge: connected»). Фікс —
    стандартний SSE-кадр `event: <name>` + `data: <голий payload>`
    (`broadcast` + hello у `/events`); Gate 2 `_sse_next` читає назву з
    `event:`-рядка.
  - **Drag-прев'ю (корінь «ставиться точка, лінія — аж на release»):**
    `_paint_preview` читав `canvas.coords("temp_line")`, але для
    marker/arrow/brush `temp_item` — це ТЕГ багатьох пунктирних сегментів;
    Tk `coords(tag)` віддає лише ПЕРШИЙ сегмент. Фікс — прев'ю зі СТАНУ
    painter: marker/arrow = `start_x/start_y` + остання drag-точка
    (`Bridge._last_drag_tk`), brush = вся `_brush_points`. `painter.py`
    diff=0 (інваріант Stage 4b).
  - **Рух елемента під drag:** при `move_drag_active` drag-відповідь тепер
    повний payload — елемент слідує за курсором ще до release.
  - **Маркер виділення (замість рамки — «щось більш елегантне»):** payload
    несе `sel` {type, coords} виділеного елемента (`_editing_idx` +
    identity-перевірка проти `collect_visible`); `mapview.js:drawSelection()`
    малює точки-маніпулятори (біле ядро + бурштинове кільце + м'яке світло):
    marker/arrow — обидва кінці, brush — перша/остання, text — одна точка;
    Escape → `sel=null`.
  - **Верифікація:** **Gate 4b 74/74** (+13 нових: SSE-wire офлайн, live SSE
    `event: paint` на undo, повна лінія прев'ю marker+brush, `sel`/Escape),
    **Gate 2 65/65**, Gate 4a ALL PASS, coords 14/14; D3 sha без змін.

## 01.12.2026

- **Web UI живий тест 2: release-lag ~900мс (корінь затримки) + баг idx=0 right-click.**
  - **Корінь затримки «малює з великою затримкою»:** кожен `on_release` і `undo`
    робив **2 синхронні atomic-записи** на головному потоці: `map_drawings.json`
    (1.8МБ, ~230мс) + `saved_schemes.json` (1.5МБ, ~230мс) + redraw ≈ **700–900мс**;
    `opQueue` моста блокувався → наступний клік чекав за собою. Drag сам по собі
    швидкий (p50 15мс) — «велика затримка» = саме release-ланцюг.
  - **Фікс B (deferred save):** у `web_bridge._install_web_mode` інстанс-патч
    `painter.save_drawings`/`_autosave_active_scheme` → `after(250)`-коалесція
    (dirty-flag; без dirty — no-op). Синхронний `flush_paint_saves()` на
    quit / зміну мапи / бій (мод читає JSON з диска — memory #2205).
    `painter.py` diff=0 (інваріант Stage 4b).
  - **Фікс A (idx=0):** `int(value or -1)` конвертував `value=0` → `-1` —
    right-click Edit/Delete на **першому** елементі ніколи не спрацьовував.
    Тепер явний `try: int(value) except: -1`.
  - **Також:** `tasklist` + `PYTHONUTF8=1` → `UnicodeDecodeError` у reader-потоці
    → `stdout=None` → крах `_ensure_tray_watcher_running` (байти декодуються
    вручну з `errors="replace"`).
  - **Gate 2 D3 інцидент:** перший прогін дав saved_schemes FAIL — причина
    безумовний `_orig_auto()` на quit навіть без pending (autosave міняв файл);
    плюс живі проби забруднили дані до 2808/2807. Відновлено з
    `.bak_pre_web` (43/2803), dirty-flag фікс → **Gate 2 65/65**.
  - **Верифікація:** Gate 2 **65/65**, Gate 4b **61/61**, Gate 4a ALL PASS,
    coords 14/14; живий ключ-проб: V/Del/Esc/rclick ✓ (SendInput 40-byte INPUT
    з shells.py — 32-byte відхилявся, хибні негативи).

## 24.11.2026

- **Web UI живий тест: фікси затримки малювання + зсуву координат + оновлення мап після зміни режиму.**
  - **B-1 (зсув «малює в іншому місці» — корінь):** клік іде з web stage (CSS px),
    а `painter._img_rect()` нормалізує через `app._map_img_rect` — letterbox
    **Tk**-канваса; JS рендерить через `imageRect` web-стаду. Різні розміри →
    елемент лягав не туди (демонстрація: 17.1% зсув фракції на 900×700 web vs
    1160×800 Tk). Фікс — конвертація **на межі мосту** у `web_bridge.py`:
    `_web_letterbox`/`_tk_letterbox`/`_web_to_tk`/`_tk_to_web` (та сама формула
    `imageRect`, border=20·sc); input web→Tk перед `_FakeEvent`, preview
    Tk→web у `_paint_preview`. `painter.py`/`mapview.js` — без правок (D2);
    roundtrip-ідентичність ×6 точок, center→center.
  - **A1 (затримка ~64мс):** `main.py:process_queue` `after(50)` → `after(5)` —
    кожен `run_on_main` чекав до 50мс просто на злив черги. Виміряно:
    `GET /api/state` **p50 33.6ms** (було 64ms).
  - **A2 (подвійний applyPaint):** прибрано `_broadcast_paint` з 4 HTTP
    paint-хендлерів (`event|key|palette` + resize) — кожна подія робила
    2× rebuild+render (HTTP-відповідь + SSE). Server-initiated (undo /
    select-all / бойовий синк) лишається в `_emit_paint`.
  - **A3 (важкий payload drag):** drag відповідає slim `{preview, last_seq,
    map_id, mode}` (елементи/palette під drag не змінюються); `applyPaint`
    має гілку partial — тільки preview+render.
  - **C1 (решта не працює — фільтр мап):** `/api/maps` завантажувався лише при
    старті сторінки → після зміни battle-mode web-комбо лишалось зі старим
    списком. `refreshMapSel()` після вдалої `battle_mode`-зміни: перезавантаження
    зі збереженням поточного вибору; якщо мапа випала з фільтра — перехід на
    першу + `change`-диспатч (set_map + loadMap + loadSchemes).
  - **C2:** `postJSON` тепер `console.error` при HTTP≠200 / fetch-fail
    (раніше мовчки → null — 503/таймаут були невидимі).
  - **Верифікація:** B-1 unit ALL PASS (roundtrip, center, 17.1% delta
    демонстрація); **Gate 2 65/65, Gate 4b 61/61, Gate 4a ALL PASS,
    test_scheme_coords 14/14**; D3: `map_drawings` sha ідентичний
    (03f7e6ab…), `saved_schemes` deep-identical (43/2803). Гейти
    запускались **послідовно** (паралельний прогін дав хибний FAIL через
    конфлікт мутексу).

## 20.11.2026

- **Web UI міграція, Етап 4b: event-shim (pointer/keys/palette → painter.py) — Гейт 4b 61/61 PASS.**
  - **Архітектура (жодної зміни бойової логіки):** палітра-«логічний хост» у Tk
    схована в off-screen (`geometry(-32000,-32000)` → `state()=='normal'` → усі
    `palette.state()`-гейти проходять; `painter.py`/`painting_palette.py` — диф 0);
    proxy-канва (`winfo_width/height` → логічний розмір web, `POST /api/paint/resize`);
    ендпоінти `POST /api/paint/event|key|palette|resize` через `run_on_main` з
    єдиним payload `{elements, palette, preview, last_seq}` (HTTP ≡ SSE → один
    `applyPaint` у JS).
  - **`web_ui/js/paint.js` (новий):** pointerdown/move/up (rAF-агрегація,
    `opQueue`-сереалізація, capture), keys через `e.code` (#1671), контекстне
    меню Edit/Delete (HTML-confirm замість `dark_confirmbox`), палітра-віджети
    → методи прихованої палітри. Ctrl+Z/Ctrl+A не перехоплюються — глобальні
    `keyboard`-гарячі клавіші вже активні (без подвійного undo). glue mapview.js:
    відкриті `st/render/loadMap` + preview-шар.
  - **Реальні баги, знайдені гейтом і виправлені:** (1) seq/idempotency — нова
    вкладка стартує з 0 → усі події падали в duplicate → сервер віддає
    `last_seq` у payload, клієнт адаптує; (2) `seq += 1` рахувався на виклику,
    а не в черзі — drag/release після adoption надсилали застаріле значення →
    перенесено в enqueue-замикання; (3) обмеження Tk-диспетчинга (не продукт):
    `event_generate -state 4` живе лише в pristine-віконці, motion взагалі
    перевизначає `-state` (приходить 0x100) — ctrl+move у гарнесі через
    pristine + state=260, прод-шлях FakeEvent покритий повністю; (4) pywebview
    `evaluate_js` не чекає Promise і забороняє top-level `return` → kick+poll.
  - **`test_paint_events.py` (Гейт 4b): 61/61 PASS** — статика (paint.js без
    дубльованої геометрії), паритет Tk event_generate vs FakeEvent (6 кроків
    marker/arrow/brush/text/undo/delete ×2 deep-equal + pristine ctrl+move ×2 +
    delta exact), live HTTP 15/15 (тимчасовий APPDATA), live JS E2E (shell A:
    click → tool → pointer-події → створення на сервері). Регресії: **Gate 2
    65/65, Gate 4a ALL PASS, test_scheme_coords 14/14**; D3 sha без змін,
    прибирання #2146 — без сиріт (msedgewebview2/порт 8789/dev_pid чисті;
    `public/locale/uk.json` відкочено — побічний експорт запуску, не частина
    зміни).

## 19.11.2026

- **Web UI міграція, Етап 4a: рендер мапи + сітки + елементів (read-only) — Гейт 4a ALL PASS.**
  - **`web_ui/js/mapview.js` (новий):** вертає порт render-ланцюжка з Python —
    `imageRect` (letterbox, border=20·sc, центрування cw>ch), `gridPrims`
    (рамка #333333, сітка #777777, Arial 9, A–K без J), `basesPrims` (XVMSymbol
    0x73/0x44, rightmost-кут 180°, assault2-fallback, mode-mapping ≡ Python),
    `buildDisplayList` (coords→px, dash 2.6/1.5·lw, arrowshape (16,20,6)·k,
    scale 0.3–3.0). Дані — `/api/map_image` + `/api/map_data` +
    `/api/paint/display_list`; pointer-подій немає (event-shim = 4b).
  - **Фікс:** `/api/map_data` віддає entry без обгортки (`jsonify(entry)`) —
    glue робив `js[id]` → null → сітки не було; симптом на live-знімку (мапа+73
    елементи є, сітки немає), корінь у формі відповіді (mapview.js: `st.data = js`).
  - **`test_render_parity.py` (Гейт 4a): ALL PASS** — референс: реальні
    `MapRenderer.draw_grid/draw_arena_bases` + `_render_elements` на
    RecordingCanvas vs headless Chromium: елементи 2803 × 3 геометрії
    (18590/21563/23775 примітивів py≡js), units (dashRuns ×4, arrowShape
    lw1..12), map-layer ×9 (2 мапи × 2 режими × 3 геометрії, grid 66/66,
    bases 4/0/2). D3: `map_drawings.json` mtime 27.10.2026 — без змін;
    прибирання #2146 — без сиріт.
  - Live-візуал: мапа Берлін + сітка + бази + 73 елементи поруч із Tk-вікном.

## 15.11.2026

- **Web UI міграція: гейт 1 закрито — D1 = A (pywebview 6.1 + WebView2).**
  - Користувач бачив вікно оболонки A вживу, структуру макета схвалює («все ок»);
    B(+strip) залишається резервним варіантом, C — відкинуто структурно.
  - Об'єктивна проба клавіатури/FPS переведена в авто-режим: 8/8 PASS у всіх режимах
    (коміт f75aed5) — раніше hotkeys падали тільки через відсутність консолі для y/n.
  - Зауваження до макета (іконки текстові, поле мапи — чорне з фігурами) — очікувані:
    на Етапі 1 це навмисний мок, справжні візуали на Етапах 3 (розмітка) і 4 (карта).

- **Web UI міграція, Етап 2: міст program ↔ web (bridge) — ВИКОНАНО, гейт 63/63 PASS.**
  - **`web_bridge.py` (новий):** Flask на `127.0.0.1:8789`, вмикається ТІЛЬКИ флагом `--web`
    (`main.py:__main__`, порт `--web-port=N`); tkinter лишається активним; read-only API:
    `/api/state`, `/api/maps`, `/api/map_image/<id>`, `/api/map_data/<id>`, `/api/schemes`,
    `/api/paint/display_list`, `/api/icons/**`, `/api/font/*` + SSE `/events`.
    Імпорт модуля — stdlib+config (Flask/project — лениво), Tk-стан через
    `app.safe_execute` (thread_queue, #2005), `emit()` thread-safe no-op без мосту,
    `stop()` — перший рядок `quit_app()`. Трас-гварди шляхів (реалів / encoded `..` /
    абсолютні) повертають 404; шрифти — whitelist.
  - **Гачки подій:** `ui_manager.show_view` → `emit("view")`; бойові колбеки `main.py` →
    `emit("battle_start"/"battle_countdown"/"battle_end")`.
  - **Екстракції-вербати (одне джерело правди для мосту і UI):**
    `map_manager.build_map_list(ui_mode)` (датапарт `load_map_list` без віджетів),
    `painter.collect_visible(map_id)` (фільтр видимості з `redraw()`: local + group read-only).
  - **Відхилення від плану (зафіксовано): SSE + HTTP замість WebSocket** — ws-бібліотеки
    немає в `.venv-1`, а спайк Етапу 1 виміряв HTTP round-trip 0.47 мс / 58.3 fps;
    `EventSource` нативний.
  - **Гейт 2 (`test_web_bridge.py`, новий): 63/63 PASS** — ast+19 статичних асертів гачків;
    базлайн лічильників; изольований SSE (hello, emit-доставка, state на fake-app, відмова
    повторного start, звільнення порту); живий запуск `python -u main.py --web` з перевіркою
    усіх ендпоінтів (API схем ≡ прямий read файлу, display_list ≡ raw-фільтр, PNG/TTF magic,
    traversal/absolute 404); kill дерева за точним тайтлом + очищення `dev_pid.txt` (#2145).
  - **D3 витримано:** `map_drawings.json` sha256 ідентичний до/після прогону;
    `saved_schemes.json` elements deep-identical (старт двічі перезаписує файл через
    bundle+RTDB merge, `main.py:414 changed=True` безумовно — вміст ідентичний);
    git-статус без нових забруднень. Смоук координат: `test_scheme_coords.py` 14/14 PASS.
  - **Контракт coords (перевірено з даних):** text = `[x,y]` (2 числа), arrow/marker = 4,
    brush = парний полілайн ≥8; усі 2803 елементи `norm:"img"`, `noCoords=0`.

## 14.11.2026

- **Web UI, Етап 1: verify-режим спайку оболонки (`shells.py a verify`) — гейт-пункти без людини.**
  - A pywebview: **усі 8 PASS**, клавіші доходять до сторінки як `['KeyV','Delete','Escape']`,
    **FPS у реальній оболонці rt 56.4 / p95 7.8 мс / setup 71.5 мс → VIABLE** (headless було 58.3/4.3).
  - Три технічні факти, знайдені автоматизацією: `SendInput` вимагає `sizeof(INPUT)==40` на x64
    (юніон без `MOUSEINPUT` → 32 байти → error 87, `sent=0`); `wScan=0` → Chromium будує порожній
    `e.code` і падає на layout-залежний `e.key` (V приходило як `'м'`) — фікс: явний `MapVirtualKeyW`;
    `VK_DELETE` (скан 0x53) = `NumpadDecimal` без `KEYEVENTF_EXTENDEDKEY`.
  - Проба клавіатури у `static/index.html` пише `e.code` (фізична клавіша, #1671), не `e.key`.
  - Запит відповіді від людини тепер неблокуючий (daemon-потік + таймаут + `isatty`), тож
    відкриття вікна через detached `Start-Process` більше не зависає.


## 13.11.2026

- **Web UI міграція, Етап 1 (спайк оболонки + доказ D2): виконано, код — `web_ui/spike/`.**
  - **D2-дельта-протокол заміряний і підтверджений:** реальний браузер (headless Chrome, `page_test.py`,
    300 елементів): LOCAL 51.7 fps · **ROUND-TRIP (D2-дельта) 58.3 fps / avg 3.42 мс / p95 4.3 мс** ·
    NAIVE (повна сцена за кадр) 15.6 fps / p95 56.5 мс. Одноразовий сетап дельти 59 мс. Висновок: Python
    лишається джерелом правди за умови шарового рендеру (статичний шар + дельта); наївний шлях відкинуто.
  - **Серверні заміри (`measure_latency.py`):** наїв — 36 мс p50 при 300 ел., 176 мс при 1500 (p95 204);
    дельта — **0.61 мс p50 / 0.99 мс p95 незалежно від кількості елементів**, відповідь 120–3700 Б;
    статичний повний шар 65 ел. = 7.36 мс (одноразово). Тест процедурний (без прив'язки до однієї мапи):
    синтетична сцена N елементів × 40 рухів, рахуються руки зміни адреси `idx,u,v`.
  - **Оболонки A/B/C (`shells.py`, автоматизована частина чек-листу):** A pywebview 6.1 — **усі PASS ×3
    послідовних прогони** (включно з SetWindowPos із фонового потоку — зона `acbb720`); B Edge `--app` — усі
    PASS крім рамки, зняття `WS_CAPTION` (`b auto strip`) дає повний PASS; C звичайний браузер — рамка/позиція
    структурно неможливі. Зведення: `shells.py report`.
  - **Сторінка спайка перевірена автоматично** (`page_test.py`): структура майбутнього Етапу 3 (топбар
    SETUP|MAPS + NEW/SAVE/LOAD/COMMUNITY + комбо, 8 секцій праворуч, 8 інструментів, 13 кольорів, canvas,
    статус-бар), клік по топбару оновлює статус; помилок у консолі нема.
  - **Що лишилось ручним для гейту 1:** бачити оболонки на екрані, V/Del/Esc/F1/F10 реальною клавіатурою,
    FPS у GUI (кнопка ALL), і **рішення D1** користувача. Тестові файли результатів пишуться в
    `%TEMP%\sm_wot_spike` (не в репозиторій), порт 8777 після тестів звільняється.


## 12.11.2026

- **Фікс прев'ю перед боєм: протокол чанків py→AS3 (заголовок передавався як b64, AS3 чекав десяткове число).**
  - **Корінь причини (доказ з game.log 11.11 23:54):** py відправляв успішно (`preview shown size=323907`,
    усі чанки + `as_previewShow` без винятку — методи в SWF є), але картинки не було. `mod_sm_tactics.py:250`
    шлював заголовок `base64.b64encode(str(n))` (для 7 шматків → `Nw==`), а `SmTacticsOverlay.as` читає його
    `parseInt(..., 10)` → **NaN** → `_pvReset()` → подальші шматки відкидались → `_pvImg` ніколи не створювався
    → `as_previewShow` лише ставив `_pvPendingShow` і чекав ніколи не настанний COMPLETE. **Тихо** — у NaN-гілці
    немає логу. У ba09835 транспорт ніколи не запускався (мод чекав `battle_preview.png`) — сьогодні був перший
    реальний прогін. Це **не регресія** перепису від 11.11: рядок `b64encode(str(n))` був у HEAD.
  - **Латентний баг рахунку (чинити разом):** `n` рахувався від `b64`, а шматки ріжуться від `full` (заголовок+b64) —
    при `len(b64) % 64K` у межах довжини заголовка AS3 отримував на 1 шматок менше → обрізаний payload.
  - **Фікс (py-only, функціональний):** `full = str(n) + '|' + b64` (десятковий заголовок під `parseInt(...,10)`);
    `n` — від `len(full)` з фікспоїнт-циклом (довжина заголовка залежить від самого `n`; монотонний, ≤3 ітерацій).
    AS3-код недоторканий; у `SmTacticsOverlay.as` виправлено лише коментар («b64(frame count)» → «decimal frame count»),
    щоб коментар не суперечив коду і майбутній «фікс» не розламав протокол знову.
  - **Верифікація (#1471):** юніт протоколу (temp, точний порт AS3-логіки `parseInt`/лічильник/`'|'`): OLD-заголовок
    відтворює баг (мертвий) на 324KB і на boundary-випадку, NEW — 4/4 зелений (324KB, boundary `len%CHUNK==0`, 1KB,
    9-12 шматків з ростом цифр заголовка); AST OK; grep `b64encode(str(` = 0; дизасембл py2.7 pyc: рівно один
    `b64encode(data)` (старий другий виклик зник); `test_scheme_coords` 14/14; `build_mod.py` — SWF перезібрано
    (275745, v36) + pyc `03F3` + wotmod 304.7 KB, скопійовано в `mods/2.4.1.1/`.
  - **Приймання в грі (очікується):** лог `preview shown ... pieces=N` + картинка з'являється. Якщо заголовок виправлено,
    а картинки нема — наступний крок: `as_previewStatus()` (AS3→py лог стану транспорту).
- **Фікс прев'ю перед боєм #2: AS3-хост покажчика — MainViewContainer відкидає прості Sprite.**
  - **Корінь причини (доказ game.log 12.11 01:57, Ruinberg):** після фіксу заголовка транспорт спрацював
    (`preview shown size=357197` о 01:57:39.954), і через 220 мс — **єдина** в лозі помилка
    `[Scaleform] if element of managedContainer is not a ModalBG, that must implements IManagedContent`.
    Ланцюг: `as_previewShow` → `_pvImg==null` (loadBytes асинхронний) → `_pvPendingShow` → COMPLETE →
    `_pvOnLoaded` → `_pvDoShow` → **`container.addChild(_pv)`** (SmTacticsOverlay.as:930). `container` =
    `MainViewContainer` — WG *managed container*: кожна дитина має реалізовувати `IManagedContent`
    (або бути ModalBG); наш `_pv` — звичайний `Sprite` → відмова → `_pv` не потрапляє у display list →
    картинки немає; `catch(e2:*)` у `_pvOnLoaded` ковтає виняток мовчки. Guard `_pvImg == null` у
    `_pvDoShow` доводить, що **декод base64 + loadBytes успішні** — увесь ланцюг транспорту працює.
    Кореляція 100%: у боях 11.11 (старий заголовок → AS3 помирав на `parseInt` → `_pvDoShow` ніколи не
    виконувався) такої помилки нема; перший запуск `_pvDoShow` (12.11 01:57) → помилка зразу. Це **не
    регресія** фіксу заголовка — він просто вперше відкрив цей латентний баг.
  - **Фікс (AS3, хост):** `_pvDoShow` тепер додає `_pv` на `getBattlePage()` (`BaseBattlePage` — звичайний
    View, managed-перевірки немає; той самий клас хостів, що й мінімап-шари) замість `MainViewContainer`;
    `cw/ch` як і раніше з контейнера (page — прямий син на (0,0), координати збігаються). Старий
    `as_showWarning` fallback (`container.addChild(_dbg)`) мав **той самий** фізично-мертвий шлях —
    переведено на page-host. Коментар контракту оновлено.
  - **Діагностика:** `as_previewStatus():String` (AS3) → py-обгортка + лог `preview status: img=… parent=…
    vis=… shown=… x/y/w` через 1 с після `preview shown` (обидві гілки показу: повна + dedup). Наступний
    тест у грі висновковий навіть без картинки: `parent=…BaseBattlePage` + `shown=1` = фікс працює.
  - **Верифікація (#1471):** py AST OK; grep: `container.addChild` для `_pv`/`_dbg` = 0; `python build_mod.py`
    (AS3 змінено → SWF-перезбір) — SWF 275926 B v36 (3 попередження давні, код 1035), pyc `03F3`,
    wotmod 305.8 KB; `test_scheme_coords` 14/14. Доставка в `mods/2.4.1.1/` — **файл заблокований
    запущеною грою** (WorldOfTanks PID 13872), повтор після закриття гри.
  - **Приймання в грі (очікується):** немає `IManagedContent` в лозі + `preview status: parent=…BaseBattlePage
    shown=1` + картинка по центру екрана; ховається на `arena.period == BATTLE` (наявна логіка).

## 11.11.2026

- **Pre-battle preview переписаний: MOD читає PNG мапи безпосередньо з `extracted_maps/` (AppData writer прибрано).**
  - **Корінь причини відсутностого прев'ю:** застосунок на машині користувача — старий встановлений EXE від 04.11.2026
    (в ньому немає `_write_battle_preview_image`, доданого в ba09835), тож ніхто не писав `battle_preview.png`+тег,
    а мод чекав саме ці файли (`mod:220` тихо виходив). Новий код працює лише при запуску з джерел.
  - **App (A):** `main.py` — видалено `_write_battle_preview_image()` + виклик з `_apply_battle_detection` (мертвий код
    на встановленому EXE); при старті пишеться `app_base_path.txt` = `config.BASE_DIR` у `USER_DATA_DIR`
    (поруч із `_write_dev_pid`) — вказівник для мода.
  - **Mod (B):** `mod_sm_tactics.py` — `_find_extracted_maps()` (ланцюг: `app_base_path.txt` → реєстр
    `HKCU\...\App Paths\SM WoT Assistant v*.exe` (пошук за префіксом, ключ версійний) → `%LOCALAPPDATA%` fallback;
    кеш у `_g`, перевірка isdir); `_preview_png_path(geom)` — кандидати у тому самому порядку, що
    `MapRenderer.map_png_candidates` (`{geom}_comp7.png` / `{geom}.png` / `_comp7_nb` / glob fallback);
    comp7 визначається через `arena.arenaType.gameplayName` (`_battle_gameplay()`), а НЕ `geometryName` —
    Standard і Onslaught ділять одну геометрію (у просторі мапи лежать і `mmap.dds`, і `mmap_comp7.dds`);
    `_maybe_show_preview` більше не читає `PREVIEW_PNG`/`PREVIEW_TAG` — годує той самий chunked-base64 міст
    зі знайденого PNG (дедуп по `(png_path, size, geom)`), debug-рядок `preview: geom=… gameplay=… png=…`.
  - **AS3:** лише коментар у `SmTacticsOverlay.as` (опис транспорту) — SWF-перезбір НЕ потрібен.
  - **Верифікація (#1471):** AST main.py + мода OK; grep залишків (`PREVIEW_PNG`/`PREVIEW_TAG`/
    `_write_battle_preview_image`) = 0; py2-тест хелперів проти реального `extracted_maps/` — 9/9 ALL OK
    (standard/comp7/`_comp7_nb`/fallback+debug-рядок); `build_mod.py` py-only → wotmod 304.6 KB, STORED,
    pyc magic 03F3, у pyc є `PREVIEW_B64_CHUNK`/`_find_extracted_maps`/`_preview_png_path`/`_battle_gameplay`;
    `test_scheme_coords.py` 14/14; live smoke — `app_base_path.txt` створено (val = корінь проєкту), stderr без
    traceback, процеси/dev_pid.txt очищені.
  - **Обмеження:** прев'ю працює лише поки desktop-програма запущена (мод отримує геометрію бою з `BigWorld`,
    але вказівник/реєстр — єдине джерело шляху до PNG); portable ZIP без жодного запуску застосунку — без прев'ю.
    In-game тест (Standard + Натиск) — за користувачем; `[SM Tactics] preview shown` у game.log = успіх,
    `preview: geom=… png=…` показує фактичний вибір.

## 09.11.2026

- **Pre-battle preview: замість вікна редактора перед боєм — картинка мапи зі схемою по центру екрана (з мода); чекбокс переїхав у налаштування мода в ангарі.**
  - **App, видалення показу редактора (A1/A2):** `main.py` — блоки показу в `on_battle_detected` (2123-2125) та
    `on_battle_countdown_started` (1261-1263), метод `_battle_restore_from_tray()`, прапорець `_restored_by_battle`
    (запис у 596 + init у 131/994 + гілка у `on_battle_ended`); `ui_manager.py` — чекбокс `unhide_on_battle` (416);
    `help_system.py` — два рядки F1; `translations.py` — ключі `unhide_on_battle`, `help_setting_unhide_on_battle`.
    Ключ `unhide_on_battle` у AppData `settings.json` лишається і ігнорується (#1219). Шлях відновлення з трею
    (F10 → клік по іконці) і battle auto-restore до редактора після бою (`_return_to_editor_with_map`) — недоторкані.
  - **App, запис прев'ю (A3):** `main.py:_write_battle_preview_image(map_id, mode)` викликається з
    `_apply_battle_detection` ПІСЛЯ запису selected_scheme.json: копіює `extracted_maps/<map_id>.png`
    (Onslaught/comp7_light → `_comp7`-варіант; резолвер виділено в `map_renderer.resolve_map_png_path()`
    і переиспользується рендерером) у `USER_DATA_DIR/battle_preview.png`, потім пише тег
    `battle_preview_map.txt` (спочатку png — обірваний запис не матиме застарілого тега); нічого — False.
  - **Mod py (B1):** налаштування ангару через ModsSettingsAPI: `createCheckbox('Show map with scheme before battle',
    'previewEnabled', True)` + `createSlider('Preview size', 'previewSize', 60, 30, 100, 5)` (30-100%, крок 5;
    дефолти йдуть у `_g` разом з elemScale/schemeOpacity). `_maybe_show_preview()` (з `_populate` і
    `register_and_push`, після `_populate`) — тільки якщо: `previewEnabled`, `ARENA_PERIOD` відомий
    (`from constants import ARENA_PERIOD` — клас, як у самого гри; fail-open), період ≥ PREBATTLE,
    `battle_preview_map.txt` збігається з геометрією бою (`_map_matches`), у flashObject є схема і є PNG;
    штовхає base64 по 16KB-шматках у міст `as_previewChunk` → `as_previewShow(pct)` (py2: `b64encode(str(...))`).
    Прибирання: опитування `BigWorld.clock().time()` 0.5с — перехід у `ARENA_PERIOD.BATTLE` → `as_previewHide()`,
    плюс `on_component_unregistered` (наша View) → ховає; після бою без повторного показу (status == BATTLE).
  - **Mod AS3 (B2, SWF перекомпільовано):** контейнер прев'ю на шар `MainViewContainer.VIEWS` (той самий
    компонент, що `as_showWarning`; НЕ через game GUI_STAGE — показ не залежить від hangar-стану).
    API: `as_previewChunk(piece)` (самописний base64-decoder — у цьому клієнті JSON/ byteArray-ліб не було,
    перевірено по робочим модах) → `as_previewShow(pct)` (Loader.loadBytes → Sprite з картинкою; рамка
    `side` від `round(pct·w/100)` по центру екрана) → `as_previewHide()`. Рендер схеми поверх — той самий
    `redraw()`, рефакторинг: `redraw(scheme, size)` (за замовчуванням `_size` — мінімап-шлях не змінився),
    `px()` множить на поточний таргет `_tSize`; у прев'ю — свій квадрат + свій зовнішній rect.
  - **Збірка SWF:** Flex SDK у %TEMP% знову випорожнений (`lib/mxmlc.jar` зник — відомий флаконний тулчайник);
    відновлено повним re-download `apache-flex-sdk-4.16.1-bin.tar.gz` (archive.apache.org, 63MB) +
    `playerglobal32_0.swc` (fpdownload.macromedia.com) у `frameworks/libs/player/32.0/` + `env.properties`
    з `env.PLAYERGLOBAL_HOME` — саме він резолвить токен `{playerglobalHome}` у flex-config (без нього mxmlc
    падає «file "{playerglobalHome}/32.0/playerglobal.swc" not found»). Результат: SWF 275744 bytes, version 36
    (3 попередження — давні Array-коерції у `drawPoiRow`, не помилки), wotmod 300.4 KB (3 entry, STORE, pyc 03F3).
  - **Тест-контракт:** `test_scheme_coords.py` T4 оновлено під нову формулу `px()` (`nx*_tSize` замість
    `nx*_size` — семантика та сама: `_tSize` за замовчуванням = `_size`, прев'ю передає свій квадрат);
    `docs/scheme-coords.md` (таблиця + секція «Мод на мінімапі») синхронізовано.
  - **Документація:** `ARCHITECTURE.md` (Battle Detection Flow п.2/п.4 — запис прев'ю, без відновлення редактора),
    `STRUCTURE.md` (рядок main.py).
  - **Верифікація (#1471):** grep залишків (`unhide_on_battle|_battle_restore_from_tray|_restored_by_battle|restore_btn_`
    по *.py) = 0; PY AST мода OK; юніт `_write_battle_preview_image` — 3/3 ALL OK (стандарт/comp7/немає мапи → False);
    `build_mod.py` — SWF + pyc; live smoke (`python -u main.py`): вікно `SM WoT Assistant v2.0.1 Beta`, stderr
    порожній, чисте вбивство дерева, dev_pid прибраний (atexit); `test_scheme_coords` 14/14. Внутрішньоігровий
    тест (показ/приховування прев'ю, слайдер розміру) — за користувачем.

- **Старт: одразу після лоадінг-сплеша відкривається розділ; екран-посадка (логотип) прибрано.**
  - **`main.py` (`finish_startup_splash`):** замість `show_main_splash()` — пряме `show_view`:
    перший запуск після встановлення (у settings.json немає `_saved_view`) → SETАP (`ai_stats`),
    будь-який наступний запуск → останній відкритий розділ із `_saved_view` (`maps`/`stats`/`ai_stats`);
    `_load_group_schemes_from_cache()` перенесено ДО показу розділу (фільтр карт по активній групі),
    `_startup_complete = True` перед `show_view`; наявний `after(100, _finish_startup_overlay)` для
    `maps` тепер живий. Без таймерів і гардів — перемикання синхронне, у момент показу вікна;
    трей-старт (ранній return) не зачіпається.
  - Наслідок: `active_view=""` після windowed-старту більше не існує; `else`-гілку
    `_restore_from_tray` і `window_manager._on_grip_release` (active_view=="") лишено як запасні
    (не чіпали). **Відомо:** трей-старт лишає `active_view=""` до розгортання — при першому
    розгортанні досі показується лого-екран (стара поведінка, поза скоупом цієї задачі).
  - `show_main_splash()` як рендерер недоторканий: resize-перемальовка, зміна карти, порожній
    список карт, failsafe.
- **Статус-бар: «Базові схеми від wotmapsbyyaya.com/maps» при показі базової схеми (два рядки, транзійний).**
  - **`main.py`:** два місця — `_on_saved_scheme_select_impl` (ручний вибір у комбобоксі) та
    `_maybe_autoload_displayed_scheme` (шлях «canvas вже відповідає», es виставлено мовчки):
    якщо `scheme.get('is_base')` → статус `Loaded: X\nБазові схеми від wotmapsbyyaya.com/maps`
    (bg `#1a3322`), інакше — як раніше (один рядок).
  - **`painting_palette.py` (`_load_from_folder`, діалог Load):** те саме за `scheme.get('is_base')`
    (дані з SCHEMES_FILE через `list_schemes_from_db` — поле `is_base` зберігається).
  - **`map_renderer.py` (`show_main_splash`):** видалено блок джерела/лінка (create_text
    `tactic_maps_source`, `link_item` + підкреслення, 3 × `tag_bind("site_link")`) + `import webbrowser`
    (більше не вживається в файлі); логотип/версія/дисклеймер недоторкані. Кликабельний лінк у меню
    шестерінки (`ui_manager.py:442`, `make_link`) — без змін. Ключ `tactic_maps_source` + uk-оверрайд
    «Базові схеми від» (#2151) переиспользовано як є — статус українською без Google.
- **Документація:** `ARCHITECTURE.md` (Key Characteristics, Application Logic Contains, Startup Flow п.12),
  `STRUCTURE.md` (рядок main.py).
- **Верифікація (#1471):** AST 3/3 OK (main, map_renderer, painting_palette); grep: `site_link`/`webbrowser`
  у map_renderer = 0; `tactic_maps_source` — main×2, palette×1, translations×2 (map_renderer нема);
  `show_main_splash` — лише edge-виклики (resize/restore/map-change/failsafe/empty-list/grip), стартовий
  виклик зник; `test_scheme_coords.py` 14/14; live smoke (`python -u main.py`, 2-й запуск,
  `_saved_view=maps`): одразу після сплеша — **MAPS з першою картою (Берлін)**, статус-бар з двома
  рядками («Loaded: Berlin [Standard]» + «Базові схеми від wotmapsbyyaya.com/maps»), stderr порожній;
  процеси/dev_pid/temp прибрано. **Артефакт захоплення (для майбутніх смоків):** оверлей `_po_win`
  несе саму назву, що й root — EnumWindows+CopyFromScreen за першим збігом назви захоплює оверлей
  (канва 760×760 без хрома); повне вікно — через `PrintWindow(PW_RENDERFULLCONTENT)` root-а (760×901).

## 08.11.2026

- **UI (вікно редагування): прибрано замок F8 і прозорість головного вікна; drag за топбар + пропорційний resize з кута.**
  - **`window_manager.py`:** видалено `format_mode_enabled`, `_is_ctrl_armed`, `_arm/_disarm_ctrl_controls`, логіку подвійного
    Ctrl, `_monitor_mouse_drag` (Alt+LMB-монітор), `start/do/stop_win_move` (Ctrl+LMB на канвасі), `_cursor_over_app()`,
    `set_clickthrough()`/`_update_lock_clickthrough` (мертві з v2.0 — norm-гілки драгу теж), імпорти `mouse`/`threading`/`time`
    якщо більше не використовуються; нове: `_bind_topbar_drag(top_bar)` (ЛКМ по порожній частині топбара тягне вікно, на
    кнопках/комбобоксах не спрацьовує), `_create_resize_grip()` + `_on_grip_press/motion/release` (18×18 grip у правому
    нижньому куті: пропорційний resize, top-left закріплено, `new_h = new_w + get_edit_extra_height()`, мін. ширина =
    max(500, filter panel), макс. = `max_window_w` + clamp по висоті екрана; під час drag — `_on_canvas_resize()`
    (дебаунс 200мс), на відпусканні — `_do_canvas_redraw()` + `save_settings()`); `resize_up/down_hotkey` (Ctrl+↑/↓)
    переписані на той самий top-left anchor без замка, з гардом текстового поля.
  - **`main.py`:** видалено `toggle_formatting_mode`, `refresh_mode_indicator` + виклик, `_last_mode_hotkey_ts`,
    F8-хендлери, `_handle_up/down_key_noctrl`, plain arrow-бінди, глобальні Ctrl+←/→ (opacity), `self.alpha`,
    `alpha_up/down*`, запис `edit_alpha`/`norm_alpha` у `save_settings` (сам ключ у AppData `settings.json` лишається
    і ігнорується — #1219), `root.attributes("-alpha", ...)`; `get_edit_extra_height()` (висота = ширина + висота панелей).
  - **`ui_manager.py`:** прибрано `btn_format_lock` (creation + pack).
  - **Тексти:** `help_system.py` (F8/opacity-рядки → «ЛКМ по топбару — перетягнути», «ЛКМ по правому нижньому куту —
    змінити розмір»), `map_renderer.py` (no-map екран без F8-іконок і opacity-рядка), `translations.py` (видалено
    `format_label`, `help_f8`, `help_armed_hint`, `help_ctrl_leftright`/`help_ctrl_left`/`help_ctrl_right`,
    `help_ctrl_lmb*`; оновлено `h2`, `help_window_resize`, `help_hotkey_*`; додано `help_drag_window`,
    `help_grip_resize`, `help_hotkey_lmb_corner`; видалено невикористані ключі), `painting_palette.py` (застрялий
    коментар про refresh_mode_indicator).
  - **Документація:** `ARCHITECTURE.md`, `STRUCTURE.md` — прибрано F8/`format_mode_enabled`/`_cursor_over_app`/
    `set_clickthrough`/alpha; додано `_bind_topbar_drag`/`_create_resize_grip`/`get_edit_extra_height`.
  - **Верифікація (#1471):** AST 7/7 OK; grep за видаленими символами (`format_mode_enabled`, `btn_format_lock`,
    `_cursor_over_app`, `set_clickthrough`, `alpha_*`, `help_f8`, `toggle_formatting_mode`) — 0 посилань; ізольований
    Tk-харнесс (temp, не репо) 14/14 PASS (drag топбара, кнопка не тягне, grip min/max/clamp/square/top-left,
    redraw+save); `test_scheme_coords.py` 14/14; live smoke `python -u main.py` — повний старт, stderr 0 байт,
    вікно `SM WoT Assistant v2.0.1 Beta` (TkTopLevel, visible=True), чистий вихід, процеси/dev_pid прибрано.
    **Артефакт середовища:** `.venv\Scripts\python.exe` — shim породжує дочірній процес; вікна Tk належать
    дочірньому pid → фільтр enum по pid запущеного процесу дає хибне «вікна немає» (пам'ять #2145).

- **Мод (ангар, ModsSettingsAPI): дефолти — element size 130%, scheme opacity 70%.**
  - **`mod_sm_tactics.py` (9 значень):** `_g`-дефолти (100→130, 80→70), дефолти `createSlider` у `_settings_template`,
    fallback-и `_on_settings_changed`/`_load_settings` (`.get(..., 130/70)`), tooltip `Default: 80% → 70%`. AS3
    (`_userAlpha=0.8`, `_userScale=1`) не чіпав — Python пушить значення при реєстрації шару (`register_and_push:105-106`)
    і при зміні налаштувань; торк AS3 змусив би перезбір SWF (надійний Flex SDK у %TEMP% флаконий). Збережені
    користувацькі значення ModsSettingsAPI мають пріоритет над дефолтами (`compareTemplates`).
  - **Збірка/деплой:** `python build_mod.py` — py-only зміна, SWF відвантажено byte-identical (incremental skip, без SDK),
    py2.7 pyc magic `03F3`; новий `sm_tactics.wotmod` (299643 B) встановлено в `<WoT>/mods/2.4.1.1/` (size-trigger
    копіювання, `map_manager.py:523`).
  - **Верифікація (#1471):** AST OK; константи `130`/`70` у свіжій .pyc (marshal-читання portable `tools/python27`);
    пакет: 3 входи, ZIP_STORED.
- **Перший екран (no-map splash): логотип притиснуто до верху.**
  - **`map_renderer.py:show_main_splash`:** раніше логотип відцентровувався у вікні (`10+mh//2`, `mh=ch-110`) — ~145px
    порожнини зверху при щільному текстовому блоці внизу; тепер якір `create_image(cw//2, 10 + lh//2)` + кеп
    `mh = ch-252-20-10` (≥20px над «Опорні схими від», запобігає наїзду при малих вікнах). Виміряно на живому вікні
    (ch=847): зображення canvas y10..488 (було y139..617). Залишкова чорна смуга ~65px — власний темний верх
    `logo.png` (437×500, контент без padding, верхні рядки майже чорні над чорним фоном).
  - **Верифікація (#1471):** AST OK; live smoke stderr 0 + знімок вікна 760×901: позиція білого тексту логотипу
    421..454 проти розрахунку 420.6..454.1 (якір y10, H=478) — зміна застосована точно.

- **Перший екран + трей: uk-словник винятків, прибрано підказки й popup-вікновідновлення, лого посередині.**
  - **`translations.py` + `locale_manager.py`:** новий `UI_OVERRIDES` (ключ **лише `uk`** — інші мови йдуть стандартним
    шляхом через модуль перекладів) з двома значеннями: `tactic_maps_source` → «Базові схеми від» (Google давав
    «Опорні схеми від») і `wargaming_disclaimer` → «Неофіційний додаток — не пов'язаний, не схвалений і не
    спонсорований Wargaming.» (без «фан»). `LocaleManager.t_ui` перевіряє `UI_OVERRIDES[self.lang][key]` **перед**
    кешем/Google — детерміновано, не залежить від зміни EN-джерела. Діє на перший екран, loading-сплеш і F1.
    Видалено мертві ключі `h1`, `h2`, `expand_btn` (використовувались лише у видаленому коді).
  - **`map_renderer.py:show_main_splash`:** прибрано всі4 підказкові рядки (`h1` F10, `h2` drag/resize, `line1` LMB,
    `line2` Ctrl+↑↓) — вікно тепер поводиться як звичайне Windows-вікно; у `elif mode=="edit"` лишився лише version.
    Лого відцентровано у вільній зоні над «Базові схеми від»: `create_image(cw//2, (ch-252)//2)`, кеп `mh=ch-252-40`
    (геометричний центр вікна наїжджав би на рядок джерела). Дисклеймер `ch-12`→`ch-26`, version `ch-38`→`ch-52`
    (однаковий +14 — крок між рядками 26px збережено, нижнє поле ~20px замість ~6).
  - **`main.py`:** прибрано popup-вікно відновлення з трею: поля `_restore_button`/`_restore_drag_start`,
    `after(200, _show_restore_button)` у `_minimize_to_tray`, `_hide_restore_button()` у `_restore_from_tray` і
    `quit_app`, методи `_show_restore_button`/`_hide_restore_button` (82 рядки). Відновлення — одиночний ЛКМ по
    іконці в треї (`WM_LBUTTONUP` → `_on_tray_click` → `_restore_from_tray`); боєві шляхи `_battle_restore_from_tray`
    не змінені. Стальні `restore_btn_x/y` у AppData `settings.json` лишаються і ігноруються (#1219).
  - **Документація:** `ARCHITECTURE.md` (2 згадки `_restore_button` + буллет `t_ui` з `UI_OVERRIDES`), `STRUCTURE.md` (F10).
  - **Верифікація (#1471):** AST 4/4; grep залишків (`_restore_button|_show_restore_button|_hide_restore_button|
    _restore_drag_start|expand_btn`, `'h1'|'h2'`) — 0; `UI_OVERRIDES == {uk: …}` assert; live smoke `python -u main.py`
    — знімок 760×901: «Базові схеми від» ✓, підказок нема ✓, дисклеймер без «фан» і піднято ✓, лого центровано
    (білий текст468..501 проти розрахунку467.6..501) ✓, stderr 0; додатково `--tray` smoke — stderr 0 (змінений
    `_minimize_to_tray` без виклику видаленого методу); процеси/dev_pid/temp прибрано.

## 04.11.2026

- **v2.0.1 Beta — оновлення сайту під v2.0 і чистка borderless-попередження.**
  - **Сайт `public/index.html`:** прибрано картку TACTIC і `img/tactic.webp`, YouTube-відео та його CSS,
    червоне попередження про borderless; підзаголовок → «maps, schemes on the minimap, AI builds»;
    оновлено описи карток (SETUP 1,000+ танків, MAPS 45 карт + Onslaught-мінімапи, підпис палітри,
    In-battle minimap замість Overlay); додано секцію «What's new in 2.0»; «How to update» — під лаунчер.
  - **Сайт `schemes.html`:** підписи режимів «Onslaught 10» / «Onslaught 8» (значення без змін),
    «community schemes» замість «tactical schemes», інструкція завантаження → COMMUNITY у палітрі
    (кнопки Import у застосунку немає).
  - **Клієнт — borderless-попередження прибрано повністю:** ключ `borderless_warning` у `translations.py`,
    червоний рядок у `map_renderer.show_main_splash`, рядок на стартовому сплеші `main.py`, блок
    `fr_warn` у `help_system.py`. У бою малює мод на мінімапі, вимога overlay-режиму неактуальна.
  - **Документація:** `ARCHITECTURE.md` / `STRUCTURE.md` — опис сайту без відео/tactic/borderless,
    з новою секцією What's new.
  - **Верифікація:** AST+імпорт 4 файлів — OK; F1-харнес 127 підписів, 1500×932 (≤1920×1200),
    0 сирих ключів, 0 стейл-фраз; `grep borderless` → 0 у коді; живий запуск 22 с — stderr порожній.
  - **Скріншоти:** знято з поточного коду 2.0.1 (ізольований AppData, справжній `locales.json`):
    start/setup/maps 800×960, палітра 580×498; конвертовано у WEBP q85 і замінено `img/start|setup|maps|draw.webp`,
    `width`/`height` в `index.html` оновлено; `img/minimap.webp` лишено (мод візуально не змінився).
  - **Реліз:** GitHub `v2.0.1` + RTDB `versions/2_0_1`/`latest` (audit PASSED), `firebase deploy --only hosting`
    → живі `verify.json` 2.0.1, нові знімки й підписи режимів; Release Cleanup (#1497) — лишили 5
    (1.0.80–1.0.82, 2.0.0, 2.0.1), `1.0.79` видалено локально/GitHub/RTDB.

## 03.11.2026

- **Реліз v2.0.0 Beta.** Повний цикл `build.py 2.0.0 --date=2026-11-02`:
  Python 3.12.7 + PyInstaller 6.20.0; EXE 30.9 MB, launcher 35.8 MB, tray watcher 7.9 MB,
  3204 data files, onedir 510 MB (5409 файлів), NSIS installer 297.7 MB, Portable ZIP 338.5 MB.
  GitHub release `v2.0.0` (prerelease, installer + portable + manifest) — audit PASSED;
  RTDB `versions/2_0_0` + `latest` — audit PASSED; news `v2.0.0 Beta` опубліковано.
- **Перед білдом:** перезібрано `sm_tactics.wotmod` (292.6 KB, 3 entries, all STORED);
  у кореневий `CHANGELOG.md` додано секцію `[2.0.0] - 2026-11-02`; `docs/release.md`
  оновлено (maps/ не в бандлі, реальні розміри артефактів, актуальні line-refs).
- **Верифікація (#1471):** AST 51/51, імпорт 35/35, `test_scheme_coords.py` 14/14,
  grep залишків TACTIC → 0 (лише `_archive/`), живий запуск 22 с — stderr порожній;
  frozen smoke — title `SM WoT Assistant v2.0.0 Beta`, чисте закриття.
- **Сайт:** `firebase deploy --only hosting` (21 file, 7 new), live `verify.json` → `2.0.0`.
- **Release Cleanup (#1497):** dist / GitHub / RTDB → 5 останніх; видалено `1.0.78`
  у всіх трьох (тег `v1.0.78` лишився); лишились `1.0.79`–`1.0.82` + `2.0.0`.

## 02.11.2026

- **v2.0 Beta — F1-довідка приведена у відповідність до v2.0, Ctrl+E прибрано.**
  - **`main.py`:** видалено fallback-хоткей `ctrl+e` на `toggle_formatting_mode` — лишився
    тільки F8 (при помилці реєстрації F8 тепер print, а не друга комбінація).
  - **Секції:** «Window Control (EDITOR Mode)» → «Window Control», «Drawing (EDITOR -> MAPS)»
    → «Drawing (MAPS)», «Drawing Palette (brush button)» → «Drawing Palette (DRAW button)».
  - **Рядок Download → COMMUNITY** (`community_btn`, опис «browse & import community schemes»).
  - **Тексти:** `help_copy` → «click it to select»; `help_armed_hint` уточнено (після F8 Unlock:
    LMB drag, ↑/↓ resize, ←/→ opacity; подвійний Ctrl тимчасово озброює ←/→ і Ctrl+LMB drag,
    ↑/↓ resize лише з F8); `help_group_filter_desc` → «after you sign in and create or join a
    group»; `help_scheme_rclick` → «set Default (Base — admin only)».
  - **Новий рядок** «Scheme list — select a scheme to load it» (задіяно наявний ключ
    `help_saved_schemes`); 8 захардкожених англійських підписів → ключі `help_hotkey_*` через
    `t('ui', …)`; видалено мертвий `help_mode_column`.
  - **Переклад:** нові/змінені ключі автоматично йдуть у стартовий batch; застарілі кешовані
    uk-рядки не показуються (snapshot-guard `locale_manager.t_ui`), AppData не чіпав (#1219).
  - **Верифікація:** AST+імпорт OK; аудит ключів 0 missing / 0 dead; F1-харнес 129 підписів,
    1500×932 (≤1920×1200), 0 сирих ключів, жодного EDITOR/TACTIC/TAB/contrast, дисклеймер
    side=bottom; grep `ctrl+e` → 0; живий запуск 22 с — stderr порожній.

- **v2.0 Beta — TACTIC-залишки прибрано з клієнта, моніторинг сайту тільки в адмінці,
  дисклеймер Wargaming — унизу скрізь.**
  - **Клієнт більше НЕ перевіряє мапи на сайті.** `map_manager`: видалено `_tactic_candidate_ids`,
    `_detect_pending_tactic_maps`, `_load/_save_site_manifest`, `_load/_save_unavailable`,
    `_site_entry_from_headers`, `_on_site_map_event`, `_rerender_current_map`, `_resolve_tactic_folder`
    та обидва виклики в `check_game_version` (fast-path на старті + після оновлення версії);
    `main`: `_daily_site_map_sweep` і добове планування `after(86400000, ...)`.
    Причина: розділ TACTIC видалено, клієнт не показує `maps/*/map.webp`, тож HEAD-свіп був
    чистим спадком (рядки `[MAP_MGR] Map not on site` у кожному старті).
  - **`map_updater.py`** (0 runtime-імпортерів після цього) → `_archive/scripts/` (git mv).
  - **Конфіг:** прибрано `MAPS_DIR`, `MAP_LIST_FILE`, `MAP_LINKS_FILE`. `maps/` (53 файли, ~14.5 MB)
    виключено з бандла (`build.py` + `wot_assistant.spec`); soft-delete `maps/.deprecated`
    (видалення після 30 днів). `map_list.json`, `map_links.json`, `ukrainian_map_names.json` →
    `.deprecated` sidecars.
  - **Адмінка:** панель «Tactic Map Updates» тепер годується ТІЛЬКИ тижневим
    `admin_backend/site_watch.py` (результат `check()` → `_site_events_list` через `_bg_poll`);
    видалено добовий RTDB-полінг `_check_site_map_events`, `_site_events_result`,
    `_last_site_poll` і `admin_backend.data.read_site_map_events`.
  - **Дисклеймер — самий низ екранів:**
    - стартовий сплеш `main.py`: disclaimer `sh-18`, percent `sh-34`; у режимі апдейту кнопки
      піднято на `by=sh-46` (раніше `sh-25` — накривали б disclaimer);
    - `launcher.py`: disclaimer `H-18`, percent `H-33`; у режимі апдейту status → `H-100`,
      «You have v» → `H-76`, кнопки `by=H-62`, disclaimer БІЛЬШЕ НЕ видаляється (`delete("disc")`
      прибрано);
    - адмін-сплеш (`admin_ui/main_window.py`): disclaimer `sh-20`, percent → `sh-40`
      (на `sh-34` відсоток накладався на дисклеймер — перевірено Tk-виміром);
    - F1-довідка: футер-рядок знизу вікна;
    - сайт: той самий рядок у кінці `schemes.html`, `drawings.html`, `admin.html`
      (index/news мали раніше).
  - **`apply_mod_mode`:** пропуск copy2, якщо `sm_tactics.wotmod` уже на місці з тим самим
    розміром — прибрано шум `WinError 32` із живого запуску, коли гра тримає файл відкритим.
  - **Верифікація:** AST + імпорт (client), grep залишків (`_detect_pending_tactic_maps`,
    `map_updater`, `MAPS_DIR`, `site_events_last_seen`, `read_site_map_events`) → 0;
    харнес лаунчера (обидва стани, дисклеймер — найнижчий текст, без перетинів з percent/bar/
    кнопками); F1-харнес 126 підписів / 0 сирих ключів; `test_scheme_coords.py` 14/14;
    живий запуск 30 с — stderr порожній, рядків site-sweep немає.

## 01.11.2026

- **v2.0 Beta - схеми більше не накривають вікно налаштувань + чистка 3 чекбоксів.**
  - **Баг (скрін 01.11.2026):** елементи схеми малювалися поверх вікна налаштувань.
    Причина: `_po_win` (topmost) і панель налаштувань (`ui_manager._show_settings_menu`,
    теж topmost) - порядок визначає останній `lift`; оверлей перепіднімався на
    кожному `painter.redraw()` (`_lift_overlay`) і на `FocusIn` root, а панель -
    ніколи. Той самий клас - F1-довідка (topmost) і палітра малювання.
  - **Фікс z-order:** новий `main._po_place_top()` - піднімає `_po_win`, потім
    замаплені `drawing_palette`, `help_manager._help_win`, `ui_mgr._settings_win`
    (остання - зверху). Усі 6 голих `_po_win.lift()` замінено на нього
    (main.py:518, 541, 1028, 1092, 1229, 1263); `_show_settings_menu` додає
    `menu.lift()` після `focus_set()`.
  - **Прибрано чекбокси `auto_sync`, `auto_mode_filter`, `auto_vehicle_filter`**
    (усі впливали лише на редактор, мод працює незалежно):
    - `auto_sync` + `auto_mode_filter` -> синхронізація мапи й режиму бою тепер
      БЕЗУМОВНА: `on_battle_detected` без гейта, `safe_battle_sync()` завжди
      `selected_battle_mode.set(ui_mode)`. При OFF редактор лишався в
      неузгодженому стані (combobox оновлено для мапи бою, канвас - попередньої).
    - `auto_vehicle_filter` -> прибрано разом з авто-фільтром класу:
      `on_vehicle_detected`, `compact_descr_map` (2 місця побудови), передача
      `vehicle_callback` у `LogWatcher`; клас-фільтр став повністю ручним.
      `log_reader.py` не змінювався (`vehicle_callback=None` default).
    - translations: `auto_sync`, `auto_mode_filter`, `auto_vehicle_filter`,
      `help_setting_auto_sync`, `help_setting_auto_mode_filter`,
      `help_setting_auto_vehicle_filter`; help_system: блоки `fr_s1`, `fr_s3`, `fr_s4`.
  - **Наслідок:** на старті бою редактор ЗАВЖДИ перемикається на мапу+режим бою
    (раніше `auto_sync` default = False). Старі ключі в AppData settings.json
    ігноруються, файл не чіпався (#1219).
  - **Верифікація (#1471):** ast-parse 7 файлів OK; імпорт main/ui_manager/
    help_system/translations/log_reader/painter/map_renderer OK;
    `test_scheme_coords.py` 14/14; F1-харнесс: 125 підписів (було 134),
    0 сирих ключів; z-order харнесс на реальному WinAPI (`GW_HWNDPREV` +
    `GetAncestor(GA_ROOT)`, 3/3): панель зверху -> `lift()` оверлея відтворює
    баг -> `_po_place_top()` повертає панель зверху; grep `auto_sync|
    auto_mode_filter|auto_vehicle_filter|on_vehicle_detected|
    compact_descr_map` - 0 посилань; живий запуск `python main.py` 30с -
    stderr порожній. Білд не запускався.

- **v2.0 Beta - дрібниці налаштувань і посилань.**
  - `auto_window_size` («Scale drawing to screen (DPI)») - default тепер **OFF**
    (`main.py:178`); додано запис у `save_settings()` (`main.py:609`) - раніше
    ключ не зберігався взагалі, тож чекбокс скидався при кожному запуску.
  - Посилання в порожньому редакторі (`map_renderer.show_main_splash`) -
    `wotmapsbyyaya.com/maps` тепер клікабельне: тег `site_link`, синій `#66aaff`,
    підкреслення лінією, курсор `hand2`, клік -> `webbrowser.open(...)`.
  - Рядки сайтів у меню налаштувань (`Website: ...`, `Basic tactical schemes: ...`)
    оформлено як посилання (`make_link`: синій текст + hand2 + hover) - поведінка
    відкриття та сама.
  - **Верифікація:** ast+імпорт main/map_renderer/ui_manager OK; харнесс сплеша
    (реальний Canvas + підміна `webbrowser.open`): 2 елементи `site_link`,
    клік по тексту -> `https://wotmapsbyyaya.com/maps`; `test_scheme_coords.py`
    14/14; живий запуск 25с - stderr порожній.

- **v2.0 Beta - стартовий екран редактора: нові тексти, чистка контрасту, розрядка рядків.**
  - **Тексти:** `tactic_maps_source` -> "Basic schemes from" (EN-джерело; uk - перекладом);
    рядок `LMB: ...` без «(after F8 / double Ctrl)» (`mini_unlock_hint` видалено);
    рядок «Shift+↑/↓: map contrast» прибрано (`help_ctrlshift_updown` видалено);
    `h1` лишається "F10: Show/Hide" (без TAB).
  - **Функцію контрасту прибрано повністю:** hotkeys `shift+up/down` і
    `ctrl+shift+up/down` (main.py), Tk-бінди `<Control-Shift-Up/Down>`,
    методи `contrast_up/down` + `_hotkey` (window_manager.py), стан `app.contrast`,
    запис `edit_contrast` у settings, `ImageEnhance.Contrast` у map_renderer;
    `help_armed_hint` без речення про контраст. AppData-ключі не чіпались (#1219).
  - **Розрядка стартового екрана:** disclaimer ch-12 (самий низ), версія ch-38,
    ↕/↔ ch-72, LMB ch-100, F8 ch-136, F10 ch-164, borderless ch-196, лінк ch-234,
    джерело ch-252; інтервали 26-36px (було 15-25 і disclaimer над версією).
  - **Stale-переклади (корінь «TACTIC карти від» / «TAB: Битва\Редактор»):**
    `locale_manager.t_ui()` віддає кеш лише якщо `en_snapshot[key]` відсутній або
    дорівнює поточному EN; інакше - англійська, поки батч Google не перекладе.
    AppData не редагувався.
  - **Верифікація:** ast+імпорт 6 файлів OK; grep `contrast|mini_unlock_hint|
    help_ctrlshift_updown` у .py - 0; layout-харнесс (реальний Canvas): тексти без
    TAB/double Ctrl/contrast, disclaimer - найнижчий, інтервали 28/36/28/34/26;
    t_ui-харнесс: stale -> EN, свіжий -> кеш, старий кеш без snapshot -> кеш;
    F1-харнесс 125 підписів, 0 сирих ключів; `test_scheme_coords.py` 14/14;
    живий запуск 25с - stderr порожній.

## 30.10.2026

- **v2.0 Beta - бойове вікно (norm) прибрано: у бою працює тільки мод.**
  - **Причина:** користувач вирішив, що окреме напівпрозоре вікно режиму бою
    більше не потрібне - схеми в бою малює мод на мінікарті. Мод стає єдиним
    рендерером у бою і вмикається завжди (без чекбокса).
  - **main.py:** видалено `toggle_editor` (перемикання edit<->norm), мертвий
    `toggle_editor_backspace`, hotkey `Tab`, `_overlay_display_allowed`
    (+2 виклики), norm-блок ініціалізації геометрії (alpha 0.5 / E_SIZE / E_POS /
    paint 1050x700), `_reset_norm_position`, `_on_overlay_mode_toggle`,
    `_on_mod_mode_toggle`, `_after_mode_change`, `_use_overlay_var`,
    `_use_mod_var`; `refresh_mode_indicator` без `battle_status_label` /
    `btn_format_lock_battle`; `toggle_formatting_mode` без norm-гілок.
  - **Безумовний бойовий потік:** `on_battle_countdown_started` - fallback-
    відновлення з трею під чекбоксом `unhide_on_battle`, потім ЗАВЖДИ
    `after(150, _battle_hide_window('countdown'))` (вікно не висить над боєм;
    if already trayed - no-op). `on_battle_ended` без гейта auto_battle:
    завжди повертає карту бою, `_restored_by_battle` -> назад у трей.
  - **Чекбокси:** видалено `mode_overlay`, `use_mod`, `auto_battle`;
    лишився `unhide_on_battle` (default True) з новим текстом
    «Show editor window before battle (if hidden in tray)»; ключ settings
    не перейменовано (без міграції). Старі ключі в settings.json ігноруються.
  - **ui_manager.py:** видалено `battle_status_top` + 3 віджети (замок,
    reset position, індикатор формату), `pack_forget` батл-бару в show_view
    (2 місця), 3 чекбокси.
  - **painter.py:** прибрано redraw-гейт (`use_mod and battle_map_data_id and
    mode=="norm"`) - гілка недосяжна, бо norm-режиму більше нема.
  - **help_system.py:** прибрано рядок TAB та секцію
    «Window Control (BATTLE Mode)» (F8-рядок лишається).
  - **translations.py:** мертві ключі `help_e`, `help_section_battle`,
    `help_ctrl_lmb_battle`, `help_battle_reset`, `help_unhide_battle`,
    `mode_overlay`, `help_setting_mode_overlay`, `help_setting_use_mod`,
    `use_mod`, `auto_battle`, `help_setting_auto_battle`; переписано
    `unhide_on_battle`, `help_setting_unhide_on_battle`.
  - **Мод завжди:** `map_manager.apply_mod_mode` без use_mod-гейта і без
    uninstall-гілки (ставиться/оновлюється завжди); `_uninstall_tactics_mod`
    видалено (0 викликів); `ensure_mod_installed` без гейта;
    `tray_watcher._sync_mod` без uninstall-сweep і `_check_mod_delivery` без
    use_mod-гейта (B2-доставка працює завжди).
  - **window_manager.py НЕ чіпався:** norm-гілки (drag/click-through) лишились
    як мертвий код - прибрати окремим кроком після перевірки в грі.
  - **Застарілі тексти порожнього редактора (map_renderer.show_main_splash):**
    прибрано fallback-напис по центру «BATTLE MODE / Press [ TAB ] to exit»
    (він же показувався при відсутньому logo.png); `h1` ->
    «F10: Show/Hide» (без «TAB: Battle\Editor»); мертві ключі
    `battle_mode`, `press_e_to_exit` видалено.
  - **Верифікація (#1471):** ast-parse 8 файлів OK; імпорт main/ui_manager/
    painter/help_system/translations/map_manager/map_renderer/tray_watcher OK;
    `test_scheme_coords.py` 14/14; перевірка ключів локалізації (271
    використаний ключ проти словника) - 0 відсутніх, 0 видалених у вжитку;
    ізольований харнесс HelpManager: 134 підписи, 0 сирих ключів, без TAB;
    живий запуск `python main.py` 30с - stderr порожній, старт до log_watcher
    + base schemes + map fast-path, force-kill без слідів. Білд не запускався.

## 29.10.2026

- **v2.0 Beta - старт: TACTIC прибрано, дислеймер Wargaming, opacity схем у моді.**
  - **TACTIC видалено скрізь:** кнопка режиму (ui_manager), map_mode=2 за замовчуванням (main.py),
    гілки is_tactic у map_manager.load_map_list (партиція + tactic_no_maps) і map_renderer,
    main._check_pending_tactic_maps + _load/_save_pending_tactic_maps + їх виклики,
    4 секції тактик у map_manager.run_map_updater (лишився інкрементальний site-sweep).
    Мертві ключі translations видалено: tactic_no_map, tactic_no_maps, tactic_source_note.
    Сайт: картка TACTIC -> 'Tactical schemes' (index.html), schemes.html без 'TACTIC mode'.
  - **Залишено навмисно:** _detect_pending_tactic_maps (оновлення зображень мап з сайту) +
    подія site_maps для адмінки; tactics_manager (імпорт/експорт схем) без змін.
  - **Дислеймер:** 'Unofficial fan-made app - not affiliated with, endorsed by or sponsored by Wargaming.'
    Стартовий сплеш (main.py, Arial 7), редактор (map_renderer, Arial 8), сплеш лаунчера
    (launcher.py, Arial 7), футери public/index.html + public/news.html.
    Ширина перевірена Tk-виміром: 371px @7 (полотно 450), 425px @8. У стані апдейта
    лаунчера підпис ховається (кнопки займають смугу y292..328).
  - **Атрибуція:** tactic_maps_source -> 'Basic tactical schemes from'; кнопка в налаштуваннях
    -> 'Basic tactical schemes: wotmapsbyyaya.com'; index.html -> 'Basic tactical schemes from ...'.
  - **Мод (opacity):** слайдер ModsSettingsAPI 'Scheme opacity' 0..100, крок 5, default 80
    (mod_sm_tactics.py: _g['schemeOpacity'], _settings_template, _on_settings_changed live apply,
    _load_settings, register_and_push); AS3 as_setAlpha (SmTacticsOverlay.as: _userAlpha=0.8,
    _layer.alpha, re-apply у as_register). SWF перекомпільовано mxmlc (Flex SDK 4.16.1 відновлено
    у %TEMP%\opencode + playerglobal 32.0, токени flex-config.xml замінені); as_setAlpha
    присутній у SWF (перевірено після розпакування CWS).
  - **Верифікація (#1471):** ast-parse main/ui_manager/map_manager/map_renderer/translations/
    launcher/painting_palette OK + мод py3-parse OK; test_scheme_coords.py 14/14;
    grep мертвих tactic-ключів - 0; wotmod перезібрано (pyc magic b'\x03\xf3', SWF v36,
    3 entries STORED). Повний білд НЕ запускався (v2.0 ще в роботі).

## 28.10.2026

- **Реліз v1.0.82 Beta — оСТАННІЙ реліз версії 1 (тег `v1.0.82-final`).**
  - **Зміст від 1.0.81:** клієнт — фікс TACTIC-URL з DOM сайту + правильний фон
    Промзони (Pilsen, `915aec1`); дані — **base_schemes 27 → 43** у бандлі
    (`a365803`); адмінка — v1.0.54 із site_watch (`b1e172c`, зібрана окремо).
  - **Дані base_schemes:** локально було 43 `is_base`, у RTDB — лише 27
    (рівно сід від 27.10; **жодна публікація із застосунку ніколи не долетіла** —
    обидва виклики `publish_base_scheme` без `on_done` ковтають збої,
    `firebase_drawings.py:210-229`). 16 відсутніх схем (47–96 елементів,
    saved 17.10–27.10) опубліковано адмін-токеном (PUT `base_schemes/{id}`,
    як сід 27.10) → **RTDB = 43, 0 битих**. Мовчазні збої публікації — фікс
    у v2 (додати `on_done` → лог + `report_fallback`).
  - **Інцидент NUL-пошкодження даних (27.10, 21:06):** три JSON у корені
    (`crew_builds.json`, `equipment_loadouts.json`, `game_entities.json`)
    виявлено заповненими NUL-байтами (mtime 21:06:12-13, довжини цілі —
    преалокація без вмісту). Під час превірки готовності білду це зупинило
    імпорт `generate_prompt_v2`. **Відновлення:** `equipment_loadouts` +
    `game_entities` → `git checkout` (HEAD валідний: 862 / 5 ключів);
    `crew_builds` (у `.gitignore`, не трекається) → копія з бандла
    `dist/…v1.0.81/_internal/` (664847 байт = довжина пошкодженого файла,
    7 ключів). Скан усіх 25 кореневих JSON → **0 NUL**. Причину запису
    NUL не встановлено (процесів-письмівників на той момент нема) — окреме
    розслідування.
  - **Верифікація (#1471):** RTDB pre-pull 27 → post-publish 43 (0 bad,
    0 чужих); `test_scheme_coords.py` **14/14**; дерево чисте перед білдом
    (`a365803` auto-commit).
  - **Білд:** PyInstaller 3257 файлів, EXE 31.2 MB, Launcher 35.8 MB,
    NSIS 318 MB, ZIP 362 MB; `[BUILD] Verification PASSED`; GitHub release
    audit **PASSED**; RTDB `1_0_82` + `latest` audit **PASSED**; news ✓.
  - **Смоук:** титул `<SM WoT Assistant v1.0.82 Beta>`, чистий kill;
    `_internal\base_schemes.json` = **43 схеми, 0 без elements**;
    AppData `saved_schemes` не зачіпаний (mtime 27.10 21:04).
  - **Cleanup #1497:** drop 1.0.77 → dist **5** / GitHub **5** (реліз
    видалено, тег лишається) / RTDB **5 + latest** (PUT null `1_0_77`).
  - **Фінальний тег:** `v1.0.81-final` видалено (локально+remote; сам реліз
    1.0.81 захищений тегом `v1.0.81`) → `v1.0.82-final` створено й запушено
    на `a365803` (= build-тег `v1.0.82`).

- **Адмінка v1.0.54: тижневий монітор зображень мап на сайті
  (`admin_backend/site_watch.py`).**
  - **Контекст:** після виправлення Pilsen (27.10) користувач вирішив, що повна
    синхронізація фонів не потрібна — тільки **відстежувати зміни зображень мап
    на сайті і повідомляти про них в адмінці**. Клієнтський sweep цього не бачить:
    сайт заливає нову версію як НОВИЙ timestamped-об'єкт (`pilsen<ts>.webp`),
    старий URL лишається незмінним → If-None-Match → 304 → жодної події.
  - **Що робить:** раз на 7 днів (гейт `should_run()`; після помилки — повтор не
    частіше ніж за годину) піднімає headless Chrome (іЗОЛЬОВАНИЙ TEMP-профіль
    `sm_wot_site_watch_profile`, 3-спробовий retry), читає `/maps` і робить
    **лише HEAD** для 45 URL (8 потоків, без завантаження зображень). Диф проти
    маніфеста `site_maps_watch.json` (APPDATA): `url_changed` / `content_changed`
    / `new_map` / `removed_map`.
  - **Стані:** перший запуск = **baseline** (пише маніфест, Log без балона);
    без змін = один Log-рядок; зміни = Log-рядки + балон із summary; помилка =
    `status=error`, маніфест НЕ перезаписується (захист baseline) +
    `report_fallback` → admin.html Errors. Хибні «видалення» відсікаються
    порогом 80% (частковий рендер сторінки = error, не diff).
  - **Інтеграція (#1598):** `_loop` (worker) → `_check_site_watch()` →
    `_site_watch_result` → `_bg_poll` (main) → Log + `notify("Site maps", ...)`;
    повторення тієї ж помилки дедуплікується по балону (`_last_site_watch_err`),
    у Log лишається завжди. Парсер карток свідомо дублює клієнтський
    `_card_entry` (клієнтські модулі поза адмін-бандлом, два deployment-таргети).
  - **Верифікація (#1471):** ast ×2 — 0 помилок; ізольований харнесс **20/0**
    (`_diff` 6, `should_run` 5, `check()` 9 на тимчасових маніфестах, fetch/HEAD
    підмінені); живий **baseline 45 maps / 26.1s** (Pilsen →
    `pilsen1779159262103.webp` — правильний об'єкт); живий **run2: unchanged 45 /
    21.1s**, `should_run → False`; імпорт-смоук `main_window` + `site_watch`.
  - `admin_version.txt`: 1.0.53 → **1.0.54** (перезбірка `build_admin.py`).

## 27.10.2026

- **TACTIC-фон Промзони (Pilsen) + корінь: URL будувався з назви, а не з сайту.**
  - **Симптом:** у TACTIC замість Промзони стояв Редшир — `maps/pilsen.webp`
    на сайті містить чужі байти (ETag 18.05.2026, 94590 байт); MAPS був
    правильний (`extracted_maps/114_czech.png` = піксель-у-піксель `mmap.dds`).
    Сайт зберігає зображення як `maps/{name}{timestamp}.webp` (поле `R2ImageURL`,
    Cloudflare R2), а шаблон `maps/{name}.webp` вказує на legacy-об'єкт, що не
    завжди належить тій мапі.
  - **Корінь:** `sync_all` брав назву з `id` картки і будував URL із назви;
    після редизайну картки мають `data-name`/`href` (без `id`) — тобто повний
    sync знаходив би 0 мап («МАПИ НЕ ЗНАЙДЕНО»). Три споживачі дублювали той
    самий шаблон: sweep `map_manager` ×2 (додавання + ETag) і `main._bg_sync`.
  - **Фікс:** `map_updater._card_entry` (назва `data-name` → `href` → `id`;
    URL з `<img src>` картки з відрізаним `Card`-суфіксом = повнорозмірний
    об'єкт, без `<img>` — fallback-шаблон) + `map_updater.resolve_site_url(eng,
    links)` — спершу реальний запис із `map_links.json`, інакше legacy-шаблон;
    ключі нормалізуються (`Empire's Border` клієнта ↔ `Empires Border` сайту).
    `map_links.json` тепер єдине джерело правди про URL.
  - **Дані Pilsen:** `map_links["Pilsen"] = …/pilsen1779159262103.webp` →
    `download_single_map` → 70806 байт, corr **0.763** (клієнт `114_czech`) /
    0.1497 (Редшир); `ensure_map_background` → `ok`; маніфест `114_czech`
    переведено на ETag реального об'єкта → sweep отримує 304 без перекачки.
  - **Верифікація (#1471):** ast ×3 — 0 помилок; харнесс 28 кейсів
    (`_card_entry` + `resolve_site_url`; для всіх 44 наявних мап — 44/44
    той самий URL, тобто поведінка без змін); `test_scheme_coords.py` 14/14;
    список мап у 10 комбінаціях — 45 рядків, 0 дублікатів, Нібельбурґ 23-й,
    позиції TACTIC ≡ MAPS; фони 45 папок — 0 невалідних (0.73–0.97).
  - Повний `sync_all` **не запускався** навмисно: він оновив би URL всіх 44 мап
    на timestamped-об'єкти → перекачка вже працюючих фонів (з перевіркою гварда).

- **Допомога (F1) і міні-допомога синхронізовані з кодом** (останнє оновлення
  допомоги — `8660d15`/`61c1d32`, відтоді 43 коміти; правка тільки контенту,
  без змін логіки):
  - **PALETTE:** перший рядок палітри нарешті відповідає коду —
    `Select, Move, Marker, Arrow, Brush + class icons LT, MT, HT, TD, SPG`
    (раніше в допомозі лишався старий порядок `marker, arrow, brush + icons`);
  - **DRAWING:** механіки, яких у допомозі не було — `V` (виділення),
    `Move tool / Alt` (підказка з авто-виділенням, #2011/#2012),
    `Shift + LMB` (множинне виділення), `Del / Esc` (злито в один рядок),
    `Arrow tip` (перетяг кінця стрілки — використано вже наявний ключ
    `help_ctrl_arrow_drag`); прибрано застарілий рядок `Ctrl + drag arrow`
    (тепер ідучи під `Arrow tip`) і дубль `Ctrl + LMB + drag` (той самий рух
    описано в секції Window Control як `LMB / Ctrl+LMB`);
  - **EDITOR:** `LMB / Ctrl+LMB` + гейт-підказка `help_armed_hint`
    («після F8 Unlock або подвійного Ctrl; Shift+↑↓ = контраст») замість
    загального «window controls»; рядки `↑/↓`, `←/→` лишились, `Shift+↑↓`
    як окремий рядок прибрано (покрито підказкою);
  - **SETTINGS:** додано 4 відсутні налаштування — `Set WoT path`,
    `Scale drawing to screen (DPI)`, `mode_overlay`, `use_mod`; тексти
    звірені з кодом, а не вигадані (`ui_manager.py:427/434/456-459`,
    `main.py:1542-1555` — оверлей і мод взаємовиключні);
  - **міні-допомога (сплеш TACTIC):** рядок `LMB:` тепер має гейт
    `(after F8 / double Ctrl)` (ключ `mini_unlock_hint`), і додано підтвердження
    походження фонів `Backgrounds are verified against the game client minimap`
    (новий ключ `tactic_source_note` — сам `tactic_maps_source` НЕ чіпав,
    бо він конкатенує URL на `map_renderer.py:317-318`);
  - **клавіші:** `+12` ключів (280 → 292), жодного видалено; 13 невживаних
    ключів — усі попередні, не чіпав;
  - **геометрія оверлея під контролем:** wrap у рядках (`row` 460,
    `hint` 700, `frow` 540) + злиття чотирьох пар рядків — оверлей
    1049×1008 → 1334×1050 і влазить у 1920×1200. Перше наскрізне вимірювання
    дало 1280×1239 (не влазив по висоті) — виправлено саме цими змінами;
    нові ключі лишаються англійськими до першого Google-перекладу при старті
    (AppData `locales.json` не чіпали, #1219);
  - **верифікація (#1471):** ast-parse 52 файли — 0 помилок; харнесс ключів —
    120 ключів допомоги/міні-допомоги, 0 відсутніх, 0 дублікатів top-level;
    смоук оверлея — 200 віджетів, 157 label, 0 missing-label; друк усіх рядків
    оверлея (ручний розбір); `test_scheme_coords.py` 14/14.
- **`admin_version.txt`: 1.0.52 → 1.0.53** — адмін-дист зібраний 25.10 19:24 не
  містить фіксу `7b499a4` (19:31), тому перед перезбіркою версія піднята (#1446).
- **`.gitignore`:** додано `*.bak_pre_wipe` — бекапи перед-wipe схем не комітимо
  (лежать локально, #2033).
- **`public/locale`:** експорт локалізації тепер `uk.json` (мова клієнта),
  `en.json` прибрано — артефакт запуску з українським клієнтом
  (`language_module.export_locale_json()`).

## 26.10.2026

**Реліз v1.0.80 Beta (27.10.2026):** останній реліз лінії v1. Увійшли: IMAGE GUARD
(26.10) + синхронізація допомоги/міні-допомоги (27.10) + адмінка 1.0.53.

**Білд:** `python build.py 1.0.80` — Python 3.12.7 / PyInstaller 6.20.0, 3257
дата-файлів; EXE 31.2 MB, Launcher 35.8 MB (bundle verification PASSED), Tray
Watcher 7.9 MB, NSIS `SM_WoT_Assistant_Setup_v1.0.80_Beta.exe` 318.4 MB, Portable
ZIP 358.6 MB, маніфест 374,833 B; verification PASSED (maps 53 / extracted_maps 111 /
icons 1286); **GitHub release `v1.0.80 Beta`** (audit PASSED) → **RTDB
`versions/1_0_80` + `latest`** (HTTP 200, audit PASSED, `download_url` збігається) →
news (HTTP 200).

**Smoke:** `dist/SM WoT Assistant v1.0.80/` → заголовок `<SM WoT Assistant v1.0.80 Beta>`,
вікно створене, чистий kill.

**Release Cleanup Protocol (#1497):** dist → 5 (1.0.76–1.0.80); GitHub → 5 релізів
(v1.0.75 видалено, тег лишився); RTDB `versions/` → 6 ключів (1_0_75 → null
адмін-токеном, перевірено GET=null).

**Адмінка:** `admin_version.txt` → 1.0.53 (#1446) → `python build_admin.py` —
EXE 31.6 MB, `_internal` 107 entries + `python312.dll` ✓,
`_internal/admin_version.txt` = 1.0.53 (guard PASSED); запущену адмінку перед
збіркою вбито (docs/release.md:64).

**Знайдено під час релізу (не регресія):** `build.py:pull_base_schemes()` отримує
**401** на RTDB `base_schemes` — і з API-ключем, і з адмін ID-токеном, хоча
локальний `database.rules.json:77` задекларований як `".read": true`. Тобто
задеплоєні правила RTDB не збігаються з файлом у репозиторії (остання правка
`database.rules.json` — 01f4ec7, 23.09.2026). Наслідок: у бандл іде локальний
`base_schemes.json` (`{}`, 3 байти) — **так само було і в 1.0.79**
(`dist/SM WoT Assistant v1.0.79/_internal/base_schemes.json` = `{}`), тобто
реліз не гірший за попередній. Потрібне окреме рішення: або deploy правил, або
pull через токен/інший вузол.

**Стан:** тег `v1.0.80` (коміт 0966902 = VERSION bump) — точка відкату релізу;
`api-integration` фіксується як фінальний стан v1, подальша робота над v2 іде на
новій гілці `v2` (v1-стан лишається недоторканим).

**RTDB rules deploy + `base_schemes` (27.10.2026, після релізу, гілка `v2`):**
живі правила RTDB не містили вузол `base_schemes` — коміт 01f4ec7 (23.09) додав
його в `database.rules.json` разом з `news`, але deploy після цього коміту не
робився, тож діяв root `.read: false` → **401 на `base_schemes.json` і з
API-ключем (`build.py:pull_base_schemes`), і з адмін ID-токеном** (сам токен
валідний: `installations` з ним → 200). Через це бандл **1.0.79 і 1.0.80** їхав
з `base_schemes.json = {}` (3 байти), а клієнтський `fetch_base_schemes_sync()`
мовчки повертав `{}`; вузол виявився порожнім (`null`) — 27 локальних
`is_base`-схем у нього не потрапляли. Зроблено:
- `firebase deploy --only database` з репозиторного `database.rules.json` →
  поведінковий дифф (REST `.settings/rules.json` не читається навіть з токеном)
  **17/18 → 18/18, 0 розбіжностей**;
- сід 27 локальних `is_base`-схем у RTDB адмін-токеном (PUT `base_schemes/{id}`,
  формат той самий, що й `firebase_drawings.publish_base_scheme`) → 27/27;
- `pull_base_schemes()` → **`base_schemes.json` = 27 схем (~900 КБ)** замість `{}`;
- хардening: `pull_base_schemes()` тепер **FATAL на 401/403** (білд зупиняється з
  підказкою `firebase deploy --only database`), 5xx/таймаут — попередження як
  раніше, порожній вузол (`null`) → легальний `{}`.

Верифікація (#1471): ast `build.py` OK; ізольований тест функції **5/5**
(401/403 → `SystemExit(1)` + файл не чіпався, 500 → попередження + файл цілий,
200 dict → запис, 200 null → `{}`); живий pull → 27 схем; повторний 18-вузловий
probe → 18/18. Патч-реліз 1.0.81 **не робимо** — оновлений seed поїде в перший
білд v2 (рішення користувача). Документація: `docs/firebase.md`, секція
«RTDB rules = джерело істини + обов'язковий deploy».

**Реліз 1.0.81 Beta (27.10.2026, патч-реліз — рішення користувача після
фінального v1):** зібрано на гілці `v2`, дельта від 1.0.80 = **0 змін коду
клієнта** (тільки сід + гард білду + документи).
- **Зміст:** `base_schemes.json` = 27 схем у бандлі (904 581 байт) замість `{}` —
  базові схеми нарешті доходять до звичайних користувачів (єдиний шлях
  доставки — бандл, `main.py:359`); FATAL-гард `build.py:pull_base_schemes`
  на 401/403; секція RTDB rules у `docs/firebase.md`.
- **Білд:** префлайт `test_scheme_coords.py` 14/14; PyInstaller 6.20.0/Py3.12.7,
  3257 датафайлів; EXE 31.2 MB, Launcher 35.8 MB (bundle verification PASSED),
  Tray Watcher 7.9 MB, NSIS 318.5 MB, Portable ZIP 361.7 MB; у лозі ключовий
  рядок `[BUILD] base_schemes.json: 27 schemes from RTDB`; Verification PASSED;
  GitHub release audit PASSED (`name='v1.0.81 Beta'`, `prerelease=True`) →
  RTDB `1_0_81` + `latest` audit PASSED (download_url) → news (HTTP 200).
- **Смоук:** титул `<SM WoT Assistant v1.0.81 Beta>`, чистий kill; у бандлі
  `_internal\base_schemes.json` = 904 581 байт, 27 схем, усі з `elements`;
  AppData не зачіпався (saved_schemes.json: 34 записи / 27 `is_base`, mtime 24.10).
- **Cleanup #1497:** dist → 5 (1.0.77–1.0.81); GitHub → 5 (реліз **v1.0.76**
  видалено, тег лишається); RTDB → `1_0_76` = null (5 + `latest`).
- **Теги:** `v1.0.81` (від білду) + **`v1.0.81-final`** — точка відкату v1
  перенесена з `v1.0.80-final` (той видалено local+remote; коміт 80-го залишається
  під тегом `v1.0.80`). Гілка `api-integration` не чіпалась; робота триває на `v2`
  (HEAD `e9a75cc chore: bump to v1.0.81`).

## 26.10.2026

- **IMAGE GUARD: системна верифікація тактичних фонів проти мінікарти клієнта.**
  - **Привід (дві скарги):** у TACTIC замість Промзони малювався Редшир; Нібельбурґ
    у TACTIC стояв останнім у списку (у MAPS — 23-й), через що виглядав як дубль
    «в іншому місці». Обидві причини — у даних, не в коді списку.
  - **Корінь 1 (чужа картинка):** фони TACTIC качаються зі стороннього сайту
    (wotmapsbyyaya.com) і приймались будь-які байти — достатньо HTTP 200 +
    >1000 байт; жодної звірки з грою не було. `maps/Pilsen/map.webp` містив
    терен Редширу: corr 0.186 з `extracted_maps/114_czech.png` проти 0.879 у
    валідних; сайт і зараз віддає ті самі байти (`pilsen.webp`, ETag
    `9a0d4e9f…` з 18.05.2026 — MD5 локального файлу збігається з live-відповіддю).
    MAPS не зачеплений: усі 73 `extracted_maps/*.png` піксель-у-піксель
    ідентичні `mmap.dds` із `spaces/*.pkg`.
  - **Корінь 2 (відсутній фон):** `maps/Nibelburg/map.webp` не існує (сайт не має
    цієї мапи), тому `_tactic_image_exists` → False і з 23.10.2026 (b4f2148)
    мапа переносилась у кінець TACTIC-списку. Дублікатів у коді немає —
    `212_epic_random_valley_sm25` виключений і в `_EVENT_MAP_IDS`, і порожніми
    `gameplayTypes`, плюс name-dedup (`map_manager.py:1051`).
  - **Рішення (data-фікси + guard, без змін логіки списку):**
    1) `maps/Pilsen/map.webp` замінено мінікартою клієнта `114_czech.png`
       (1024×1024 WEBP, corr=1.0; різниця координат 0.000 — наявні схеми не
       з'їдуть, бо простір координат image-fraction, #2033);
    2) `maps/Nibelburg/map.webp` створено з `212_epic_random_valley.png` —
       мапа повернулась на 23-тє місце, списки TACTIC і MAPS тепер ідентичні;
    3) **guard** у `map_updater.py`: `verify_image_for_name()` (відхилення
       чужих байтів при завантаженні — файл не пишеться), `verify_map_background()`
       (звірка наявного фону), `ensure_map_background()`/`ensure_local_backgrounds()`
       (офлайн-ремонт/створення з мінікарти), Pearson по 96×96 сірих, поріг 0.5
       (валідні 0.730–0.968, медіана 0.908; чужі 0.186/0.397);
    4) `map_manager._detect_pending_tactic_maps` викликає
       `ensure_local_backgrounds()` ДО мережевого sweep (офлайн, ~2.3 с на 45
       мап), а при відхиленні завантаження фіксує ETag лише якщо локальна копія
       валідна — інакше добовий sweep качав би ті самі байти щодня.
  - **Наслідки для майбутнього:** мапа без фону на сайті більше не ховається в
    хвості — вона отримує фон з клієнта; чужа картинка з сайту більше не
    потрапить у білд. Клієнт гри лишається джерелом істини, сайт — тільки
    накреслення поверх мінікарти.
  - **Верифікація:** ast-parse 4 файлів; dry-run guard (45 кандидатів, 43 ok /
    1 wrong / 1 missing, дзеркало `_resolve_tactic_folder` — 0 розбіжностей);
    відмова/прийом реальних байтів (`Redshire`-байти для `Pilsen` → (False, 0.186));
    ідемпотентний повтор (45 ok, 0 змін, 2.26 с); мережа (Pilsen 304 — перекачки
    не буде, Nibelburg 404, Nordskar 304); повний sweep end-to-end 49.6 с без
    завантажень і подій; харнесс списків 10 комбінацій — PASS, 45 рядків, 0
    дублікатів, позиції TACTIC == MAPS, Нібельбурґ 23-й в обох.
  - **Файли:** `map_updater.py` (+235), `map_manager.py` (+57),
    `maps/Pilsen/map.webp` (замінено), `maps/Nibelburg/map.webp` (новий).

## 25.10.2026

- **Адмінка v1.0.52: єдиний стиль Treeview (шапка+обводка) по всій адмінці.**
  - **Привід:** у новій секції <Tactic Map Updates> титул-бар і обводка були БІЛІ
    (дефолтний clam `#dcdad5` + 3D-рамка) — у той час як усі інші секції темні
    з золотими заголовками. Аудит: той самий білий дефолт мали ще `Err.Treeview`,
    діалоги Queue drill і ErrDrill — тобто проблема була класовою, не локальною.
  - **Єдине джерело правди:** хелпер `_admin_tree_style(style, name)` у
    `admin_ui/panels_content.py` (темний стиль: тіло `#12141C`/`#DDE0EA`,
    шапка `#181B26`/`#D4A843` bold, borderwidth 0) — застосовано до ВСІХ 8
    Treeview панелі/діалогів (SiteMaps, Errors, Builds + queue-drill повторно,
    `_drilldown_errors`, ErrDrill ×2).
  - **Корінь білої обводки (піксельні зонди 25.10.2026):** 2px світло-сіра
    рамка навколо тіла дерева малюється **елементом `Treeview.field`** у
    темі clam — НЕЯВНО, незалежно від `borderwidth=0`, `relief`, `lightcolor`/
    `darkcolor` чи ключа `border` у layout (усі варіанти перевірено зондами:
    білий вбивається лише lightcolor/darkcolor, сірий — лишається). Рішення:
    `style.layout(f"{name}.Treeview", [("Treeview.treearea", {"sticky":"nswe"})])`
    — без field рамки не малюється, фон дає style `background=#12141C`,
    рядки — `fieldbackground`; шапка не залежить від field. Доказ: зонди
    `D:\TMP\probe6_sweep.py` / `probe7_treearea.py` (CLEAN на всіх ребрах).
  - **Верифікація (#1471):** AST ×2 + smoke-імпорт `admin_ui` OK; харнесь
    `_archive/scripts/harness_site_maps_2026_10_23.py` **60/0 PASS**
    (стаб `_StyleStub` доповнено методом `layout`); зонд через РЕАЛЬНИЙ
    хелпер — CLEAN (0 білих/сірих пікселів). Перезбірка `build_admin.py` →
    **v1.0.52** (guard `_internal` OK, 107 entries); PrintWindow-знімок
    підтвердив: Ver 1.0.52, Time/Event золотом, обводки немає, інші секції
    без змін.
  - **Правило (надалі):** будь-який новий Treeview в адмінці — ТІЛЬКИ через
    `_admin_tree_style` (жодного самостійного `style.configure(...Treeview...)`).


## 24.10.2026

- **Адмінка v1.0.51: перезбір + інцидент втрати admin_settings.json + фікс класу.**
  - **Перезбір:** запущена адмінка була старою dist-збіркою від 11.09.2026 (Ver 1.0.50 — на скрині),
    у якій не було ні `service_events`-опитування (b4f2148), ні секції «Tactic Map Updates»
    (a645bb5). Старий процес закрито → `python build_admin.py` (локально, гейта git нема) →
    EXE 31.6 MB, `_internal` 107, бандл `admin_version.txt=1.0.51`. Жива перевірка на скрині:
    **Info → Ver 1.0.51** + заголовок **«Tactic Map Updates»** в самому низу стека (збережений
    порядок панелей не містить нової → додається в кінець; шапка перетягується drag-to-reorder,
    `admin_panels_layout.json`). Секція порожня («No site map updates yet») — очікувано:
    `service_events` поки без подій.
  - **Інцидент (моя помилка верифікації):** тимчасовий фіп `start_minimized` через PowerShell
    `Set-Content -Encoding UTF8` записав файл з **BOM** → Python `json.loads('\ufeff...')` кидав →
    `_load_settings()` мовчки повертав `{}` → стартовий авто-детект `wot_path`
    (main_window.py:101-102) зберіг **порожній dict + wot_path** → `admin_settings.json`
    знищено до 56 байт (втрачено: `start_with_windows`, `lang`, `community_linked`, `language`,
    `window_w/h/x/y`, `launch_on_game_start`; відомі значення відновлено: `wot_path` +
    `start_minimized=true`; геометрія перезапишеться при ресайзі, решту — перечілити в Settings).
  - **Фікс класу (`_load_settings`):** читання `encoding="utf-8-sig"` (BOM більше не вбиває
    парсинг) + пошкоджений файл більше НЕ знищується мовчки — перейменовується в
    `admin_settings.json.corrupt-<ts>` (патерн safe_io; доказ зберігається, далі працює свіжий
    dict). Тест-фірст (#1471): `_archive/scripts/harness_settings_bom_2026_10_24.py`
    (AST-виділення, APPDATA в тимчасову папку) — **ДО фіксу 5/3** (BOM → `{}`, без rename),
    **ПІСЛЯ 8/0 PASS**; AST + смоук-імпорт `admin_ui.main_window` OK. Фікс у наступній збірці
    `build_admin.py` (запущений процес працює зі старим кодом — перезапуск адмінки підхопить
    і фікс, і відновлений файл налаштувань).
  - **Правило (див. пам'ять):** JSON у `%APPDATA%` ніколи не писати PowerShell
    `Set-Content -Encoding UTF8` (BOM) — або Python, або
    `[IO.File]::WriteAllText($path, $t, [Text.UTF8Encoding]::new($false))`.


## 23.10.2026

- **Тактичні мапи сайту: Нібельбурґ у TACTIC + трекінг додавань/змін + сповіщення адмінки.**
  - **Причина:** `212_epic_random_valley` (Нібельбурґ) є в клієнті (PNG у `extracted_maps/`), але
    ховався з TACTIC: (1) у `MAP_NAMES_EN` була лише event-версія `_sm25`; (2) фільтр
    `_tactic_image_exists` виключав мапи без `maps/<folder>/map.webp`; (3) сайт
    `images.wotmapsbyyaya.com/maps/nibelburg.webp` → 404 (мапи на сервері ще немає).
    Спека користувача: якщо мапа у клієнті є, а на сайті ні — показувати порожнє вікно з написом
    «тактичної схеми для цієї мапи ще нема», а не ховати мапу зі списку.
  - **`config.MAP_NAMES_EN`:** додано `"212_epic_random_valley": "Nibelburg"` (до першого успішного
    probe — інакше URL без назви → 404 → постійний `unavailable_tactic_maps.json`; список наразі
    `["59_asia_great_wall"]` — Нібельбурґ ще не отруєний).
  - **`map_manager.load_map_list`:** TACTIC-фільтр замінено на стабільний розподіл «з картинкою
    перші, без — в кінці» (двічі: до дедупу за display-назвою, щоб дедуп віддав перевагу
    зображеному, і після сортування, яке розриває порядок). `_tactic_image_exists` лишився для
    розподілу. У не-Public групах мапа без схем у групі як і раніше фільтрується.
  - **`translations.tactic_no_map`:** «This map is not yet available for TACTIC mode» →
    «No tactical scheme for this map yet» (кеш locales.json самозагоюється за en_snapshot).
  - **`map_updater.py` — лені-імпорти selenium:** `from selenium import ...` (рядки 8-12) перенесено
    всередину `sync_all()` — єдиного споживача webdriver. `import map_updater` тепер працює без
    Chrome: `download_single_map()` (requests) та клієнтський трекінг мап не залежать від selenium.
    Корінь-фікс класу помилок `map_manager.py:541 No module named 'selenium'` (мережеві
    HEAD-перевірки помирали ще до запиту).
  - **Інцидент (той самий power-loss клас):** робоча копія `map_updater.py` (незакомічена спроба
    переписування, 8207 байт) знищена до нулів. Відновлено з git (v1.0.54, 193 рядки, повна
    версія з `download_single_map`) + лені-імпорти. Джерельні .py захищені git; користувацькі
    JSON — `safe_io` (22.10).
  - **Трекінг змін на сайті (`_detect_pending_tactic_maps`):** окрім наявного «додавання» (HEAD →
    200: завантаження; 404 → unavailable) додано детект **змін**: умовний HEAD `If-None-Match` за
    маніфестом `USER_DATA_DIR/site_maps_manifest.json` (`{etag,last_modified,size}`, атомарно через
    `safe_io`); baseline першого запуску пише ETag **без** події; різні ETag → перекачка + подія
    `map_changed`. Мережева помилка HEAD більше НЕ додає в unavailable (раніше таймаут = постійне
    отруєння; добовий sweep має шанс повторити). **404 теж НЕ додає в unavailable**: з добовим
    sweep постійний blacklist отруїв би Нібельбурґ першим ранковим запуском (сайт його ще не має),
    і після появи мапи на сайті завантаження ніколи б не відбулось — наявний skip-список
    (legacy `59_asia_great_wall`) лишається для старих записів, нові не записуються.
    Гард `_sweep_running` — без накладань потоків
    (startup + добовий цикл). Скидання `unavailable` при зміні версії сайту не додається
    (захист від деніалу).
  - **Події → адмінка:** `service_messages.log_event_now()` (новий) — `log_event` + негайний
    `try_flush_service_messages()` у фоновому потоці (подія досить у чергу перед flush —
    durability). Категорія `site_maps`, RTDB `service_events` (`.write: true` без токена,
    `.read: auth != null` — правила НЕ мінялись, деплою немає). Клієнт додає/оновлює мапу →
    POST → адмінка балоном+логом за життя сесії.
  - **Адмінка (`admin_ui`, `admin_version` 1.0.50 → 1.0.51):** `admin_backend/data.py:
    read_site_map_events()` (GET `service_events` з admin-токеном, фільтр category=site_maps);
    `AdminApp._check_site_map_events()` у `_loop` з гейтом 86400s (`site_events_last_seen` в
    `admin_settings.json`; ключ `timestamp|message`; без стану → всі наявні; перший тік — одразу
    при старті). Доставка worker→main через `_site_events_result` + `_bg_poll` (пам'ятник #1598 —
    жодних Tk-викликів з потоку). Балон групується: 1 подія → її текст, N → «N site map updates»
    (унікалізовані, ≤5 у тексті).
  - **Живе перемикання вікна:** якщо додана/оновлена мапа зараз показана (`current_map_eng`) —
    `root.after(0)` → `show_main_splash()` (без аргументу: картинка вже існує → мапа) +
    `painter.redraw()`. Порожнє вікно змінюється на мапу без перезавантаження вікна і без
    крадіжки фокусу. #2006 (es/undo) недоторканий — on_map_select НЕ викликається.
  - **Кадентність (спека користувача):** клієнт — sweep при старті (наявні місця:
    check_game_version + швидкий шлях) + раз на добу (`after(86400000, _daily_site_map_sweep)` у
    `_on_startup_ready` з re-arm); адмінка — при старті + раз на добу. Щогодинні/щохвилинні
    перевірки відхилені.
  - **Не чіпалось (свідомо):** мертва retry-черга `_check_pending_tactic_maps` (main.py) —
    `pending_tactic_maps.json` не існує, `_tactic_sync_needed` ніколи не True; `sync_all()` сайту
    (окремий механізм, не трекінг); `database.rules.json` (service_events вже `.write: true`).
  - **Секція «Tactic Map Updates» в адмінпрограмі (спека користувача: «будь-яке оновлення на
    сайті з тактиками повинно відображатись в адмінпрограмі»):** нова панель `SiteMapsPanel`
    (`admin_ui/panels_content.py`, за зразком ErrorsPanel) — Treeview Time|Event, newest-first,
    cap 50, empty-state «No site map updates yet»; реєстрація `add_panel("sitemaps", "Tactic Map
    Updates", ..., width=350)` між Community і Errors. Рендер **тільки з кешу**
    `app._site_events_list` — без мережі на головному потоці. Кеш оновлює той самий добовий
    воркер `_check_site_map_events` (старт + 86400s — кадентність не змінена): успішний fetch →
    кеш=події + `_site_events_ping=True` **незалежно від дедупу балонів** (секція показує всю
    історію, навіть якщо сповіщення вже бачили ці події); помилка мережі → кеш НЕ чиститься.
    Доставка через `_bg_poll`: ping → `after(0)` → точковий refresh ТІЛЬКИ своєї панелі (не весь
    dock — не форсує важкий errors-фетч). Балон/лог-дедуп недоторканий. Верифікація #1471:
    харнесс `harness_site_maps_2026_10_23.py` розширено розділами 8-10 (кеш/ping, панель з
    customtkinter/ttk-стабами, AST-реєстрація) — **60/0 PASS**; смоук-імпорт обох модулів OK
    (customtkinter у .venv-1).



## 22.10.2026

- **ЗАХИСТ ВІД РАПТОВОГО ВИМКНЕННЯ ПК (power-loss) + фікс «перше відкриття мапи без схем».**
  - **Інцидент:** `%APPDATA%/SM WoT Assistant/map_drawings.json` після збою живлення = 1 017 517 байт,
    **100% нулів** (mtime 22.10 20:43); `saved_schemes.json` (20:42) цілий. Корінь: звичайний
    `open(path, "w")` без fsync — живе вимкнення фіксує розмір файлу, але не дані; далі `load_json`
    мовчки повертав `{}` → малюнки «зникали», наступний save добивав файл (41 → 6 мап).
  - **`safe_io.py` (новий модуль):** `write_json` — атомарний запис `*.tmp → flush+fsync → os.replace`;
    `read_json` — самозагоєння: пошкодження (garbage / порожній / нульовий) → доказ
    `*.corrupt-<ts>` (не знищувати) → відновлення з `*.bak` → інакше default + `report_fallback`
    (admin.html Errors, канал #1889). Ротація `*.bak` = один раз на сесію з валідного стану,
    ТІЛЬКИ файли `config.USER_DATA_DIR` (бандл — без змін, стара поведінка).
  - **Підключено (затверджений обсяг):** `data_manager.load_json/save_json` (settings, map_drawings
    та всі виклики), `tactics_manager._load_db/_save_db` (saved_schemes), `locale_manager.save_locales`,
    запис settings у `language_module.setup()`.
  - **Симптом «при першому відкритті мап схем немає, після повторного вибору з'являються» (той самий
    інцидент):** канва бралась із знищеного map_drawings, а автозавантаження схеми навмисно вимкнене
    (варіант Б #2014 — авто-завантаження знищувало наявний вміст канви). Фікс:
    `_maybe_autoload_displayed_scheme` (main.py) на **порожню** канву через `after(0)` викликає той самий
    шлях ручного вибору `_on_saved_scheme_select` (на порожній канві діалоги «зберегти/скинути»
    пропускаються, main.py:2016). Гарди `_autoload_scheme_if_blank`: канва заповнилась / es прив'язана /
    вибір користувача змінився / мапа змінилась / `_scheme_switch_in_progress` → пропуск. Наявний вміст
    НІКОЛИ не підміняється — #2014 недоторканий.
  - **Середовище (діагностика логів):** помилки `map_manager.py:541` (`No module named 'selenium'`) та
    `[SERVICE] Batch translate FAILED` давав НЕКОРЕКТНИЙ venv — після збою запуск ішов з `.venv`
    (Python 3.14, selenium/deep_translator відсутні); канонічний `.venv-1` (3.12, як у `.vscode`) містить
    обидва пакети. `build.py` вимагає 3.12 — запускати і збирати з `.venv-1`.
  - **Перевірка (#1471):** харнесс `_archive/scripts/harness_safe_io_2026_10_22.py` **52/0** — ast ×6,
    атомарний запис (невдалий запис не чіпає оригінал, stale `*.tmp` ігнорується), ротація `.bak`
    (один раз), гілки відновлення (garbage / нульовий / без бекапа / бандл поза user-data), Е2Е через
    AST-витягнуті з main.py методи: порожня канва → завантаження + es + save_drawings; 9 негативних
    сценаріїв гардів. Старі малюнки з бекапа `bak_pre_wipe` (13.10) не відновлювались — користувач
    підтвердив, що всі схеми цілі.

## 17.10.2026

- **СПОВІЩЕННЯ ПРО ПОМИЛКИ МОДА — фікси після першого запуску (false positive 02:00 + clobber).**
  - `tray_watcher.py` + `log_reader.py` (сигнатури дзеркаляться, міняти разом): package-сигнатура вимагає
    error-ключове слово — реальний УСПІШНИЙ рядок `Mod package '.../sm_tactics.wotmod' loaded` (16.10 16:49:54)
    більше НЕ спрацьовує (був першим snippet у вікні → fake-балон о 02:00); ASL one-line
    `failed to load mod_sm_tactics.pyc: ... ImportError` (реальні помилки 15.10) додано як окрему сигнатуру;
    `.pyc`-рядки ASL лоадера більше НЕ озброюють вікно пари File→Error (тільки traceback
    `File "...mod_sm_tactics.py"` з негативним lookahead `(?!c)`).
  - **Staleness-гейт** (`_installed_mod_mtime` + `_error_is_fresh` / `_mod_error_stale`): game.log —
    append-only без ротації (#2053), backward-вікно 2MB містить помилки старих білдів. Сповіщення ТІЛЬКИ якщо
    таймстамп помилки новіший за mtime встановленого `mods/<ver>/sm_tactics.wotmod`; mod_mtime None → гасимо
    (відсутність файлу окремо сповіщає B2). Реплей реального лога (18.8MB, 3 ImportErrors 15-16.10):
    0 сповіщень (усі пригнічені як старі). LogWatcher отримав `wot_path=` (main.py) для гейту backward-скана.
  - **`_sync_mod` guard (#clobber 16-17.10):** ніколи не затирати новіший dst старішим src за mtime —
    вчора src із `_internal` (13.10, 297777B) затер зфіксований 16.10 білд (298906B) у `mods/2.4.1.0/`
    лише за різницею розмірів. Екстрений ремонт: root копія (298906) → `_internal` + `mods/2.4.1.0/`,
    hash-верифікація.
  - Перевірка (#1471): харнесс `_archive/scripts/harness_mod_error_notify_2026_10_16.py` (v2) **69/0** —
    package-loaded no-fire, ASL one-line fire, ASL-success no-arm, staleness unit (fresh/stale/no-ts/no-mod),
    sync-guard (newer-dst-not-clobbered / older-synced / missing-copied), LogWatcher backward stale-suppressed
    + fresh-fires, AST ×5. Реплей реального game.log з реальними settings: SUPPRESSED (correct).
  - `tray_watcher.exe` перезібрано (7.9MB, 17.10 03:24) та встановлено (`%LOCALAPPDATA%\SM WoT Assistant\`).

## Механiзм сповiщень про помилки мода: LogWatcher-детекцiя + watcher balloon + B2-доставка (16.10.2026)

**Проблема:** поломка мода пiсля оновлення клiєнта (приклад: g_entitiesFactories, 2.4.1.0) лишалась повнiстю тихою — гра писала traceback у game.log, але нiхто не дивився. Iнший клас тихої поломки: файл мода взагалi не потрапив у mods/<версiя>/ (вiдсутнiсть файлу не лишає слiдiв у логу — пункт меню просто зникає).

**Сигнатури (з реального game.log 16.10.2026, без вигадок):**
- import-pair: `File "...mod_sm_tactics.py"` → протягом 4 наступних рядкiв keyword (Error/Exception/Traceback/failed/not found) — ловить двостроковий traceback (File-рядок сам не мiстить слiв Error);
- `[SM Tactics] ... failed|not found|Error...` — власнi LOG.error мода (init failed, loadView failed, battle app not found...);
- `Mod package ... sm_tactics ... load error` (#2025 клас).
Навмисно НЕ ловить: логування успiху ([SM Tactics] ready/view registered/NO SCHEME) та помилки стороннiх модiв (Aslain тощо, #2041). Dedup: LogWatcher — по snippet (iдентичний раз, рiзнi окремо); watcher — один balloon за iгрову сесiю.

**Два виконавцi без дублювання сповiщень (координацiя _notify_mod_error):**
- Програма запущена → LogWatcher ловить наживо (live-цикл кожнi ~2с) → dark_messagebox + report_fallback(level=critical) + console (канал #1889) — watcher мовчить;
- Програма НЕ запущена → tray_watcher сканує game.log раз на ~60с (iнкрементальний offset + 2MB backward-baseline + tail-рядки для цiлiсностi пар на межi чанкiв) → balloon (чистий ctypes Shell_NotifyIconW без iконки-бандлу, ~20с) + прапорець mod_error_pending.json (config.MOD_ERROR_FLAG_FILE) → програма при наступному стартi тихо репортить у Firebase i видаляє прапорець (без другого messagebox — balloon вже був).

**Backward one-shot (#1890):** LogWatcher.start() синхронно сканує останнi 2MB на помилки мода ДО старту потоку (помилка могла бути записана до старту програми); бойовi подiї з цього вiкна НЕ реплеяться. on_mod_error призначається в main.py ПЕРЕД start() (iнакше backward-скан бачить None-колбек).

**B2-доставка ( watcher, ~60с поки гра запущена):** use_mod=true + гра >3 х60s-циклiв + sm_tactics.wotmod вiдсутнiй у mods/<поточна версiя>/ → balloon "Мод не встановлено..." (або "файл вiдсутнiй в iнсталяцiї" якщо немає джерела) + flag-файл. Ловить клас 16.10.2026, коли file-вiдсутнiсть взагалi не видима у логу.

**Файли:** tray_watcher.py (_match_mod_error, _scan_game_log, _show_balloon, _write_mod_error_flag, _notify_mod_error, _check_mod_delivery, main-loop), log_reader.py (_match_mod_error_text — свiдома дубляцiя для standalone-watcher, on_mod_error, backward one-shot, live-детекцiя), main.py (wiring перед start(), _on_mod_error, _process_mod_error_flag), config.py (MOD_ERROR_FLAG_FILE), translations.py (mod_error_title/mod_error_hint).

**Верифiкацiя (#1471):** харнесс _archive/scripts/harness_mod_error_notify_2026_10_16.py — 48/0 (сигнатури x2-копiї, scan incremental/dedup/truncation/chunk-split, координацiя, B2, LogWatcher backward без реплею + live + dedup), AST x5; watcher EXE перезбiр (onefile 7.9MB) + встановлення у %LOCALAPPDATA%\SM WoT Assistant\ + запуск (2 PID = parent+child onefile).


## Фікс мода для client 2.4.1.0: g_entitiesFactories видалено з API клієнта (пункт меню модів не змовився з’явитися), 16.10.2026

**Коріь (доказано game.log 16:51:58):** mod_sm_tactics.py:35 rom gui.Scaleform.framework import g_entitiesFactories, ScopeTemplates, ViewSettings → ImportError: cannot import name g_entitiesFactories. Клієнт **2.4.1.0 видалив цю атрибут** (0 входжень у 12933 модулях scripts.pkg; на 2.4.0.2 працювало). Мод падав ЇОН ІМПОРТІ → init() не виконано → реєстрація ModsSettingsAPI не доходить → пункт меню модів відсутний. План А (папковий синк) працював бездона — це незалежна поломка всередини цього же оновлення (так саме полетів Aslain Script Loader).

**Аудит імпортів (рядки 27-42):** тільки рядок 35 зламаний. Перевірено на scripts.pkg 2.4.1.0: ViewSettings/ScopeTemplates/ComponentSettings ✓ у framework/__init__, EVENT_BUS_SCOPE+g_eventBus ✓ у gui/shared/__init__, ServicesLocator+ppLoader ✓ personality, SFViewLoadParams ✓ loaders, BATTLE_VIEW_ALIASES+MINIMAP ✓ genConsts, IGuiLoader ✓ skeletons/gui/impl, InputHandler.g_instance.onKeyDown/onKeyUp ✓ ✓, helpers/dependency.pyc ✓.

**Фікс (mod/res/scripts/client/gui/mods/mod_sm_tactics.py, 3 місця):**
- рядок 35: без g_entitiesFactories (import ScopeTemplates, ViewSettings);
- новий _entities_factory(): try старий шлях (rom gui.Scaleform.framework import g_entitiesFactories) → except ImportError → rom helpers import dependency + rom skeletons.gui.impl import IGuiLoader → dependency.instance(IGuiLoader).entitiesFactory (той самий шаблон як MIT OpenWG openwg_scaleform.get_entities_factory, який сьогодні вживає XVM на цьому клієнті);
- _setup_view_framework: actory = _entities_factory() → actory.addSettings(...) (аргументи lias, clazz, swf, layer, None, scope — паралетр з поточною XVM).
- setModTemplate/повна назва меню/init/fini/loadView — не чіпано.

**uild_mod.py:** інкрементальний skip у 
ebuild_swf() — якщо committed SWF новіший за AS3-джерело і шрифтів → вйосить байт-в-байт (проверено живим): Flex SDK лежить у %TEMP% і періодовно втратує файли (	hemes/Spark/spark.css зник між 13.10 і 16.10.2026) — py-only зміна мода не має залежати від тимчасового тулчайника; spark.css відновлено з apache/flex-sdk (raw) для майбутньих перезбоїв SWF.

**Верифікація (#1471):** харнесс _archive/scripts/harness_mod_factory_2026_10_16.py **9/0** (ast.parse, compile, стара гілка старого клієнта, нова гілка 2.4.1 → DI-ланцюг, addSettings з 6 аргументами + 3 addListener + прапорець імпорту, grep: g_entitiesFactories лише всереди резолвера); py2.7 компіляція реальним Python 2.7 — magic 62211 (найсильніша перевірка py2-синтаксу); пакет: ZIP_STORED, 3 ентри, 291.9 KB; інстальовано в mods/2.4.1.0/ (SHA256 збіг, єдина копія, без застарілих папок). Живой-перевірка: запуск гри → прочитати game.log.


## План А: mod-sync у tray_watcher + безумовний автозапуск спостерігача (мод завжди в актуальній папці гри), 16.10.2026

**Контекст:** після патчу гри 2.4.1.0 мод зник — `mods/2.4.1.0/` порожня, файл лишився у `mods/2.4.0.2/` (гру видалила стару версійну папку). Корінь: `launch_on_game_start=false` → програма не запущена → `apply_mod_mode()` не виконувався; гірше — `main.py:195-199` при знятому чекбоксі ще й **видаляв** запис HKCU\Run, тож tray_watcher не існував узагалі (`close_with_game` теж був мертвий). Окремо: помилка Aslain Script Loader у грі — незалежний сторонній завантажувач з `res_mods/`, видалено окремо, зв'язку з нашим модом немає (#2041, #2027).

**Зміни (4 файли):**
- `tray_watcher.py`: `_sync_mod(settings)` у стандартному циклі (старт + кожні ~60s): `version.xml` → нормалізація версії регекстом + prefer-наявна-папка (як `map_manager`) → копіювання `sm_tactics.wotmod` (джерело: frozen — `_internal/sm_tactics.wotmod` біля exe, dev — project root) → `_cleanup_stale_wotmods()` прибирає НАШ файл з інших версійних папок (точне ім'я без wildcard #1492; `res_mods/` та сторонні моди не чіпаємо #2041). `use_mod=false` → прибрати наш файл з усіх папок. Джерела немає → no-op (без half-sync). Гейт запуску програми: `_launch_if_enabled(settings)` — ТІЛЬКИ за `launch_on_game_start`.
- `main.py`: `__init__` завжди `_set_windows_startup(True)` + `_ensure_tray_watcher_running()` (більше не залежить від чекбокса — мод-синк + close_with_game тепер працюють завжди). Фікс `_ensure_tray_watcher_running`: `tasklist /fi` обрізає Image Name до 25 символів (`SM WoT Assistant Tray Wat`) → перевірка по `basename[:25]` (раніше повна назва ніколи не збігалась → кожен старт породжував дублікат, який вмирав на mutex 183).
- `ui_manager.py`: `_on_launch_on_game_start` більше не чіпає реєстр — лише зберігає налаштування + ensure (видалення запису при знятті чекбокса прибрано).
- `build.py: copy_data_files()` — бандлить `sm_tactics.wotmod` (джерело для `apply_mod_mode` і нового watcher-синку у frozen-білді); WARNING якщо файл не зібрано через `build_mod.py`.

**Негайно на машині (16.10):** `sm_tactics.wotmod` скопійовано в `_internal` встановлення (бандл раніше не містив мод — причина, чому встановлена програма ніколи не ставила мод сама); новий watcher EXE перезібрано (`build_tray_watcher()`) та встановлено; запис HKCU\Run активний.

**Верифікація (#1471):** харнесс `_archive/scripts/harness_tray_modsync_2026_10_16.py` **27/0** (копіювання, ідемпотентність, перехід версії, use_mod off/on, no-source no-op, порожні settings, fallback `game_version`, гейт запуску, джерело dev/frozen, нечитабельні папки); AST x4; smoke фікса ensure (old check=False → new=True); живий тест: `python main.py --tray` → HKCU\Run записано, watcher стартував, stderr порожній; **живий mod-sync: забрали мод з `mods/2.4.1.0/` → watcher відновив за 65с** (297777 байт, mtime джерела збережений). Тестові процеси після перевірки вбиті.

## One-shot міграція legacy-координат схем (фікс зсуву ~10% + залежності від розміру вікна), 13.10.2026

**Корінь (spread + resize-залежність):** той самий commit `8085639` (02.10.2026). Legacy-елементи (канвас-дроби) після letterbox-фіксу рендеряться як image-дроби → стиснення до центру (±15-20px), а піксельна помилка від ландшафту `|u_old - f|·img_size` **масштабується з вікном** — користувач бачив «повзучку» схеми при ресайзі редактора. Це той самий баг, друга симптоматика.

**Фікс (один, на обидва симптоми):**
- `tactics_manager.py`: чистий конвертер `migrate_legacy_elements()` — `u_new = (u_old·canvas − org)/img_size` (без клампу, точне відновлення намальованої позиції), norm-стемп `"img"`; `migrate_schemes_db()` — файловий рівень + бекап `saved_schemes.json.bak_pre_norm` перед першим перезаписом.
- `painter.py: migrate_legacy_coords()` — конвертація in-memory drawings + бекап `map_drawings.json.bak_pre_norm` + `save_drawings()`.
- `main.py: _maybe_migrate_legacy_norm()` — one-shot (прапорець `_norm_migrated`), виклик з `_finish_startup_overlay` + `map_renderer.show_main_splash` (потрібна валідна геометрія `_map_img_rect`).
- Ідемпотентно: наявний `norm` → пропуск; другий прогін = no-op; бекап не перезаписується.
- Мод: coords у `saved_schemes.json` після міграції = image-дроби = те, що AS3 множить на розмір мінімапи → лягає правильно.

**Верифікація:** харнесс `_archive/scripts/harness_norm_migrate_2026_10_13.py` **30/0** (точність ±1e-9, ідемпотентність, letterbox, x1/y1, без клампу, бекапи, resize-інваріантність: до міграції offset>5px і масштабується, після = 0 на будь-якому розмірі); multi-sel харнесс 36/0; paint-fix харнесс 24/3 (3 FAIL = попередні, підтверджено git worktree на HEAD); AST x4; live-запуск на реальних даних: 539 drawings + 308 scheme elements мігровано, бекапи створені, stderr порожній.

## 13.10.2026 — Повне очищення схем + контракт координат (впевненість на майбутнє)

**Контекст:** після зсуву legacy-схем (коміт `8085639`) користувач вирішив перемалювати все
з нуля. Система координат вже єдина (image-fraction 0..1 над квадратом `img_size`,
`painter._img_rect()`; мод AS3 `px() = [nx·_size, ny·_size]` — той самий простір, калібровано ±1px).
Зроблено повне очищення + зафіксовано контракт, щоб зсув не міг повторитись ніде.

### Очищення (бекапи `.bak_pre_wipe`)
- AppData: `saved_schemes.json`→{}, `map_drawings.json`→{}, `group_schemes_cache.json`→{}, `selected_scheme.json`→видалено
- Root seed `map_drawings.json`→{} (нові встановлення стартують чистими)
- RTDB: `schemes/`→PUT null (GET перевірено = null), `groups/{gid}/schemes`→null + `updated_at` bump
- RTDB `base_schemes/` НЕ чіпав (користувач почистить сам)

### Контракт координат
- `docs/scheme-coords.md` — єдине джерело правди: image-fraction 0..1, top-left origin, y-down,
  квадрат `img_size`; джерело геометрії — ТІЛЬКИ `painter._img_rect()`; norm:"img" обов'язковий;
  таблиця всіх ланок (редактор/firebase/групи/імпорт-експорт/мод) без трансформацій coords.
- `test_scheme_coords.py` (корінь) — постійний регресійний тест, запускати перед білдом:
  round-trip save/load ≡; resize-інваріантність (4 розміри вікна); legacy-зсув існує до міграції
  і зникає після; AS3-паритет формули; firebase/import pass-through без арифметики coords;
  norm-стемпи; валідність JSON-магазинів. **14/0**.

### Верифікація
- `test_scheme_coords.py`: 14 passed / 0 failed
- Live-запуск з порожніми магазинами: stderr 0 байт, без Traceback
- RTDB GET `schemes/` = null

## Схеми здвинулись вниз і вліво: захист координат `norm:"img"` + Shift-множина + груповий рух, 12.10.2026

**Корінь причини (pixel-analysis скриншотів D:\\TMP):** коміт `8085639` (02.10.2026) змінив простір координат схем з канвас-дробів (`x/canvas_w`) на image-rect-дроби (`(x-org)/img_size`). Старі схеми (малюнні за рамкою `border ≈ int(20*min(cw,ch)/800)`) притягуются до центру мапи на ±15-20px (зміряно: Widepark +17px вниз / -19px вліво; Berlin ≈∓13px). У TACTIC це видно як подвоєні лінії (`map.webp` містится запечена схема). Дані Користувача МІШАНІ (додавав/переміщув елементи після 02.10) — автоматична міграція даних ВИМКНЕНА.

**Фікс (forward-only, без міграції даних):**
- `painter.py`: нові створенні і пересутутій елемент отримує `"norm":"img"`; завершення руху теж стамп (одиночний і груповий). **Перетягнувня legacy-елемента ВИПравляє це назавчи** (координати переписуются в image-простір). Ctrl+Z відкачує і norm (`had_norm` snapshot).
- Shift+click = toggle у множині (`_multi_sel`); клік по елементу з множини = груповий рух всії множини; клік поза множиною = одиночне виділення + зняття множини; Shift+клік по порожньому = зняття множини.
- ALL (Ctrl+A): клік по елементі = груповий рух усіх видимих; клік по порожньому = вимкнення ALL.
- Undo: нові типи `move_group` (один запис на групу) і `delete_multi`; Del видаляє множину одним кроком.
- Індикатор (варіант A): без рамок на canvas — кнопки типів усіх вибраних + рядок стану `Selected: N` (`status_selected_n`).
- Мод без змін: `mod_sm_tactics.py:53` читає `saved_schemes.json` напряму, AS3 ігнорує зайві `norm` — мод отримує веб-нормалізовані координати та лягають на мінімапі правильно.

**Верифікація:** AST x5 OK; ізольований harness `_archive/scripts/harness_multi_sel_2026_10_12.py` 36/0. Старий harness 24/3 — ті самі 3 FAIL на чистом HEAD (git worktree) — попередні, не від цьох змін.

---

## Мод без запущеної програми: персистентний вибір + ланцюг fallback (★ → map-base → warn) , 07.10.2026

**Симптом:** закритий desktop → бій → `scheme=None` → мінімап порожній; спроби «прямого читу» зазнавали `no arena geometry` дві доби.
**Корінь:** (1) `selected_scheme.json` стирався в `on_battle_ended` і перетирався в `None` на будь-яку помилку вибору — файл не переживав бій; (2) `avatar_getter.getArena/getArenaInfo` **приймають `avatar`-аргумент** — виклик без аргута давав TypeError, який мовчки ковтав `except` (помилка нашого коду, не клієнта).
**Фікс:**
- `selected_scheme.json` = «останнє підтверджене вибирання»: стирання в `on_battle_ended` прибрано, усі гілки невдач бойового запису — `kept existing` (0 стирань);
- фолбек-ланцюг (семантика користувача): **явний вибір → ★ (будь-яка схема, ручний маркер, без авто-призначення ★) → свіжа `Standard`-схема ЦІЄЇ мапи (`map-base`) → не-стандартний режим без схем → одноразовий тост `SM Tactics: no scheme for this map/mode` через `gui.SystemMessages.pushMessage/SM_TYPE.Warning` → `base-any` (глобальна Standard, поки бази робляться) → деградація `geo-unknown-base/star-any-map`**;
- правильні виклики `getArena(avatar)/getArenaInfo(avatar)` + поджерельні `geo try(N): via=… g=… at=…` логи (ретрай ×15).
- **Geo живе (08.10):** `via=arena.arenaType g=38_mannerheim_line at=<ArenaType>` — правильний ланцюг `avatar.arena` / `avatar_getter.getArena(avatar)` (діагностика `Avatar.pyc`: прямих `avatar.geometryName` НЕМАЄ — лішь `arena.arenaType.geometryName`); прибрано затирання `at=None` у хвості функції.
- **Коль call-site (08.10):** після вдалого фолбеку локальні `None` більше НЕ затирають `_g` (живий лог: `minimap registered (scheme=Mines [Standard], elements=60)` + `vis=1/1`, без `no scheme`), подвійна реєстрація лишилась безпечним повторним push.
- **Верифікація (живий бій 07.10, desktop закритий):** `fallback -> star-any-map scheme='Mines [Standard]' n=60` → `setElements=ok n=60` → `attach='grid;w=490' ping='ok'` → `vis=1/1` — **схема на мінімапі без програми** ✓.
**Статус чесно:** у тестових режимах користувача `geo try(0..15): via=None g=None at=None` (атрибути порожні навіть з правильними викликами) → поки працює гілка ★/деградації; пер-мапна `map-base` і тост-попередження чекають діагностики `Avatar.pyc` (наступний крок).

---

## Мод: масштабування з мінімапом + повзунок розміру схеми + назва MAPS Assistant, 06.10.2026

- **Живе масштабування мінімапа:** ENTER_FRAME-спостерігач `getBounds(host)` (кеш у `_relayout`) — зміна меж >0.5px → `_relayout()+redraw()`, схема росте разом із мінімапом у бою (тест користувача: «Все Ок! Працює!»).
- **ModsSettingsAPI slider** `createSlider('Element size','elemScale',100,50,200,5)` (сигнатури витягнуто з `templates.pyc` під py2.7): `sc × _userScale` масштабує всі розміри елементів, позиції незмінні; збереження в налаштуваннях мода, застосування при push + живцем (тест: «Працює!»).
- **Назва мода** у вікні налаштувань → `MAPS Assistant`.
**Верифікація:** py2.7 (magic 03F3), SWF містить `as_setUserScale`/`_userScale`, pyc містить `elemScale`/`MAPS Assistant`; пакет 3 entry STORED у `mods/2.4.0.2/`.

---

## Фінал калібрування мінімап-оверлею: сітка +/-1px, гліф на точці, фолбек схеми бою, 05.10.2026

**Симптоми:** (1) зміщення схеми на мінімапі «трохи вгору-ліворуч» від орієнтирів; (2) після окремих бойових сесій — «нічого на мінімапі»; (3) залишкові цикли трея-вікно.

**Корінь 1 (позиція):** шар кріпився до `entriesContainer` (простір маркерів 210x210, без сітки) і додавався `addChild` до НАШОГО View-SWF (вміст у верхньому лівому куті екрана). **Фікс:** кріпимо до `background.parent` з `getBounds(той самий батько)` — система координат збігається за побудовою; перепривязка при кожному `as_setElements` (шар завжди зверху ігрових дітей). Підгон сітки (період49): лінії V=16/H=17 = рамка (16,17)-(506,507) **збіг +/-1px**; `_size` = 490.

**Корінь 2 (гліфи):** `poi_oy = 24*sc` піднімав гліф НАД збереженою точкою (~14px) — у всіх 4 елементів систематично y-14px. **Фікс:** підйом прибрано в ОБОХ місцях (`painter` 3 sites + AS3 `drawPoiRow`) — гліф центрований на точці (скриншот34: квадрат на парку Енська).

**Корінь 3 (порожній бій):** при випадковій мапі без своєї схеми фільтр комбобокса дає `values=0` -> `idx mismatch -> scheme=None` (приклад: Карелія 04:14). **Фікс:** фолбек на `settings.last_selected_scheme` (мапо-агностично за протоколою «мапа байдужа»), гілка логується `fallback:`; плюс усі `[WRITE]/[WIN]/[AS]`-діагностики пишуться UTF-8 (раніше кирилиця ламала cp1251).

**Верифікація:** ланцюг логів `init -> minimap registered -> setElements=ok n=6 -> render-info`; кадр34 = схема на місцях (квадрат-на-парку); AST (main/painter/palette) + py2.7 pyc + SWF v36; live старт stderr=0.

## Розділення оверлею та схем: мод = повне вимикання оверлею в norm, 03.10.2026

**Симптом:** при увімкненому мода оверлей (головне вікно + `_po_win`) продовжував зявлятися поверх гри: напис `[Форматування]` (дитина `battle_status_top` ГОЛОВНОГО вікна, `ui_manager:113`) над мінімапом; `[WIN]`-лог показав бурління `hide OK -> show OK` ~раз/сек (бойові події/Tab знаходили шлях показу).

**Дизайн-рішення (користуваць):** розділити СХЕМИ і КАРТИНКУ оверлю: чекбокс Mod -> оверлей **вимкнено повнистю в norm** (ангар+бій), схеми лише модом на мінімапі; послідовність з трею: **трея -> старт бою -> ВЇКНО РЕДАКТОРА (edit) показується** -> безпосередньо (countdown) **замість перемикання на оверлей -> ВИМИКАННЯ** (режим лишается edit, Tab повертає редактор) -> після бою назад у трея. Мод вимкнено / edit-режим -- без змін.

**Фікс:** хелпер `_overlay_display_allowed()` (`mod AND mode!=edit -> False`) застосовано до всіх показ-шляхів (`show_view`, `on_map_select`, `_restore_overlay_state`, `_adjust_for_canvas`, `_on_root_show`); `toggle_editor` при вході в norm з модом -> `_battle_hide_window()`; `on_battle_countdown_started` з модом -> ховання замість `toggle_editor`; блок показу з трею на старті бою звільно навіть (прибрано `not use_mod`).

**Верифікація:** AST, живий старт 14\`c -- stderr 0; лайв-тест сценарію (трея -> редактор -> бій) підтверджено користувачем: "Так - працує!".



## Діагностика-оверлей: JSON у SWF замінено власним парсером + вікно не вилазить у бої, 02.10.2026

**Симптом:** після оновлення гри 2.4.0.1 -> 2.4.0.2 схема не з’являлась на мінімапі (`attach=... n=0`, мовчи `push failed`), а під час бою вікно застосу поверталося над мінімапом (`[FACE]`-смуга визна та вкрадала фокус).

**Корінь 1 (n=0):** AS3-рендер використовував `JSON.parse/stringify`; після оновлення клієнта відмовий `JSON.parse` мовчки спорожнював масив елементів (`catch -> []`), а незахиснений `JSON.stringify` в `as_getDebugInfo` кидав виняток І обривав подальший ланцю (застосування видимості). У робочих модах (pruszko та інші з паку) JSON в AS3 взагал вооблівся взагалівся.

**Корінь 2 (вікно над мінімапом):** старт бою ховав вікно, а пізнічне запланований `safe_battle_sync -> show_view -> root.deiconify/lift/focus_force` повертав його назад (пробілеся напис `[Форматування]` над мінімапом).

**Фікс:** власний міні-парсер payload (масив плоских об'єктів, escape/`\uXXXX`, ~150 рядків, без JSON); `as_setElements`/асякі статусні рядки (`setElements=ok n=N` / `parseErr`); `_apply_visibility` перенесено ДО діагностичних викликів; вікно захистане гардом `_hidden_by_battle`.

**Верифікація:** py2.7 (03F3), SWF 272792 v36 без `JSON.parse`, 3 entry STORED, встановлено в `mods/2.4.0.2`; live-бій: `setElements=ok n=13`, `attach=...n=13`, `render-info vis=1/1`, схема на мінімапі.

---

## Бій з модом: вікно застосунку ховається повністю + render-info діагностика, 01.10.2026

**Симптом:** при увімкненому моді під час бою зверху лишалося висіти вікно застосунку (norm-режим, з мапою/базами) — користувацьке правило: «працює АБО оверлей, АБО схеми на мінімапі через мод»; плюс потрібен доказ рендеру елементів без участі користувача.
**Фікс:** `_battle_hide_window()` — старт бою + `use_mod` → `root.withdraw()` (прапор `_hidden_by_battle`); кінець бою / Tab → показ назад (захист від F10-tray); відновлення з трею пропускається коли мод увімкнено. AS3 `as_getDebugInfo()` → python логує після push і через 5с: `n/size/attached/branch/childIdx/first` — видно чи елементи дошли в SWF і де перший з них (відносно `flags.width`). Прибрано сміттєву папку `mods/ v.2.4.0.1 #952` (залишок старого бага версії; точкове видалення, без wildcard).
**Верифікація:** AST (main/map_manager/mod) + py2.7 pyc (03F3) + SWF 271738 v36; пакет у `mods/2.4.0.2/` (всі entry STORED, шляхи `/`).

---

## Фікс редактора (overlay не вирівнювався з картою) і масштабування стрілок, 01.10.2026

**Симптом:** схема в редакторі малювалась зсунутою/«мікроскопічною» у лівому верхньому куті, частина елементів обрізана; стрілки не масштабувались з елементом (лінія 2px під головою 16px).
**Корінь (докази `render_dbg.txt`):** два джерела розмірів — `redraw()` без аргументів брав розмір з overlay `_po_canvas` (застрягав на дефолті 1×1/378×265), а `map_renderer` передавав `app.w/app.h` (880); `_sync_po_pos` мав охоронця `cx<=0 → return` + мовчазний `except` і **не мав синку при показі вікна** (`<Configure>` не срабатує при чистій зміні видимості) → оверлей міг лишатись на створювальному дефолті ввесь сеанс. Стрілки: `painter._arrow_shape` мав `max(1.0, lw/3)` floor — при `lw<3` голова фіксована 16×20 і не зменшувалась з масштабом елемента.
**Фікс:** `redraw()` без аргументів → єдине джерело `app.canvas` (карта); `_sync_po_pos` — розмір завжди дзеркалить карту, позиція з clamp, `<Map>`-бинд на `_po_win` (пересинк при кожному показі); `_arrow_shape` — строго `(16,20,6)×lw/3` без floor + AS3-паритет (ті самі константи, хвіст `min(alen,d)`).
**Верифікація:** `render_dbg.txt` — фінальний блок: `app.canvas = _po_canvas = 820×820 @ (0,293)`, `_po_win geom=820x820+0+293`, bbox елементів = coords×розмір ✓; AST пас ✓. Debug прибрано (`_dbg_render`-блок, `[SYNC-DBG]`-принти, мод `DEBUG=False` — без зеленої рамки на мінімапі).

---

## Перебудова мінімап-оверлею за спільнотним зразком — View замість ExternalFlash, 01.10.2026

**Симптом:** попередня архітектура (окремий `ExternalFlashComponent` + екранний rect + z-стек + прив'язка 400/300) не давала видимості в бою попри доведений дохід даних (`as_ping='ok'`, `push=True`); кілька циклів live-тестів без результату. Користувач зупинив процес і вказав: вивчати готові робочі моди (модпак на машині + мережа) замість власних експериментів.
**Корінь:** невірна архітектура — окремий повноекранний шар конкурує за шар/координати з мінімапом; спільнота (відкритий `wotstat/wotstat-positions` → Minimap Overlay; хуки `locastan.yayaminimap` у модпаку) робить принципово інакше.
**Рішення (повна перебудова, один live-тест = працює):**
- **AS3**: `SmTacticsOverlay extends AbstractView` (WG SWC з `as3/libs/` wotstat-репо, авто-завантаження з `build_mod.py`) — шар `addChildAt` **всередині `minimap.entriesContainer`** (розмір з `flags.width`, координати нормалізовані 0..1 — формат наших схем); зникають екранний rect, прив'язка-400/300, z-стек і backgroundAlpha за конструкцією; SWF у `res/gui/flash/` (підтверджено їх `build.sh`);
- **Python**: View (`ViewSettings` + `app.loadView` на `AppLifeCycleEvent.INITIALIZED(SF_BATTLE)`) + event bus `ComponentEvent.COMPONENT_REGISTERED/UNREGISTERED(BATTLE_VIEW_ALIASES.MINIMAP)` — **без monkeypatch** `_populate/_dispose`; збережено: читання `selected_scheme.json`, Alt-режими (`InputHandler` + `isAltDown`), ModsSettingsAPI (soft-dep), `[SM Tactics]`-лог;
- **Збірка**: py2.7 pyc (magic 62211) + ZIP_STORED + авто-fetch WG-SWC/шрифтів.
**Докази:** лог `view registered → battle app → SFWindow[SM_TACTICS_OVERLAY_VIEW] → minimap registered (scheme='Ensk для ТТ', 13 elements) → attach='minimap;size=210' ping='ok'`; скриншот: зелена debug-рамка точно по панелі мінімапа + маркери схеми на мінімапі.
**Статус:** працює в бою (attach/ping, маркери на мінімапі); debug прибрано того ж дня — див. запис вище «Фікс редактора...».

---

## Етапи 3-4: AS3-рендерер та новий Python-мод (мінімап-схема), 30.09.2026

**Симптом:** старий `mod_sm_tactics.pyc` не імпортувався (`No module named LAYERS`) → тост «Failed to load» що старту; тестовий пробник блокував клавіатуру і малював червоний прямокутник (знятий з гри).
**Корінь:** (1) старий код писався під неіснуючі модулі клієнта; (2) flash-компонент без `wg_inputKeyMode = NO_HANDLE` перехоплював весь ввід (патерн pruszko: InputKeyMode.NO_HANDLE + focus/moveFocus=False); (3) SWF без `as_populate/as_dispose` → AttributeError «PyGFxDisplayObject has no attribute» (контракт фреймворку).
**Фікс:** повна заміна: `mod/src/as3/com/sm/tactics/SmTacticsFlash.as` (as_populate/as_dispose, as_setLayout/as_setElements/as_setVisible/as_setDebug; рендер marker/arrow/brush/zone/dot/text + POI-гліфи через вбудовані XVMSymbol/FontAwesome, пунктир сегментами як painter, стрілки за arrowshape 2.2/2.6/0.9lw; прив'язка кореня HALF 400/300 — SWF задекларовано 800×600) + перепис `mod_sm_tactics.py` (чисті імпорти, хуки `MinimapComponent._populate/_dispose` із збереженням ланцюжка, rect із `flashObject.x/y + currentWidth/currentHeight` (пробник: 1290+630=1920 — кут збігається точно), Alt через `InputHandler.onKeyDown/Up + isAltDown()`, ModsSettingsAPI soft-dep з dropdown «Always/Show on Alt/Hide on Alt», читання `selected_scheme.json` на populate, debug-рамка #1463) + `build_mod.py` (збірка SWF за рецептом: пробілова форма опцій, CWD=frameworks, `-default-size 800 600`; пакування meta+pyc+swf, STORED, magic-верифікації).
**Верифікація:** py2.7 `COMPILE OK` (magic 62211); SWF v36 264KB; збірка 3 entry all STORED; read-back `mods/2.4.0.1/sm_tactics.wotmod` (meta `<root>`, CWS v36, pyc 03F3). LIVE-тест — окремим кроком (тренувальна кімната).

## Фікс: wotmod-пакети відхилялись грою — «compression not supported», 30.09.2026

**Симптом:** гра показувала діалоги `World Of Tanks - Load error: Mod package './mods/2.4.0.1/sm_tactics(.probe).wotmod' not loaded` — ні наш бандл, ні тестовий пробник не завантажувались.
**Корінь (game.log PY_DEBUG):** `Mod package '...' load error: compression not supported` — читач пакетів BigWorld у клієнті 2.4.0.1 приймає **тільки ZIP_STORED (compress=0)**; обидва наші пакети були DEFLATE (build_mod.py → `ZIP_DEFLATED`, дефолт Python zipfile; пробник → .NET Optimal). Еталон: усі робочі моди (pruszko.distance_marker, FastReconnect, Damage-Sticker) — STORE. Другорядне: meta.xml бандла мав нетиповий root-тег `<mod>` (робочі — `<root>`, без XML-декларації). Мод ніколи не працював у грі також і через це (плюс py3-pyc під Python 2.7 — див. попередні діагнози).
**Фікс:** `build_mod.py` — `ZIP_STORED` + прибрано компіляцію py3-pyc (пакується лише `.py`; лоадер `gui/mods/__init__` приймає `.py`/`.pyc`, гра — Python 2.7/magic 62211); `mod/meta.xml` → `<root>` + 4 теги як у робочих; бандл і пробник перезібрано та встановлено в `mods/2.4.0.1/`.
**Верифікація:** усі entry обох встановлених пакетів `compress=0`, розділювачі `/`, meta `<root>` (python zipfile read-back). Остаточно — живий запуск гри: відсутність діалогів та `load error` у game.log.

---

## Перемикач Оверлей/Мод: два взаємовиключні чекбокси + sweep-очищення, 29.09.2026

**Симптом:** один чекбокс `use_mod` у Settings не гарантував взаємовиключення
показу схеми оверлеєм та модом мінімапа — при вимкненні галочки раніше
встановлений `sm_tactics.wotmod` лишався в `mods/<версія>/` → мод продовжував
малювати схему разом з оверлеєм = накладання. Чекбокс був без `command`:
клік не ставив/не прибирав мод і не перемальовував оверлей миттєво.

**Корінь:** `_install_tactics_mod` (map_manager.py) мав тільки гілку
копіювання (enabled), гілки видалення не існувало взагалі; checkbox
(ui_manager.py) мав дефолтний `command=save_settings` без жодної
побічної дії.

**Фікс (4 файли):**
- `main.py`: нова похідна `_use_overlay_var` (канонічне джерело —
  `settings["use_mod"]`, зворотна сумісність без нового ключа);
  обробники `_on_overlay_mode_toggle` / `_on_mod_mode_toggle` (взаємне
  вимкнення; клік по активному → повторне підтвердження, «обох вимкнено»
  не буває) → `_after_mode_change` = `save_settings()` +
  `map_mgr.apply_mod_mode()` + `painter.redraw()`.
- `ui_manager.py`: два чекбокси ПІДРЯД у Settings —
  «Display schemes on window overlay» (`mode_overlay`) згори,
  «Display schemes on game minimap (mod)” (`use_mod`) знизу.
- `map_manager.py`: `_install_tactics_mod` → `apply_mod_mode` —
  enabled = копіювання (була логіка), disabled = `_uninstall_tactics_mod`
  sweep: точне ім'я `sm_tactics.wotmod` з усіх `mods/<*​>/` (побудова
  шляхів у Python, без wildcard — #1492); сусідні моди/пробник не
  чіпаються. Стартові виклики (map_manager:181, 452) тепер приводять
  стан гри у відповідність до галочки при КОЖНОМУ старті.
- `translations.py`: новий ключ `mode_overlay`.

**Верифікація:** AST OK (4 файли); ізольований тест на реальних методах
**11/11 PASS** (sweep прибирає лише `sm_tactics.wotmod` з двох версійних
папок, сусіди/пробник/директорія з таким ім'ям/файл на рівні mods/ — цілі;
enable встановлює, disable прибирає, edge-шляхи не кидають); живий запуск
— stderr 0 байт, fast-path з `apply_mod_mode` відпрацював без помилок.
Новий лейбл до перекладу: Google Translate цього разу відповів
rate-limit → лейбл тимчасово англійський, самозагоїться при наступному
вдалому батчі (#1670).

---

## Фікс: неможливо намалювати два елемента близько (конфлікт «клік=виділення» з малюванням, 27.09.2026)

**Симптом:** при активному інструменті малювання прес біля/на існуючому
елементі потрапляв у гілку виділення (`on_press`) → замість малювання
елемент виділявся — малювати другий елемент впритул було неможливо.

**Корінь:** конфлікт двох фіксів цього дня. Етап 4 («клік по елементу =
виділення при будь-якому інструменті») жив у `on_press` і передував
гілці малювання; але вся правильна логіка «клік-без-руху → виділення,
потяг → створення» вже була в `on_release` (`_select_at`, raw_dist < 4) —
ранній return її просто обходив для інструментів малювання.

**Фікс (один умовний блок, painter.py `on_press`):** гілка виділення
працює ТІЛЬКИ коли активний інструмент НЕ з `("marker", "arrow", "brush",
"text")`. Тепер при активному малюванні:
- прес біля/на елементі → стартує малювання (можна впритул/поверх);
- клік без руху (<4px) → `on_release` → `_select_at` → **виділення, як
  і раніше** (поведінка Етапу 4 на release не втрачена);
- потяг → створення елемента;
- рух елемента при активному малюванні — через V/select або Alt
  (спек #2011/#2012: інструмент вибору вибирає, Alt = spring-move);
- select/move/без інструмента/закрита палітра — без змін.

**Верифікація:** AST OK; ізольований harness (реальний Tk-пайплайн
`event_generate -button 1`) **13/13 PASS**: потяг з кінця існуючого елемента
→ створення; чистий клік по елементу → виділення без створення; select
(клік/потяг=рух); без інструмента; Alt+потяг → рух; текст/POI з зони
елемента → створення; чистий клік по порожньому → без елемента. Живий
прогін — stderr 0 байт, 0 traceback. Harness → `_archive/scripts/`.

---

## Фікс: вікно редагування прозоре для ЛКМ (TOCTOU-гонка click-through, 27.09.2026)

**Симптом:** у якийсь момент edit-вікно ставало прозорим для ЛКМ (кліки
проходили крізь нього) — і лишалось таким до перезапуску.

**Корінь (race, а не регресія коду малювання):** `WS_EX_TRANSPARENT`
вмикається поллером у 60FPS-фоновому потоці `_monitor_mouse_drag`
(window_manager.py), і всі місця мали гард `mode == "norm"` **ДО** обчислення
стану. Гонка TOCTOU:
1. поллер пройшов перевірку `mode == "norm"` → обчислив `want=True`;
2. головний потік: `toggle_editor()` → `mode = "edit"` (main:885) →
   `set_clickthrough(False)` (886) — очистив;
3. поллер продовжує → `set_clickthrough(True)` (570) → ставить
   WS_EX_TRANSPARENT на edit-вікно;
4. далі поллер у edit **ранньо повертається** і ніколи не виправляє стиль →
   прозорість «залипає» назавжди.

Вікно гонки ≈ інтервал поллера (16мс), тому спрацьовувало випадково —
найчастіше при автоперемиканні бою (auto-battle → `toggle_editor` на фоні
поллера). Те саме місце гонки — кінець drag (window_manager:221-222), той
самий потік.

**Фікс (два шари):**
1. **Гард у `set_clickthrough()`:** `if enabled and self.app.mode != "norm":
   return` — включати прозорість поза бойовим режимом заборонено в самому
   місці запису (перевірка = запис → гонка неможлива). Всі легітимні виклики
   `set_clickthrough(True)` і так мали гард `mode=="norm"`, поведінка norm
   не змінилася.
2. **Самолікування в `_update_lock_clickthrough()`:** у гілку
   `mode != "norm"` додано: якщо трекери `_ct_transparent`/`_ct_po_transparent`
   ще `True` → `set_clickthrough(False)`. Будь-який уже-застряглий стан
   (включно з поточним на ПК) виліковується протягом одного циклу поллера
   (~16мс) після запуску.

**Верифікація:** ізольований harness на реальному Tk-root + реальному
GWL_EXSTYLE **7/7 PASS**: (а) edit → enable блокується; (б) штучно
виставлений WS_EX_TRANSPARENT у edit → self-heal чистить; (в) norm → enable
працює; (г) norm+Ctrl → unlock; (д) norm без Ctrl → lock; (е) повне
відтворення гонки «пізній enable після toggle» → блокується; (е2) heal
no-op. Живі прогони ×2 — stderr 0 байт, 0 traceback, `[DEBUG-CT]` прибрані.
AST OK. Harness → `_archive/scripts/`.

---

## Фікси малювання: закрита палітра, hit-test, undo (27.09.2026)

**Відступи пунктиру +50% (28.09.2026, за запитом користувача):** у всіх
5 викликах `_dash_runs` (marker, arrow, brush, zone, прев'ю) `off` змінено
`lw` → `1.5 * lw` — відступ між штрихами тепер 1.5× товщини; штрих
(2.6×lw) без змін. Верифікація: юніт `_dash_runs` — відступи 4→6 при lw=4
(усі рівні 6.0, +50%), AST OK, живий прогін stderr 0 байт, 0 traceback.

**Три скарги — три корені:**

1. **ЛКМ при закритій палітрі ставив елемент і вилітав палітра:**
   `_close()` не деактивував «сталий» інструмент (гард `if not active_tool` в
   `exit_edit_mode`), тож закриття палітри лишало `painter.active_tool` живим →
   `on_press` проходив гілку малювання → текст/POI створювався по кліку →
   `_edit_object_at` → `palette.show()` (виліт).
   **Фікс:** `_close()` тепер викликає `_deactivate_tool()` в усіх гілках
   (painting_palette.py) + оборонний гард `if not palette_visible: return` у
   `on_press` ДО гілки малювання (painter.py): при закритій палітрі — жодних
   елементів/виділень. Правий клік → Edit лишається штатним показом палітри.

2. **Поле вибору більше за елемент:** `_find_object_index_at` рахував у
   нормалізованих координатах (x/cw, y/ch), а поріг ділив на `min(cw,ch)` → на
   асиметричному канвасі горизонтальний радіус = `18×cw/ch` ≈ 24px (зона
   вибору ~24-36px ≫ елемент r≈12px). **Фікс:** обчислення у ПІКСЕЛЯХ
   (dx×cw, dy×ch, `_distance_to_segment` теж у пікселях) + пер-типові пороги:
   marker 14px, arrow/brush-сегмент 8px, text/POI 10px, marker_tip 10px
   (константи `TH_MARKER/TH_SEGMENT/TH_TEXT` у `_find_object_index_at`).

3. **Undo поводився дивно:** три незалежні стеки з фіксованим пріоритетом
   (move > delete > create) замість хронологічного LIFO → Ctrl+Z відкочував
   НЕ останню дію; хак-корекція індексів (`i-1 if i>idx`) була сумісна лише з
   тим пріоритетом і сама ламала порядок; `_move_history`/`_deletion_history`
   НЕ очищувались при зміні мапи (main:1304 чистив лише creation) і не мали
   звірки з мапою → відкат руху міг застосуватись до чужого елемента/чужої
   мапи; resize мутував coords/scale без запису в історію.
   **Фікс:** один хронологічний стек `_undo_stack` (справжній LIFO):
   - `create` зберігає **сам dict** → відкат = видалення за ідентичністю (`is`),
     без індексів і без хак-корекцій (видалено);
   - `delete` = (map_id, idx, obj) — за LIFO індекс завжди валідний;
   - `delete_all` = один запис зі списком (відновлення за зростанням idx);
   - `move` = (map_id, idx, original) — з map_id;
   - `update` = snapshot scale/coords ДО мутації → Ctrl+Z відкочує resize;
   - очищення стеку: зміна мапи, нова схема, clear, import-replace (усюди
     `_undo_stack.clear()`).

**Верифікація:** AST ×3; ізольований harness **21/21 PASS**
(закрита палітра / hit-test на суміжних елементах / LIFO-сценарії:
create→delete→undo, delete→create, delete_all, move, update, empty stack);
живий прогін — stderr порожній, 0 traceback. Harness → `_archive/scripts/`.

---

## Фікс: більша стрілка в пунктирній лінії + бездіалогове закриття палітри при роботі зі схемою (27.09.2026)

**Скарги користувача:** (1) зробити стрілку у пунктирній лінії більшою; (2) при закритті палітри малювання під час роботи на вже існуючій схемі не показувати вікно збереження — бо діє автозбереження.

**Корінь (2):** діалог давав тільки `_close()` при `es (_editing_scheme) = None`. Діагностика на реальних даних користувача: `last_selected='Berlin [Standard]'` (28 el), canvas=32 (спільних coords 26, coverage 0.765) — вчорашній Етап 3 вимагав **точного** JSON-збігу, він ніколи не спрацьовував → es=None → `_autosave_current_scheme` мовчки повертався → при закритті `_has_unsaved_drawings()` → діалог. Тобто автосейв НЕ працював, хоча комбобокс показував схему.

**Фікси:**
1. **Стрілка** (`painter.py`): хелпер `_arrow_shape(lw)` — `arrowshape=(2.2·lw, 2.6·lw, 0.9·lw)` замість дефолту Tk `8 10 3` (зміряно probe-скриптом: `{довжина, ширина, надріз}`); суцільний хвіст під стрілкою подовжено до довжини стрілки (`_alen`), щоб більша стрілка не лягала на проміжок пунктиру. Застосовано на всіх 8 сайтах: marker, arrow, brush (початок/кінець), прев'ю `_draw_temp_line` (маркер-овал, тимчасова стрілка), тимчасові лінії в `on_press`/`on_drag`. Zone і `mod_sm_tactics.py` не чіпались.
2. **Прив'язка es** (`main.py:_maybe_autoload_displayed_scheme`) — дві ланки замість точного збігу:
   - **точний** JSON-збіг серед display-списку поточного режиму (`_find_exact_scheme_for_canvas(db=False)` — тільки `_saved_schemes_map`, щоб es поза комбобоксом не ламав інваріант display ≡ es) → перемикання display на власницю canvas (Ensk-кейс: display показував 'Ensk [Standard]', canvas ≡ 'Ensk для ТТ' → display синхронізовано);
   - **частковий** збіг coords ≥ 0.5 (`_scheme_coverage`) → canvas виріс із відображуваної схеми (Berlin 0.765) → es прив'язується, автосейв оживляється. Поріг 0.5: coords — точні float, випадковий збіг чужої схеми ≥50% малоймовірний.
   - Гард: наявна es НІКОЛИ не переприв'язується (захист від запису canvas у чужу схему); порожній canvas → без прив'язки.
3. **`_close`** (`painting_palette.py`): при es=None перед діалогом — остання спроба `_maybe_autoload_displayed_scheme()` (rebind on close).
4. **`_has_unsaved_drawings`**: точний збіг шукається через `_find_exact_scheme_for_canvas(db=True)` по **всьому** saved_schemes (будь-який режим) — якщо вміст уже збережено під іншим battle_mode, діалог зайвий.

**Верифікація:** AST ×3 OK; ізольований тест на реальних даних AppData (read-only, `save_settings` заглушений — settings.json не торкається, #1219): **11/11 PASS** (Berlin coverage-прив'язка, Ensk exact-перемикання, El Halluf/Westfield точний збіг, порожній canvas → без прив'язки, чужа es не переприв'язується, `_has_unsaved_drawings` коректні для збереженого/незбереженого); живий прогін 35с — stderr 0 байт, 0 traceback; debug-принти `[DEBUG-CL]`/`[DEBUG-AS]` прибрані.

---

## Фікс: повний аудит механізмів малювання — розділення станів, скасування випадкових елементів, безпечний автосейв (27.09.2026, день)

**Скарги користувача:** (1) на схемах з'являються елементи, які він не ставив; (2) самовільно перемикаються інструменти малювання; (3) малювання/переміщення/видалення не працюють у нормальному режимі.

**Корені причини (статичний аудит `painter.py` / `painting_palette.py` / `main.py`):**

- **A1/B1 — змішаний стан.** `_active_tool_code` в палітрі виконував три ролі одночасно: реально активний інструмент, індикатор виділення об'єкта (`_highlight_toolbar_button`), код POI-іконки. Через це: `load_object` підсвічував кнопку типу при `active_tool=None` → кнопка помаранчева, а інструмент вимкнений («малювання не працює»); клік по такій кнопці: `_on_toolbar_click` → `exit_edit_mode()` стирає `_active_tool_code` → `None == code` не співпадає → мовчки **активує** інструмент замість вимкнення («самовільне перемикання»).
- **A2 — текст/POI без скасування.** Умова скасування в `on_release` (painter) — тільки `("marker","arrow","brush")`; `"text"` (а це всі POI-іконки, `set_tool("text")`) виключена → кожен клік по карті створював елемент.
- **A3 — snap-баг.** Скасування marker/arrow вимагало ТОЧНОЇ рівності пікселів (`start_x == event.x`), а `on_press` snap-зсував початок до сусіднього елемента (радіус 15px) → чистий клік біля елемента = створений елемент.
- **A4 — забруднення схем автосейвом.** `_maybe_autoload_displayed_scheme` (main.py) прив'язував `_editing_scheme` до ВІДОБРАЖЕНОЇ схеми без звірки вмісту, а `_autosave_current_scheme` писав у неї ВЕСЬ canvas. Шлях забруднення: зміна бойового режиму → `_refresh_saved_schemes_list` фільтрує за mode → `last_selected_scheme` не знайдено → показує першу схему нового режиму → es стрибає → canvas зі старим вмістом пишеться в чужу схему.
- **C1 — вибір блокувався активним інструментом.** При активному marker/arrow/brush клік по елементу малював поверх замість виділення → `_edit_obj` не виставлявся → Del/рух були недоступні.

**Виправлення:**

- **painting_palette.py — розділення станів:** новий `_sel_code` (індикатор виділення, пише тільки `_highlight_toolbar_button`) окремо від `_active_tool_code` (тільки реально активний інструмент: `_set_tool_from_code`/`_deactivate_tool`/`_sync_tool_state`). `_update_toolbar_buttons` малює обидва стани: активний `#ffaa00`, виділений `#6b4400`. `_on_toolbar_click` тепер справжній toggle. `_sync_tool_state` дістав гілки select/move і НЕ спалює чужий POI-код для text (раніше примусово ставив `0x2B`). `_write_to_object` для text: poi береться з об'єкта (`_sel_poi`) при редагуванні, з активного інструмента — при створенні.
- **painter.py — скасування випадкових елементів:** `on_press` зберігає «сиру» точку пресу ДО snap (`_raw_press`); `on_release` скасовує marker/arrow/brush, якщо відстань від сирої точки < 4px (прибирає і 1px-дріб, і snap-баг). Для text: клік по елементу = виділення (`_select_at`), по порожньому = створення.
- **painter.py — Етап 4 (варіант Б):** клік по існуючому елементу при БУДЬ-ЯКОМУ активному інструменті = виділення + потенційний рух (AI-логіка: клік = вибір, потяг = рух); малювання тільки по порожньому полю. Прибирає C1.
- **main.py — безпечний автосейв (варіант А):** `_maybe_autoload_displayed_scheme` прив'язує es ТІЛЬКИ якщо canvas збігається з вмістом схеми (`_canvas_matches_scheme`, json-порівняння); при розбіжності es НЕ переприв'язується і НЕ скидається (автосейв робочої схеми лишається живим). `_on_saved_scheme_select_impl`: перед заміною canvas, що не належить жодній схемі (es=None, coords не збігаються) — `_show_save_or_discard_dialog(force_new_name=True)` з можливістю скасувати вибір; інакше дані губилися мовчки.

**Верифікація:** AST-parse ×3 OK; ізольований harness (`event_generate` з `-button 1`, вікно за межами екрана) — **27/27 PASS, 0 traceback**: T1 чистий клік без елемента, T2 потяг = створення + сталість інструмента, T3 клік по елементу = виділення без створення, T4 клік у snap-зоні без створення, T5 text клік/виділення, T6 toggle і два кольори кнопок, T7 poi збереження при редагуванні/створенні, T8 `_canvas_matches_scheme` (4 кейси), T9 рух при активному marker без створення, T10 es-прив'язка (3 кейси). Живий прогін `main.py` 40с — 0 traceback, 0 у stderr, дійшов до LogWatcher/синхронізацій. Smoke-логи та harness прибрано (harness → `_archive/scripts/`).

---


## Фікс: індикатор виділення = підсвітка в палітрі (жовті рамки ПРИБРАНО) (26.09.2026, ніч) — [ВІДКАТЕНО 27.09.2026]

**Повний відкат до fa0ba90 (27.09.2026, на вимогу користувача):** гілка `exit_edit_mode → _highlight_toolbar_button(painter.active_tool)` з цієї секції ламала малювання: для всіх POI/XVM-інструментів `active_tool == "text"` (кнопки з кодом `"text"` не існує) → `_active_tool_code = "text"` → `_write_to_object` для text-об'єкта писав `poi = []` (другий і наступні POI-елементи створювались порожніми) + toggle-off світної POI-кнопки не спрацьовував. Відкочено також `058e139` (жовта рамка) і debug-харнесс `[TOOL]` (SM_DEBUG_TOOL/_dbg_tool, незакомічений). Код main/painter/painting_palette = fa0ba90. Деталі нижче — як історичний аудит-трейл.

**Відкат:** жовті пунктирні рамки навколо виділеного елемента (`_selection_bbox` + блок у `redraw`, коміт 058e139) — **прибрано**: користувач їх не просив і вони не потрібні. Жовта рамка select-all (стара, 1421) — ціла.

**Корінь «не видно, що виділений» (уточнення користувача: «виділення видно в ПАЛІТРІ»):** мій Етап-3 зробив `_highlight_toolbar_button` умовним (`if not active_tool`, painting_palette:1948) → при активному select/move інструменті кнопка типу елемента більше не підсвічувалась = жодного індикатора виділення.

**Фікси (painting_palette.py):**
- `_load_object_into_ui`: підсвітка кнопки типу елемента **безумовна** (завжди, як раніше); `set_tool(None)` — ЛИШЕ коли інструмент неактивний (сталість інструментів збережена). Додатково: для text-об'єктів відновлено збереження `poi` при активному інструменті (за умовного блоку `_active_tool_code` лишався інструментальним → `_write_to_object` міг стерти poi).
- `exit_edit_mode`: при активному інструменті підсвітка повертається на кнопку **активного інструмента** (кнопка елемента не лишається світитись після зняття виділення).

**Верифікація:** AST ×2 OK; grep — `_selection_bbox`/F-SEL/одиночна рамка = 0, `outline="yellow"` лише select-all (1421); smoke 18с, 0 traceback.

---

## Фікс: рамка виділення елемента + доказ відсутності «клік→видалення» (26.09.2026, ніч) — [ВІДКАТЕНО 27.09.2026: разом з усією нічною сесією, код = fa0ba90]

**Симптоми користувача:** «не видно, що елемент виділений ЛКМ», «другий клік видаляє без попередження».

**Діагностика (харнесс `SM_DEBUG_SEL` + два синтетичні ЛКМ через `event_generate`, реальний Tk-пайплайн):**
- `click1: idx=0 → load_object → visible=True, count 7→7`; `click2: exit_edit → load → visible=True, count 7→7, edit_obj=set`; **0 traceback** → **шлях «клік→видалення» у поточному коді ВІДСУТНІЙ**, елементи НЕ зникають і не ховаються.
- Отже «видалення» у звітах пояснюється **старою сесією до коміту fa0ba90** (там F1 робив `after(0)` повне завантаження схеми = підміна canvas; зафіксовано попереднім звітом). **Рішення: перезапуск застосунку.**
- Статично підтверджено: жовта рамка `outline="yellow"` існувала **лише для select-all** (`if self._select_all:`, старий 1421) — рамки ОДНОГО виділення не було ніколи (docs обіцяли «yellow dashed selection rectangle»). Плюс Етап-3 вимкнув підсвітку кнопки тулбара при активному інструменті → взагалі жодного фідбеку.

**Фікс (painter.py):**
- Новий `_selection_bbox(obj, cw, ch, margin)` — bbox елемента в пікселях (marker/arrow/brush/zone/точкові/text; legacy `x1/y1` fallback).
- У `redraw` після select-all блоку: `if not self._select_all and self._editing_idx >= 0` → жовтий пунктирний прямокутник (`dash=(4,4)`) навколо виділеного елемента, якщо він `is_visible`.
- Діагностика `[DEBUG-SEL]` (принти в on_press/_edit_object_at/is_visible/delete-функціях + харнесс) повністю прибрана: grep 0 маркерів, AST OK ×3, smoke 20с без traceback.

---

## Фікси: Alt рухав вікно, select «зникав» вміст + Ctrl+Z, тулбар (26.09.2026, вечір)

**1. Alt+ЛКМ у edit рухав ВІКНО програми (навіть коли заблоковане) + traceback на кожен клік (window_manager, `_setup_mouse_drag.on_mouse_click`):**
- **Корінь (доказ від source mouse-lib):** `ButtonEvent = namedtuple('ButtonEvent', ['event_type', 'button', 'time'])` — **не має `.x`** → `self.mouse_last_pos = (event.x, event.y)` (старий 345) крав `AttributeError` на **КОЖЕН** Alt+ЛКМ; краш стається **ПІСЛЯ** `mouse_drag_active = True` → стан застрягав → `on_mouse_move` (MoveEvent має x,y) рухав вікно; жодного гейту edit/Lock у хука не було. Лог користувача: трейсбеки `AttributeError: 'ButtonEvent' object has no attribute 'x'` на кожен Alt-клік.
- **Фікси:** (1) `if self.app.mode == "edit": return` — у edit Alt зарезервований під spring-loaded рух ЕЛЕМЕНТА (painter alt-branch); (2) `self.mouse_last_pos = mouse.get_position()` (публічний API, екранні координати, сумісні з MoveEvent) з try/except. **Norm (бойовий) режим — без змін** (Alt+ЛКМ рухає вікно як документована фіча).

**2. «Select видаляє елементи безслідно, Ctrl+Z не працює» → корінь у F1 варіанта A (main, `_maybe_autoload_displayed_scheme`):**
- **Механізм:** авто-черга `after(0, _on_saved_scheme_select)` після refresh виконувалась при наступному idle (тому «при кліку») → повний load → `save_drawings` **перезаписував map_drawings вмістом відображеної схеми** → canvas підмінювався, елементи «зникали безслідно»; `ctrl_z_undo` (painter:439, механічно справний — 3 стеки історії) не мав чого відкочувати, бо це **заміна списку, а не видалення** (в історію не іде). Аудит: шлях клік→`_delete_*` у коді відсутній, діалоги не з'являлись — підтверджує заміну, а не видалення.
- **Фікс (варіант Б, схвалений користувачем):** F1 тепер **ТІЛЬКИ link-only** — виставляє es з відображеної схеми + синхронізує `settings.last_selected_scheme` (display ≡ es, між показаним і цільовим більше нема розбіжності); **canvas НІКОЛИ не підмінюється автоматично**; повний load — лише при ручному виборі в комбобоксі (та пре-існуючий шлях після видалення схеми, main:1975 — залишено). Автосейв наздоганяє схему до canvas при наступній зміні.

**3. Тулбар палітри (painting_palette):** `move` переміщено **одразу після `select`** (ряд1: select, move, marker, arrow, brush, 5×XVM; mid=10); select/move отримали **світліший фон** — при створенні `bg="#555"/fg="#ccc"` (інші `#333/#aaa`) + той самий світліший неактивний стан у `_update_toolbar_buttons` (per-code `light_codes`), активний — `#ffaa00` як у всіх.

**Верифікація:** AST×3 OK; grep: F1 без авто-full-load (залишок `after(0,…)` лише в шляху видалення 1975), WM edit-gate+`get_position` без реального `event.x`, порядок `select, move, marker, arrow, brush`, mid=10, світлі кольори обидва; живий smoke 22с — stderr=0, 0 traceback. LSP-діагностики всі пре-існуючі (god-object / tkinter-stub / optional-mouse).

---

## Автосейв схем + сталі інструменти + select/move/V/Alt/Del/Esc (26.09.2026)

**Корінь «автосейв не працює» (діагностика [DEBUG-AS], живі сценарії):** es (`_editing_scheme`) виставлявся **лише** при ручному кліку по комбобоксі / «Нова схема» / діалозі Save (main:1710/1773, palette:1802); `_refresh_saved_schemes_list` **показував назву** схеми (last_selected) **без завантаження** → на старті та після кожної зміни мапи/бойового автосинку (on_map_select `map_changed` скидав es, main:1297) комбобокс містив назву, а `_autosave_current_scheme` мовчки повертався (`autosave SKIP: es=None`) → схема лишалась старою, а `load_scheme_from_db` при наступному виборі **підміняв canvas старим вмістом** (втрата змін). Додатково `_on_size_change` взагалі без автосейву.

**Фікси:**
- **F1 (main, `_maybe_autoload_displayed_scheme`):** у кінці refresh — display = реальна схема + es відсутній/інший → `after(0, _on_saved_scheme_select)` (повний варіант A зі збереженням старої es-схеми перед підміною). **Захист від втрати:** es=None + canvas мапи не порожній і ≠ вміст схеми → **лише прив'язка es без підміни canvas** (наступний автосейв наздожене схему до canvas).
- **F2 (palette, `_on_size_change`):** обидві гілки (select_all + edit_obj) тепер викликають `_auto_save_if_matches_existing()` + `_autosave_current_scheme()` — паритет з `_on_any_change`.
- Верифікація живо: старт → `refresh_end es=set` → автосейв OK; ручний клік → OK; зміна розміру → OK; F1 link-only спрацював на Берліні (canvas ≠ схема).

**Сталість інструментів (Етап 3):** після створення елемента інструмент більше НЕ вимикається (прибрано `active_tool=None`, painter:782); клік-без-руху лишає інструмент; `_load_object_into_ui`/`exit_edit_mode` НЕ перехоплюють підсвітку тулбара і НЕ вимикають активний інструмент (умови `if not painter.active_tool`); вимкнення = повторний клік по кнопці / інша кнопка.

**Нові інструменти (Етап 4):** `select` (F245, гаряча **V** — VK-кейкод 86 layout-незалежно #1671, гард фокусу в Entry, гейт: palette+edit+map) — AI-логіка: клік = виділити, потяг = рух, клік по порожньому = deselect; `move` (F047) — постійний рух з автовибором; тулбар 19 кнопок (select першим, move після brush). Ctrl+LMB-рух без інструмента — недоторканий.

**Alt spring-loaded (Етап 5):** `<KeyPress/KeyRelease-Alt_L/Alt_R>` (root + palette + canvas + overlay) → флаг `_alt_active` + курсор fleur; **on_press перевіряє ФЛАГ, не state-біти** — біт 0x8 на цій системі НЕ є Alt (звичайна V приходить з state=8, замір [DEBUG-V] 26.09; [CLIP]-доказ state=12 на Ctrl підтверджено); Alt+клік → елемент під курсором рухається з **автовибором** (PS Ctrl+Move), порожнє поле → нічого; `<FocusOut>` скидає флаг (загублений KeyRelease). Реальний SendInput-доказ: Alt down → flag=True → клік → alt-branch → release → False.

**Del + Esc (Етап 6):** `<Delete>` (canvas + palette + root + overlay, гард фокусу в Entry) → `palette._delete_selected()` (select-all + підтвердження як раніше), інструмент лишається. **Esc** з пріоритетами: (1) скасувати активний рух/прев'ю з **відновленням оригінальних координат** (зі snапшоту кандидата/move_drag, без запису в історію), (2) select-all → off, (3) зняти виділення; інструмент НЕ вимикається.

**Верифікація:** юніт/harneс-тести E3/E3b/E4/E4b/E4c/E5/E6/E6b + реальний ввід (SendInput) PASS; AST×3; grep: 0 DEBUG-залишків; фінальний smoke 30с — 0 traceback, stderr=0. Тимчасовий харнесс (SM_DEBUG_AS) повністю видалено.

---

## Фікс: пунктирні лінії схем — штрих ×2 при незміненому відступі (26.09.2026)

**Симптом (користувач, 26.09):** «Треба зробити пунктирні лінії вдвічі довші, відступ між ними лишити як є» + «відстань між пунктирами така ж як і сам пунктир — напевне впливають якісь інші параметри; ми це вже виправляли (2e7d2fd), тоді з'явились ті значення, але пунктири не змінились».

**Корінь (доказово, заміри Tk-рендеру 26.09):** Tk `-dash` на цій платформі **ненадійний**: значення `off` повністю ігнорується (`(5,5)`=`(12,6)`=`(6,30)`=`'6 30'` → однаковий рендер), відступ малюється рівним товщині лінії, а зв'язок `on`→довжина штриха нелінійний і нестабільний на різних ширинах (аномалія на w=8). Тому зміна патерну (5,5)→(12,6) у 2e7d2fd (21.09) візуально нічого не дала — патерн не впливав на результат.

**Фікс (painter.py):** пунктир тепер малюється **явними сегментами** через новий `MapPainter._dash_runs(points, on, off)` — детерміновано на будь-якій товщині/DPI: **штрих = 2×lw, відступ = lw** (раніше видиме = 1×lw/1×lw, тобто відступ не змінюється, штрих подвоюється). Замінено 5 фінальних рендерів (marker, arrow, brush, zone, прев'ю малювання) + `temp_item`-прев'ю тепер перемальовується через `_draw_temp_line` (замість `canvas.coords`, бо маємо множинні сегменти). Стрілки marker/arrow/brush малюються суцільним «хвостом» розміром у товщину (накривається власне стрілкою). НЕ чіплено: жовта рамка виділення `(4,4)` (не елемент схеми), мод `mod_sm_tactics.py`. **Доповнення того ж дня (за запитом користувача): коефіцієнт 2× → 2.6× (+30%)** — у всіх 5 викликах (маркер/стрілка/бруш/зона/прев'ю), відступ лишився = lw; верифікація: 5/5 сайтів, AST, візуальний замір (w=4→10, w=6→16, w=8→21, відступ = w), smoke 18с без помилок.

**Верифікація:** юніт `_dash_runs` 15/15 PASS (пряма, ламана з вершинами, замкнена zone, усічення в кінці); статика: `dash=(12,6)`/`(8,4)` залишків 0, `(4,4)` = 1 (рамка); візуальний замір через реальний метод: w=3→6/3, w=4→8/4, w=6→12/6, zone→6/3 — всі точні; інтеграційний виклик реального `_render_elements`: marker 6/3, brush 10/5, zone 6/3, без винятків; живий smoke: 25с, stderr=0, 0 traceback.

---

## Фікс: комбобокс схем зникав з тулбару при старті (26.09.2026)

**Симптом (користувач, 26.09):** «Комбобокс повністю зник при першому ж старті програми!» — віджет вибору збереженої схеми фізично відсутній у тулбарі.

**Корінь (аудит коду + даних):** `saved_schemes_cb` створювався без `pack` (ui_manager.py:72); єдиний `pack` був лише в непорожній гілці `_refresh_saved_schemes_list`, а порожні гілки (`not map_id` / `len(display_list)==0`) ставили disabled+плейсхолдер, але не пакували віджет. При старті перша мапа за сортуванням = `105_germany` (Берлін), схем на ній нема (наявні лише на 5 мапах: Енськ, Вайдпарк, Вестфілд, Ель-Халлуф, Опост) → refresh порожній → віджет ніколи не запакований → зникнення. Дефект з моменту появи віджета (e1b3e32, реліз 1.0.79), не регресія ca07bf9.

**Зміни:**
- `main.py _refresh_saved_schemes_list`: `pack(side="left", padx=5, pady=2, before=draw_btn)` додано в обидві порожні гілки (тепер 3/3 гілки пакують) — комбобокс завжди в тулбарі, порожній стан = сірий «no saved schemes».
- `ui_manager.py`: `pack` одразу після створення віджета (гард до першого refresh; без `before=` — `draw_btn` ще не створено, перший refresh перевставляє перед `draw_btn`).
- Специфікація користувача зафіксована: 3 контексти ангару (Загальний / Натиск 10 / Натиск 8), event-режими (Steel Hunter, Waffenträger) вже відфільтровані; після бою фільтри лишаються в поточному режимі + на останній мапі бою, без відкату; фільтр мапа×режим (#1942) і авто-перемикання режиму — без змін.

**Верифікація:** AST 2/2 OK; статика — 3/3 `pack()` у `_refresh_saved_schemes_list`, creation-pack без `before=`; live-запуск з тимчасовим `[DEBUG-SCHEMES]`: `map=105_germany mode=Standard n=0 cb=PACKED` (×2), stderr=0; DEBUG прибрано (залишків 0); фінальний smoke — процес живий 25с, stderr=0, чистий kill.

---

## Фікси після v1.0.79: мерехтіння при вході в бій + зламане збереження схем (25.09.2026)

**Симптоми (користувач, 25.09):** після релізу 1.0.79 при автовході в бій вікно дуже швидко кілька разів перемикає edit→norm→edit; механізм збереження схем «хаотично зберігає, потім зникає» — без видимих помилок.

**Корені (аудит коду + реального saved_schemes.json + game.log):**
1. **Мерехтіння — regresia 1.0.79, той самий корінь що у фіксі 339d896 (16.08):** `on_battle_detected` виконується в потоці LogWatcher, а з 1.0.79 отримав важкі прямі Tk-операції (`_refresh_saved_schemes_list`, `_select_default_scheme_for_battle`, `_write_selected_scheme_from_combobox`, `after_cancel`) — ганяються з mainloop через `safe_battle_sync` (пакування віджетів з двох потоків → нестабільний стан вікна). Лог-сторона чиста: 1 ARENA + 1 countdown + 1 hangar на бій (перевірено на 96 боях).
2. **Схеми губилися:** `on_map_select` (новий код 1.0.79) безумовно скидав `_editing_scheme` + undo-історію — бойовий автосинк викликає його для ТІЄЇ Ж мапи при кожному вході в бій → прив'язка автозбереження мовчки відмикалася, редакції не писалися в схему.
3. **Дублікати схем:** усі save-шляхи брали `selected_battle_mode` (UI-фільтр), який `auto_mode_filter` автоскидає під час бою → збереження йшло під іншим `battle_mode` → upsert не знаходив оригінал → дубль під новим режимом; при поверненні фільтра оригінал зі старим вмістом («редакції зникли»), дубль ховався («схема зникла»). Доказ у БД: `Westfield` (16:51) + `Westfield [Standard]` (17:01) — два записи з однаковим вмістом.

**Зміни:**
- `main.py on_battle_detected`: ВСЯ Tk-робота перенесена в один замикання `_apply_battle_detection` через `root.after(0, ...)`; у тілі колбеку — лише звичайні атрибути + планування (відновлено інваріант 339d896).
- `main.py on_map_select`: `_editing_scheme = None` + очистка undo-історії ТІЛЬКИ при реальній зміні мапи (`map_changed`).
- `main.py scheme_save_mode()` (новий): режим збереження = власний `battle_mode` прив'язаної схеми, fallback — UI-фільтр.
- Save-шляхи переведені на `scheme_save_mode()`: автозбереження палітри, збереження при перемиканні/створенні схеми (`main`), ручний SAVE і save-as-copy діалоги (`painting_palette`).
- `_editing_scheme` тепер зберігає `battle_mode` при всіх sites прив'язки (select/new/dialog).
- Навмисно НЕ змінено: coords-match автозбереження (консистентний у межах UI-режиму), фільтр комбобокса map+battle_mode (#1942 — за дизайном), створення `Map [Mode]` при перемиканні з не-прив'язаними майданчиками (safety-net проти втрати даних).

**Верифікація:** AST 2/2 OK; статичний інваріант — top-level `on_battle_detected` = лише attrs/after (Tk лише в after-замиканні); `on_map_select` гард; `scheme_save_mode` логіка 3/3; карта всіх 8 save-сайтів — es-mode де потрібно; live smoke: старт застосунку без помилок (LogWatcher з кінця game.log), чистий kill. Live-тест користувачем: вхід у бій з трей + збереження/перемикання схем.

---

## Реліз v1.0.79 Beta (24.09.2026)

**Зміст релізу (з v1.0.78):** base schemes (admin mark/delete/rename + force Save-as-new + RTDB + bundle), scheme save/load UX overhaul (auto-save, New Scheme, context menu, validation), 187 мертвих translation-ключів видалено, Onslaught comp7 мінікарта + бази/спавни + click-through замка (root+overlay), arenaType 30/33/34/35 → Onslaught-фільтри.

**Збірка:** `python build.py 1.0.79` — preflight clean → PyInstaller (Python 3.12.7, onedir) → 3219 data files → launcher 35.8 MB (bundle PASSED) → tray watcher 7.1 MB → NSIS `SM_WoT_Assistant_Setup_v1.0.79_Beta.exe` 311.4 MB → portable ZIP 350.4 MB → verification PASSED (EXE 31.2 MB, 52 maps, 104 extracted_maps, 1268 icons) → manifest → **GitHub release v1.0.79 Beta** (audit PASSED) → **RTDB publish** (HTTP 200, latest → 1.0.79 Beta, audit PASSED) → news published (HTTP 200).

**Smoke:** dist EXE запускається (вікно «SM WoT Assistant v1.0.79 Beta»), чистий kill. AST 7/7 OK, offline type→mode mapping OK, nested bbox ×6 OK, no DEBUG.

**Release Cleanup Protocol (#1497):** dist → 5 (1.0.75–1.0.79); GitHub → 5 (v1.0.74 видалено, тег лишився); RTDB versions → 5 + latest (1_0_72/73/74 PUT null admin-токеном).

---

## Натиск: бази/спавни + мінікарта comp7 + click-through замка (23.09.2026)

**Симптом:** на деяких мапах Натиску 10 бази/спавни не на місці; при закритому замку оверлей не пропускає кліки на мінімапу гри.

**Корені (аудит 30 мап):**
1. `map_extractor` екстрактував лише `mmap.dds` — у Натиску гра малює **`mmap_comp7.dds`** (відрізняється для 28/30 мап) → бази накладалися на інше зображення.
2. `28_desert` vs `28_desert_comp7_nb` — **різні** бази/spawns; обрізка суфікса для `map_data` показувала хибні координати.
3. `114_czech`, `31_airfield` — JSON застарів від XML клієнта.
4. Вкладений `<comp7><boundingBox>` (6 мап) ігнорувався; `draw_arena_bases` мав фіксований `border=20` vs scaled у `draw_grid`.
5. **Click-through:** `set_clickthrough` чіпав лише root; overlay `_po_win` (накриває канвас) лишався clickable → кліки з'їдалися, мінімапа гри недоступна.

**Зміни:**
- `map_extractor.py`: екстракція `mmap_comp7.dds` → `{map_id}_comp7.png` (+ 29 PNG уже витягнуто)
- `map_renderer.py`: `_resolve_map_data_id()` (raw `_comp7_nb` лише для активної мапи), `_active_bbox()` (вкладений comp7 bbox), border scaling = `draw_grid`, завантаження `{id}_comp7.png` в режимі Onslaught/OnslaughtLight
- `main.py`: `battle_map_data_id` (raw з логу) в `on_battle_detected`, скид в `on_battle_ended`
- `wot_decoder.py`: парсинг вкладеного `boundingBox` у `gameplayTypes/*`
- `map_data.json`: 114_czech + 31_airfield (bases/spawns з клієнта), nested bbox для 6 мап
- `window_manager.py`: `set_clickthrough` = root **і** `_po_win`; трекери `_ct_transparent` + `_ct_po_transparent`; Ctrl вимикає прозорість обох (unlock)

**Верифікація:** AST OK ×5; smoke — resolve raw/fallback, nested bbox airfield, 114_czech/31_airfield bases, border=25 @1000px, clickthrough AST — OK. Live: Натиск (бази+мінікарта) + замок+клік по мінімапі гри.

---

## Battle mode auto-switch: arenaType 30/33/34/35 for Onslaught (23.09.2026)

**Симптом:** при автоперемиканні на початку бою в Натиску у фільтрах стояв «Стандартний бій».

**Корінь:** у `game.log` Натиск пише `arenaType = 30` (рідше 33), у мапінгу `type_to_mode` були лише 1–5 → fallback `"ctf"` → Standard. Типи 4/5 у логу не зустрічаються.

**Джерело типів (клієнт `menu.json` → `loading/battleTypes`):** 30/33=Onslaught, 34=Onslaught Training, 35=Onslaught Light (Лайт). Ангар Натиску: `h33_comp7` (виключається з arena-детекції). Мапи Натиску з суфіксом `_comp7_nb` обрізаються в `on_battle_detected`.

**Зміни:**
- `log_reader.py`: `type_to_mode` + 30/33/34→`comp7`, 35→`comp7_light`; тимчасові `[DEBUG]` print'и — **прибрано перед релізом v1.0.79** (офлайн-верифікація пройдена)
- `main.py`: `[DEBUG]` у `on_battle_detected` / `safe_battle_sync` — прибрано перед v1.0.79
- `map_extractor.py`: прибрано `[DEBUG]` module-loaded / extract-called (Forbidden #7)
- `ARCHITECTURE.md`: Battle Detection Flow — реальний мапінг типів

**Верифікація:** офлайн — рядки логу → `last_type=30` → `mode=comp7` → `ui_mode=Onslaught`; AST OK; live-бій Натиску очікується.

---

## Base Schemes: admin-only mark/delete/edit + force Save-as-new + RTDB (23.09.2026)

**Механіка:** Base-схеми в розділі Base за замовчуванням; позначити/видалити/редагувати rename може лише адмін; користувач при правці base зобов'язаний зберегти як НОВУ схему (назва+опис); доставка з релізу (`base_schemes.json` bundle) + RTDB `base_schemes/` для будь-якого адміна з будь-якого ПК.

### Права:
| Дія | Адмін | Користувач |
|-----|-------|------------|
| Make/Remove base | ✅ → RTDB | ❌ (немає в меню) |
| Delete base | ✅ → RTDB | ❌ |
| Rename/Edit base | ✅ | ❌ (немає в меню) |
| Бачити розділ Base | ✅ | ✅ з bundle |
| ★ Default на base | ✅ | ✅ |
| Правка малюнка base → Save as new | ✅ (автосейв поверх) | ✅ зобов'язання |

### Файли:
- `main.py`: `_detect_admin_installed()` (A: admin_settings/admin_creds в AppData, B: HKCU\Run) → `_admin_present`; `_load_base_schemes_bundle()`; `_sync_base_schemes_from_rtdb()` (admin, background); context menu гейтинг; `_editing_scheme.is_base`; `_on_close_request` force_new_name
- `painting_palette.py`: автосейв no-op для base не-адміна; admin → `publish_base_scheme` після автосейву; `_close` → `_show_save_or_discard_dialog(force_new_name=True)`; заборона перезапису base при Save-as-new
- `firebase_drawings.py`: `publish_base_scheme`, `delete_base_scheme`, `fetch_base_schemes_sync` (admin_auth ID token)
- `config.py`: `BASE_SCHEMES_FILE` (bundle root)
- `database.rules.json`: `base_schemes/` `.read:true`, `.write: auth.uid==admin`
- `build.py`: `pull_base_schemes()` RTDB → `base_schemes.json` перед PyInstaller
- `base_schemes.json`: seed `{}` (bundle, spec glob *.json)
- `translations.py`: `base_no_overwrite`, `base_modified_title`

### Верифікація:
ast-parse 7 файлів + 38 smoke-тестів — ALL PASSED (`_smoke_base_schemes.py`, видалено після прогону).

---

## v1.0.74 — Drawing UX Overhaul: LMB Move + Auto-save + New Scheme (22.09.2026)

**Ключові зміни:** Пересування елементів ЛКМ без Ctrl, автосейв при редагуванні збереженої схеми, кнопка «Нова схема» з діалогом назви, прибирання «незрозумілого вікна» при виході з малювання.

### painter.py — LMB move (без Ctrl):
| Подія | Що робить |
|-------|-----------|
| `on_press` (без інструменту) | Клік по елементу → вибір + запис `_press_candidate` (start position, original coords) |
| `on_drag` (B1-Motion) | Якщо миша зрушила >5px → кандидат → активний рух (`move_drag`), та ж логіка `on_move_drag` |
| `on_release` (ButtonRelease-1) | Рух → фіналізація + `_autosave_active_scheme()`; клік → тільки вибір |
| `_autosave_active_scheme()` | Хелпер: викликає `palette._autosave_current_scheme()` |
| Commit-точки | `on_move_release`, `on_release` (create), `_delete_edited_object`, `_delete_all_selected` → автосейв |

### painting_palette.py — autosave + dialog refactor:
| Метод | Що робить |
|-------|-----------|
| `_autosave_current_scheme()` | Зберігає поточний малюнок під `_editing_scheme["name"]` через `save_scheme_to_db` (upsert) |
| `_ask_scheme_name_desc(title_key, default_name)` | Діалог назва+опис (вилучено з `_choose_save_action`, перевикористовується в New Scheme) |
| `_choose_save_action()` | Тепер викликає `_ask_scheme_name_desc` всередині |
| `_close()` | Якщо `_editing_scheme` є → автосейв + закрити без вікна; інакше fallback-діалог для нових без імені |

### main.py — _editing_scheme + New Scheme handler:
| Місце | Зміна |
|-------|-------|
| `__init__` | `self._editing_scheme = None` — відстеження «яку схему редагую» |
| `_on_saved_scheme_select` | SET: `_editing_scheme = {"name", "desc", "map_id", "drawing_id"}` |
| `on_map_select` | RESET: `_editing_scheme = None` |
| `_on_new_scheme_clicked()` | НОВИЙ: діалог назви → збереження поточних елементів на їхній схемі → чиста мапа → палітра |

### ui_manager.py — кнопка:
- `new_scheme_btn` ("NEW SCHEME") в `map_toolbar` між схемою і DRAW

### translations.py:
- `new_scheme_btn`, `new_scheme_title`

---

## v1.0.73 — Admin Pipeline Integration + New UI (09.09.2026)

**Ключова зміна:** Інтеграція extraction pipeline в новий CustomTkinter UI адмін-програми.

### admin_ui/main_window.py — повна інтеграція з pipeline:

| Метод | Що робить |
|-------|-----------|
| `_do_scan()` | Викликає `admin_build_generator.detect_changed_tanks()` |
| `_gen_queue()` | Викликає `generate_builds(queue=...)` в thread |
| `_gen_all()` | Викликає `generate_builds(force=True)` в thread |
| `_extract_now()` | `_extract_full_pipeline()` + `_publish_tank_data()` в thread |
| `_listen_toggle()` | 24h auto-extract daemon loop |

### BuildsPanel (panels_content.py):

- Кнопки: Scan, Generate Queue, Regen All, **Extract**, **Listen**
- Extract: запускає повний pipeline (game client → extraction → Firebase)
- Listen: toggle auto-extract кожні 24h

### build_admin.py:

- Entry point змінено з `admin_app.py` → `admin_ui/main_window.py`
- Додано hidden imports: admin_ui, admin_backend, extraction pipeline, customtkinter
- Admin version: 1.0.45 → 1.0.46

### Додано в клієнті (stats_ai.py + main.py):

- `_sync_tank_data()` — завантаження tank_db, crew_builds, equipment_loadouts, game_entities, tank_tth, tank_slots_full з Firebase RTDB `tank_data/` node
- Версійний контроль через `tank_data/version` — завантажується тільки при зміні версії
- Збереження в обидві директорії (USER_DATA_DIR + BASE_DIR)
- `_run_firebase_sync()` розширено: tank_data → popular_tanks → builds → reload_tank_data

### Додано в адміні (admin_build_generator.py):

- `_publish_tank_data(base_dir, user_data_dir)` — публікація локальних JSON файлів в Firebase RTDB `tank_data/` node
- Викликається в `listen_mode()` при старті та після scripts.pkg зміни
- Версійний контроль через `tank_data/version` (auto-increment)

### Видалення після тестування:

Видалити після v1.0.74 якщо працює стабільно:
1. `map_manager.py` — `if not _ADMIN_MIGRATION:` блоки та `_ADMIN_MIGRATION` flag
2. Відновити прямі виклики якщо буде потрібно повернення
3. Видалити `tank_extractor` import якщо повністю не використовується

---

## Admin v1.0.45 + verification Phase 0 fix + UI redesign (04.09.2026)

**8 комітів:**

1. **`fix(admin)`** — manifest path defaults to AppData + remove SingletonLock before profile copy (`9f8af33`). Frozen onefile EXE CWD = `_MEIPASS`; нова `_manifest_default_path()` повертає `%APPDATA%/SM WoT Assistant/.tank_extract_manifest.json`. `_copy_chrome_profile` прибирає SingletonLock перед copytree (WinError 183 race).
2. **`fix(admin)`** — auto-fit window + scrollable content area for small screens (`8018e22`). `bbox('display')` для auto-height, scrollable Canvas wrap для tall content.
3. **`data(client v.2.4.0.0)`** — 8 нових промптів (Pl40, Pl44, R233, R234, R236, R239, S37, S41) + A195_Gorilla slots (`092daa5`). Всі з клієнта.
4. **`fix(website)`** — CHP equality guard + reduced AI Builds to 4 stat-boxes (`a3d1f61`). Видалені 3 version-only stat-boxes (builds-version, prompts-version, popular-version).
5. **`fix(verification)`** — graceful bundle integrity fallback + exit when frozen (`bb5583d`). Search chain BUNDLE_DIR → CWD → BUNDLE_DIR/.. (parent). `sys.exit(0)` ТІЛЬКИ при `getattr(sys, 'frozen', False)`.
6. **`feat(admin)`** — compact stat layout + clickable drilldown Toplevel per card (`4f57081`). 18pt → 12pt, 5 плиток clickable (Tanks raw/db, Queue, Tanks prompts, Errors). Кожна відкриває Toplevel з Search Entry + Nation Combobox + Treeview + Scrollbar + Status bar. Double-click → JSON detail.
7. **`feat(website)`** — compact stat-boxes + clickable drilldown modal (`a312616`). 28px → 18px, modal з Search + Table + Status. Дані з `builds/tanks`, `prompts/tanks`, `installations/`, `error_reports/`.
8. **Cleanup** — видалені всі untracked сміттєві файли: `proof_final.html`, `tmp_*`, `run_admin_smoke.py`, `magic-context.jsonc.MOVED_READPLEASE`, `RemixIcon_*.zip`, `admin_main.py*`, `build_admin_web.py*`, `admin_backend/`, `admin_web/`, `admin_web_backup_*/`, `img/`.

**Ключові зміни:**

- **Verification Phase 0** (main.py:557-595) — `report_error` + `_show_verification_error` БЕЗ `sys.exit(0)` → half-broken app run. Фікс: search chain `BUNDLE_DIR → CWD → BUNDLE_DIR/..`; `sys.exit(0)` тільки при `frozen=True`. Dev mode продовжує з тим, що має.
- **Admin app stats layout** (admin_app.py:1286-1304) — `font=("Segoe UI", 18)` → `("Segoe UI", 12)`, padding 3 → 2. Кожна плитка (5 з 8) — `cursor=hand2` + click handler → `_show_stat_drilldown(drill_key)`.
- **Drilldown Toplevel** (admin_app.py:1356-1485) — `Toplevel` з `Search Entry` (live filter), `Nation Combobox` (тільки якщо `has_nation`), `Treeview` + `Scrollbar`, `Status bar` (`N / total`), `Double-click` → `_show_tag_detail(tag, source_key)` (JSON detail).
- **Community popup** — вже існує через `_enter_community()` (fullscreen Workspace + embedded Chrome). Кнопка `Community` у top_bar (`admin_app.py:1249`) відкриває його. Без нових змін.
- **Website stat-boxes** (public/admin.html:22-25) — 28px → 18px, 16px/24px padding → 8px/12px, `cursor=pointer` + `:hover` background.
- **Website drilldown modal** (public/admin.html JS) — `#drilldownModal` (fixed inset:0, 70% black bg) з Search + Filter Combobox + Table (sticky header, monospace rows). `setupDrilldowns()` навішує обробники на 4 stat-boxes (builds, prompts, queue, installations). Дані з `db.ref('builds/tanks' / 'prompts/tanks' / 'installations' / 'error_reports')`.

**Висновок для користувача:** `tank_db` (= 1029) = джерело істини. `prompts` має дорівнювати `db` (admin app self-healing v1.0.44 автоматично генерує відсутні). `builds` має дорівнювати `db` (admin app self-healing запускає генерацію). `queue = db - builds` — derived в UI, не зберігається. Коли всі три рівні — картки зелені.

---

## Admin v1.0.45 + verification Phase 0 fix + UI redesign (04.09.2026)

**Клієнт гри оновився до v.2.4.0.0 #930 (02.09.2026). WG змінив формат кількох ключових XML-файлів:**

1. **`item_defs/vehicles/<nation>/*.xml`** (vehicle XML) — тепер записуються як BigWorld binary (сигнатура `EN\xa1b`, 1325 файлів по 30-90 КБ кожен). Раніше `extract_metadata` декодував їх через `WotXmlParser`, тепер — тільки для `list.xml` (Bug 3.y), але vehicle XML залишались binary. `tank_extractor._parse_tth_from_vehicle_xml` відкривав файл як UTF-8 з `errors='ignore'`, мовчки видаляв binary header, лишав сміття — `ET.fromstring` → None → TTH залишався старий (`27.07.2026`, 1264 записів, без нових танків).

2. **`extracted_data/common/post_progression/field_modifications.xml`** — теж BigWorld binary. `parse_game_entities._parse_field_mods_from_xml` падав з `parse error: not well-formed (invalid token): line 1, column 2` → fallback повертав 15 hardcoded mods (застарілих), пропускаючи нові з v.2.4.0.0.

3. **`build_tth_database` regression** — попередня логіка: «якщо `out` порожній — fallback, інакше перезаписати старий файл». При binary regression (out=1211) перезаписувала старий tank_tth.json (1264) → **втрата 53 записів**. Виявлено 02.09.2026 при Bug 3 фіксі.

**Фікс (`0304817` нащадок, один коміт):**

- **`tank_extractor.py:470-510` (Bug 3.z.A)** — `_parse_tth_from_vehicle_xml` тепер визначає BigWorld binary (`EN` / `\x62\xa1` сигнатура) і декодує через `WotXmlParser` inline перед читанням. Той самий паттерн, що `admin_build_generator._slots_and_crew_from_client` використовує для slot generation.

- **`tank_extractor.py:612-668` (Bug 3.z.B)** — `build_tth_database` regression guard: якщо `existing` має >0 записів і `len(out) < 0.5 * len(existing)` — **зберігаємо existing, return True** без перезапису. Захист від часткової регресії парсера. Логує `[DATABASE] TTH regression guard: new=X < 50% of existing=Y. Keeping existing tank_tth.json`.

- **`tank_extractor.py:262-298` (Bug 3.z.D)** — `extract_metadata` тепер декодує ВСІ `item_defs/vehicles/<nation>/*.xml` файли через `WotXmlParser` (раніше — тільки `list.xml`). Skip `common/`, `components/`. Idempotent: re-decode на вже-декодованому файлі — fast no-op (WotXmlParser перевіряє сигнатуру). Результат: `extracted_data/<nation>/*.xml` завжди в текстовій формі після `extract_metadata`. Усуває root cause — наступний `_parse_tth_from_vehicle_xml` отримує чистий XML.

- **`parse_game_entities.py:505-535` (Bug 3.z.C)** — `_parse_field_mods_from_xml` додає той самий binary-detect + inline decode перед `ET.parse`. Результат: field_mods парсяться правильно (26 записів замість 15 fallback).

**Результати live-тестування (02.09.2026):**
- `tank_tth.json`: 1264 → **1326** записів (+62 нових танків з TTH: G183, G193, G195, G196, G197, G198, A195, GB151, GB155, It43, Pl38, R233, R234, R236, S37 тощо)
- `field_modifications`: 15 fallback → **26** real entries (additionalGrousers, betterFriction, improvedAimingHandling тощо)
- `extracted_data/<nation>/*.xml`: 133 binary → **0 binary** (1340 text), всі наступні extract будуть парситися без issue
- Виправлено втрату 53 записів при наступному `build_tth_database`

**Не змінюється:**
- ❌ `tank_slots_full.json` (17.08.2026) — оновлюється тільки через `admin_build_generator._persist_client_tank_data` при AI build generation. Для повного оновлення потрібен shared `_slots_and_crew_from_client` refactor (наступний коміт, окрема задача)
- ❌ `tank_slots_db.json` — orphan-файл (22.05.2026), ніким не використовується, не в bundle critical files
- ❌ `game_entities_english.json` (17.08.2026) — static fallback (read-only seed для першого запуску)

---

## Admin v1.0.41: _check_tank_prompt_match merged local+RTDB prompts (02.09.2026)

**Проблема (Bug 6, #1692):** `admin_app._check_tank_prompt_match` (admin_app.py:1348) викликав `load_prompts()` (admin_build_generator.py:111), яка читала **тільки локальний** `prompts_cache.json` (995 записів). Після admin rebuild + backfill (v1.0.8 #1537 — `save_prompt` гейт на `_upload_prompt` успіх), локальний файл відстає від RTDB. RTDB `prompts/tanks` має 1023+ промптів (admin._fill_progress показує `ok_count=122` з останнього запуску), але `check_prompt_tank_mismatch(tank_db=1023, prompts=995)` повертає `tanks_only=[13]` → картка «Танки/Промпти» червона, лог `[ПОМИЛКА] Невідповідність резервуарів/підказок: 1023 tanks vs 1010 prompts` друкується при КОЖНОМУ рестарті admin.

**Фікс:**
- **Нова функція `load_prompts_merged(timeout=10)`** (admin_build_generator.py:122-160): local + RTDB merge. `requests.get(_rtdb_url("prompts/tanks"), timeout=10)` — RTDB `prompts/` має правило `read open` (per #1529), `write auth != null` — API-ключа достатньо для GET, admin-токен не потрібен. **RTDB override local** (ground truth). Silent fallback: будь-яка `requests.RequestException`/parse помилка → повертає локальний dict без exception — GUI thread не падає.
- **`admin_app.py:27`**: додано `load_prompts_merged` до імпортів з `admin_build_generator`.
- **`admin_app.py:1351`**: `_check_tank_prompt_match` тепер викликає `load_prompts_merged()` замість `load_prompts()`.
- **`admin_app.py:930` НЕ змінюємо** — initial load на старті лишається локальним (без зайвого HTTP на cold start).

## Admin app ↔ website event-driven sync (02.09.2026 #1692)

**Проблема:** адмінпрограма показувала `1023/1010`, а сайт — тільки 1010 (count of `builds/tanks`). Після генерації 37 нових білдів цифри **не змінювались одразу ні в адмінці, ні на сайті** — користувач бачив застарілі дані навіть після перезапуску.

**Корінь (3 незалежні баги):**

1. **`_upload_prompt` умовний на `prompt_new=True`** (admin_build_generator.py:1509-1511): танки з вже-валідним локальним prompt ніколи не перепублікували в RTDB → `prompts/tanks` відставав від `builds/tanks`.
2. **Website `loadBuildsData` НЕ мав live listener** на RTDB version change — тільки event-driven `pollPendingUpdates` (5s під час генерації), після завершення — кеш.
3. **Website не показував `prompts/tanks` count** взагалі — card "Tanks" = `Object.keys(builds/tanks).length` (тільки builds).

**Фікс:**

- **`admin_build_generator.py:1509-1533` (Commit 1)**: `_upload_prompt` тепер викликається **ЗАВЖДИ** після `_upload_build` успіху (раніше тільки на `prompt_new=True`). Зразу після upload викликається нова функція `_update_prompts_version()` — bump `prompts/version` в RTDB.
- **`admin_build_generator.py:929-953` (Commit 1)**: нова функція `_update_prompts_version()` — аналог `_update_builds_version()`, але для prompts. Викликається одразу після `_upload_prompt` (рядок 1530), НЕ в final `if ok_count > 0` блоці (per-tank, не per-run).
- **`public/admin.html:817-855` (Commit 2)**: `loadBuildsData()` тепер читає `prompts/tanks` count (новий stat-box "Tanks (prompts)") + `prompts/version` (stat-box "Prompts Version").
- **`public/admin.html:858-861` (Commit 2)**: нові event-driven listeners `db.ref("prompts/version").on("value", loadBuildsData)` + `db.ref("builds/version").on("value", loadBuildsData)` — миттєвий refresh website після кожного RTDB version bump, БЕЗ polling.
- **`AGENTS.md` "Soft-delete (Корзина)"** (Commit 3): нове правило для депрекації файлів — 3-фазний процес (DEPRECATED marker → 30 днів спостереження → підтверджене `git rm`).
- **`tank_slots_db.json.deprecated` (Commit 3)**: sidecar marker для orphan-файлу `tank_slots_db.json` (0 імпортерів, 22.05.2026, план видалення v1.0.74). Файл лишається на диску, всі runtime посилання відсутні.

**Результати:**
- `prompts/tanks` в RTDB: 1010 → **1010+37=1047** (якщо запустити generation зараз)
- Website показує `Tanks (prompts)`, `Prompts Version`, `Tanks (builds)` — всі 3 синхронно оновлюються на кожен RTDB bump
- Admin app показує коректний `tank_db / merged_prompts` одразу після `_do_generate` finally block
- `tank_slots_db.json` soft-deleted, файл лишається на диску 30 днів (план: v1.0.74 = 02.10.2026)

**Верифікація (live, 02.09.2026):**
- `load_prompts_merged()` з недоступним RTDB host (`_rtdb_url` → invalid) → повернув local dict (995 entries) + `[WARN] load_prompts_merged: RTDB fetch failed, using local: Failed to parse: ...`. Silent fallback ОК.
- З доступним RTDB (live: `https://sm-wot-assistant-default-rtdb.europe-west1.firebasedatabase.app`) — поверне 1023+ entries (один GET повертає весь піддерев).
- `check_prompt_tank_mismatch(1023, 1023+)` → `tanks_only=[]`, `prompts_only=[]` → картка зелена, лог без `[ПОМИЛКА]`.
- `admin_version.txt` 1.0.40 → **1.0.41** (admin v1.0.41 rebuild після цих змін).

---

**Проблема (Bug 5, #1692):** `_kill_chrome_matching` (admin_build_generator.py:517) викликав `Stop-Process -Force` через PowerShell. `Stop-Process -Force` на Windows — **асинхронний**: він посилає `WM_CLOSE`/`TerminateProcess` і повертає керування, але OS може тримати 50-500мс перед тим, як chrome.exe реально відпустить handles на файли профілю (`Preferences`, `Local State`, `Login Data`). Після `subprocess.run` наступний `shutil.rmtree(CHROME_COPY_DIR, ignore_errors=True)` (рядок 1322) — **мовчки ігнорує WinError 183** (файл зайнятий), лишаючи сміття в `%TEMP%\sm_wot_admin_chrome_profile`. Далі `shutil.copytree` (рядок 486) намагається копіювати частково заблоковані файли → `RuntimeError("Profile copy incomplete: missing Local State")`. Це призводить до того, що `generate_builds` не отримує наступного танку, manifest не оновлюється → нескінченний re-trigger detect.

**Підтверджено в admin.log:**
- 16:19:26 `Помилка генерації: Profile copy failed (WinError 183)` — після 122 успішних танків
- 16:19:30 `Невідповідність резервуарів/підказок: 1023 проти 1010`
- 19:51:39 `HTTPSConnectionPool ... SSLEOFError` — на G151_Pz_Sfl_IC (123-й танк) — SSL EOF, не Chrome race, але manifest через _pending НЕ оновлюється → 19:51:55 `Виявлено 693 змінених танків!` — повторно ті самі теги

**Фікс (admin_build_generator.py):**
- **Нова функція `_wait_chrome_dead(pattern, timeout=10, interval=0.2)`** (рядки 540-575): після `Stop-Process` викликає `Get-CimInstance Win32_Process` (той самий PowerShell pipeline, що й kill) кожні 200мс — повертає коли process зник або timeout (10с). Caller не блокується назавжди (hard timeout).
- **`_kill_chrome_matching` (рядки 540-545)**: після `subprocess.run([powershell, ...])` викликає `_wait_chrome_dead(pat, timeout=10)`. Гарантує, що `shutil.rmtree` наступного рядка бачить повністю звільнений профіль.

**Використання (auto-applied всюди де викликається `_kill_chrome_matching`):**
- `admin_build_generator.py:602, 635, 1410` — 3 вхідні точки (`_create_driver` retry, mid-run reconnect, listen_mode)
- `admin_app.py:2018, 2021, 2052, 2284` — community-браузер (4 вхідні точки) — **ОКРЕМА підсистема**, не змінюється (community_chrome_profile має свої специфічні таймаути)

**Верифікація (live, 02.09.2026):**
- `_wait_chrome_dead('NONEXISTENT_PROFILE_xyz', timeout=2, interval=0.2)` повернулась за **0.94с** (один PowerShell call підтверджує відсутність процесу → early return). Smoke ОК.
- py_compile + import smoke для всього admin_build_generator.py → ОК
- `admin_version.txt` 1.0.39 → **1.0.40** (admin v1.0.40 rebuild після цих змін)

---

**Проблема (Bug 7, #1692 follow-up):** `admin_build_generator.detect_changed_tanks()` повертав **693 «зміни»** на кожному запуску (`admin.log:15:18:41 / 19:51:55`) — manifest не мав способу запам'ятати «цей файл вже виявлено, очікує генерації». Коли `generate_builds` падав (Chrome WinError 183, network SSL EOF, AI parse fail), manifest НЕ оновлювався → наступний `detect_changed_tanks` (60-хв цикл listen_mode, або 30-хв WG scan) повертав ті самі теги → нескінченний re-trigger `pending_updates/builds` → admin вічно бачив «693 змінених» і генерував 1-2 танки, потім знову 693.

**Фікс (admin_build_generator.py):**
- **detect_changed_tanks (рядки 196-241)**: при старті читає `manifest._pending` (`{tag: {fp, ts, arcname}}`); при скануванні scripts.pkg, тег що є в `_pending` — `continue` (пропускаємо).
- **Нова функція `_mark_pending` (рядки 244-280)**: при виявленні нових тегів — atomic write `manifest._pending[tag] = {fp, ts, arcname}` через `tmp + os.replace`. Запобігає partial-write corruption (#1346, аналог `save_prompt`).
- **update_manifest_for_tags (рядки 354-359)**: cleanup `_pending` для done_tags (`pending.pop(tag, None)`) — успішна генерація прибирає тег з pending, наступний detect не побачить його.

**Цикл тепер:**
```
detect: new file F141 → not in _pending → add to changed → _mark_pending
  → write _pending[F141]
generate: F141 OK → update_manifest_for_tags([F141])
  → data.update(fp) AND pending.pop(F141)
  → next detect: F141 has fp matching current → NOT in changed ✓
  → manifest stays clean
```

**Цикл БЕЗ _pending (раніше):**
```
detect: new file F141 → not in manifest → add to changed
generate: F141 FAIL (Chrome race / network / AI parse)
  → done_tags = [] → manifest NOT updated
  → next detect: F141 still not in manifest → STILL in changed (693 again)
  → infinite loop
```

**Тепер:**
```
detect: new file F141 → not in manifest, not in _pending → add to changed → _mark_pending
generate: F141 FAIL
  → done_tags = [] → manifest NOT updated → BUT _pending[F141] still present
  → next detect: F141 in _pending → SKIP ✓
  → no infinite loop
```

**Верифікація (live, 02.09.2026):**
- `detect_changed_tanks` з тестовим manifest (містить `F28_105_leFH18B2` у `_pending`) → повернув 0 тегів (бо `F28` пропущено через `_pending` filter)
- `_mark_pending` додав теги до `_pending` (atomic write через `tmp + os.replace`)
- `update_manifest_for_tags(['F28_105_leFH18B2'])` → `F28` **видалено** з `_pending` (cleanup працює)
- `admin_version.txt` 1.0.38 → **1.0.39** (admin v1.0.39 rebuild після цих змін)

---

**Проблема (Bug 1, #1692):** `tank_extractor.py:12 BASE_DIR = os.getcwd()` — manifest-и `.tank_extract_manifest.json` + `.icon_extract_manifest.json` писалися в `BASE_DIR = CWD`. У frozen onefile EXE CWD = `%TEMP%\_MEIxxxxx` (PyInstaller bootloader extraction), у dev CWD = залежна від способу запуску (різні ярлики → різні папки). У `admin_app.py:1143-1168` (`_resolve_manifest`) вже є правильний патерн — manifest у `%APPDATA%/SM WoT Assistant/`, але `tank_extractor.py` (використовується в main.py + listen-mode daemon + CLI) мав свій власний шлях. Наслідок: `detect_changed_tanks` в `admin_build_generator.py:170-231` (викликається з AppData manifest) повертав **693 змінених** на кожному запуску (`admin.log:15:18:41`) — `manifest` (AppData, 20.08) не відповідав `scripts.pkg` (оновлений 02.09). main.py бачив manifest у `D:\!\WORK\...` (root, 28.08), а адмінка — в AppData. **Розбіжність локацій.**

**Фікс (tank_extractor.py:1-30, 60-87):**
- `BASE_DIR = config.BASE_DIR` (BUNDLE_DIR у frozen, `dirname(__file__)` у dev — стабільний шлях)
- Manifest paths → `config.USER_DATA_DIR/.tank_extract_manifest.json` та `config.USER_DATA_DIR/.icon_extract_manifest.json` (як в `admin_app.py:1143-1168`)
- Одноразова міграція `_migrate_legacy_manifest()` у `TankExtractor.__init__`: якщо AppData manifest відсутній і legacy manifest існує в `BASE_DIR` — `shutil.copy2` у AppData. Idempotent. Той самий патерн, що `admin_app.py:1149-1161` (seed на старті).

**BUILD artifacts залишаються в `BASE_DIR`:**
- `EXTRACT_DIR` (= `extracted_data/`) — build data, копіюється `build.py:336-343` у бандл
- `ICONS_DIR` (= `extracted_icons/`) — build data, копіюється `build.py:336-343`
- `tank_db.json` / `tank_tth.json` — `data_manager.py:load_tank_db` 3-level fallback (read тільки) — лишаються в `BASE_DIR` (= `BUNDLE_DIR`)

**Верифікація (live, 02.09.2026):**
- `python -c '... TankExtractor(...)'` → `meta_manifest_path = C:\Users\PRO\AppData\Roaming\SM WoT Assistant\.tank_extract_manifest.json` ✓
- Міграція: legacy `D:\!\WORK\...\tank_extract_manifest.json` (28.08) → AppData (копійовано через `shutil.copy2`, `[MIGRATE]` log)
- `extract_metadata(force_full=False)` після інстанса → AppData manifest mtime **оновлено** (`before: 1788387220.22064` → `after: 1788387645.734969`); BASE_DIR manifest лишається без змін
- Тепер `admin_build_generator.detect_changed_tanks(wot_path)` (який приймає `manifest_path` як параметр) може бути викликаний з `config.USER_DATA_DIR/.tank_extract_manifest.json` — той самий файл, що й `tank_extractor.py:extract_metadata` щойно оновив. **Ніяких 693-зміних-хибних-позитивів.**

---

**Проблема (#1692 follow-up, admin.log:15:18:39 + 15:18:41 «693 змінених танків» + 16:19:30 «1023 vs 1010»):** `pause_tank_auto_rebuild=True` (stability_mode, default) викликав лише `extract_metadata` + `update_tth_database_safe` (інкрементальний merge TTH) — але **НІКОЛИ** `build_database()`. Коли WG додавав новий танк у `scripts.pkg` (`extract_metadata` витягав новий XML у `extracted_data/<nation>/`), `tank_db.json` лишався застарілим (останнє повне оновлення — 13.08.2026). Admin `generate_builds()` фільтрував queue по `tank_db`: `all_tags = [t for t in queue if t in tank_db]` → повертав `[]` → хибний `"All tanks already cached!"` → manifest НЕ оновлювався → новий танк (аналог F141_Durendal #41ec299) назавжди ховався від автооновлення. Підтверджено: 12 нових німецьких танків (G183/G193/G195/G196/G197/G198 + 5 _siege_mode клонів) + 9 інших у `scripts.pkg` (02.09.2026 v.2.4.0.0 #930) відсутні в `tank_db.json` від 13.08.

**Три підбаги виправлені в одному коміті:**

**Bug 3 (map_manager.py:295-302)** — у stability_mode гілці після `extract_metadata` додано guard `if force_full or tex.changed_metadata_count > 0: tex.build_database()`. Gate запобігає повній перебудові на КОЖНОМУ старті — спрацьовує лише при реальних змінах або при `force_full=True` (`need_tank_rebuild` / `should_force_refresh`).

**Bug 3.x (tank_extractor.py:898-919, build_database)** — попередній regex `r'^<[^>]+>'` замінював XML declaration `<?xml ... ?>` на `<root>`, а реальний root tag `<list>` лишався без заміни → ET.fromstring падав з `mismatched tag`. Виправлення: спочатку викидаємо `<?xml ... ?>` declaration regex'ом, потім через `re.search` знаходимо справжній root tag і обгортаємо `<root>...</root>` навколо нього (раніше перший-ліпший tag).

**Bug 3.y (tank_extractor.py:212-249, extract_metadata)** — `extract_metadata` раніше обробляв тільки `item_defs/vehicles/*.xml` (vehicle XML), але НЕ `list.xml` (index танків нації). list.xml лежав у `extracted_data/<nation>/` як BigWorld binary (`EN\xa1b` signature) з 28.07.2026. Новий блок всередині `with zipfile.ZipFile(...) as z`: для кожного `item_defs/vehicles/<nation>/list.xml` — pull з pkg, write raw, якщо binary — `WotXmlParser.decode_file(target, target)` (in-place decode). Germany вже був декодований (звідси +12 нових одразу), 10 інших націй теж тепер декодовані.

**Верифікація (live, 02.09.2026):** simulation зі stale `tank_db.json` (1141) + manifest видаленим:
- `extract_metadata(force_full=False)` повернув `changed_metadata_count=1525` (бо manifest застарів)
- Bug 3 guard спрацював → `build_database()` запустився
- Усі 11 list.xml декодовані (signature `3c3f786d` = `<?xm`, Germany: `3c3f786d`; раніше всі крім Germany мали `454ea162` = binary)
- `tank_db.json`: 1141 → **1189** танків (+48 нових)
- Перевірено PRESENT: G183_Fossa_VM_68, G193_Pz_Kpfw_55, G195_HWK_40, G196_Versuchspanzer_57, G197_Pz_Kpfw_Neu, G198_Kampfpanzer_67, G204_PzVI_Tiger_P_CFE_A, G200_Chi_Go, G56_E-100_7x7, A195_Gorilla, A197_Jezevec, A71_T21_MapsTraining_Dummy_LT_2 (фільтрується by design `technical_tags=["mapstraining","dummy"]`), GB151_Headshaker, GB155_Pike, GB158_Executor, It43_CAV_mod_71, Pl38_63TP_Rycerski, R233_NK_1, R234_T_13, R236_Object_265_II, S37_Ambassador, S41_BV_111
- `admin_build_generator.load_tank_db()` тепер поверне 1141 (raw) - 118 (bad_tags) = ~1023, плюс 12 нових німецьких = ~1035 (точне число буде відоме після першого admin restart)

---

## Реліз v1.0.72 Beta (28.08.2026, повний цикл build.py)

Збірка: `python build.py 1.0.72` — PyInstaller (Python 3.12.7, onedir) → copy_data_files (3142 файли) → verify.json (30 танків) + popular_tanks_seed → launcher 35.8 MB (bundle verification PASSED: tcl86t/tk86t/_tkinter) → tray watcher 7.1 MB → NSIS installer 226.8 MB (`SM_WoT_Assistant_Setup_v1.0.72_Beta.exe`) → portable ZIP 246.8 MB → verification PASSED (52 maps, 68 extracted_maps, 1249 icons) → manifest → **GitHub release v1.0.72 Beta** (audit PASSED: name='v1.0.72 Beta', prerelease=True) → RTDB publish (HTTP 200, display_version "1.0.72 Beta", latest pointer оновлено, audit PASSED). Перший реліз після реверсу Alpha→Beta (#1658).

**Smoke:** зібраний EXE запущено — процес живий 32+ сек (пройшов стартові верифікації), коректно зупинено.

**Cleanup (#1497):** локально dist/ → 5 папок (1.0.68–1.0.72) + Setup/Portable/manifest; GitHub → 5 релізів (v1.0.67 видалено, тег лишився); RTDB versions/ → 5 ключів (1_0_68..1_0_72) + latest (PUT null через `_put_json(url, None)`, #1470).

**Вміст релізу (з v1.0.71, 19.08–28.08):** click-through бойового вікна + Ctrl+клік розблокування (#1666); lang phase 1 fix (кеш перекладів більше не глушить весь UI до англійської); painter clipboard (Ctrl+C/Ctrl+V, +20px каскад, stamping з палітри); зняття class-icon штампів + is_visible unconditional + видалення sync_schemes_with_mode; палітра: mode-чекбокси видалені; data pipeline sanitize (контроль-символи у XML, battleAbilities фільтр, path-style іконки) + game_entities.json регенерований; SETUP TTH блок (grid-фікс unmapped-парсела, autowidth колонка); RTDB builds 998→995.

---

## Перехід Alpha → Beta у всіх релізах (28.08.2026)

**Рішення користувача:** реверс «Alpha назавжди» (#1658, 16.08.2026) — напис "Beta" повертається у цьому та всіх наступних релізах.

- `config.py:19` — `load_version()` повертає `" Beta"` замість `" Alpha"` (заголовки вікон → "SM WoT Assistant v1.0.72 Beta")
- `build.py` — механічний rename `is_alpha` → `is_beta`; `" Alpha"` → `" Beta"` (GitHub release title `v1.0.72 Beta`, RTDB `display_version`); `_Alpha` → `_Beta` (назви installer/portable: `SM_WoT_Assistant_Setup_v1.0.72_Beta.exe`); `--prerelease` лишається True (Beta = prerelease); змінні в snake_case (`beta_exe`/`beta_zip`/`beta_suffix`)
- `launcher.py:88` + `main.py:2508` — regex EXE-імен вже приймає `(?: Beta| Alpha)?` (легасі-сумісність; реальні EXE завжди чисті) — без змін
- `firebase_reporter.py:304` — `v.split()[0]` вже відсікає будь-який суфікс — без змін

**Верифікація (#1471):** AST-parse config.py + build.py OK; `load_version()` → "1.0.71 Beta"; grep-аудит build.py: 0 залишків `alpha`/`Alpha`.

---

## RTDB-чистка івент-білдів: builds/tanks 998→995 (28.08.2026)

За питанням юзера «чому танків 995, було 996?» встановлено: 995 = tank_db.json (1141 сирих) мінус 146 івент-клонів (`_BAD_TAG_MARKERS`, admin_build_generator.py:42-53); «996» — історичне число промптів у стані розбіжності (#1604). RTDB builds/tanks мав 998 — 3 «зайві» білди без локальних танків. Видалено (PUT null через `_put_json(url, None)`, #1470): `A168_XM_57_CFE_I`, `Ch47_BZ_176_CFE_B` (CFE-клони), `Ch74_Waffentrager_15` (нема в локальному clean-сеті). Після: RTDB builds = **995**, 0 розбіжностей.

---

## SETUP: блок ТТХ — ширина + автоширина назв + КОРІНЬ зникнення (28.08.2026)

Юзер: «у розділі сетап треба розширити зону з написами ТТХ десь на 100 пік... треба зробити щоб ТТХ з зображенням танку було такої ж ширини як і нижній блок».

**Коміти:** e42970e (fill="x") → 028bf89 (width=max(frame,440)+Configure) → 6b9df34 (автоширина назв: знято width=15) → 954ef68 (ФІНАЛЬНИЙ, grid).

**Епопея зникнення (2 раунди «блок пропав»):** [TTH-DEBUG] вимірами встановлено: `late: frame=600x1 wrapper=600x1 table=388x192` — wrapper мав висоту **1px** при живому контенті (таблиця 192px). **КОРІНЬ: pack заморожує парсел на момент пакування.** Рендер (`_finish_tank_detail`) будує блок, коли кадр ще НЕ розмірений (frame_w=1, unmapped) → pack розклав wrapper у парсел 1×1 → кадр пізніше виріс до 600×204, а pack ніколи не перерахував wrapper (хитання ev_h 1↔204 = бій pack↔grid). Фікс: **wrapper у grid sticky nsew** (не pack!) — grid автоматично слідкує за клітинкою: ширина = ширині кадра (= нижній блок), висота = контенту. Configure-хендлер/_tth_wrapper видалені як мертві. Верифікація: репліка «unmapped→grown» (wrapper 600×162 повний), 0 залишків, compile, жива перевірка юзера «Все Ок!».

**Підсумок змін (stats_ai.py):** `_detail_tth_fixed_width` 250→**350**; назви — автоширина (було width=15, обрізало українські назви); блок = ширині нижнього блока на будь-якій ширині вікна.

**УРОК (durable):** пакувати pack-ом у НЕвідображений кадр (1×1) = назавжди заморожений парсел; grid sticky nsew не має цього бага — для динамічних контейнерів, що будуються до маппінгу, використовувати grid. (див. пам'ять сесії)

---

## Конвеєр даних: санітайзинг декодера + фільтр івент-здібностей (28.08.2026, Фаза 2)

Юзер (термінал): `[ПОМИЛКА] ET ParseError: not well-formed (invalid token): line 11, column 16` на `optional_devices.xml` + «Іконки не знайдено: 33». Юзер припустив: «комп7 здається це якісь івентні елементи які ми відфільтровуємо?» — підтверджено даними клієнта.

**Корінь 1 (ParseError):** декодер `decode_xml.WotXmlParser` емітує XML-невалідні контрольні символи з бінарних значень — свіже in-memory декодування pkg-запису дало 29 символів (0x0B у `<crystal>`, 0x13, 0x0F...). Це ламало ET.parse → game_entities.json зберігався БЕЗ deluxe/experimental обладнання (тиха втрата). Фікс: `sanitize_xml_text` (decode_xml.py) на виході decode_file + на вході parse_xml_file — вбиває клас назавжди, лагодить застарілий файл без ре-екстракції.

**Корінь 2 (33 іконки):** клиент маркує comp7_*/poi_* як `<type>battleAbilities</type>` + notForSale + roleEquipment/poiEquipment (Onslaught-здібності, НЕ обладнання), але extract_equipment_from_xml класифікував їх як «standard» і клав у game_entities (159 записів у equipments-1!). Фікс: пропускати battleAbilities (клієнтська класифікація, без хардкоду імен; прецедент — generate_prompt_v2:422 skip comp7_). Плюс нормалізація path-style icon (`../maps/icons/artefact/turbocharger.png` → `turbocharger`, новий формат WG).

**Результат перегенерації** (python parse_game_entities.py): optional_devices.xml парситься (89 пристроїв), equipment 210→140 (реальне обладнання), іконки 33→1 (лишився radioman_lastEffort — іконки НЕМАЄ в жодному pkg клієнта, інформаційно; turbocharger ×2 виправлено нормалізацією). game_entities.json перегенеровано (вона в _CRITICAL_JSON бандла — важливо до релізу).

Верифікація: py_compile + реальні методи (decode_file→parse_xml_file→extract_equipment_from_xml): 10/10 (0 контрольних символів у декоді, stale-файл парситься, 0 comp7/poi у результаті, lastEffortBattleBooster/реальне обладнання на місці, 51=29 eq+22 consumables). Docs: game-data.md секція «Санітайзинг декодера + фільтр battleAbilities».

---

## Малювання: фільтри-теги замість значків + буфер обміну + чекбокси режимів геть (27.08-28.08.2026, кроки 1-3)

Юзер (26.08): «Чекбокси на панелі малювання додавали значки техніки при малюванні елементів - це треба відключити а замість цього вибраний чекбокс має фільтрувати схеми за класами техніки... Чекбокси режимів бою на палітрі малювання здається не потрібні бо перед тим як малювати схему ми вибераємо мапу у вікні редагування і тим самим вибираємо і режим бою».

**Контекст:** перша спроба (7fa275f/ab91000) була відкочена через крах старту (keysym `cyrillic_es` у bind() — Windows Tk відкидає) та накладені помилки; задача перероблена покроково по команді юзера з верифікацією кожного кроку.

**Крок 1 (5967e9a):** значки класів видалені скрізь (рендер ×3, `_draw_class_icons`, `class_icon_codes`, `_get_marker_class_anchor`, hit-test/drag-гілки, coords-обчислення в палітрі ×2); `is_visible` без гейту; налаштування «Sync schemes with battle mode» видалене (чекбокс+var+save+2 ключі; автосинк перед боєм — окремі чекбокси). Верифікація: таблиця істинності 13/13 на реальному коді (порожні теги = всюди; HT-тег ⇔ HT у фільтрі; Storm-тег ⇔ радіо Storm; UK-легасі; перетин).

**Крок 2 (06b6277):** Ctrl+C/Ctrl+V через `<Control-KeyPress>` + keycode (VK 67/86) — розкладконезалежно, без keysym-імен (урок краху 26.08); бінди на root + обидва канваси + палітру; `"break"` без подвійного спрацювання; гард текстових полів; статус-підказки (4 нові ключі). Верифікація: реальний Tk-бінд прийнятий + event_generate + таблиця 8 станів.

**Фікс 1 (f18e245):** регресія `on_press` — розвкладений select-all блок давав UnboundLocalError: palette на кожному кліку; повернено baseline-вкладеність. (LSP «palette is possibly unbound» був реальним попередженням — тепер звіряється з baseline.)

**Фікс 2 (8a58061):** буфер мовчазно не спрацьовував при фокусі на оверлеї `_po_win` (bindtags без root) — додано бінд на Toplevel оверлея + тимчасові [CLIP]-принти.

**Фікс 3 (3beb952):** [CLIP] довів: реальний Windows Tk дає `state=12` (Control + біт 0x8) для звичайного Ctrl+C/V — гард `state & 0x8` (помилково прийнятий за Alt) блокував УСЕ; гард знято. Верифікація рівно продакшн-значеннями (state=12/268, keycode 67/86).

**Фікс 4 (e7cf824):** паста «в інший режим вставляє, на поточну мапу ні» — (1) успадкування modes від оригінала ховало копію при іншому радіо → паста тепер штампує теги з поточних чекбоксів палітри; (2) `_strip_duplicates` мовчазно зрізав тотожну копію → паста зберігається через `data_mgr.save_drawings` без dedup.

**Фікс 5 (8a284ba):** копія лягала РІВНО на оригінал (невидима) → зсув +20px каскадом (coords + text_coords, `_paste_count` скидається на copy).

**Крок 3 (ce7ee19):** чекбокси режимів палітри ВИДАЛЕНО (mode_vars/mode_labels/UI-блок/`_mode_mo_keys`/select-all-штамп/load_object/`_write_to_object`); паста `modes=[]` (універсальна); мертвий `battle_mode` ключ ×2 видалено (`battle_mode_label` лишився); мертвий import language_module з палітри знято; [CLIP]-принти прибрані (підтверджено живцем).

**Хелп (F1):** додано рядки Ctrl+C (копіювати вибраний елемент) / Ctrl+V (вставити копію +20px, класи з чекбоксів палітри); описи фільтрів оновлені (завжди активні; чекбокси палітри тегують елементи).

Верифікація кожного кроку: py_compile + import-smoke + headless-тести реального коду (is_visible 13/13; паста 9/9 + 8/8; крок 3 — 7/7; on_press runtime) + жива перевірка юзера. Docs: painter.md секція «Фільтри/буфер — фінальний стан».

---

## Адмінка v1.0.38 (25.08.2026): без резидентного офскрін-Chrome у треї (фантомна «закладка» в таскбарі)

Юзер: «декілька годин назад на панелі завдань я побачив закладку з хромом яку не можна було відкрити - таке ставалось коли ми налаштовували адмінпрограму і що дивно що не були завантажена ні основна програма ні адмін програма».

**Розслідування (усі факти з доказів):**
1. Адмінка v1.0.37 (зібрана 25.08 00:32) жила в треї з 00:45; о **12:45:18** спрацював 12г-цикл Community → офскрін Chrome стартував (`[12:45:18] Community: browser started`), фетчі ok 12:45:42, кеш збережено. За дизайном v1.0.37 браузер **лишався резидентним** — вікно припарковане на `-32000,-32000`, тому клік по його кнопці в таскбарі нічого не показує («не можна відкрити»). Це і був фантом.
2. О **12:55:57** впала сама Windows (EventLog 6008 «завершення роботи о 12:55:57 було неочікуваним» + Kernel-Power 41; WER-крешів застосунків нема). Все вбито; після ребуту автостарт має лише трей-вотчер → «ні основна ні адмін програма не завантажені». Хронологія підтверджена: admin.log/community_cache.json mtime 12:45:42, профіль Chrome 12:48:52, трей-вотчер створений 13:10:54.
3. chrome.exe у процесах з 13:45 = власний Chrome юзера (реальний профіль), до інциденту не стосується.

**Фікс (варіант A, схвалений юзером):** `_refresh_community_background._work` → finally, після всіх існуючих кроків: `if not self._community.get("fs"): self._community_kill_browser()`. Після КОЖНОГО завершеного фонового refresh браузер зупиняється, якщо Community не у fullscreen — невидимого Chrome з недосяжною кнопкою більше не існує як клас. Це скасовує рішення v1.0.37 «лишається резидентним» (нове рішення юзера 25.08). Ціна: наступний фетч/вхід у Community = холодний старт драйвера ~3-5с. Безпека: `fs=True` ставиться синхронно ДО запуску потоків (`_enter_community`), kill уже викликається з фонового потоку в `_reset_browser_data` (прецедент), подвійний kill із `_on_close`/`_exit_app` ідемпотентний.

Верифікація (#1471): baseline py_compile OK; після правки py_compile OK; AST-smoke — finally закінчується умовним kill, docstrings оновлені, `_community_kill_browser` не пошкоджений (driver/tg_started/log на місці), точки виклику 1798/2347(new)/3045/3054, симуляція умови на 4 станах (fs False/True/відсутній/None). `admin_version.txt` 1.0.37 → **1.0.38**, rebuild build_admin.py.

---


## Бойове вікно: прозоре для кліків під замком, розблокування Ctrl+клік по замку (24.08.2026)

Юзер: «Треба зробити бойове вікно прозорим для клику миші коли вікно заблоковане на замок - щоб натиснути на замок треба зажати Контрл» (тільки бойове вікно, edit не чіпали).

**Було:** замок (формат OFF) у norm → `set_clickthrough(True)` на корінь → всякий клік іде в гру, кнопка замка недосяжна, розблокування тільки F8.

1. **`window_manager.py`:** `set_clickthrough()` запам'ятовує стан у `self._ct_transparent` (init None); новий `_update_lock_clickthrough(ctrl_pressed)` викликається з існуючого 60FPS-потоку `_monitor_mouse_drag` (нуль нових потоків): активний ТІЛЬКИ при формат OFF + mode="norm" + не drag + не діалог + вікно видиме; Ctrl затиснута → `set_clickthrough(False)` (вікно клікабельне), відпущена → `set_clickthrough(True)`; стиль міняється лише при зміні бажаного значення. В інших станах не втручається (стилями володіє колишня логіка).
2. **`main.py` toggle_formatting_mode:** гард — розблокування кнопкою замка в norm вимагає фізично затиснуту Ctrl (GetAsyncKeyState VK_CONTROL); F8 без змін.
3. Побічні ефекти: самолікувалась непослідовність «замок через кнопку лишав вікно клікабельним» (поллер вирівнює за ~100мс); з затиснутою Ctrl клікаються всі кнопки топбару бойового вікна; фокус грі при відпусканні Ctrl НЕ повертається автоматично (рішення — менше сюрпризів).

Верифікація: AST OK обидва файли; `import window_manager` OK; grep — поллер визначений+викликається, стан-трекінг на місці. Жива перевірка за юзером.

---


## Адмінка v1.0.37 (24.08.2026): Reddit/Ko-fi оновлюються при старті програми (Chrome офскрін у трюї)

Юзер: «тепер треба редіт і кофі оновлювати при старті програми» + «лиши» (на питання про резидентний Chrome).

**Корінь:** повний refresh на старті спрацьовував, але гейт `_app_visible()` пропускав Reddit/Ko-Fi поки застосунок у треї (політика «no Chrome in tray»). Оновити їх без браузера неможливо — обидва джерела вимагають cookie-сесію.

**Зміни (`_refresh_community_background._work`):**
1. Гейти браузерних блоків `not http_only and self._app_visible()` → просто `not http_only` (yt-fallback / reddit / kofi). Повний шлях (старт + 12г) тепер фетчить браузерні платформи і в треї.
2. Прибрано else-гілки `status="hidden"` — на вході (http_only) статус Reddit/Ko-fi більше не перезаписується на «Не підтверджено», лишається останній реальний («ok»/«blocked»).
3. Chrome стартує офскрін при старті адмінки і лишається резидентним (рішення юзера) — перевикористовується 12г-циклом і входами в Community; toolwindow guard як і раніше не дає іконки в таскбарі.
4. Мертва `_app_visible()` видалена (після зняття гейтів не мала викликів); docstring `_community_ensure_browser` оновлено (політика «no Chrome in tray» скасована).

Верифікація: import-smoke OK; grep — 3 гейти `not http_only`, `_app_visible` = 0 посилань. Інцидент: перший запис admin_version.txt не виконався (bath-виклик прогнав лише bash) → білд пішов з лейблом 1.0.36 на коді 1.0.37 → перезаписано, перезбірка коректна. `admin_version.txt` 1.0.36 → **1.0.37**, rebuild (8.6 MB, _internal 69).

---

## Адмінка v1.0.36 (24.08.2026): вхід у Community без фонових вкладок (HTTP-only refresh)

Юзер: «треба щоб інформація по вкладках оновлювалась при старті програми або кожні 12 годин — щоб при розгортанні розширеного вікна не вискакували закладки у браузері різних програмних закладок».

**Корінь:** `_enter_community` запускав повний `_refresh_community_background()` при КОЖНОМУ вході → 3 фонові CDP-вкладки (YT watch / Reddit submitted.json / Ko-fi Manage) з'являлись і зникали у стрічці вкладок вбудованого браузера під час розгортання.

**Фікс (варіант B):**
1. `_refresh_community_background(http_only=False)` — новий прапорець: `http_only=True` фетчить ТІЛЬКИ HTTP-джерела (RTDB-лічильники, Errors, GitHub, Patreon, YT через API key) — нуль дотиків до браузера.
2. Гейти `not http_only and self._app_visible()` навколо трьох браузерних блоків: `_fetch_yt_chrome`, `_fetch_reddit_browser`, `_fetch_kofi_chrome`.
3. Вхід у Community → `_refresh_community_background(http_only=True)` — плитки свіжіють тихо; розгортання більше НІКОЛИ не відкриває вкладок.
4. Браузерні платформи (Reddit/Ko-fi/YT-fallback): старт програми (перший прохід фонового циклу, `last_comm=0`), цикл 12 годин, ручні Refresh/«Зв'язати» — без змін.

**Свідомий трейдоф:** якщо адмінка живе в трюї і 12г-тік станеться поза Community — Reddit/Ko-fi оновляться тільки вручну (плитка покаже кешоване число). Розширення варіантом C (точкове автооновлення застарілої вкладки при її відкритті) можливе пізніше як надбудова.

Верифікація: import-smoke OK; grep — рівно 2 точки виклику (вхід http_only=1, цикл повний), 3 гейти на місці. `admin_version.txt` 1.0.35 → 1.0.36, rebuild (8.6 MB, _internal 69).

---


## Адмінка v1.0.35 (24.08.2026): Reddit — тільки сесія браузера (без автологіну), embed-фікси, ✕/Alt+F4 у Community

Контекст: Reddit-акаунт проєкту отримав прапорець «automated activity» — причиною була форма-автологін з vault (`_login_reddit`: fill username/password + submit). Рішення: програма НІКОЛИ не логіниться сама — читає публічний профіль через існуючу сесію браузера (ручний логін бота).

**Reddit rework:**
1. Видалено 4 функції: `_fetch_reddit_http` (анонімний .json — 403 з 2026), `_reddit_logged_in` (чек /settings/), `_login_reddit` (vault-автологін — корінь проблеми), `_fetch_reddit_chrome` (оркестратор з логіном). Мертва `_parse_reddit_html` теж видалена.
2. Нова `_fetch_reddit_browser()`: їде на сесії постійного профілю, БЕЗ логіну; фонова вкладка → `submitted.json` → парс JSON з `<pre>` (той самий доведений формат); 0 постів + CAPTCHA-маркери на сторінці → статус `blocked` (червона дія «залогінься вручну»), інакше `empty`.
3. Диспетчерські точки: `_refresh_community_background` (гейт `_app_visible`, hidden → "hidden"), `_community_refresh_tab("reddit")`, `_community_link_platform("reddit")` — один виклик без фолбеків.

**Embed-фікси (`_community_poll_embed`):**
4. Фокус: `SetFocus(chrome)` на КОЖЕН полл поки Chrome видимий — прибрано гейт `_cursor_over_hwnd` (наведення без кліку не повертало фокус після `focus_force()` при вході в fs; Ctrl+V/ESC «иноді не працювали»).
5. Мультивіконність: додаткові top-level вікна Chrome pid (CAPTCHA-попапи) вбудовуються у `_browser_frame` теж (`_top_level_windows` + IsWindowVisible + GetWindowRect-розмір, трекінг `embeded_windows`) — раніше попап «блимав» поза фреймом і був недосяжний (#1733).
6. Очищення: `_community_move_browser_offscreen` розгортає extra-вікна назад у offscreen top-level; `_community_kill_browser` скидає `embeded_windows`.

**UI:**
7. Кнопка **✕** у шапці fs (hdr, праворуч) → `_exit_community`.
8. **Alt+F4** у fs → `_exit_community` замість close-to-tray: `_enter_community` підмінює `WM_DELETE_WINDOW` на `_fs_on_close` (зберігаючи оригинал у `_fs_prev_close`), `_exit_community` відновлює.

**Чистка:** i18n `-key_reddit_user -key_reddit_pass -act_login_reddit`; `h_comm_login_d` переписано; поля Reddit у вкладці API Keys видалено; мертвий `_cursor_over_hwnd` видалено (після зняття гейту). Vault reddit username/password більше ніде не читаються (файл admin_vault.json не чіпається).

**Верифікація:** AST OK; import-smoke OK (методи _fs_on_close/_on_close/_fetch_reddit_browser на місці); grep мертвих символів = 0; 3 точки виклику; kofi/YT/GitHub/Patreon потоки не зачеплені. Жива перевірка CAPTCHA-попапу — за юзером.

**Версія:** admin_version.txt 1.0.34 → 1.0.35, rebuild build_admin.py.

---


## Адмінка v1.0.34 (21.08.2026): Patreon — плитка/вкладка в Community, сайт, FUNDING, reddit-матеріал

Юзер: «Треба додати патреон — https://www.patreon.com/cw/SMWoTAssistant».

**Джерело даних (без auth/Chrome/vault):** Patreon має ПУБЛІЧНИЙ legacy-API `https://www.patreon.com/api/campaigns/16413892` (campaign id з og:image teaser сторінки; перевірено живим запитом — 200, повний JSON): `patron_count`, `paid_member_count`, `campaign_pledge_sum` (місячний дохід USD), `creation_count` (пости), `created_at`. Кампанія опублікована 21.08.2026, наразі 0 патронів.

**Фікс (адмінка):**
1. `admin_app.py`: `_PATREON_URL` + `_PATREON_API`; `_fetch_patreon()` → `{patrons, paid, pledge, currency, posts, created}` (ok/http_*/error); `_COMMUNITY_PAGE_URLS["patreon"]`.
2. Плитка **Patreon** (кількість патронів) після Ko-fi; вкладка **Patreon** (field/value: Patrons / Paid members / Monthly pledge / Posts / Created) після Ko-fi — порядок плиток == порядок вкладок (правило v1.0.30); посилання в Overview (рядок Donations, між Monobank і PayPal); рядок статусу джерела.
3. Проводка: `_refresh_community_background` + `_community_refresh_tab("patreon")` + `_update_tiles` + `_update_comm_tabs` + whitelist `community_cache.json` (+"patreon" в обох шляхах) + `h_comm_tiles_d`.
4. i18n: `tile_patreon`, `tab_patreon`, `col_field`, `col_value`, `col_patrons`, `col_paid`, `col_pledge`, `col_posts`, `col_created`; seed 206/206 (EN+UK, h_comm_tiles_d оновлено).
5. `admin_version.txt` 1.0.33 → 1.0.34, rebuild (8.6 MB, _internal 69, TMP-обхід), адмінка запущена.

**Сайт (файли, без деплою):** 4-та картка "Patreon" в секції Support (`public/index.html`, 🤝 + посилання на /cw/SMWoTAssistant) + `public/img/qr_patreon.png` (api.qrserver.com 600×600 — як qr_monobank.png; чорний-ratio 52.5% — валідний QR, не помилка).

**GitHub:** `.github/FUNDING.yml` + `patreon: SMWoTAssistant` (кнопка Sponsor; fast-forward на main після коміту, правило #1588).

**Reddit:** `reddit_post.md` — Patreon у секції Support + `img_patreon.png` у `%TEMP%\opencode\reddit_upload\` (ручна публікація, #1570).

Верифікація: AST OK; smoke — живий `_fetch_patreon` (patrons=0, paid=0, pledge=0, currency=USD, posts=1, created=2026-07-14), 9 i18n ключів на місці, `_COMMUNITY_PAGE_URLS["patreon"]` коректний, seed 206/206 у бандлі. Юзер має бачити: плитку Patreon з числом патронів (зараз 0), вкладку Patreon зі статистикою, вкладка відкриває сторінку /cw/SMWoTAssistant у вбудованому браузері; на сайті — 4-ту картку з QR.

---

## Адмінка v1.0.33 (21.08.2026): моніторинг розбіжності «Танків/Промптів» 995/996 + надійний Ctrl+V у вбудованому браузері

Юзер: «Танків 995 а промптів 996 — треба за цим слідкувати щоб цифри співпадали а якщо неспівпадають видавати помилку і шукати причину і виправляти. У встроєному браузері іноді не працює вставка з буфера горячими клавішами».

**Причина розбіжності 995/996 (підтверджено даними):** `admin_build_generator.load_tank_db()` фільтрує tank_db.json за `bad`-списком (івент-клони: `_cfe`, `_7x7`, `_fl`, `_sh`, `_storymode`…) + tier 1-11 → 995; `load_prompts()` рахує ВСІ ключі prompts_cache.json → 996. Диф = рівно один тег: **`Ch45_WZ_114_CFE_D`** — CFE-клон WZ-114 (база `Ch45_WZ_114` є і в 995, і в RTDB). Клон згенеровано під час інциденту 13.08 (коміт c04e20f, «промпт опубліковано (prompts_cache 996)»), але він відфільтрований з tank_db → невидимий у застосунку → prompt/build = мертві дані, що ламають лічильники.

**Фікс (клас-рішення, щоб розбіжність була неможлива в принципі):**
1. `admin_build_generator.py`: винесено `_BAD_TAG_MARKERS` (єдина точка правди, був інлайн-список у load_tank_db) + `_is_bad_tag(tag)`. `load_tank_db` — той самий фільтр (995 без змін).
2. Запобігання: `detect_changed_tanks()` і `scan_incomplete_builds()` пропускають `_is_bad_tag` теги → івент-клони ніколи не потрапляють у генерацію/свіп, промпти для них не створюються. Нові регулярні танки (як F141_Durendal) детектяться як завжди.
3. Моніторинг `check_prompt_tank_mismatch(tank_db, prompts)` → `(prompts_only, tanks_only)` — диф по ключах. У `admin_app.py`: нова картка **«Tanks / Prompts»** (зелена при співпадінні, **червона** при розбіжності, оновлюється в `_update_cards`); перевірка на старті (`_check_tank_prompt_match` замість голого `log_tanks_prompts`) і після кожного `_do_generate` (finally) — при розбіжності `[ERROR]`-рядки в лог з конкретними тегами (prompt without tank / tank without prompt). i18n: `card_tp`, `log_tp_mismatch`, `log_tp_orphan_prompt`, `log_tp_orphan_tank` (UK-кеш перекладається автоматично).
4. Очистка поточної розбіжності: ключ `Ch45_WZ_114_CFE_D` прибрано з `prompts_cache.json` (996→995); RTDB PUT null (адмін-токен, патерн #1470) для `prompts/tanks/Ch45_WZ_114_CFE_D` + `builds/tanks/Ch45_WZ_114_CFE_D` — верифіковано GET (обидва → null).

**Ctrl+V у вбудованому браузері (корінь):** v1.0.32 (765e157) давав фокус Chrome лише (1) разово через 150 мс після embed і (2) після кліку над браузером у 200 мс-поллі (`GetAsyncKeyState`). Hover+Ctrl+V **без кліку** (або після `root.focus_force()` з `_enter_community`) → ввід іде в Tk root → «іноді не працює». **Фікс:** безперервна асерція — поки курсор над embedded Chrome (`_cursor_over_hwnd`), `SetFocus(hwnd)` КОЖЕН полл (200 мс), клік-гейт і one-shot таймер прибрані. Обмеження: сайти з блоком clipboard-permission не лікуються фокусом.

Верифікація: AST OK; smoke (`_is_bad_tag`: Ch45_WZ_114_CFE_D→True, Ch45_WZ_114→False, F141_Durendal→False; `load_tank_db` 995 + `load_prompts` 995, диф порожній; admin_app імпортується, нові `_TR_EN` ключі на місці); RTDB GET-перевірка після видалення. build v1.0.33 (8.6 MB, _internal 69) через TMP-обхід (канонічна папка знову «locked» — інцидент #1546). Юзер має бачити: картка «Tanks / Prompts» зелена 995/995; Ctrl+V у вбудованому браузері працює без кліку (наведення курсора достатньо).

---

## Адмінка v1.0.32 (21.08.2026): вставка Ctrl+V працює у вбудованому браузері (SetFocus); reddit_post.md — матеріал як на домашній сторінці

Юзер: «Не працює вставка з буфера обміну у вбудованому браузері. Підготуй мені текст з заголовками і зображеннями і посиланнями як на домашній сторінці сайту щоб я вставив все у редіт».

**Корінь (підтверджено кодом):** Chrome вбудовано через `SetParent` + `WS_CHILD` (`_embed_hwnd`) — WS_CHILD-вікно іншого процесу НІКОЛИ не отримує фокус клавіатури від простого кліку: клік миші Chrome візуально обробляє, але Ctrl+V/набір тексту ідуть у Tk root (який тримає фокус через `focus_force()` при вході у fullscreen). Вбудований Chrome жодного разу не отримував `SetFocus` → клавіатурний ввід у браузер мертвий.

**Фікс:**
1. Новий helper `_cursor_over_hwnd(hwnd)` — `GetCursorPos` + `WindowFromPoint` + ланцюг `GetParent` (до 12 рівнів) — визначає, чи курсор над вікном Chrome (враховує дочірні renderer-вікна; патерн #1500 `_cursor_over_app` з window_manager.py).
2. `_community_poll_embed` — після успішного embed: `after(150, SetFocus(hwnd))` — фокус у браузер одразу при вході.
3. Той самий poll-цикл (200мс): якщо `hwnd` живий, `visible=True`, курсор над Chrome (`_cursor_over_hwnd`) і був клік (`GetAsyncKeyState(VK_LBUTTON/VK_RBUTTON)` — біт «натиснута зараз» АБО «була з минулого поллу») → `SetFocus(hwnd)`. Фокус повертається Chrome при кожному кліку в браузері; Tk-поля (API Keys) не чіпаються (курсор не над Chrome).

**reddit_post.md — матеріал для публікації** (структура як index.html): заголовки секцій (Screens: Start/SETUP/MAPS/TACTIC/Battle overlay, Features, Video overview, YouTube channel, Download, Website, Support), markdown-плейсхолдери `![...](img_*.png)` — при drag&drop PNG у Reddit-редактор він підставить реальний URL i.redd.it; список зображень-файлів у коментарі; посилання: GitHub releases, сайт, YouTube канал @SMWoTAssistant + відео, Ko-fi, Monobank, QR-коди. PNG вже в `%TEMP%\opencode\reddit_upload\` (8 файлів, назви збігаються з плейсхолдерами).

Верифікація: AST OK; smoke 4 сценарії (`_cursor_over_hwnd` bool без винятків, hwnd=0 → False; poll-цикл перепланується; після embed → `after(150, SetFocus)`). build v1.0.32 (8.6 MB, _internal 69) через TMP-обхід; адмінка запущена (15:21). Юзер має бачити: клік у вбудованому браузері → Ctrl+V вставляє з буфера обміну (Reddit-редактор, логіни, поля).

---

## Адмінка v1.0.31 (21.08.2026): YouTube — сторінка каналу @SMWoTAssistant завжди; Reddit empty пояснено + матеріал для публікації

Юзер: «На ютуб повинна завантажуватись сторінка мого каналу - https://www.youtube.com/@SMWoTAssistant і по посиланню теж. Підготуй на редіт матеріал для публікації - показує ерор - емпті - може тому що немає публікацій?»

**YouTube (корінь):** `_navigate_platform_tab` для youtube: без `channel_id` → головна `youtube.com` (не канал!), з `channel_id` → `channel/{id}/videos`; кнопка «YouTube» в Overview вела на `watch?v=4JlDkM65PxY` (відео, не канал).

**Фікс:**
1. `_YT_CHANNEL_URL = "https://www.youtube.com/@SMWoTAssistant"` — константа каналу.
2. `_navigate_platform_tab` youtube → **завжди** `_YT_CHANNEL_URL` (хендл стабільний, не залежить від fetch channel_id; гілка channel_id і fallback на головну прибрані — жодного автоплею відео).
3. Кнопка «YouTube» в Overview (`_link`) → `_YT_CHANNEL_URL`.
4. Фетч-логіка `_fetch_yt_chrome`/`_fetch_yt_api` НЕ чіпана (працює у невидимій фоновій вкладці).

**Reddit (пояснення, не баг):** `empty` — це чесний стан «0 публікацій у профілі SM-WoT-Assistant» (лог: `[DEBUG][fetch] tab=reddit -> empty`, `[DEBUG][link] reddit -> empty linked=True`). З v1.0.30 плитка не показує хінт помилки для `empty`, вкладка показує «✓ Прив'язано». Після першої публікації статус стане `ok`. **Матеріал для публікації підготовлено:** `reddit_post.md` — додано розділ «📺 YouTube channel: https://www.youtube.com/@SMWoTAssistant» (поруч із відео-оглядом); PNG-скріншоти вже готові в `%TEMP%\opencode\reddit_upload\` (8 файлів, конверсія webp→PNG зроблена 17.08, правило #1565). Публікація — вручну в браузері (Reddit API відмовив, #1587).

Верифікація: AST OK; smoke 3 сценарії (youtube без channel_id → `@SMWoTAssistant`; з channel_id → все одно `@SMWoTAssistant`; Overview-кнопка → `_YT_CHANNEL_URL`). build v1.0.31 (8.6 MB, _internal 69) через TMP-обхід; адмінка запущена (15:07). Юзер має бачити: вкладка YouTube → сторінка каналу `@SMWoTAssistant`; кнопка YouTube в Overview → та сама сторінка; плитка Reddit без помилки (empty — просто немає постів, поки не опубліковано).

---

## Адмінка v1.0.30 (21.08.2026): однаковий порядок плиток і вкладок, невидимі фонові вкладки, плитка Reddit без хибної помилки

Юзер: «треба навести лад у плитках і закладках треба поставити їх у однаковій послідовності. На закладці оверв'ю починає завантажуватись адмін сторінка сайту — потім відкривається друга закладка з редіт потім в ній відкривається сторінка ко фі потім закладка вимикається і залишається адмін сторінка — навіщо все це? Ще на плитці редіт позначена помилка — ерор хоча стоїть зелена позначка — Прив'язано!»

**Корінь №1 (різний порядок):** вкладки (`_build_community_ui`): overview, youtube, reddit, github, kofi; плитки (`_build_tile_strip`) були: overview, youtube, github, kofi, reddit — GitHub/Ko-fi/Reddit переставлені.

**Корінь №2 (стрибки вкладок при вході в Community):** `_open_bg_tab` робив `Target.createTarget(bg)` → `activateTarget(main)` → ПОТІМ `drv.switch_to.window(bg)`. Але `switch_to.window()` у Selenium САМ активує вкладку в UI браузера — activateTarget стояв ДО перемикання, а не після, тому фонові фетчі `_refresh_community_background` (reddit_chrome → kofi_chrome) показувалися юзеру: admin.html → вкладка Reddit → вкладка Ko-fi → закриття → admin.html.

**Корінь №3 (плитка Reddit «⚠ error» при «✓ Прив'язано»):** при вході статус reddit = `empty` (0 постів — чесний стан), але `_tile_hint` не знав статус `empty` → остання гілка → `tile_error`. Вкладка ж через `_set_tab_status` (reddit: `empty` у чистих статусах + linked=True) показувала «✓ Прив'язано» — повна суперечність.

**Фікс:**
1. **Порядок плиток = порядку вкладок:** overview, youtube, reddit, github, kofi, installs, errors (перестановка `_tile(...)` викликів).
2. **Невидимі фонові вкладки** (`_open_bg_tab`): порядок змінено — `drv.switch_to.window(bg)` СПОЧАТКУ (Selenium-контекст на bg для фетчу), `Target.activateTarget(main)` ПІСЛЯ (UI браузера завжди на головній вкладці); `main_handle` винесений на початок методу і доступний у fallback-гілці `new_window` (там теж activateTarget(main) після створення вкладки). Фетчі працюють тихо, жодних стрибків вкладок.
3. **`_tile_hint`:** `empty` додано до чистих статусів (`None, "ok", "idle", "hidden", "empty"`) → плитка Reddit без хінту при 0 постах, узгоджено з «✓ Прив'язано» на вкладці.

Верифікація: AST OK; smoke 4 сценарії (порядок плиток == вкладок; `_tile_hint("empty") == ""`, blocked/no_key/error без змін; `_open_bg_tab`: switch → activateTarget(main) у правильному порядку; fallback: new_window → activateTarget(main) → about:blank). build v1.0.30 (8.6 MB, _internal 69) через TMP-обхід (canonical dir знову заблокований невидимим хендлом); адмінка запущена (14:45). Юзер має бачити: плитки в тому ж порядку, що вкладки; при вході в Community — жодних нових вкладок/стрибків сторінок; плитка Reddit зелена «Прив'язано» без помилки.

---

## Адмінка v1.0.29 (21.08.2026): плитка Overview + жорстка прив'язка плитка→сторінка браузера

Юзер: «Треба додати плитку оверв'ю. Перевірити щоб кожній плитці відповідала своя сторінка у браузері — не треба відкривати інші закладки і треба до кожної плитки прив'язати свою сторінку у браузері».

**Корінь «плитка ≠ сторінка»:** клік по плитці з головного вікна → `_enter_community()` завжди спочатку навігував Огляд (`_select_tab("overview")` + `_nav_overview` через 1200мс), і лише через 250мс `_select_tab(tab)` перемикав на вкладку плитки → `_navigate_platform_tab(tab)`. Race: `_nav_overview` перезаписував навігацію назад на admin.html (браузер лишався на чужій сторінці); поки драйвер `creating` — навігація тихо губилась (`drv is None` → return); клік по плитці ВЖЕ активної вкладки не давав `<<NotebookTabChanged>>` → навігації немає взагалі; фетч-вкладка у фоновому CDP могла перехопити `drv.get`.

**Фікс:**
1. **Плитка Overview** — перша в стріпі (`_build_tile_strip`, спільний для головного вікна і fullscreen): значення = `builds_ver` з RTDB (стан конвеєра AI-білдів), хінт порожній; i18n `tile_overview` EN "Overview" / UK "Огляд" + `h_comm_tiles_d` оновлено (197/197 ключів seed, без дифів).
2. **Пряма прив'язка плитка→сторінка:**
   - `_enter_community(target_tab=None)` — вхід з плитки: одразу `_select_tab(target_tab)` і `_nav_to(target_tab)`-ретрай (без Огляд-флешу); вхід через кнопку Community — Огляд як раніше (v1.0.28 поведінка збережена, `_nav_overview` → `_nav_to`).
   - `_open_community_tab` fs-гілка: після `_select_tab(tab)` — **явна** `_navigate_platform_tab(tab)` (покриває клік на вже активній вкладці).
   - `_navigate_platform_tab._go`: `switch_to.window(handles[0])` перед `drv.get(url)` — навігація тільки в головній вкладці юзера, фетч-вкладка не перехоплює, нових закладок не відкривається.

Верифікація: AST OK; seed round-trip 197/197; smoke: tile strip (порядок overview→youtube→github→kofi→reddit→installs→errors, значення 17/«—»), 7 навігаційних сценаріїв (вхід з плитки → target одразу; fs-клік на активній вкладці → явна навігація; навігація тільки в main-вкладці; errors/apikeys не навігують; youtube без channel_id → youtube.com; вхід з кнопки → Огляд). build v1.0.29 (8.6 MB, _internal 69) через TMP-обхід; адмінка запущена. Юзер має бачити: плитку Overview першою з версією білдів; клік на будь-яку плитку → браузер одразу на сторінці цієї платформи (жодних чужих сторінок/вкладок).

---

## Адмінка v1.0.28 (21.08.2026): браузер знову з'являється (fix kill-race), кеш даних + оновлення при вході та раз на 12 годин, YouTube без автоплею, старт на Overview

Юзер: «Зараз взагалі немає браузера!!!» + «при старті програми і може 1 раз на 12 годин і повинен бути кеш; ручне керування — це про запам'ятовування логіну і завантаження сторінок; по замовченню запускай програму на оверв'ю» + «на YouTube автоматичне відтворення відео — треба вимкнути».

**Корінь «немає браузера» (критичний):** новий код навігації v1.0.27 (`_nav_overview` при вході + `<<NotebookTabChanged>>`) викликає `ensure_browser(fs=True)` ПОКИ браузер ще створюється/вбудовується (`visible=False`) — а `_community_ensure_browser_inner` при visible-mismatch робив `drv.quit()` + перестворення → циклічне вбивство браузера, він ніколи не встигав вбудуватись. Раніше ensure викликався лише з кнопок (після вбудовування) — race не виникав.

**Фікс:**
1. **Критичний:** `_community_ensure_browser_inner` — visible-mismatch гілку ВИДАЛЕНО: наявний драйвер просто повертається (видимістю керує embed/offscreen lifecycle, вбивство під час створення прибрано). Підтверджено тестом: ensure(True) → ensure(False) → ensure(True) = ТОЙ САМИЙ драйвер.
2. **Кеш даних** — `community_cache.json` (AppData): `_load_community_cache`/`_save_community_cache` з валідацією (тільки youtube/reddit/github/kofi dicts); при старті кеш завантажується → плитки/вкладки показують дані миттєво (не «Loading…»); запис після кожного оновлення (фоновий цикл, Refresh, «Зв'язати»).
3. **Оновлення даних:** при вході в Community — ОДНОРАЗОВЕ повне тихе оновлення (`_refresh_community_background` — всі платформи у фонових CDP-вкладках) + запис кешу; фоновий цикл — **1 раз на 12 годин** (43200с); вручну — Refresh/«Зв'язати». Жодних 10 хвилин.
4. **YouTube без автоплею:** видима навігація — НІКОЛИ `watch?v=` (поки channel_id невідомий — `youtube.com` головна; після fetch канал `channel/{id}/videos`); фетчова вкладка — `watch?v=...&autoplay=0` + JS-пауза/мут відео.
5. **При вході — завжди Overview:** `_select_tab("overview")` при вході (скидання останньої вкладки) + браузер на `admin.html`.

Верифікація: AST OK; тест: кеш round-trip з валідацією (junk відфільтрований), ensure-mismatch не вбиває драйвер (той самий), cleanup 0 залишків; build v1.0.28 (8.6 MB, _internal 69) через TMP-обхід; адмінка запущена (21.08, 03:46). Юзер має бачити: браузер вбудовується при вході; плитки/вкладки з даними (з кешу миттєво + свіже при вході); YouTube без відтворення; старт на Overview.

---

## Адмінка v1.0.27 (21.08.2026): кожна вкладка — своя адмін-сторінка; CDP activateTarget — fetch-навігації невидимі

Юзер: «На оверв'ю завантаж адмінсторінку нашого сайту» + «ні одна вкладка не завантажує свою сторінку» + «на Reddit написано Пов'язано, а в браузері завантажується домашня сторінка гугл; спочатку сторінка налаштування редіту, потім чорна сторінка з кодом, потім google». Розбір: (1) навігації fetch (settings/ → submitted.json) відбувались у ВИДИМІЙ вкладці юзера — tab-ізоляція не працювала: CDP createTarget створював/активував вкладку в UI (або CDP падав і спрацьовував fallback new_window = новий таб зі стартовою сторінкою google); (2) навігація при перемиканні вкладок була відсутня зовсім.

**Фікс:**
1. **Навігація при перемиканні вкладок** — `_navigate_platform_tab()` + bind `<<NotebookTabChanged>>`: активна вкладка програми керує браузером (ручне керування):
   - Overview → `https://sm-wot-assistant.web.app/admin.html` (адмін-сторінка сайту)
   - YouTube → канал проєкту (`/channel/{id}/videos`, id визначається автоматично; без id — основне відео `watch?v=`)
   - Reddit → `https://www.reddit.com/user/SM-WoT-Assistant/`
   - GitHub → `https://github.com/SM-WoT-Assistant/SM-WoT-Assistant/releases`
   - Ko-fi → `https://ko-fi.com/Manage/` (дашборд адміна)
   - API Keys / Errors — браузер не чіпають.
   При вході в Community — автоматична навігація на Overview (з retry, поки браузер створюється).
2. **`_open_bg_tab` переписано (метод класу з логом):** CDP `Target.createTarget` + **`Target.activateTarget(main_handle)`** — навіть якщо Chrome активує нову вкладку, UI гарантовано повертається юзеру; `[DEBUG][bgtab] cdp=ok / cdp=fail:<err> -> fallback` в admin.log. Fallback: `new_window("tab")` + негайний `about:blank` (жодної стартової сторінки google). Підтверджено живим тестом: `[DEBUG][bgtab] cdp=ok` + після fetch рівно 1 вкладка (фонова закрита), контекст на вкладці юзера; навігація `_navigate_platform_tab("reddit")` → URL профілю Reddit.

Верифікація: AST OK; живий тест (fetch → 1 вкладка, CDP ok, навігація працює, cleanup 0 залишків); build v1.0.27 (8.6 MB, _internal 69) через TMP-обхід; адмінка запущена (21.08, 03:14). Юзер має бачити: при вході в Community — адмін-сторінка сайту; при перемиканні вкладок — сторінка вкладки; при Refresh/«Зв'язати» — жодних стрибків сторінок (фетч у невидимій фоновій вкладці).

---

## Адмінка v1.0.26 (21.08.2026): повне ручне керування — жодних фоновим циклів оновлення; плитка Reddit; CDP-вкладки; «залізний» зв'язок помилок

Юзер: «Забудь про 10 хвилин! Вимкни це! Треба залізний зв'язок з повідомленням про помилку! Ручне керування — це ж адмінка!» + «немає плитки Reddit» + «при логіні на Ko-fi браузер скидає сторінку на Reddit». 

**Фікс:**
1. **Фонові цикли вимкнено повністю**: платформний цикл (10 хв, `_refresh_community_background`) і RTDB-лічильники (5 хв) видалені з `_start_background`; стартовий `after(8000, _refresh_community_background)` прибрано. Браузер і RTDB НІКОЛИ не чіпаються самі. Лишились лише технічні: heartbeat (60с admin_app/status), 24h cleanup/fill-sweep, моніторинг версії гри (30 хв) — вони не чіпають браузер і не «оновлюють дані».
2. **Ручне керування**: дані платформ — тільки кнопки Refresh / «Зв'язати» на вкладках; при вході в Community — ОДНОРАЗОВЕ тихе оновлення RTDB-лічильників (Installs/Errors плитки) без браузера.
3. **Плитка Reddit** додана в стріп (після Ko-fi): кількість постів + статус-хінт, клік → вкладка Reddit. i18n `tile_reddit` (EN "Reddit" / UK "Редіт"), seed 196/196.
4. **CDP фонові вкладки** — `_open_bg_tab()`: fetch-вкладки створюються через `Target.createTarget` (НЕ активуються в UI, close не перемикає видиму вкладку юзера) — фікс «браузер скидає сторінку на Reddit» (причина: `new_window("tab")` активував вкладку, а close перемикав UI на сусідню — червону Reddit). Fallback на `new_window` якщо CDP недоступний.
5. **«Залізний» зв'язок помилок**: при кожному ручному оновленні (Refresh/«Зв'язати»), якщо результат не ok/empty — `_community_action_needed()`: червоний банер + tray-повідомлення + статус вкладки + admin.log (раніше тільки для needs_*/captcha).

Верифікація: AST OK; seed 196/196 (en_snapshot+uk); fetch-тест з CDP-вкладками: reddit_chrome -> empty, kofi_chrome -> {'total': 0, 'count': 0}, cleanup спрацював (залишків 0); build v1.0.26 (8.6 MB, _internal 69) через TMP-обхід; адмінка запущена (21.08, 02:53). Юзер: вкладки оновлюються тільки кнопками; браузер не стрибає на Reddit; плитка Reddit у стріпі.

---

## Адмінка v1.0.25 (21.08.2026): повна інтеграція браузера — watcher-embed, жодних іконок у таскбарі, кнопка «Зв'язати» з вічною пам'яттю

Юзер: «Браузер має бути повністю вбудованим, без іконок у панелі завдань; програма має чітко бачити сторінки і синхронізувати логін; зроби кнопку „зв'язати", щоб програма запам'ятала назавжди; навіщо чекати 10 хвилин». Діагноз по живих вікнах (EnumWindows pid Chrome 19420): головне вікно Chrome (1400×900) було top-level оф-скрін з іконкою в таскбарі — раніше вбудоване вікно (embed ok 01:44:21) зникло: Chrome перестворив його (корінь — `drv.close()` у tab-ізоляції закривав ОСТАННЮ вкладку → Chrome закриває вікно і створює нове, top-level, без embed). Статус Reddit «BLOCKED» у повноекранному режимі — мій же fs-guard v1.0.24 блокував Chrome-фетчі у фоновому циклі, лишаючи статус від HTTP-шляху.

**Фікс (9 змін):**
1. **Watcher-embed** — `_community_poll_embed` тепер ПОСТІЙНИЙ монітор (кожні 200мс, поки юзер у Community): якщо hwnd Chrome мертвий (перестворення) — знаходить нове головне вікно через `_find_hwnd_by_pid` і вбудовує знову. Вікно браузера НІКОЛИ не «зникає» з фрейму.
2. **`WS_EX_TOOLWINDOW`** — `_toolwindow_hwnd()` + daemon `_start_toolwindow_guard` (кожні 3с, поки живе драйвер): КОЖНЕ top-level вікно Chrome pid отримує TOOLWINDOW → **жодна іконка Chrome в таскбарі неможлива в принципі** (ні головне, ні нові вікна/попапи). Підтверджено тестом: exstyle=0x80 на всіх вікнах.
3. **close-guard у tab-ізоляції** — фетч закриває фонову вкладку тільки при `len(window_handles) > 1` — ніколи не закриває останню (прибирає сам корінь перестворення вікна).
4. **fs-guard прибрано** — фоновий цикл знову запускає Chrome-фетчі у повноекранному Community (tab-ізоляція захищає вкладку юзера) → статус Reddit/Ko-fi автоматичний і чесний (ок/empty замість blocked).
5. **Кнопка «Зв'язати»** (btn_link, зелена) на вкладках Reddit і Ko-fi — миттєва перевірка сесії + дані, без очікування 10-хв циклу (`_community_link_platform`).
6. **Вічна пам'ять зв'язку** — `_remember_linked()` зберігає стан `community_linked` (reddit/kofi: True/False) у `admin_settings.json` після кожного refresh/link; при старті адмінки статус вкладок одразу «✓ Зв'язано» / «Не зв'язано» (`_set_tab_status` linked-гілка).
7. **Баг-фікс з аудиту** — `tg_started` тепер скидається при dead-driver і visible-mismatch скиданні драйвера в `_community_ensure_browser_inner` (інакше TOOLWINDOW-guard не перезапускався б після перестворення драйвера).
8-9. i18n: 3 нові ключі (`btn_link`, `st_linked`, `st_not_linked`) — _TR_EN + admin_uk_seed.json (en_snapshot+uk, 195/195).

Верифікація: AST OK; живий тест TOOLWINDOW (8 top-level вікон Chrome → exstyle 0x80/0x180 на всіх); аудит race-умов (enter-guard, poll-послідовність, close-guard, linked-логіка); build v1.0.25 (8.6 MB, _internal 69) через TMP-обхід; адмінка запущена (21.08, 02:31). Юзер має побачити: браузер стабільно вбудований без іконок; кнопку «Зв'язати» на вкладках Reddit/Ko-fi; статус «✓ Зв'язано» після логіну, що переживає перезапуски.

---

## Адмінка v1.0.24 (21.08.2026): браузер більше не «зникає» — fetch-навігації в окремій фоновій вкладці

Юзер повідомив: «При спробі зайти у обліковий запис Reddit зникає вікно браузера; другий раз — натиснув Refresh — знову зникло». Розбір по admin.log (01:19-01:23): фонові/Refresh-фетчі Reddit викликали `drv.get(settings/)` → `drv.get(submitted.json)` ПРЯМО у вбудованому браузері — сторінка юзера (форма логіну / його робота) навігувалась на технічні сторінки (біла JSON-сторінка), тобто «вікно зникає» = навігації fetch під час роботи юзера. `no such window: target window already closed` у логу — вікно закривалось (ESC/X) під час цих навігацій.

**Фікс (дві частини):**
1. **Tab-ізоляція fetch** — `_fetch_yt_chrome`, `_fetch_reddit_chrome`, `_fetch_kofi_chrome` (і автологіни всередині) тепер працюють у НОВІЙ фоновій вкладці (`drv.switch_to.new_window("tab")`), після завершення — `drv.close()` + `drv.switch_to.window(main_handle)` (вкладка юзера захоплюється на початку). Вкладка юзера НІКОЛИ не навігується — логін/робота в браузері не перебиваються, «зникнення» неможливе. Fallback: якщо `new_window` не підтримується — працює в поточній вкладці, як раніше.
2. **fs-guard у фоновому циклі** — `_refresh_community_background` НЕ запускає Chrome-фетчі (yt_chrome/reddit_chrome/kofi_chrome), поки юзер у повноекранному Community (`not self._community.get("fs")`); у fs оновлення — тільки HTTP/API джерела (github/rtdb/errors/yt_api) та Refresh-кнопки (які теж ізольовані у фоновій вкладці).

Верифікація: AST OK; fetch-тест: reddit_chrome -> empty, kofi_chrome -> {'total': 0, 'count': 0} (ізоляція не змінила результатів); cleanup браузера після тесту (`_community_kill_browser`). Build v1.0.24 (8.6 MB, _internal 69) через TMP-обхід; адмінка запущена (21.08, 01:38). Юзер має бачити: браузер стабільний у фреймі під час логіну і Refresh; фонові фетчі непомітні.

---

## Адмінка v1.0.23 (21.08.2026): програма бачить залогінену сесію Reddit/Ko-fi у вбудованому браузері

Юзер повідомив: «Зайшов на сторінку Reddit і Ko-fi, але програма не підхоплює це» — у статусі вкладки Reddit було `login_form_missing`, Ko-fi — помилка автологіну. Діагноз через живу серію тестів на профілі юзера (headless AdminApp + fetch-методи + HTML-дампи): **перевірка сесії в обох фетчах була хибною** — програма не розпізнавала, що юзер уже залогінений у `community_chrome_profile`, і наосліп лізла в автологін.

Факти (підтверджені дампами реальних сторінок 2026):
1. **Reddit**: `reddit.com/api/v1/me` працює тільки з OAuth-токеном, cookie-сесію браузера НЕ бачить (завжди False); `reddit.com/login/` НЕ редиректить залогіненого юзера (форма-перевірка теж безсила). Натомість `reddit.com/settings/` — приватна: залогінений бачить її, не-залогіненого викидає на `/login`. Публічний `submitted.json` без OAuth — 403+HTML (перевірено живим запитом), АЛЕ з кукі залогіненої сесії браузера повертає валідний JSON.
2. **Ko-fi**: старий шлях донатів `ko-fi.com/manage/donations` — **404 з 2026** (саме тому парсер бачив порожнє). Новий дашборд: залогіненого `ko-fi.com` редиректить на `https://ko-fi.com/Manage/`, самі донати — `/Manage/SupportReceived` (title «Ko-fi | Transactions»), суми — елементи з класом `transaction-row-amount` (тільки CSS у дампі — у юзера транзакцій поки 0; `$12` на сторінці — ціни підписок, не донати).

**Фікс (тільки перевірка сесії + шляхи; парсери відповідно):**
1. `_reddit_logged_in` → `drv.get("https://www.reddit.com/settings/")`; залогінений = url без `login` і title без `404` (редирект на `/login` = не залогінений).
2. `_fetch_reddit_chrome` → замість HTML-парсингу профілю: `drv.get(".../submitted.json")` (з кукі сесії) + JSON-парсинг (той самий формат, що у `_fetch_reddit_http`); 0 постів → статус `empty` (чесний стан, не помилка).
3. `_kofi_logged_in` → `drv.get("https://ko-fi.com/Manage/SupportReceived")`; залогінений = url без `/login` і title без `404`.
4. `_fetch_kofi_chrome` → шлях `/Manage/SupportReceived` замість мертвого `/manage/donations`; **0 донатів на валідній сторінці — нормальний стан** (повертає `{"total": 0, "count": 0}`, статус OK) замість помилки `no_amounts_parsed`.
5. `_parse_kofi_amounts` → додано клас `transaction-row-amount` у regex.
6. [DEBUG]-логи fetch-статусів в admin.log (`[DEBUG][fetch] yt=... red=... kofi=... gh=...` у `_refresh_community_background` + `[DEBUG][fetch] tab=... -> ...` у `_community_refresh_tab`) — статуси тепер видно в логу (раніше не логувались зовсім).

Верифікація: AST OK; тест на профілі юзера: `reddit_chrome -> empty` (сесія розпізнана, 0 постів), `kofi_chrome -> {'total': 0, 'count': 0}` (сесія розпізнана, 0 донатів) — помилок `login_form_missing`/`no_amounts_parsed` більше немає. Build v1.0.23 (8.6 MB, _internal 69) через TMP-обхід; адмінка запущена (21.08). Юзер має побачити вкладки Reddit/Ko-fi зі статусом OK (0 постів/0 донатів — чесний стан, поки даних нема) замість помилок логіну.

---

## Адмінка v1.0.22 (20.08.2026): фікс регресії 1.0.21 — «термінал замість браузера»

Юзер повідомив: «Замість браузера відкрився термінал». Живий лог v1.0.21 (юзерська сесія 20:18) показав: `[DEBUG][locate] pid=16664 hwnd=919816` + `[DEBUG][embed] ok=True` — embed СПРАЦЮВАВ, але вбудував НЕ те вікно. Розбір: у v1.0.21 я «оптимізував» `_locate` — pid брався з `drv.service.process.pid`, але у Selenium `service.process` — це процес **chromedriver, а не Chrome**. chromedriver — консольний процес; selenium запускає його `Popen`-ом без `CREATE_NO_WINDOW`, тому у windowed-адмінці він отримує **видиме консольне вікно**, і `_find_hwnd_by_pid` вбудував саме його (термінал у фреймі), а Chrome лишився поза екраном. У v1.0.18 працювало, бо pid брався через `_chrome_main_pid` (PowerShell → pid саме Chrome).

**Фікс:**
1. `_locate` повернуто на `_chrome_main_pid(_COMMUNITY_PROFILE_DIR)` як єдине джерело pid (видалено `drv.service.process.pid`) — робочий шлях v1.0.18.
2. `webdriver.Chrome(..., service=Service(creation_flags=subprocess.CREATE_NO_WINDOW))` у `_community_ensure_browser_inner` — chromedriver стартує без консольного вікна взагалі (прибирає і «термінал», і мерехтіння; до речі, мерехтіння в 1.0.20/1.0.21 теж було від цього Popen).

Верифікація: AST OK; `Service(creation_flags=0x08000000)` валідний; build v1.0.22 (8.6 MB, _internal 69) — **TMP-обхід спрацював автоматично** («canonical dir locked — building into Admin_TMP_BUILD, then deploying»); адмінка запущена (23:22, «Змін не виявлено»). Чекає живої перевірки юзера: Community → у фреймі Chrome (ко-фі сторінка, НЕ термінал), повторний вхід — вбудовується знову.

---

## Адмінка v1.0.21 (20.08.2026): embed-фікси раунд 2 — правильне вікно + чистий профіль + швидкий старт

Юзер повідомив два залишкові симптоми після v1.0.20: (1) «браузер поза вікном — іконка в таскбарі», (2) «мерехтить термінал», (3) під час дебаг-тесту: «у вікні програми повідомлення про відновлення вікон, а браузер окремо маленьким вікном». Живий дебаг (smoke2: повний AdminApp + автовхід у Community з [DEBUG]-принтами) показав: embed МЕХАНІЧНО працює (SetParent ok, frame_id валідний) — у тому числі у правій колонці; тобто саме перенесення браузера вправо (v1.0.19) embed не ламає. Знайдені реальні корені:

1. **Вбудовувалось НЕ те вікно**: після аварійного вбивства Chrome (силові kill адмінки/Task Manager) профіль має `exit_type=Crashed` + залишки `Last Session`/`Current Session` → Chrome відкриває модальний діалог «Відновити сторінки?» (ігнорує `--window-position`), а `_find_hwnd_by_pid` брав ПЕРШЕ видиме вікно — діалог! У фрейм вбудовувався діалог, головне вікно лишалось окремо. Фікс: `_find_hwnd_by_pid` вибирає НАЙБІЛЬШЕ видиме вікно за площею `GetWindowRect` (діалог 400×150 ніколи не переможе головне 1400×900); `_fix_crashed_profile_prefs` додатково видаляє `Last Session`/`Current Session`/`Last Tabs`/`Last Version` → діалог взагалі не з'являється.
2. **Мерехтіння терміналу**: `subprocess.run(["powershell", ...])` у `_chrome_main_pid` (admin_app.py) та `_kill_chrome_matching` (admin_build_generator.py) БЕЗ `creationflags=CREATE_NO_WINDOW` — у frozen windowed EXE кожен запуск створює консольне вікно. Фікс: `CREATE_NO_WINDOW` в обох (як у ai_engine.py).
3. **Заблокований профіль → довгий старт**: після силових вбивств адмінки залишки Chrome тримають `community_chrome_profile` → `webdriver.Chrome()` retry 20-30с (юзер бачив іконку в таскбарі і йшов до embed). Фікс: `_community_ensure_browser_inner` тепер викликає `_kill_chrome_matching(_COMMUNITY_PROFILE_DIR)` ПЕРЕД стартом драйвера.
4. **`_locate` без PowerShell**: pid береться з `drv.service.process.pid` (Selenium), `_chrome_main_pid` — лише fallback.

[DEBUG]-принти переведені з `print` у `self._log` (admin.log) — у frozen EXE stdout невидимий; прибрати після живого підтвердження (#1463).

**build_admin.py durable fix (#1546):** невидимий хендл на `dist/SM WoT Assistant Admin/_internal` ПОВЕРНУВСЯ (WinError 32 на rmdir, запис всередину ок) — clean() тепер толерантний (`_rmtree_tolerant`: файли видаляє, заблоковану директорію лишає порожньою), а main() при заблокованій канонічній папці збирає в `dist/Admin_TMP_BUILD` і перезаписує поверх (`copytree dirs_exist_ok=True`).

Верифікація: AST OK; тест вибору найбільшого вікна (BIG 800×600 vs small 200×100 → обрано BIG); build v1.0.21 (8.6 MB, _internal 69) через TMP-обхід + деплой у канонічну папку; адмінка запущена (20:16, «Змін не виявлено»). Чекає живої перевірки юзера: Community → браузер справа (ко-фі, не діалог), ESC → вхід → знову вбудовується, мерехтіння терміналу нема.

---

## Адмінка v1.0.20 (20.08.2026): фікс embed браузера — циклічний embed + unembed + Crashed-bubble

Після v1.0.19 юзер повідомив: «Браузер стартує поза вікно програми — бачу тільки іконку в панелі завдань». Діагноз (підтверджено admin.log + поведінкою): Chrome стартує оф-скрін (-32000,-32000) і embed НЕ відбувається, вікно лишається top-level поза екраном з кнопкою в таскбарі. Два корені в embed-ланцюзі:

1. **Одноразовий embed** (`_community_poll_embed`): прапорець `embed_pending` скидався ПЕРЕД спробою, і після неї `visible=True` ставився безумовно — якщо SetParent тихо «вдавався» з `frame_id=0` (фрейм ще не замапований у новій 3-рівневій ієрархії `_comm_root→main→right→_browser_frame`, `winfo_id()`=0 → SetParent(hwnd, 0) = від'єднання, не помилка), повторної спроби НЕ БУЛО НІКОЛИ.
2. **Повторні входи**: `_exit_community` робив лише `SetWindowPos` оф-скрін — Chrome лишався `WS_CHILD`; `EnumWindows` (пошук hwnd у `_locate`) бачить тільки top-level → наступний вхід не міг знайти вікно назавжди.
3. **Бонус — «Відновити сторінки?»**: при аварійному завершенні (вбивство адмінки/Task Manager) профіль Chrome отримує `exit_type=Crashed` → при наступному старті Chrome показує модальний діалог відновлення, який ІГНОРУЄ `--window-position` і з'являється в центрі екрана поверх адмінки.

**Фікси (admin_app.py):**
1. `_embed_hwnd` — повертає `bool`: `SetParent` повертає попередній батько; `None` = фейл → `visible` не ставиться наосліп.
2. `_community_poll_embed` — циклічний embed: повторює спробу кожні 200мс, поки `winfo_id()!=0` і `SetParent` не вдасться; одноразовий `embed_pending`-гейт прибрано.
3. `_unembed_hwnd` (новий) — від'єднання `SetParent(hwnd, NULL)` + повернення `WS_POPUP`; `_community_move_browser_offscreen` викликає його перед зсувом — повторний вхід знову знаходить вікно через EnumWindows.
4. `_fix_crashed_profile_prefs` (новий) + `--disable-session-crashed-bubble` — профіль з `exit_type=Crashed` переписується на `Normal` перед стартом драйвера; діалог відновлення не з'являється.
5. [DEBUG] принти в `_locate`/`_community_poll_embed`/`_embed_hwnd` — тимчасово, до живого підтвердження (#1463).

Верифікація: ast OK; ізольований smoke механіки embed (без Chrome/fullscreen): embed#1 ok=True → unembed → embed#2 ok=True → PASS. Білд `build_admin.py` → 8.6 MB, `_internal` 69; адмінка перезапущена (19:14, «Змін не виявлено»). Чекає живої перевірки юзера (Community → браузер справа, ESC → знову Community).

---

## Адмінка v1.0.19 (20.08.2026): Community Workspace — браузер справа + Errors tab + 401-фікс Installations

Білд: `python build_admin.py` — PyInstaller onedir (`SM WoT Assistant Admin.exe` 8.6 MB, `_internal` 69 entries, guard PASSED), версія з `admin_version.txt` (1.0.19). `build_admin.py clean()` цього разу СПРАЦЮВАВ — невидимий хендл на `dist/SM WoT Assistant Admin/` (#1546) розблокувався після вбиття запущеної адмінки; in-place деплой не знадобився. Адмінка перезапущена: «Танків: 995, Промптів: 996», «Змін не виявлено».

**Що зроблено:**
1. **Браузер справа** (`admin_app.py:_build_community_ui`): замість вертикального паку всього в `_comm_root` — горизонтальний спліт `main` (grid): ліва колонка (hdr + tiles + Notebook + banner, weight 3, minsize 480) і права (`_browser_frame`, weight 2, minsize 480). Embed-ланцюг (`_community_poll_embed`/`_on_browser_frame_configure`/`_sync_browser_geometry`) читає розміри з `_browser_frame` через winfo — позиційно незалежний, без змін. Верифікація (#1463): smoke-геометрія на 1440×900 — left 892px / right 518px / browser_frame 518×886 (скриншот 22KB).
2. **Errors tab** (нова вкладка після API Keys): Treeview (time/type/source/version/error, width dict розширено), Refresh-кнопка + статус, `_fetch_errors_list()` — `error_reports` з `&orderBy="timestamp"&limitToLast=200`, сорт за timestamp desc, останні 200. Оновлення в `_refresh_community_background` + `_community_refresh_tab("errors")`. Tile Errors тепер відкриває вкладку Errors (було overview). Нові i18n ключі: `tab_errors`, `col_time`, `col_source`, `col_version`, `col_error` — `_TR_EN` + `admin_uk_seed.json` (en_snapshot + uk, 192/192 без дифів).
3. **Installations = 0 → 401 фікс** (`_fetch_installations`): `installations/` потребує auth!=null (правила #1529) — read через `admin_auth._rtdb_url_with_token()` (додано `import admin_auth`). Жива перевірка: 264 інсталяції + розбивка по версіях. Без `admin_creds.json` → None → tile «—» (не брехливий 0).
4. **Знайдено і виправлено сусідній баг**: `_cleanup_old_error_reports()` і `_fetch_errors_list()` конкатенували query з `?`, а `_rtdb_url()` вже повертає `?auth=KEY` → RTDB 400 «orderBy must be defined» → автоочищення error_reports старших 60 днів ТИХО не працювало (перші спроби cleanup 400-ились). Фікс: `&orderBy=...`. Підтверджено: запит тепер повертає 59 записів.

---

## Реліз v1.0.71 Alpha (19.08.2026, повний цикл build.py)

Збірка: `python build.py 1.0.71` — PyInstaller (Python 3.12.7, onedir) → copy_data_files (3131 файли) → verify.json (30 танків) + popular_tanks_seed → launcher 35.8 MB (bundle verification PASSED: tcl86t/tk86t/_tkinter) → tray watcher 7.1 MB → NSIS installer 225.8 MB (`SM_WoT_Assistant_Setup_v1.0.71_Alpha.exe`) → portable ZIP 246.9 MB → verification PASSED (52 maps, 68 extracted_maps, 1246 icons) → manifest → **GitHub release v1.0.71 Alpha** (audit PASSED) → RTDB publish (HTTP 200, latest pointer оновлено, audit PASSED).

**Що увійшло в реліз (від v1.0.70):**
1. **Фікси бою** (937ee7d): стейт-машина бою в LogWatcher (`_battle_active` — hangar без бою/дублікат/reset більше не дає хибний battle_ended), скасування пендінгу повернення в edit при новому бою, `toggle_editor` перезаписує позицію (самолікування race), unhide-fallback на countdown (вікно завжди показується з трею перед боєм), drag-race: `save_settings` через `after(0)` + скасування drag при зміні режиму.
2. **Палітра — Download-діалог** (3fc980d, c4e6eaf): список над груповими кнопками (логіка вікна), фіксована висота списку зі скролом (`pack_propagate(False)`, `dl_h = min(320, max(180, (sh-40) - base_h))`), вікно не виходить за екран — кнопки групових схем завжди видимі.
3. **Фокус після малювання + персистенція товщини/розміру** (2bbea59): після створення елемента виділення лишається на ньому, Escape/ЛКП на порожньому знімає; `draw_thickness`/`draw_size` запам'ятовуються в settings.
4. **Сайт**: скриншот вікна малювання (`img/draw.webp`), рядок про підтримку всіх мов гри; задеплоєно на Firebase Hosting.

**Release Cleanup Protocol (#1497) після релізу:** локально dist/ — видалено v1.0.66 (лишились v1.0.67–v1.0.71); GitHub — видалено release v1.0.66 (лишились 5 останніх); RTDB versions/ — PUT null для 1_0_66 (лишились 1_0_67–1_0_71 + latest).

---

## Виконано 19.08.2026: мови на сайті + скриншот вікна малювання + фокус після малювання + персистенція товщини/розміру

1. **Сайт — всі мови гри**: `public/index.html` (підрядок під підзаголовком: "Supports ALL World of Tanks client languages — the app automatically detects your game language") + `reddit_post.md` (рядок з 🌍).
2. **Скриншот вікна малювання**: користувач надав `D:\!WORK\WOT\WOTtraner\IN\Foto\Draw.png` (580×545) → сконвертовано PIL у `public/img/draw.webp` (17.5KB, WEBP quality=85) → картка "Drawing window" в галереї `public/index.html` (після TACTIC, перед Overlay) з описом про фокус/Escape/персистенцію.
3. **Фокус після малювання** (`painter.py` + `painting_palette.py`):
   - `painter.py:674` — після створення об'єкта в `on_release` викликається `_edit_object_at(len(drawings)-1)` — виділення/редагування лишається на намальованому елементі (замість старого `_deactivate_tool()` + показу палітри без виділення).
   - Escape знімає виділення: `painter.py:151` bind `<Escape>` на обох канвасах → `on_escape_deselect` → `palette.exit_edit_mode()`; палітра теж має власний `<Escape>` bind (`painting_palette.py:73`).
   - ЛКП на порожньому місці — вже існувало (`painter.py:261-268`: клік по об'єкту = edit, по порожньому = `exit_edit_mode()`).
4. **Персистенція товщини/розміру**:
   - `painter.py:50` — `_thickness = int(settings.get("draw_thickness", 3))`.
   - `painting_palette.py:59-62` — `_thickness_var`/`_size_var` ініціалізуються з `settings.draw_thickness`/`draw_size`.
   - `_on_thickness_change`/`_on_size_change` пишуть у `app.settings` + `_save_draw_prefs()` → `app.save_settings()`; гвард `_loading_obj` не дає перезаписати налаштування при завантаженні об'єкта в палітру.
   - Нові об'єкти отримують збережені значення: `"thickness": self._thickness` (`painter.py:638`) + `obj["scale"] = self._size_var.get()` через `_write_to_object` (`painting_palette.py:1537, 1565`).
   - **Верифікація (#1471/#1584)**: ast-parse painter.py/painting_palette.py/main.py OK; isolated smoke-тести — відновлення thickness з settings (7), flow on_release → створення → apply_to_new_object(thickness=7, scale=2.0) → load_object → show → `_editing_idx=0`, палітра `_on_thickness_change`/`_on_size_change` → settings + save_settings + гвард `_loading_obj` (7 залишається при завантаженні).

---

## Фікси бою та палітри (19.08.2026): стейт-машина бою, race позиції edit, unhide-fallback, обрізання групових кнопок

**Звіти користувача:** (1) іноді з трею бій стартує, а вікно редагування перед боєм не показується; (2) одного разу після ручного запуску програми edit-вікно "впало" на місце бойового (низ-праворуч); (3) мерехтіння перемикань при завантаженні гри; (4) у палітрі при відкритті Download кнопки групових схем знизу обрізаються.

**Факти з python.log користувача (16 боїв, 18-19.08):** патерн ідеальний `арена → h42 (hangar, 1 лінія) → арена` — дублікатів hangar-ліній НЕМАЄ, фікс b5abb58 працює. АЛЕ перша лінія сеансу гри (рестарт python.log) = hangar → хибний `on_battle_ended` з `last_battle_map` з пам'яті → несподіване перемикання в edit на старті гри. Ре-queue мінімум 21с — race after(200) не підтверджено, але клас закрито.

**Корінь проблеми (1)-(3):** `LogWatcher` фірив `on_battle_ended` на КОЖНУ hangar-лінію без стейту бою — хибні battle_ended на старті гри (reset файлу) та при дублікатах hangar. Дрейф позиції edit (2): `save_settings()` викликався з фонового drag-потоку — race зі зміною `self.mode` під час `toggle_editor` записував бойову позицію в `edit_x/edit_y`. Непоказ edit-вікна (1): unhide робив ТІЛЬКИ `on_battle_detected` (arena-лінія) — при загубленій лінії вікно лишалось у треї до countdown, який вікно не показував.

**Фікси:**
1. **log_reader.py — стейт-машина бою:** `_battle_active` (арена → True, hangar → fire `battle_ended` тільки якщо був бій; hangar без бою / дублікат / reset — тихо скидає стан); countdown фіриться лише при `_battle_active`.
2. **main.py:** `_battle_edit_return` — `on_battle_detected` скасовує пендінг `after(200)` повернення в edit; `toggle_editor` після `geometry()` перезаписує `edit_x/y/cx/cy` (або norm_) актуальними значеннями (самолікування race-мусору); **unhide-fallback** — `on_battle_countdown_started` показує вікно з трею (`_restore_from_tray` + `_restored_by_battle=True`), якщо arena-виявлення не встигло.
3. **window_manager.py:** кінець drag → `root.after(0, save_settings)` (не з фонового потоку); `_drag_mode` — drag прив'язаний до режиму початку, при зміні `mode` скасовується (Alt+ЛКМ hook — той самий захист).
4. **painting_palette.py:** `_show_download_dialog` — висота за контентом `target_h = min(max(winfo_reqheight(), 780), screenheight - 120)` замість жорсткого `580x780` — групові кнопки завжди видимі (DPI-масштабовані дисплеї), список скролиться.

**Верифікація (#1471):** ast-parse 4 модулів OK; smoke-тести стейт-машини на реальному LogWatcher: старт гри (hangar → без detected/ended), бій (detected→countdown→ended ×1), дублікат hangar (h42+hangar_v4 → ended ×1), countdown без арени (без фірингу), ре-queue (2 бої → 2 ended, 2 countdown); формула висоти палітри (3 кейси). [BATTLE]-принти розширені прапорами (`hidden`, `mode`, `unhide_on_battle`) для живого підтвердження перемикань юзером.

### Доповнення: Download-діалог остаточно (перевірка юзера, той самий день)

Перший фікс виявився неповним — юзер побачив: "видно тільки напис Групові схеми, кнопки обрізаються, кнопки Download/Cancel видавлюють меню груп". **Корінь:** `req_h` вимірювався з ПОРОЖНІМ `download_frame` (список будується асинхронно через `after(0)`), а `_build_download_ui` потім додає фільтри + tree + **ряд кнопок Download/Cancel** (~280px) — повний контент перевищує вікно → pack зрізає найнижчі елементи = групове меню.

**Фінальне рішення (після відхилення юзером перестановки `after=group_mgmt` — "кнопки групових схем повинні бути в низу палітри щоб зберегти логіку цього вікна"):**
- `download_frame` знову пакуються **над** групами (`before=self._status_lbl`) — логіка вікна збережена
- **`pack_propagate(False)` + фіксована висота** списку: `dl_h = min(320, max(180, (screenheight - 40) - base_h))` — фільтри + tree + кнопки Download/Cancel скроляться **всередині** своєї зони (tree має scrollbar) і не роздувають вікно
- `_resize_for_download()` переписаний: `target_h = min(base_h + dl_h, screenheight - 40)` де `base_h` = висота палітри БЕЗ списку (включно з групами, виміряна з порожнім download_frame) — **групи завжди в межах вікна на будь-якому DPI/екрані**; вікно піднімається якщо виходить за екран
- після-наповнення перерахунок (`after(50)` у `_build_download_ui`) прибрано — висота списку фіксована, перерахунок більше не потрібен
- **Верифікація:** емпіричний тест у пам'яті (реальна палітра + mock-список з 20 рядками + кнопки Download/Cancel): `list above groups: True (892 <= 920)`, `groups visible: True (973 <= 978)`, вікно в межах екрана, компактна геометрія (580x549) відновлюється при закритті

---

## Фікси Community Workspace: embed браузера з потоку + вставка в поля API-ключів (19.08.2026, адмінка v1.0.18)

**Звіти користувача:** (1) вікно браузера не видно у вікні адмінки — висить на панелі завдань, перемкнутись неможливо; (2) неможливо вставити API-ключі з буфера обміну у відповідні поля.

**Корінь проблеми №1 (підтверджено admin.log):** рядок `Помилка фона: main thread is not in main loop` одразу після `Community: browser started`. `_community_show_browser()` викликався з **фонового демон-потоку** (через `_community_ensure_browser` → `_refresh_community_background` / `_community_refresh_tab` — всі fetch-шляхи працюють у daemon-потоці), а всередині робив Tkinter-виклики `winfo_id()/winfo_width()/winfo_height()`. Це кидало `RuntimeError: main thread is not in main loop`, яке ковталося голим `except Exception: pass` — embed тихо не відбувався. Chrome лишався оф-скрін (-32000,-32000), видимий на панелі завдань, і як окреме top-level вікно перехоплював фокус клавіатури → поля API-ключів не отримували Ctrl+V (проблема №2).

**Фікс (admin_app.py):**
1. `_community_show_browser()` переписано — тепер thread-safe: важкий пошук HWND (PowerShell/ctypes) виконується у worker-потоку `_locate`, який лише виставляє прапорець `embed_pending`; жодних Tkinter-викликів з фонового потоку.
2. Новий `_community_poll_embed()` — виконується на головному потоці через `root.after(200, ...)`: робить embed (`_embed_hwnd` + winfo-виклики), ставить `visible=True` лише після успіху і зупиняється; перезапускається на кожному `_enter_community`.
3. `_enter_community()` тепер активно запускає браузер (thread `_community_ensure_browser(True)`), якщо driver ще не створений — раніше браузер стартував лише лазі-фетчем, і при вході з трея фрейм був порожній.
4. Гвард `creating` у `_community_ensure_browser()` — серіалізація створення driver (два потоки більше не створюють два webdriver.Chrome з тим самим профілем).
5. У кінці створення driver embed викликається якщо `visible or fs` (раніше лише `visible`).

**Фікс проблеми №2:** новий `_bind_entry_menu()` — ПКМ-контекстне меню Cut/Copy/Paste/Select All для всіх полів вкладки API Keys (патерн ui_manager.py:564-575 головної програми). Плюс нові i18n-ключі `menu_cut`/`menu_paste` у `_TR_EN` та `admin_uk_seed.json` (en_snapshot + uk).

**Верифікація (#1471, #1584):**
- ast-parse admin_app.py, json.load обох seed-файлів, юніт-тест дифа `_load_uk_translations` (2 нові ключі детектуються)
- Живий smoke (Python 3.12, головний потік у mainloop): `_enter_community()` → Chrome стартує → HWND знайдено → **GetParent(hwnd) == frame_id** (вбудовано!) → `visible=True`; вихід та повторний вхід — re-embed також успішний (embed2=True)
- `_bind_entry_menu`: кожне Entry поля API-ключів має `<Button-3>` біндінг
- Тестові процеси прибрані (Chrome community-профілю не лишилось), мутекс-поведінка при запущеній старій адмінці підтверджена (exit 0)

**Збірка:** admin_version.txt → 1.0.18 (#1446), `python build_admin.py` (перед цим убити запущену адмінку).

---

## Community Workspace в адмінці — плитки, вбудований Chrome, статистика, DPAPI-vault (18.08.2026, адмінка v1.0.17)

**Що зроблено:** новий розділ в адмінці (admin_app.py, 1104 → 2389 рядків) + новий модуль admin_vault.py.

1. **Плитки** в головному вікні (YT views | GH downloads | Ko-fi | Installs | Errors) + помаранчеві хінт-повідомлення коли канал потребує підключення (`needs API key` / `needs login` / `blocked` / `action needed`); клік → повноекранний Community-режим.
2. **Повноекранний режим** (кнопка Community / ESC вихід): плитки + 6 вкладок (Overview / YouTube / Reddit / GitHub / Ko-fi / API Keys) + червоний банер дій + **вбудований браузер**: Selenium-Chrome з постійним профілем `%APPDATA%/SM WoT Assistant/community_chrome_profile/` (сід 1 раз з реального профілю, логини переживають рестарти), у fullscreen вшивається через `SetParent` + WS_CHILD у frame адмінки — жодних окремих вікон; у треї Chrome не працює (kill при мінімізації).
3. **Ланцюг джерел**: YouTube API (key з vault) → Chrome `ytInitialData` (новий 2026 формат `lockupViewModel` + legacy `videoRenderer`); Reddit `submitted.json` → Chrome (сесія-чек + автологін, CAPTCHA → дія); Ko-fi Chrome автологін → best-effort парс донатів; GitHub публічний API; RTDB лічильники (installations по версіях, errors, schemes, users, builds/version).
4. **admin_vault.py** — Windows DPAPI-сховище (`CryptProtectData`/`CryptUnprotectData`, ctypes), файл `admin_vault.json` в AppData, service→field, розшифровка на вимогу, ніколи не логується. Вкладка API Keys: YouTube key, Reddit username/password, Ko-fi email/password/client_id/secret/refresh_token (масковані "•••", порожнє поле = видалити) + Reset browser data. Firebase admin_creds.json не зачіпається (рішення користувача).
5. **Потік дій**: детект капчі/логін-форми → трей-балун + червоний банер + хінт плитки → адмін розв'язує у вбудованому браузері → продовження (поллінг на наступному циклі).
6. **i18n**: +83 ключі в `_TR_EN` (185), `admin_uk_seed.json` — 183 UK + свіжий en_snapshot (нуль Google-запитів на свіжій інсталяції).
7. **Верифікація (#1471)**: ast + метод-аудит (0 missing), юніт-тести парсерів (обидва формати ytInitialData, shreddit-post, kofi, `_parse_views` EN/UK/RU) + vault round-trip, живий smoke (Python 3.12): fullscreen 6 вкладок → SetParent hwnd вбудовано → YouTube сторінка + ytInitialData → GitHub 6 downloads → Reddit грейс `needs_reddit_creds` → yt chrome fetch 1 відео (12 переглядів) → чистий kill.
8. **Збірка**: admin_version.txt → 1.0.17, `python build_admin.py`.

**Примітки для майбутніх сесій:**
- YouTube 2026: канал-вкладка /videos віддає `lockupViewModel` (title в `metadata.lockupMetadataViewModel.title.content`, статистика в `contentMetadataViewModel.metadataRows[*].metadataParts[*].text.content`, videoId з thumbnail `/vi/{id}/`), старий `videoRenderer` підтримується для сумісності.
- Смок-тести адмінки ганяти Python 3.12 (`C:\Users\PRO\AppData\Local\Programs\Python\Python312\python.exe`) — selenium 4.41 стоїть там, а `.venv` (3.14) його не має.
- Reddit публічний `.json` зараз блокується (Content-Type HTML) — Chrome-шлях з логіном обов'язковий; статус грейс-стану перевірено живим запуском.
- Ko-fi парс — best-effort (`class*="amount|donation"` + валюта); якщо дашборд змінить структуру — статус `no_amounts_parsed`, налаштувати під живе (потрібен вхід з креденціалами користувача).
- `community_chrome_profile` може розростатись — кнопка Reset browser data на вкладці API Keys.

---

## Спонсорство: Ko-fi + Monobank банка (17.08.2026)

**Рішення:** Reddit API відмовив у доступі (не вписуємось у політику); Buy Me a Coffee та GitHub Sponsors **не працюють для України** (BMC — тільки Stripe-виплати, України немає в списку; GH Sponsors — Ukraine на waitlist, підтверджено в github discussion #67578). PayPal.me відсутній (обмеження для України).

**Вибрано:** Ko-fi (виплати через PayPal — працює в Україні) + Monobank банка (приймає картки всього світу).

**Зміни:**
- `.github/FUNDING.yml` (новий) — `ko_fi: smwotassistant` + `custom: ["https://send.monobank.ua/jar/WqyWjTRpy"]` — кнопка Sponsor у репо
- `public/index.html` — секція "Support the project": Ko-fi віджет (`kofiwidget2`, офіційний скрипт storage.ko-fi.com) + картка Monobank з QR-кодом (`public/img/qr_monobank.png`, згенерований через api.qrserver.com, 600×600)
- `public/img/qr_monobank.png` (новий) — QR на банку WqyWjTRpy
- `reddit_post.md` — секція "☕ Support" (Ko-fi, банка, QR) — для ручної публікації в браузері (API немає)
- Деплой hosting (#1303), main fast-forward + push — FUNDING.yml на default гілці

**Перевірка:** сайт віддає секцію Support + Ko-fi + QR (200 OK), FUNDING.yml у main через GitHub API (75 байт), дерево чисте на api-integration (b96e105).

**Доповнення (17.08.2026, коміти 21cf183, 2a99427, ee35a18):**
- Ko-fi віджет оновлено: `kofiwidget2.init('Support me on Ko-fi', '#f26900', 'T0T1258SJ2')` (ID сторінки з дашборду; vanity-URL лишається `smwotassistant`)
- Картка PayPal: `public/img/paypal_qr.png` (з `D:\!WORK\WOT\WOTtraner\IN\PayPalQR.png`, QR згенерований самим застосунком PayPal — акаунт nkc@ukr.net)
- QR Ko-fi: `public/img/qr_kofi.png` (api.qrserver.com, 600×600) — тепер усі 3 картки мають QR
- Footer: посилання на Reddit профіль `reddit.com/user/SM-WoT-Assistant` (живий, HTTP 200)
- `reddit_post.md` — 3 QR у секції Support (Ko-fi, Monobank, PayPal); комплект PNG для ручної публікації: `%TEMP%\opencode\reddit_upload\` (5 скріншотів + img_qr + img_kofi + img_paypal)
- Кнопку "Watch on YouTube" видалено з сайту (iframe відео лишився) — ee35a18
- Всі зміни сайту задеплоєні та перевірені (200 OK)

---

## Перенесення репозиторію в організацію SM-WoT-Assistant (17.08.2026)

**Зміна:** репозиторій перенесено з `nkcgml-boop/SM-WoT-Assistant` в організацію `SM-WoT-Assistant/SM-WoT-Assistant` (GitHub автоматично редиректить старі URL — старі посилання не зламались).

**Переналагодження (виконано):**
- `git remote set-url origin https://github.com/SM-WoT-Assistant/SM-WoT-Assistant.git`
- `build.py:747,869,928` — hardcoded GitHub шлях у `verify_release_artifacts()` / `audit_rtdb_entry()` / `write_version_to_rtdb()` замінено на новий (AST OK)
- `public/index.html:63,145` — кнопка Download + `GITHUB_RELEASES` → задеплоєно (`firebase deploy --only hosting`, сайт віддає новий URL)
- `docs/release.md:78` — команда Release Cleanup Protocol оновлена
- `reddit_post.md` — посилання оновлено (untracked)

**Не потребувало змін:** RTDB `versions/` (старі `download_url` валідні через redirect, нові білди запишуть новий шлях), лаунчер/auto-update (читає `download_url` з RTDB), asset-імена.

**Перевірка:** `gh api` — репо в організації (public, main, релізи v1.0.66–v1.0.70 на місці), сайт віддає новий URL, старого `nkcgml-boop` у дереві не лишилось.

---

## Реліз v1.0.70 Alpha (16.08.2026)

**Реліз:** повний цикл build.py (PyInstaller → NSIS → ZIP → verify → manifest → GitHub release → RTDB publish + аудити 4 фаз) — PASSED.

**Вміст релізу:**
- `339d896` — старт бою з трею: завжди вікно редагування + Tk тільки в main-потоці (фікс мерехтіння)
- `d4ccc92` — фікс блимання термінала під час інсталяції (nsExec::ExecToStack)
- `8a6fac7` — bump VERSION → 1.0.70 (авто-коміт build.py), тег `v1.0.70` (пуш)
- `265fa2a` (Beta→Alpha), `9cf8f69` (сайт: скріншоти+lightbox, задеплоєно раніше)

**Передбілдна перевірка (#1471):** AST-parse main.py + LogWatcher smoke (4 бої) + dev smoke ×3 (`python main.py`: старт чистий, splash → трей, стабільний 4+ хв, stderr порожній) — PASSED.

**Release Cleanup Protocol (#1497):** лишились 5 останніх — v1.0.66–v1.0.70: dist/ (папки + Setup/Portable/manifest), GitHub релізи (v1.0.65 видалено, тег лишається), RTDB versions/ (1_0_65 — PUT null адмін-токеном через `admin_auth._rtdb_url_with_token`; API-ключ → 401 після правил #1529 — клієнтським ключем видалення неможливе).

**Адмінка:** не мінялась (v1.0.16) — перезбірка не потрібна.

---

## Фікс старту бою з трею: вікно редагування + прибирання мерехтіння (16.08.2026, раунд 2)

**Скарга (вдруге за день):** мерехтить з одного режима на інший, коли ще завантажується гра — не повинно бути ніяких перемикань; і після фіксу b5abb58 (раунд 1) перестала показувати вікно редагування після початку бою, коли програма відкривається із згорнутого стану.

**Очікувана поведінка (спека користувача, #1561):** згорнутий → старт бою → вікно редагування → бойове вікно перед самим боєм → згорнутий по завершенню бою. Якщо програма перед боєм у режимі редагування — поведінка випливає з цього стану.

**Докази (реальний python.log користувача, 16.08, 8 боїв):** `Loading space: spaces/XX` (T0) → `WaitingSpace→BattleLoadingSpace` (T0+2с) → `BattleLoadingSpace→BattleSpace` + `arena period: 2` (T0+12-15с = старт відліку) → бій → `BattleSpace→WaitingSpace` → `Loading space: spaces/h42_Wot_Bday_2026` (+15с, hangar). Налаштування користувача: `start_minimized=true, unhide_on_battle=true, auto_battle=true`.

**Кореневі причини (2 баги):**
1. **Зникло вікно редагування:** b5abb58 прибрав `toggle_editor` на детекті. Після 1-го бою програма згортається в норм-режимі (туди її перекинув відлік), і на 2-му+ бою розгортається вже в бойовому вікні — вікно редагування більше ніколи не з'являється. Зламаний проєктний ланцюг 0ba70f5 «edit на старті → norm на відліку».
2. **Мерехтіння:** `on_battle_detected` викликав `_restore_from_tray()` напряму з потоку LogWatcher (main.py:1372) — важкі Tk-операції (deiconify/lift/focus_force/show_view з update_idletasks, операції оверлея) ганялися з Tk mainloop (tkinter не thread-safe) → нестабільний стан вікна. Всі інші колбеки бою вже робили `root.after(...)` — цей єдиний був прямим.

**Фікс (мінімальний диф, тільки main.py):**
- `main.py:1380` — `self._restore_from_tray()` → `self.root.after(0, self._battle_restore_from_tray)` (усі Tk-операції в головному потоці — race прибрано).
- `main.py:1041` — новий метод `_battle_restore_from_tray()`: `_restore_from_tray()` + `if self.mode != "edit": self.toggle_editor()` — старт бою з трею ЗАВЖДИ показує вікно редагування з картою бою, незалежно від режиму, в якому програму згорнули. Видимі norm-користувачі не зачіпаються (restore-шляху немає → фліпу немає → подвійне мерехтіння раунду 1 не повертається).

**Підсумкова поведінка:** згорнутий → старт бою → **вікно редагування** (карта бою) → відлік (~12с, «перед самим боєм») → **бойове вікно** → кінець бою → згорнутий. Видимий edit-користувач: edit → відлік → norm → після бою → edit (без змін). Норм-користувач — без змін.

**Верифікація (#1471):** AST-parse main.py OK; LogWatcher smoke-тест (синтетичний лог: 4 бої, включаючи той самий мап-повтор, event-hangar h42/h33, hangar_v4, fallback-маркер `arena period: 2` без BattleSpace) — arena рівно 1× на бій, countdown 1× на арену (dedup працює), hangar 4×, event-hangar НЕ детектиться як арена — PASSED. Прямих Tk-викликів у потоці watcher не лишилось (статична перевірка). Жива перевірка повного циклу — гра користувача.

---

## Фікс блимання термінала під час інсталяції (16.08.2026)

**Скарга:** під час інсталяції блимає термінал.

**Діагноз:** `installer.nsi:31` — `ExecWait 'taskkill /f /im "SM WoT Assistant Tray Watcher.exe"'`. `taskkill.exe` — консольна програма, а NSIS `ExecWait` запускає її у видимому консольному вікні → чорне вікно блимає на початку інсталяції. Інші кандидати виключені: головний EXE `console=False` (wot_assistant.spec:117), Launcher/Tray Watcher `--windowed` (build.py:372, 443), uninstall-секція без консольних викликів.

**Фікс:** `ExecWait` → `nsExec::ExecToStack` (стандартний плагін NSIS, перевірено `Plugins\x86-unicode\nsExec.dll`): прихований запуск консольної програми + синхронне очікування (File /r має побачити трей-вочер мертвим).

**Рішення користувача:** реліз v1.0.69 НЕ перезбирається і не змінюється — перевірка фіксу на наступному релізі.

---

## Перехід Beta → Alpha у всіх релізах (16.08.2026)

**Рішення користувача:** напис "Beta" замінюється на "Alpha" у цьому та всіх наступних релізах.

**Змінені файли (8):**
- `config.py:19` — `load_version()` повертає `" Alpha"` замість `" Beta"` (заголовки вікон → "SM WoT Assistant v1.0.69 Alpha")
- `build.py` — механічний rename `is_beta` → `is_alpha`; `" Beta"` → `" Alpha"` (GitHub release title `v1.0.69 Alpha`, RTDB `display_version`); `_Beta` → `_Alpha` (назви installer/portable: `SM_WoT_Assistant_Setup_v1.0.69_Alpha.exe`); `--prerelease` лишається True (Alpha = prerelease); змінні в snake_case (`alpha_exe`/`alpha_zip`/`alpha_suffix`); докстрінг почищено від застарілого `--beta`
- `launcher.py:88` + `main.py:2468` — regex EXE-імен приймає `(?: Beta| Alpha)?` (легасі-сумісність; реальні EXE завжди чисті)
- `firebase_reporter.py:304` — коментар (код `split()[0]` працює з будь-яким суфіксом)
- `AGENTS.md:54`, `ARCHITECTURE.md` (5 місць), `STRUCTURE.md` (2 місця) — документація оновлена

**Верифікація (#1471):** AST-parse 5 модулів OK; regex-тест 4 кейсів OK; `load_version()` → "1.0.68 Alpha"; кирилиця в коментарях не пошкоджена (0 replacement chars). BOM, доданий PowerShell-ом при write, видалено.

**Реліз:** v1.0.69 Alpha — повний цикл build.py (GitHub release + RTDB publish) + Release Cleanup Protocol (#1497).

---

## Сайт: скріншоти секцій замість текстових карток + lightbox (16.08.2026)

**Зміни на `public/index.html` (задеплоєно на Firebase Hosting):**
1. Секцію Features (4 текстові картки SETUP/MAPS/TACTIC/Overlay) **видалено** — на її місці секція **Screens** з 5 блоками (зображення + заголовок + опис англійською):
   - `img/start.webp` → Start (загальний опис програми)
   - `img/setup.webp` → SETUP (без згадки ШІ-інструментів)
   - `img/maps.webp` → MAPS
   - `img/tactic.webp` → TACTIC + посилання `<a href="https://wotmapsbyyaya.com/maps">` (джерело карт)
   - `img/minimap.webp` → Overlay (бойовий режим)
2. **Lightbox без бібліотек**: клік по зображенню → затемнений оверлей (max 92vw/92vh), клік/Esc → закриття. Зображення з `loading="lazy"` + `width/height` (без стрибків лейауту).
3. **WebP замість PNG** (стиснення PIL, quality=82, method=6): 5 файлів ~4 MB → ~410 KB (start 36KB, setup 68KB, maps 117KB, tactic 126KB, minimap 63KB). Оригінали PNG лишились недоторканими в `D:\!WORK\WOT\WOTtraner\IN\Foto`. WebM — відеоформат, для статичних знімків використано WebP.
4. Видалено невикористані CSS-класи `.features`/`.feature-card`.
5. Верифікація після деплою: index 200, всі 5 webp віддаються як `image/webp`, посилання на wotmapsbyyaya.com присутнє.

---

## Фікс івент-хангара + стабілізація авто-перемикання бою (16.08.2026)

**Скарга користувача:** 1) авто-перемикання в бойовий режим на початку бою іноді мерехтить; 2) якщо програма згорнута в трей і розгортається з початком бою, то після бою має повертатись у згорнутий режим — а зараз повертається в режим редагування.

**Діагноз (2 кореневі причини):**
1. **Івент-хангар ламає hangar-детект** — клієнт з 14.08.2026 грузить хангар як `Loading space: spaces/h42_Wot_Bday_2026` (святковий хангар), а не `spaces/hangar`. `hangar_re` ніколи не матчився → `on_battle_ended` не викликався → `_restored_by_battle` лишався True → програма ніколи не поверталась у трей. Гірше: `arena_re` матчив `h42_Wot_Bday_2026` (гвард `startswith("hangar")` його не ловив) → повернення в хангар трактувалось як бойова арена → `on_battle_detected("h42_Wot_Bday_2026")` → `toggle_editor` (mode=="norm") → EDIT MODE. Це і є «повертається у режим редагування».
2. **Потрійний повний ребілд UI на старті бою** — `safe_battle_sync` → `switch_to_maps(2)` → `show_view("maps")` (повна перебудова навіть коли вже в maps-в'ю) + `toggle_editor` на детекті (norm→edit) + `toggle_editor` на відліку (edit→norm) = 2-3 повні перебудови зі зміною геометрії та альфа-спалахом за ~11 секунд. «Іноді» = коли користувач у norm-режимі на момент детекту.

**Зміни:**
1. **log_reader.py:24** — `hangar_re` → `r"Loading space: spaces/(?:hangar\w*|h\d+_\w+)"` (покриває hangar, hangar_v4, hangar_v4_last_stand, h33_comp7, h33_battle_royale_2021, h42_Wot_Bday_2026 — всі підтверджені в map_data.json + python.log; реальні арени завжди починаються з цифри — перевірено по всіх 67 просторах).
2. **log_reader.py:122** — гвард арени: `not (map_id.startswith("hangar") or re.match(r"h\d+_\w+", map_id))` — без цього h42 все одно летів би в `on_battle_detected` (арена-гілка виконується після hangar-гілки для того ж рядка).
3. **main.py `on_battle_detected`** — прибрано `toggle_editor` на детекті: norm-користувачі лишаються в norm (оверлей вже показує карту бою через safe_battle_sync), edit-користувачі лишаються в edit; єдиний світч — на відліку (countdown → norm), як задумано в 0ba70f5 «auto-battle edit->norm sequence».
4. **main.py `safe_battle_sync`** — `switch_to_maps(2)` лише якщо не `active_view=="maps" and map_mode==2` (прибирає зайвий повний ребілд при кожному детекті; список мап при зміні режиму бою оновлюється через trace `_on_battle_mode_changed` → `load_map_list`).

**Верифікація (#1471, до змін):** AST-parse 4 модулів чистий; ізольований тест regex на 7 реальних рядках python.log (6 арен — без змін, h42 — hangar замість арени); класифікація всіх 67 просторів map_data.json — 0 конфліктів. Після змін: AST чистий, smoke-тест LogWatcher на темповому логу (бій → h42-хангар → новий бій) — hangar-подія настала, фальшивої арени для h42 немає, ланцюг наступного бою не зламаний. Тестовий лог видалено.

---

## Зламаний dist-бандл адмінки + гвард перебірки (адмінка v1.0.16, 13.08.2026)

**Проблема:** адмінка не запускалась — bootloader: `Failed to load Python DLL '...\dist\SM WoT Assistant Admin\_internal\python312.dll'. LoadLibrary: Не найден указанный модуль`.

**Діагноз (прямий огляд файлів):** `dist\SM WoT Assistant Admin\_internal` — порожній (0 файлів, 0 МБ); EXE в dist — старий білд (13.08 0:33:16, 8 967 927 Б), тоді як останній успішний збір v1.0.15 (EXE 03:53:28, 8 973 177 Б) існував лише в робочому каталозі `build\admin_app\...` — результат у dist не долетів. Це продовження інциденту v1.0.14/v1.0.15: dist був заблокований невидимим хендлом (WinError 32 на rename/delete, ймовірно AV-мініфільтр) → попередні збірки йшли в `%TEMP%\opencode\admin_build14\` і `admin_build15\`; часткова спроба clean()/COLLECT лишила `_internal` вичищеним (mtime 1:04:58) при старому EXE. «Успішні» запуски 01:05/03:53 (admin.log) були саме з %TEMP%-копій; автозапуск HKCU\Run → dist → фейл bootloader.

**Зміни:**
1. **Перебірка v1.0.16** — лок зник (clean() пройшов повністю): `dist\SM WoT Assistant Admin` тепер повний — `_internal` 1192 файли / 179.2 MB, python312.dll присутній, бандл `_internal\admin_version.txt` = 1.0.16.
2. **Гвард у build_admin.py** (`build_admin_exe`, після перевірки EXE): `_internal` має існувати, бути непустим і містити `python312.dll`, інакше `[BUILD] FATAL` + exit(1); при успіху друкує `Admin EXE: X MB, _internal: N entries`. Зламаний COLLECT більше не лишиться непоміченим.

**Верифікація (#1471):** білд v1.0.15 → smoke (процес живий PID 14920, admin.log «Танків: 995, Промптів: 996»); білд v1.0.16 з гвардом («Admin EXE: 8.6 MB, _internal: 69 entries») → smoke (PID 12268, log 16:09:35) → тестові процеси закриті.

**Примітка:** `%TEMP%\opencode\admin_build14/15` (2×187.8 MB) видалено — канонічна папка розблокована, копії зайві. Якщо «Failed to load Python DLL» повториться — перш за все перевірити `_internal\python312.dll` у dist.

---

## WHY стає ВИДИМИМ + повністю фонова генерація (адмінка v1.0.15, 13.08.2026)

**Мета (запит користувача):** 1) щоб клас багів «тихий FAILED + вічний ре-детект» більше ніколи не повторювався; 2) всі процеси генерації — повністю у фоні: жодних вікон/терміналів поверх інших.

**Частина 1 — fix forever (причини в 5 видимих каналах):**
1. `generate_builds()` тепер повертає `(ok, done_tags, reasons)` — `reasons = {tag: "категорія: деталь"}` для КОЖНОГО невдалого танка + `reasons["summary"]`. Категорії явні: `unknown_tank`, `client_parse_fail`, `no_prompt`, `ai_no_response`, `ai_parse_fail`, `upload_fail` — жодна не колапсується в голий `False`. Причини йдуть у 5 каналів: консольний принт, admin.log + GUI-лог + трей-балун (в адмінці v1.0.15 замість голого «Генерація FAILED»), повідомлення RTDB `pending_updates/builds` (status="error", message=summary), й `report_fallback(source="admin_generation", ...)` → `error_reports/` (секція Errors на admin.html).
2. **Fail-реєстр** у `.tank_extract_manifest.json` (`_failures: {tag: {count, fp}}`): `update_manifest_failures()` інкрементує лічильник для неаплоаднутих тегів (ключ — фінгерпринт scripts.pkg-файла танка), `exclude_failed_tags()`/детект відсікають танк при `count >= 3`. Скидання: успішна генерація (через `update_manifest_for_tags`) або зміна фінгерпринта (новий гарячий фікс гри дає свіжу спробу). Вічна петля FAILED неможлива; при цьому новий патч гри автоматично дає танку шанс.
3. Інші захисти класу: `detect_changed_tanks` повідомляє про відсутність scripts.pkg через `report_fallback` замість тихого `[]`; `_tank_record_from_client` КИДАЄ `RuntimeError("list.xml parse failed: ...")` замість тихого `None` (причина `client_parse_fail` доходить до всіх каналів); `_fill_progress.json` перенесено в `config.USER_DATA_DIR` + гвард `start_idx >= len(all_tags) → 0`; прибрано подвійний бамп `builds/version` у `_do_generate` (бібліотека бампить лише при `ok_count > 0`).
4. Свеп неповних білдів (GUI `_run_build_fill_sweep`) фільтрується через `exclude_failed_tags` — танки з 3+ послідовними фейлами не зациклюють щоденну регенерацію.

**Частина 2 — повністю у фоні:**
1. Chrome ВСЕГДИ оф-скрін: `--window-position=-32000,-32000` замість `--start-maximized` (колишнє повноекранне вікно поверх інших). Сторінка AI Mode повністю рендериться оф-скрін (перевірено скріншотом).
2. Адмінка за замовчуванням стартує у системному треї: `start_minimized: True` для нових інсталяцій (X → у трей, повний вихід через Settings, автозапуск через `--tray`).
3. Dev-запуски генерації без терміналів — `pythonw.exe` (консольна версія більше не потрібна; причини фейлів і так у admin.log + RTDB).

**Верифікація (#1471):** ast 4 модулі (`admin_build_generator`, `admin_app`, `tank_extractor`, `firebase_reporter`); 8 ізольованих юніт-тестів fail-реєстру (виключення count≥3 / детект при count<3 / скидання по успіху / скидання по зміні fp / інкремент 2→3 з ключем fp / exclude_failed_tags 3 сценарії / unknown-шлях віддає reasons / stale-index гвард у force-прогоні); probe RTDB: `report_fallback` з адмін-контексту → запис у `error_reports` (деталь у `details.context`); probe Chrome: `_create_driver()` → позиція вікна `(-32000, -32000)`, сторінка рендериться (скріншот 27KB). Жива адмінка v1.0.15: запуск у треї, «Танків: 995, Промптів: 996», «Змін не виявлено» (маніфест не ре-детектує закриті танки).

**Примітка:** знову зібрано у `%TEMP%\opencode\admin_build15\` — `dist/SM WoT Assistant Admin` досі заблокований невидимим хендлом (див. v1.0.14). Своп у канонічну папку — після розблокування. Застарілий кореневий `_fill_progress.json` видалено (мертвий шлях).

---

## Новий танк Ch45_WZ_114_CFE_D: 3 кореневі баги в адмін-генерації (адмінка v1.0.14, 13.08.2026)

**Проблема:** о 22:28 12.08 гарячий фікс гри додав у scripts.pkg новий китайський танк Ch45_WZ_114_CFE_D (WZ 114 CFE D, tier 9, HT). Адмінка детектувала його (періодичне сканування "1 змінених танків!" о 23:27, 23:34, 00:27), але генерація падала "Генерація FAILED" без жодної помилки. Три окремі кореневі причини ланцюгом:

1. **list.xml: новий маркер ціни `&lt;( ` від WG.** У `&lt;price&gt;`-блоках танків без ціни WG раніше ставив `&amp;`, тепер `&lt;( ` (невалідний XML). `ET.fromstring(china/list.xml)` → "invalid token" → `_tank_record_from_client()` повертав **None** → танк ішов у `unknown` → `total=0` → тихий `(False, [])`. Маніфест не просувався → танк ре-детектувався щогодини → вічний цикл FAILED. (Той самий латентний мінування був і в `tank_extractor.py` — наступна повна екстракція тихо загубила б китайський лист, ремейк бага F141_Durendal #1519.)

2. **Застарілий `_fill_progress.json`.** `generate_builds()` для queue-шляху брав `start_idx = prog["index"]` з файлу прогресу попередньої сесії (07.08, index=1) → `to_process` порожній → цикл не виконувався взагалі (ok=1 зі старого файлу) → теж тихий `(False, [])`.

3. **Race гідрації сторінки AI Mode (Chrome 151).** Після фіксу 1+2 танк доходив до `_submit_to_ai`, але textarea знаходилась у напів-ініціалізованому стані: селектори ловили прихований textarea (0×0, `is_enabled()`=True без `is_displayed()`), а `click()` одразу після знахідки падав "element not interactable" (React-гідрація замінює ноди — стейл-референс ніколи не стає клікабельним). Два RECONNECT-цикли (2×60с таймаути) → `[FAIL] no response`.

**Зміни:**
1. `admin_build_generator.py::_clean_xml` — додано ескейп сирого `<`: `re.sub(r'<(?![\w/!?-])', '&lt;', text)` (після `&amp;`-ескейпу).
2. `tank_extractor.py::_sanitize_list_xml` (новий модульний хелпер, використано в обох місцях парсингу list.xml: `build_database` + `update_compact_descr`) — ескейп `&amp;` + `&lt;` + зріз UTF-8 BOM (ламав парсинг на column 3).
3. `generate_builds()` — свіжий прогрес для queue/single_tag: `{"pass":1,"index":0,...}`; `load_progress()` лишився лише для force/batch (легасі crash-resume). Застарілий `_fill_progress.json` більше не впливає на queue-шляхи.
4. `_submit_to_ai()` — (а) readyState-гейт у циклі пошуку: textarea приймається лише при `document.readyState == "complete"`; (б) приймаються лише `is_enabled() AND is_displayed()` (відсікає прихований 0×0 інпут); (в) клік-ретрай 20×1с з ПОВТОРНИМ пошуком елемента кожну спробу (React замінює ноди).
5. `_update_builds_version()` викликається лише при `ok_count > 0` — failed-рани більше не бамплять `builds/version` і не форсують у всіх клієнтів повний ре-синк незмінених даних (до фіксу кожен FAILED-цикл бампав версію 15→16→17 без жодного аплоаду).

**Верифікація (#1471):** ast 3 модулі; dev: `_tank_record_from_client` → запис `{"name": "WZ 114 CFE D", tier 9, HT, China, is_premium: true, compact_descr: 64305}`; `_slots_and_crew_from_client` OK; повний dev-прогон `generate_builds(queue=['Ch45_WZ_114_CFE_D'])` → `[OK] uploaded` → RTDB `builds/tanks/Ch45_WZ_114_CFE_D` повний (ammo AP/APCR/HE, consumables, equipment improvedhardening/gunrammer/verticalstabilizer, crew 5 ролей з перками, field_mods), `builds/version` 17, промпт в RTDB (6070 chars) + `prompts_cache.json` → 996. AppData `.tank_extract_manifest.json` просунуто для Ch45 → старт v1.0.14: "Змін не виявлено" — цикл закритий.

**Обмеження/примітки:** `dist/SM WoT Assistant Admin` на момент білда був заблокований невидимим хендлом (не процес, не Explorer, не Restart Manager — ймовірно AV-мініфільтр; rename/delete → WinError 32, запис усередину працює) → v1.0.14 зібрано в `%TEMP%\opencode\admin_build14\` (перевірено: `_internal\admin_version.txt` = 1.0.14, EXE 8.6MB) і запущено адмінку звідти; своп у канонічну папку — після розблокування. Білд у dev-дереві: tank_db.json 1141, tank_slots_full.json 1268 (+35, комічено), crew_builds.json 1141 — Ch45 увійде в наступний реліз бандла (патерн F141_Durendal #1528).

---

## Стійкість до частих оновлень Chrome (адмінка v1.0.12, 12.08.2026)

**Проблема:** Chrome автооновлюється регулярно (02:54 12.08 — 151.0.7922.109). Після v1.0.11 (always-copy, #1542) сам DevToolsActivePort-клас вилікуваний, але залишались дірки на оновлення: (1) SM-помилки драйвера (офлайн, `Could not obtain version`) не входили в ретрай — падали одразу; (2) вікно "новий major Chrome, драйвер ще не випущений" давало `This version of ChromeDriver only supports...` і ретрай повторював ту саму помилку; (3) смерть сесії ПІД час генерації (`WebDriverException` у `_submit_to_ai`) не ловилась — весь цикл падав, решта черги чекала до наступного свепу; (4) версії браузера/драйвера ніде не логувались — діагностика інциденту займала години.

**Зміни (тільки `admin_build_generator.py`):**
1. `_DRIVER_RETRY_MARKERS` — 7 класів помилок, що лікуються ретраєм: `session not created`, `This version of ChromeDriver only supports`, `Could not obtain version`, `Could not successfully connect to the driver manager`, `Error communicating with the remote browser`, `Local file not found`, `se-manager`.
2. `_create_driver()`: 3 спроби (було 2) з паузами 3с/15с; неретраябельні помилки кидаються одразу; після 3 спроб — RuntimeError з чітким текстом "Chrome був оновлений, драйвер ще не опублікований — повторіть пізніше".
3. Лог версій на старті сесії: `[CHROME] session OK: chrome=151.0.7922.109 chromedriver=151.0.7922.138` (з капабіліті сесії) — діагностика будь-якого майбутнього інциденту за 1 рядок.
4. Авто-reconnect у `generate_builds()`: `WebDriverException` з `_submit_to_ai` → `driver.quit()` + kill лефтоверів + `_create_driver()` + повтор поточного танка (максимум 1 reconnect поспіль; повторний фейл → fail танка + в чергу через save_progress).

**Верифікація (#1471):** ast-parse OK (1281 рядків); ізольований тест маркерів 11/11 (7 retryable — всі реальні тексти помилок SM/драйвера, 4 не-retryable — ConnectionResetError/InvalidArgumentError/NoSuchDriver/Chrome crash — кидаються одразу); живий smoke reconnect (детермінований, окрема копія профілю, RTDB-записи замокано): round 1 → фейковий WebDriverException → `[RECONNECT]` → реальна нова сесія → round 2 реальний AI-запит → `ok=True done=['A01_T1_Cunningham']` за 240с — цикл відновлення пройдено повністю. Живий бандл v1.0.12: старт 18:26:50, свіп знайшов 16 неповних після генерації 40 (строгий чек #1540 — цикл продовжується), генерація іде. Проміжна спроба smoke зі зовнішнім kill chrome виявилась недостовірною (AI відповів за 26с — kill прилетів після завершення танка) — замінено на детермінований фейк-виняток.

**Обмеження:** reconnect не лікує "драйвер ще не опублікований" (там чесний шлях — дочекатись публікації, повтор через щоденний свеп або ручну кнопку Generate); 3 спроби з паузами додають до ~20с до старту сесії у разі тимчасового фейлу.

---

## DevToolsActivePort-інцидент: ізольована копія профілю завжди (адмінка v1.0.11, 12.08.2026)

**Проблема:** 12.08 16:12–16:21 три генерації підряд падали з `session not created: DevToolsActivePort file doesn't exist` (таймаут 60с) — 40 неповних білдів недогенеровані. Симптом-аналіз: Chrome стартує (browser-процес живий, extension GC працює, Crashpad порожній), але **ніколи не пише DevToolsActivePort**. Ізольовані тести (#1471): копія профілю + будь-який драйвер (.77/.138) = OK за ~3с; **реальний профіль + будь-який драйвер = відтворення бага** (62с таймаут ×2). Корінь: сучасний Chrome (136+) **блокує remote-debugging на дефолтному user-data-dir** — браузер запускається без девтулс-порту, chromedriver чекає файл 60с. Драйвер не винен (.77 і .138 поводяться однаково; Selenium Manager оновив .77→.138 16:12:53 наявно збіглось). Додатково: при фейлі `_create_driver()` spawn-нутий chrome.exe витікав і тримав профіль → каскад: наступні спроби копіювали профіль під живим процесом, або отримували hand-off вихід `Chrome instance exited`.

**Зміни (тільки `admin_build_generator.py`):**
1. `_create_driver()`: **завжди ізольована копія профілю** (`_copy_chrome_profile` у `%TEMP%\sm_wot_admin_chrome_profile`) — гілка "реальний профіль" видалена. Копія зберігає CAPTCHA-free логін (`Default`), старт на не-дефолтній директорії → remote-debugging працює завжди, чи відкритий Chrome, чи ні.
2. `_kill_chrome_matching(pattern)` — прицільний kill chrome.exe за CommandLine (Get-CimInstance + Stop-Process, PowerShell); викликається перед копією і в ретраї; користувацький Chrome не чіпається (верифіковано: 33 його процеси вціліли при вбивстві 13 лефтоверів).
3. Ретрай: 2 спроби; на `session not created` — kill лефтоверів + rmtree копії + свіжа копія + 3с пауза.
4. `_PROFILE_SKIP`: + `"lockfile"` (Chrome 151+), + `"Profile *"`, + `"Guest Profile"` (швидкість копії; інші профілі не потрібні — запускається `--profile-directory=Default`).
5. Видалено `_chrome_running()` — мертвий код після always-copy (грep-верифікація).
6. Вручну розблоковано RTDB `pending_updates/builds` (застряглий `status=generating` від мертвого процесу 16:21 блокував свеп #1540) → `status=error` з поясненням.

**Верифікація (#1471/#1463):** матриця ізольованих тестів: копія+.77 OK, копія+.138 OK, копія з живим lockfile OK (lock не заважає), реальний профіль+.77 FAIL 62с, реальний профіль+.138 FAIL 62с — баг відтворено, драйвер виключено; каскад "другий екземпляр на зайнятій копії" відтворено (`Chrome instance exited`) і виліковано kill-хелпером (13→0, користувацький Chrome недоторканий); фінальний тест у прод-сценарії: Chrome закритий + `_create_driver()` = OK за 53.7с (копія ~50с + сесія 3с). Живий бандл v1.0.11 (build_admin.py): адмінка стартує, свеп 40 танків запущено 17:35:04, RTDB progress дійшов до 4/40 (17:40), 18 chrome-процесів на копії — повний цикл (сесія→генерація→RTDB) працює в замороженому EXE.

**Обмеження:** копія профілю на кожен старт генерації (~50с, ~1-2 ГБ) — ціна стабільності; при фейлі копії (наприклад, диск заповнений) — явний RuntimeError, не тихий фейл.

---

## Щоденний авто-свіп неповних білдів (адмінка v1.0.10, 11.08.2026)

**Проблема:** нові танки отримують перші білди від ШІ з пропущеними секціями (обладнання/спорядження/перки екіпажу), бо інформація про танк з'являється в мережі поволі. Гейт повноти `_is_build_complete` перевіряє лише `equipment_1` + `consumables_1` — білд без перків екіпажу проходить, аплоадиться і ніколи не перегенеровується. Аудит 995 білдів RTDB проти клієнтських слотів (`tank_slots_full.json`): **118 неповних** — J20_Type_2605 без crew взагалі, 113 без перків лоадера, 4 без водія, 3 без радиста, 1 без командира, 1 без навідника. Обладнання/спорядження — 0 неповних.

**Зміни:**
1. `admin_build_generator.py`: `_normalize_crew_role()` (loader_radio→loader+radioman, `gunner_2`→gunner, регістр), `strict_build_incomplete(tag, build_data)` — строгий чек: всі 4 слоти `equipment_1/2` + `consumables_1/2` непусті + кожна роль екіпажу з клієнта (`_gp.tank_slots`/crew_roles) присутня в білді з непустими перками; `scan_incomplete_builds()` — 1 GET `builds/tanks.json` + порівняння → `{tag: [missing]}`; `_run_daily_sweep()` — пише `pending_updates/builds` {status: generating, queue: неповні} для демона.
2. `listen_mode`: таймер `_last_sweep` (24 год, перший — одразу при старті демона); гвард пропускає свіп якщо генерація вже йде: `pending_updates/builds.status == "generating"` АБО `admin_app/status == "generating"` зі свіжим `last_seen` (<180 с, захист від застряглого статусу після падіння GUI).
3. `admin_app.py`: `_run_build_fill_sweep()` у `_start_background` (24 год; перший — ~120 с після старту... фактично негайно, див. нюанс нижче) — сканує неповні та генерує **напряму** (без pending-тригера), щоб паралельно запущений демон не підхопив ту саму чергу і не подвоїв генерацію; запуск у потоці (`threading.Thread`, патерн авто-детекту); `_do_generate` вже має штатний флоу (RTDB status, manifest по done_tags, last_generated_at, нотифікації). Нові ключі i18n: `log_sweep_queued`, `log_sweep_error`.
4. Нюанс: `self._last_sweep = -86280.0` порівнюється з `time.time()` (epoch) → свіп спрацьовує фактично одразу при старті GUI (як `_last_cleanup = 0.0` — #1485), а не через 120 с. Результат: адмінка заповнює неповні білди при КОЖНОМУ старті (якщо генерація не йде) — відповідає меті, але ініціалізацію навмисного дельта-затримання не реалізує.

**Верифікація (#1471):** ast-parse обох модулів; smoke `strict_build_incomplete` (Durendal→[], J20→всі crew missing, M48A2→['crew:loader'], Type 59 loader_radio→[], gunner_2 білд-роль→[], порожні перки→missing, equipment_2 порожній→missing); сухий scan → 118 неповних (відповідає аудиту). Білд v1.0.10 (build_admin.py, стара інстанція вбита перед перезбіркою, #1491). Живий запуск EXE: «Танків: 995, Промптів: 995»; о 18:03:50 свіп спрацював — «Генерую 118 білдів...»; RTDB `pending_updates/builds` status=generating. Генерація ~118 білдів триває (1.5–3 год, Chrome).

**Відомі обмеження (успадковані, не регресії):**
- `_do_generate` пише `pending_updates/builds` БЕЗ поля queue (#1443) → якщо паралельно працює демон `--listen`, він побачить queue=None і форс-регенерує ВСІ 995 танків. Раса існувала з ручною кнопкою Generate; авто-свіп підвищує ймовірність. Не вмикати демон одночасно з GUI-генерацією (або фіксувати окремо).
- Застряглий статус "generating" після падіння GUI блокує авто-свіп обох сторін (гвард); лікується демоном (споживає trigger) або ручною кнопкою Generate. Патерн pending_updates успадкований.
- Цикл самолікування: неповний білд → свіп → регенерація → все ще неповний → наступного дня знову, поки всі секції не заповняться.

---

## Реліз v1.0.68 (11.08.2026)

**Мета:** бандл тепер містить оновлені дані з робочого дерева — `tank_db.json` 1140 (з **F141_Durendal**), `tank_slots_full.json` 1267, `crew_builds.json` 1140. У встановленому застосунку F141_Durendal видимий у списку SETUP (закрито #1528). Клієнтський код не змінювався з v1.0.67; реліз просуває дані.

**Зміни в бандлі (порівняно з v1.0.67):**
1. `_internal/tank_db.json` = 1140 записів (було 1139 у v1.0.67), Durendal присутній — верифіковано.
2. `_internal/tank_slots_full.json` = 1267 (Durendal), `_internal/crew_builds.json` = 1140 танків (Durendal).
3. `ai_builds_cache.json` — сід version 0 < RTDB 7 → при першому запуску форс-синк усіх білдів (за #1528 не чіпали).
4. Нові правила RTDB (10.08) працюють: `build.py:write_version_to_rtdb` опублікував версію через `admin_auth` (ID-токен, HTTP 200).

**Процес:** dev-перевірка перед білдом (#1471): ast-parse 11 клієнтських модулів + живий запуск main.py — 0 помилок, tank_db 1140, RTDB-пінг успішний, `pending_updates/builds` signaled (ET ParseError optional_devices.xml — відомий до-існуючий, #1532). Білд повний цикл PASSED (GitHub release v1.0.68 Beta + audit, RTDB publish 200 + audit). Smoke: v1.0.68 EXE коректно завершився по мутексу (вже запущена встановлена v1.0.67, PID 13252 — single-instance працює).

**Cleanup (#1497):** локально dist/ → 5 папок (1.0.64–1.0.68) + manifest/Setup/Portable; GitHub → 5 релізів (v1.0.63 видалено, тег лишився); RTDB versions/ → 5 ключів (1_0_64..1_0_68) + latest (PUT null через `_put_json`, ID-токен).

**Після релізу:** встановлений застосунок оновиться через launcher при наступному запуску (RTDB latest = 1.0.68).

---

## Самолікування prompts_cache.json: 995 танків / 995 промптів (11.08.2026)

**Проблема:** стартовий лог адмінки «Танків: 995, Промптів: 994» — розбіжність рівно в один ключ: `prompts_cache.json` — статичний файл, згенерований разово архівованим `builds_table.py`, ніколи не оновлювався при житті. Танк **F141_Durendal** (доданий 07.08.2026, #1526) мав білд і промпт у RTDB (`prompts/tanks/F141_Durendal`, 5945 символів — підтверджено живим GET), але в локальний кеш промпт не потрапляв.

**Зміни:**
1. **Бекфіл:** промпт F141_Durendal скопійовано з RTDB у кінець `prompts_cache.json` (збережено історичний порядок ключів, без sort_keys) → 995/995.
2. **`admin_build_generator.py:save_prompt(tag, prompt)`** (новий): у `generate_builds()` після успішного `_upload_prompt()` (гейт на результат аплоаду — інакше недолетілий у RTDB промпт міг би "замаскуватися" локальним кешем, `prompt_new=False` назавжди) дописує новий промпт у `PROMPTS_FILE` — файл більше не дрейфує від tank_db. Валідація на load і write (#1346): пошкоджений/не-dict кеш скидається, невалідні промпти (<50 символів, не str) не пишуться.
3. **`load_prompts()`** став толерантним: пошкоджений JSON або не-dict значення → `{}` замість необробленого JSONDecodeError (краш адмінки на старті при пошкодженому файлі).
4. `admin_version.txt` 1.0.7 → **1.0.9** (1.0.8 — самолікування; 1.0.9 — гейт `_upload_prompt` → `save_prompt`), перезбірка `build_admin.py` (#1531 — зміна admin_build_generator.py обов'язково = перезбірка EXE).

**Верифікація (#1471, #1479):** ast-parse обох файлів; 6 smoke-тестів `save_prompt`/`load_prompts` (roundtrip, пошкоджений кеш на обох шляхах, невалідні промпти, порядок ключів, не-dict JSON); бандл `_internal/prompts_cache.json` = 995 (Durendal присутній), `admin_version.txt` = 1.0.9; живий запуск нового EXE → `admin.log`: «Танків: 995, Промптів: 995». Адмінка запущена і працює (після вбивтя старої інстанції для перезбірки, #1491).

---

## Захист RTDB правилами + реальний Auth для адмін-тулінгу (10.08.2026)

**Проблема:** лист Firebase «база містить незахищені правила» — `database.rules.json` мав кореневий `.read/.write: true` (будь-хто з URL бази міг читати/записувати все).

**Дослідження (empirical):** RTDB НЕ валідує `auth=` параметр (real key / garbage / без auth → усі 200) — API-ключ НЕ є автентифікацією; застосунок і публічний сайт у правилах оцінюються як `auth == null`. Єдиний компонент з реальним Auth — admin.html (`signInWithEmailAndPassword`). Auth-користувач підтверджено: `smwotassistant@gmail.com`, UID `W0bTk96xJMeVEEbplvMbxtl5igo2` (signInWithPassword → `INVALID_LOGIN_CREDENTIALS`, не `EMAIL_NOT_FOUND`).

**Зміни:**
1. `admin_auth.py` (новий, корінь): `get_id_token()` — `accounts:signInWithPassword` з `%APPDATA%/SM WoT Assistant/admin_creds.json` (`{email, password}`, gitignored), кеш + авто-рефреш по refreshToken (~1 год); `_rtdb_url_with_token()` — ЗРІЗАЄ наявний `?auth=` перед додаванням токена, бо RTDB використовує ПЕРШИЙ auth-параметр (API-ключ → 401). Без креденціалів → `None` + одне попередження.
2. `admin_build_generator.py:_put_json` — записи через ID-токен; без креденціалів → видимий фейл (False + повідомлення). `_get_json` не змінювався (читання відкриті).
3. `build.py:write_version_to_rtdb` — `?auth=<idToken>`; без креденціалів → False + повідомлення (білд не падає, RTDB-крок пропускається).
4. `admin_app.py` НЕ змінювався (імпортує `_put_json` з генератора) — **але зібраний адмін-EXE v1.0.6 пише API-ключем і тепер отримує 401 — потребує перезбірки `build_admin.py`** (див. нижче).
5. `database.rules.json` (задеплоєно `firebase deploy --only database` 10.08.2026):
   - корінь `.read/.write: false`;
   - `versions/builds/prompts/popular_tanks` — read open, **write тільки `auth != null && auth.uid == 'W0bTk96xJMeVEEbplvMbxtl5igo2'`** (клієнт їх лише читає);
   - `installations`/`service_events` — read `auth != null`, write open (клієнтський ping/flush);
   - `admin_app` — read+write `auth != null` (читає лише admin.html, пише адмін-EXE з токеном);
   - `error_reports` — read open, write через **wildcard `$id`: `!data.exists() || auth != null`** (create для клієнта POST, delete/overwrite тільки з токеном — адмін-cleanup #1485);
   - `schemes`/`groups`/`user_groups`/`users`/`pending_updates` — open (клієнтський контент + trigger від клієнта);
   - `drawings` — read-only (легасі).

**Нюанс правил для push (empirical):** append-only правило на рівні НОДИ для POST оцінюється НА САМІЙ НОДІ — `data.exists()` = true (нода існує) → 401. Тільки wildcard `$id` дає create-семантику для push.

**Верифікація (#1471):** ast-аудит змінених модулів; smoke signIn (токен 940 симв.); curl-матриця: всі відкриті читання 200 (versions/builds/schemes/users/pending_updates/error_reports/drawings/popular_tanks), auth-читання 401 (installations/service_events/admin_app), записи адмін-нод без токена 401, PUT/DELETE з токеном 200 (через `_put_json` → True), error_reports: create 200 / overwrite без auth 401 / delete з токеном 200; installations PUT/DELETE 200; service_events POST 200. Dev-запуск `main.py`: `[REPORTER] Пінг успішно` + `[MAP_MGR] pending_updates/builds signaled` — клієнтські write-шляхи живі з новими правилами.

**ВАЖЛИВО (операційно):** задеплоєний адмін-EXE `dist/SM WoT Assistant Admin` (v1.0.6) має старий `_put_json` (API-ключ) → записи в `builds/prompts/popular_tanks/versions/admin_app` тепер 401. Перед наступним використанням адмінки: бамп `admin_version.txt` → 1.0.7 та `python build_admin.py`. Демон `--listen` запускається з сирців — підхоплює зміну без перезбірки.

---

## Канонічні ARCHITECTURE.md / STRUCTURE.md у корені (07.08.2026)

**Рішення:** кореневі `ARCHITECTURE.md` (48 KB) і `STRUCTURE.md` (33 KB) — канонічні project-docs (opencode інжектить їх у контекст як `<project-docs>`; вони свіжіші за фактами: WotXmlParser/decode_xml, is_beta unconditionally, актуальні версії). `docs/architecture.md` + `docs/structure.md` (вербатім-копії від 04.08, містять застарілі факти: WotXmlDecoder, ai_webview_gui, VERSION 1.0.65) переміщено в `_archive/docs/` (`git mv`, історія збережена). AGENTS.md docs index оновлено на кореневі файли. Версійні факти в кореневих синхронізовано (admin_version.txt 1.0.4 → 1.0.6) + додано опис done_tags-механізму в секцію AI Pipeline.

---

## Фікс механізму оновлення білдів + новий танк F141_Durendal (07.08.2026, адмінка v1.0.6)

**Проблема:** після оновлення гри до v2.3.1.1 (#910, 06.08) адмінка повідомила «Генерація завершена!» (06.08 19:06, 82с), але білд нового танка F141_Durendal НЕ потрапив у RTDB, а манифест змін `%APPDATA%/SM WoT Assistant/.tank_extract_manifest.json` вже містив його fingerprint → detect назавжди приховував танк від автооновлення.

**Корінь (2 дефекти в одному ланцюзі):**
1. `tank_db.json` застарів (29.07, без F141_Durendal): головний застосунок у stability_mode викликає лише `extract_metadata` (копіює XML у `extracted_data`), а не `build_database()`. `generate_builds` фільтрував queue-тег по tank_db (`all_tags = [t for t in queue if t in tank_db]`) → total=0 → `return True` («All tanks already cached!») — хибний успіх.
2. `admin_app._do_generate` при ok=True оновлював манифест для ВСЬОГО queue (`update_manifest_for_tags(..., queue)`), включно з незгенерованими тегами — «з'їдений» танк.
3. Додатково: `generate_prompt` резолвить танк через `tank_slots_full.json` (1266 записів, без F141) → навіть свіжий tank_db.json не допоміг би («Tank not found»).

**Фікс (admin_build_generator.py + admin_app.py):**
- `generate_builds` повертає `(ok, done_tags)` — список тегів, реально завантажених у RTDB; хибний успіх при total=0 прибрано (`(False, [])`).
- Манифест оновлюється ТІЛЬКИ для `done_tags` (admin_app.py:892, слухач listen_mode).
- Теги з queue, відсутні в tank_db, добудовуються з клієнта: `_tank_record_from_client` (list.xml: tier/class/nation/premium/compact_descr), `_slots_and_crew_from_client` (vehicle XML: crew roles, supplySlots→equipment_slots + slot_types + consumable_slots, postProgressionTree, customRoleSlotOptions, optDevsOverrides). Записи вносяться в module-level словники `generate_prompt_v2` (tank_db/tank_slots/crew_builds) і зберігаються в локальні JSON (`_persist_client_tank_data`).
- Прибрано debug-дамп `ai_response_dump.txt` (після верифікації навігаційного ретраю).

**Дані:** tank_db.json (1140), tank_slots_full.json (1267, +F141), crew_builds.json (1140) оновлені з клієнта; ключ `F141_Durendal.xml` видалено з манифесту.

**Верифікація (живий цикл):** detect → `['F141_Durendal']` → `--builds F141_Durendal` → RTDB `builds/tanks/F141_Durendal` = повний білд (equipment_1: verticalstabilizer/improvedaiming/coatedoptics; consumables_1: largerepairkit/largefirstaidkit/automaticfireextinguisher; без `#artefacts:` сміття, #1452) → манифест оновлено по done_tags → detect = 0 змін. `builds/version` → v7.

**Перезбірка адмінки:** admin_version.txt → 1.0.6 (#1446), `python build_admin.py` → `dist/SM WoT Assistant Admin/` (onedir). Головний застосунок не чіпався. Повний опис — docs/admin.md.

---

## Chrome profile isolation в адмін-генераторі (07.08.2026)

**Проблема:** `admin_build_generator.py:_create_driver()` (спільний для демона `--listen` і адмінки через `admin_app.py:24`) використовував реальний профіль Chrome. При запущеному Chrome → `session not created: Chrome instance exited` (профіль заблокований SingletonLock) → після оновлення гри демон падав на генерації білдів кожен цикл.

**Фікс:** при запущеному Chrome профіль копіюється в `%TEMP%\sm_wot_admin_chrome_profile` з виключенням кешів і Singleton-локів (`_chrome_running()` tasklist + `_copy_chrome_profile()`); неповна копія → RuntimeError; при закритому Chrome — як раніше. Верифікація: AST + smoke 11/11. Повний опис — docs/admin.md (07.08.2026).

**Перезбірка адмінки:** admin_version.txt → 1.0.5 (#1446), `python build_admin.py` → `dist/SM WoT Assistant Admin/` (onedir). Головний застосунок не чіпався.

---

## v1.0.67 (06.08.2026)

**Зміни після v1.0.66 (коміти 9990b5e..446bc4e, гілка api-integration):**
- Повернуто 2 мапи (59_asia_great_wall / Кордон Імперії, 37_caucasus / Перевал) — прибрано з `_EVENT_MAP_IDS`; 44 мапи в Standard (ctf).
- Назви мап завжди в мові клієнта гри: `regenerate_map_dictionary(_lang_module)` на кожному старті (деталі нижче, розділ 04.08.2026).
- Фікс дрейфу позиції вікна редагування: `WindowManager._cursor_over_app()` WindowFromPoint + GetParent-ланцюг, mode-гейт drag (деталі нижче).
- Аудит 04.08: 125 мертвих модулів → `_archive/scripts/`, чистка dist/GitHub/RTDB (5 останніх), реорганізація docs (13 тематичних файлів).
- Реліз: повний цикл build.py (PyInstaller → NSIS → ZIP → verify → manifest → GitHub release → RTDB) + Release Cleanup Protocol (лишились v1.0.63–v1.0.67).
- Адмінка не змінювалась (v1.0.4, onedir).

---

## Виправлення мап та дрейфу позиції вікна (04.08.2026)

**Назви мап завжди в мові клієнта гри (language_module.py):**
- **Проблема:** `regenerate_map_dictionary(lm)` запускалась ТІЛЬКИ при зміні мови клієнта (гілка "rebuilding"). Коли мова не змінювалась — «no change, skipping rebuild» — словник назв мап не оновлювався. Тому dev-словник лишався англійським від епохи EN-клієнта (03.08) назавжди: dev-запуск показував англійські назви, встановлений бандл — українські.
- **Фікс:** виклик `regenerate_map_dictionary(_lang_module)` перенесено після популяції `_lang_module` з кешу (крізь обидві гілки) — словник перегенерується з клієнта (arenas.mo) у мові клієнта на КОЖНОМУ старті. Гварди: `dictionaries.get("arenas")` + try/except + «10+ валідних записів» у самій функції (порожні дані не зіпсують словник). У no-change гілці `lm.dictionaries` порожні (#1451) — тому використовується `_lang_module`, а не `lm`.
- **Ефект:** назви мап завжди з клієнта в мові клієнта (зараз uk: «Кордон імперії», «Перевал», «Карелія»); dev і встановлений консистентні; хардкоджений `MAP_NAMES_EN` не використовується для відображення (тільки тактичні папки/публікація).
- Верифікація: AST; ізольована регенерація з uk-кешу (89 мап, укр. назви); живий запуск — регенерація відбулась навіть при «no change»; `t_map` повертає укр. назви.

**Повернуто дві мапи, які не показувались у MAPS/TACTIC (аудит: 59 мап клієнта vs список програми):**
- `59_asia_great_wall` (Кордон Імперії / Empire's Border) — прибрано з `_EVENT_MAP_IDS` (map_manager.py:19). Мапа жива в клієнті (ctf, CRC збігається), всі дані є (мінімапа, тактична картинка `maps/Empires_Border/map.webp`, словник) — виключав лише застарілий хардкод-сет із v1.0.54.
- `37_caucasus` (Перевал / Mountain Pass) — прибрано з `_EVENT_MAP_IDS` + виправлено назву в `config.py:100`: `"Pass"` → `"Mountain Pass"` (назва з клієнтського .mo `arenas.mo`; тактична папка `maps/Mountain_Pass` існує, але `_resolve_tactic_folder` не знаходила її через хибну назву `"Pass"`).
- Підтверджено правильно сховані (клієнтські XML через WotXmlParser): sm24/nom (StoryMode/NewOnboarding-сценарії), `*_scc` (SCC), `*_ls26_*` (Last Stand, у arenas.mo взагалі немає назв), epic/BR, `140/141/142`, `*_wt` (не в клієнті).
- Після фіксу: 44 мапи в Standard (ctf).

**Усунено дрейф позиції вікна редагування (window_manager.py):**
- **Корінь:** регресія `a70e476` (25.06.2026) прибрала mode-гейт у `_monitor_mouse_drag.drag_ready` → F8 (клейке Lock/форматування) + будь-яке ЛКМ у грі (приціл, мінімапа) тягнуло вікно за курсором; `save_settings()` на відпуск ЛКМ назавжди зберігав зсув у `edit_x/edit_y` → вікно "з часом" опинялось на місці бойового вікна (низ-праворуч). Попередні фікси (7b3faf7, 2707d98) правили лише save/restore-симптоми.
- **Фікс:** новий `WindowManager._cursor_over_app()` (WindowFromPoint + winfo_id/GetParent, чистий ctypes, потокобезпечний) + гейт: глобальний drag дозволений у norm-режимі (фіча перетягування click-through вікна) і в edit — лише коли курсор над вікном програми. Той самий гейт застосовано до Alt+ЛКМ хука `_setup_mouse_drag` (живий у dev; у білді `mouse` не бандлиться).
- **Другий раунд (живий дебаг, #1463):** перша версія гейта блокувала drag по канвасу — WindowFromPoint над канвасом повертає hwnd ОВЕРЛЕЯ `_po_win` (він покриває весь канвас; map рендериться на ньому), а не рута → гейт не розпізнавав вікно → "вікно редагування взагалі не переміщується". Діагностика на живому застосунку (EnumWindows + WFP-проби + тимчасові [DEBUG]-принти в моніторі) виявила ще дві пастки: (1) WFP повертає дочірні WS_CHILD hwnd (canvas/entry — 2 рівні нижче клієнтського), (2) кеш hwnd оверлея заповнювався нулем на старті (до створення `_po_win`) і більше не перевірявся. **Фінальний фікс:** `_cursor_over_app()` піднімається ланцюгом `GetParent` до 8 рівнів і порівнює з {клієнтський/wrapper рута, клієнтський/wrapper оверлея}; нульовий кеш оверлея не закріплюється (перевірка повторюється); продовження drag розв'язане від `over_app` (тягнемо поки затиснута ЛКМ — перетин межі вікна не обриває drag).
- Верифікація (живий застосунок, 4 фази): F8 ON + drag по ЦЕНТРУ КАНВАСА → рухається ✓; топ-бар → рухається ✓; поза вікном → НЕ рухається ✓ (анти-drift); F8 OFF + канвас → НЕ рухається ✓. Позиція вікна відновлена, [DEBUG]-принти прибрані, AST-аудит чистий.

---

## Аудит файлів і сховищ (04.08.2026)

**Локальні файли (97.8 GB → 8.6 GB, -89.2 GB):**
- 125 мертвих модулів → `_archive/scripts/` (git mv, історія збережена): старий AI-пайплайн (ai_assistant/ai_normalizer/ai_scraper×3/ai_triple_scrape/ai_webview_gui), старі промпти (generate_prompt v1, generate_prompt_is7), легасі-декодер (bw_xml, decode_vehicle_xml, __decode_defs, __decode_and_search_grid, decode_xml.orig, debug_decode_xml), old_stats_ai, patch_* ×11, fix* ×4, check_* ×14, debug-скрипти, find_* ×7, deep_* ×3, analyze_* ×4, tomato/selenium/click-ера ×23 (tomato_selenium, open_tomato_consumables, explore_tomato_sections...), try_*/get_*/search_* ×9, arc_* ×2, разові утиліти (quick_parse, read_arenas, parse_decoded, parse_slots×2, repair_tth, temp_extract, tmp_test, generate_chars, diagnostic, AUTO_UPDATE_GUIDE, field_mods_report), екстрактори-разовики (extract_vehicle_slots×2, extract_slots_from_decoded, extract_full_tank_data, extract_all_client_data, build_field_mod_pairs_by_tank, create_tank_slots_db, create_english_names, add_english_tank_names, add_field_mods, parse_mo_localization), builds_table.py, network_requests.py, test.py, xvm_chars.png, show_xvm.html, run_test.bat, temp_list.xml, scripts.pkg.zip (бекап клієнтського пакета).
- 23 тестові артефакти — git rm: tomato_*.html ×12, tomato_*.json ×6, scraper_test_out.html, vehicle_slots_test.json, vehicle_slots_v2.json, tui.json.
- Untracked: temp_scripts.zip (162 MB), *.log, *_err/_out.txt ×10, tmp/, __pycache__ — видалено.
- extracted_gui/ (1.26 GB, розпакований gui-part1.pkg — застосунок не читає) — видалено.
- dist/: 90.3 GB → 4.8 GB (лишились v1.0.62-v1.0.66 + Admin).

**Збережені (перевірено імпорти):** tth_updater, extract_equipment_loadouts, build_crew_builds, name_localizer, map_updater, ukrainian_map_names.json, map_links.json, ai_engine (AI_CONS_MAP для generate_prompt_v2:382), .client_update_manifest.json.

**GitHub (50.64 GB → 2.88 GB):** видалено 60 старіших релізів (v1.0.1-v1.0.61), лишились v1.0.62-v1.0.66 (теги збережені).

**RTDB versions/ (45 → 6 ключів):** видалено 1_0_22-1_0_61 + легасі-вузол admin (адмінка без auto-update з #1431); лишились 1_0_62-1_0_66 + latest.

**Нові правила:** AGENTS.md — Release Cleanup Protocol (dist/GitHub/RTDB → 5 останніх після кожного релізу) + No dead code (новий .py без імпортерів → одразу в _archive/scripts/; тестові виводи не комітити). docs/release.md — розділ з повною процедурою.

## Single-instance mutex fix (04.08.2026, v1.0.66)
1. **Баг**: `ctypes.windll.kernel32.CreateMutexW` + `ctypes.windll.kernel32.GetLastError()` — GetLastError читається через windll-хендл БЕЗ `use_last_error=True`, тому ЗАВЖДИ повертає 0 → перевірка `== 183` ніколи не спрацьовувала → single-instance тихо не працював: стартували дублі процесів (два tray_watcher.exe, два admin.exe — підтверджено в дикій природі).
2. **Фікс** (4 файли: main.py:83, launcher.py:68, tray_watcher.py:211, admin_app.py:1034): патерн `_k32 = ctypes.WinDLL("kernel32", use_last_error=True)` + `_k32.CreateMutexW.argtypes = (c_void_p, c_bool, c_wchar_p)` + `_k32.CreateMutexW.restype = c_void_p` + перевірка `ctypes.get_last_error() == 183`.
3. **Перевірено** (03-04.08.2026): smoke — 2-й інстанс main.py виходить за ~8с; 2-й dev tray_watcher виходить; встановлені старі EXE (v1.0.65) дають дублі — новий реліз лікує.
4. **tray_watcher.py:13** — `DEBUG = False` (релізна гігієна; DEBUG-принти залишаються в коді).
5. **Реліз**: v1.0.66 (03.08-батч: мутекс-фікс ×4, PUT null у firebase_reporter.py:66/admin_build_generator.py:45, захист дублікатів назв груп firebase_groups.py, автовисота DrawingPalette painting_palette.py, [SYNC]-теги stats_ai.py, чищення тестових залишків). admin_version.txt → 1.0.4.


## Реорганізація документації (04.08.2026)
- AGENTS.md (51 КБ, 30 секцій) розбито: правила лишились у AGENTS.md (~140 рядків), тематичні знання → docs/ (13 файлів), історія → docs/changelog.md.
- ARCHITECTURE.md → docs/architecture.md, STRUCTURE.md → docs/structure.md (як є, без змін вмісту).
- Застарілі .md (tomato, AI browser, Orion, чеклісти, PROJECT_*) → _archive/docs/.

## 03-04.08.2026 (v1.0.66, адмінка v1.0.4)
1. Мутекс-фікс ×4 (#1474): main.py, launcher.py, tray_watcher.py, admin_app.py — WinDLL(use_last_error=True) + get_last_error()==183.
2. PUT null видалення (#1470): firebase_reporter.py:66, admin_build_generator.py:45.
3. Захист дублікатів назв груп (#1469): firebase_groups.py create/join.
4. Автовисота DrawingPalette: painting_palette.py (3 правки: _saved_pos, _refresh_linked_schemes_list, _adapt_palette_height).
5. Лог-теги [AI Browser]→[SYNC]: stats_ai.py.
6. Чищення тестових залишків: opencode — копія.json, пусті папки public/admin/, temp_scripts/decoded_test/, DEBUG=False (tray_watcher.py:13).
7. Реліз v1.0.66: build.py повний цикл (PyInstaller → NSIS → ZIP → GitHub release → RTDB) + firebase deploy --only hosting.
8. Адмінка v1.0.4: build_admin.py → onedir у dist/SM WoT Assistant Admin/ (канонічна точка; root-однофайловик прибрано; clean() чистить папку і root).

## Історія до 04.08.2026 (з архівованого CHANGELOG.md, 22.05)
# WoT Assistant - AI Build Display Fixes

## Підсумок змін (2026-05-10)

### Мета
Виправити UI для відображення AI білдів - додати індикатори номерів (1 і 2) перед секціями обладнання, потім знову увімкнути AI запити.

### Що було зроблено

#### 1. AI Engine
- Переключено з 3 запитів на 1 запит для Google AI
- Вимкнено local database fallback (AI only)
- Додано логіку закінчення кешу через 30 днів
- Використовується Google AI режим через WebEngineView (без API ключів)

#### 2. UI Fixes (stats_ai.py)

**Виправлення IndentationError (лінія 1999):**
- Видалено зайвий відступ у секції loading_labels
- Код `icon_box.pack...` був неправильно відступлений

**Виправлення geometry manager конфлікту (grid/pack):**
- Додано індикатори номерів 1 і 2 перед обладнанням
- Використовується `pack` для цифр (в батьківському фреймі)
- Обладнання тепер рендериться в окремих фреймах (`equip_grid_frame_1`, `equip_grid_frame_2`) з `grid`
- Це вирішує помилку: "cannot use geometry manager grid inside ... which already has slaves managed by pack"

#### 3. Видалено дублікати коду
- Видалено повторювані блоки створення міток 1 і 2
- Код тепер чистіший і не дублюється

### Структура коду

```python
# Цифра 1 перед обладнанням (використовує pack)
self._loadout_num_label.pack(side="left", padx=(0, 2))

# Оборудование в отдельном фрейме с grid
equip_grid_frame_1 = tk.Frame(equip_body, bg="#111111")
equip_grid_frame_1.pack(side="left", fill="none", expand=False)
render_items(equip_grid_frame_1, build_data.get("equipment_1", []), "artefacts")

# Цифра 2 перед обладнанням (використовує pack)
self._loadout_num_label_2.pack(side="left", padx=(0, 2))

# Оборудование в отдельном фрейме с grid
equip_grid_frame_2 = tk.Frame(equip_body_2, bg="#111111")
equip_grid_frame_2.pack(side="left", fill="none", expand=False)
render_items(equip_grid_frame_2, build_data.get("equipment_2", []), "artefacts")
```

### Наступні кроки
1. Перевірити чи працює UI після фіксу
2. Ввімкнути AI запити в ai_engine.py
3. При потребі відновити loading placeholders

### Файли
- `stats_ai.py` - Основний UI з виправленнями
- `ai_engine.py` - AI двигун (запити вимкнені)
- `ai_scraper_triple.py` - Скрейпер для Google AI режиму
- `MMM25_AI_BUILD_GENERATOR.md` - Документація

### Ключові рішення
- Single request замість triple для швидшої відповіді
- Cache expiry: 30 днів
- Використання WebEngineView для Google AI
