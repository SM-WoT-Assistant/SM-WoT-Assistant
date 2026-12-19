# Відомі невирішені баги (bugs)

## Системні (не наш код)
- **BSOD bugcheck 0x1A MEMORY_MANAGEMENT** — 03.08 16:09 (під час E2E-тестів), 04.08 10:58 та 11:07 (без жодних тестів) — 3 краші за ~19 год. Параметри 0x41790/0x125/0x126, дамп у C:\Windows\MEMORY.DMP (2.5 ГБ). Висновок: залізо/драйвери (RAM), не застосунок.

## Overlay / вікна
- Z-order конкуренція між layered-оверлеєм (_po_win) і topmost-діалогами — не вирішено (#1259). SetParent/SetWindowLongPtrW/WS_CHILD/PIL-композиція/DXGI/transparentcolor-блендінг — гірші трейдофи, не замінюють архітектуру.

## Firebase / дані
- **#1452 (оновлено 19.12.2026): ЗАКРИТО.** Повний цикл: код-фікси (ci()-мапа раціонів,
  prompt suffix, валідація, queue-merge `_queue_union`, listener lock, Chrome-бабл),
  `WOT Tank:` заголовок, назви crew-перків з клієнтського `.mo`, self-heal слотів
  (клас G183), двошаровий фікс `crew_bad_format` (порожній пул `_2`-ролей + стрип `[]`
  Firebase), спостережуваність integrity-fail. Фінальний прогін 19.12: черга 19 тегів
  (18 нових танків оновлення без збірок + Ch74) → `ok=19, fail=0`; F36 (bad tag)
  видалено; **рескан RTDB 1047/1047 good, bad=0; prompts=builds=1047 (паритет 0/0)** —
  warning `Builds ≠ Prompts` закрито. Залишків #1452 немає.

## Відкладене
- **'My Garage'** (#1455): Favorites (manual toggle, settings.json favorite_tanks) + Garage data (WG API wg_api.py або preferences.xml парсинг) + toggle "Мої танки"/"Всі танки" + детальний вигляд двоколонковий (AI vs фактичний). Потребує фіксованого compact_descr, авто-оновлюваних game_entities, динамічних stats_data мап.

## Суміжні документи
- docs/cache.md — валідація кешів (#1346): захист від корупції на load і save.
- docs/painter.md — overlay startup fix (6 пунктів), двовіконна архітектура (#1259).
- docs/admin.md — Chrome profile isolation (07→12.08): завжди ізольована копія профілю, Chrome може бути відкритий чи закритий (#1436).
