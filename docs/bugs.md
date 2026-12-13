# Відомі невирішені баги (bugs)

## Системні (не наш код)
- **BSOD bugcheck 0x1A MEMORY_MANAGEMENT** — 03.08 16:09 (під час E2E-тестів), 04.08 10:58 та 11:07 (без жодних тестів) — 3 краші за ~19 год. Параметри 0x41790/0x125/0x126, дамп у C:\Windows\MEMORY.DMP (2.5 ГБ). Висновок: залізо/драйвери (RAM), не застосунок.

## Overlay / вікна
- Z-order конкуренція між layered-оверлеєм (_po_win) і topmost-діалогами — не вирішено (#1259). SetParent/SetWindowLongPtrW/WS_CHILD/PIL-композиція/DXGI/transparentcolor-блендінг — гірші трейдофи, не замінюють архітектуру.

## Firebase / дані
- **#1452 (оновлено 13.12.2026)**: код-фікси виконані (ci()-мапа раціонів, prompt
  suffix, consumables/crew/field_mods валідація, perk list/dict, queue-merge +
  `_queue_union`, listener lock + PID-recycling, Chrome-бабл, гонка 30→60с +
  дампи відповідей). Залишок: **39 тегів з битими consumables у RTDB** чекають
  регену, але **Google AI Mode відмовляє анонімним сесіям** (rate-limit після
  ~150 запитів 10-11.12; живий дамп 13.12 = «Схоже, за цим пошуковим запитом
  немає відповіді») — дії: закрити Chrome перед копіюванням cookies / повторити
  після охолодження. Окремо: G183_Radkampfwagen немає в `tank_slots_full.json`
  (no_prompt), Ch68/Ch71 — дата-пробіли в тегах; поза #1452: 295 crew-тегів
  (perk'и без іконок у клієнті) + 36 ammo.

## Відкладене
- **'My Garage'** (#1455): Favorites (manual toggle, settings.json favorite_tanks) + Garage data (WG API wg_api.py або preferences.xml парсинг) + toggle "Мої танки"/"Всі танки" + детальний вигляд двоколонковий (AI vs фактичний). Потребує фіксованого compact_descr, авто-оновлюваних game_entities, динамічних stats_data мап.

## Суміжні документи
- docs/cache.md — валідація кешів (#1346): захист від корупції на load і save.
- docs/painter.md — overlay startup fix (6 пунктів), двовіконна архітектура (#1259).
- docs/admin.md — Chrome profile isolation (07→12.08): завжди ізольована копія профілю, Chrome може бути відкритий чи закритий (#1436).
