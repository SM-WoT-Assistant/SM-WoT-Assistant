import os
import json
import config
import translations
import copy

class LocaleManager:
    def __init__(self, app):
        self.app = app
        self.lang = app.settings.get("language", "en")
        
        self.locales_file = config.LOCALES_FILE
        self.languages = self.load_locales()
        
        # Ensure English base exists
        if "en" not in self.languages:
            self.languages["en"] = copy.deepcopy(translations.TRANSLATIONS["en"])
        
        # Ensure current language exists
        if self.lang not in self.languages:
            self.languages[self.lang] = {"ui": {}}
        
        # Ensure all EN UI keys exist in current language
        self._ensure_ui_keys()

        # Batch translation gate: t_ui() returns EN until batch completes
        self._batch_ui_done = False
        
    def _ensure_ui_keys(self):
        """Ensure current language has all EN UI keys (translated or fallback)."""
        en_ui = translations.TRANSLATIONS.get("en", {}).get("ui", {})
        curr_ui = self.languages[self.lang].setdefault("ui", {})
        
        changed = False
        for key, en_val in en_ui.items():
            if key not in curr_ui:
                # Will be translated on demand via t_ui
                curr_ui[key] = en_val  # Fallback to EN initially
                changed = True
        
        if changed:
            self.save_locales()
        
    def load_locales(self):
        if os.path.exists(self.locales_file):
            try:
                with open(self.locales_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                print(f"[LOCALE] Load error {self.locales_file}: {e}")
        return {}
        
    def save_locales(self):
        # safe_io: атомарний запис — обрив живлення не обнуляє кеш перекладів
        import safe_io
        if not safe_io.write_json(self.locales_file, self.languages, indent=4):
            print(f"[LOCALE] Save error {self.locales_file}")

    def set_language(self, lang_code):
        self.lang = lang_code
        self.app.settings["language"] = lang_code
        self.app.save_settings()
        if lang_code not in self.languages:
            self.languages[lang_code] = {"ui": {}}
        self._ensure_ui_keys()

    def batch_translate_ui(self, progress_cb=None):
        """Translate ALL untranslated or stale UI keys atomically.
        ALL keys must succeed or NONE are saved.
        Terminal service messages for diagnostics.
        Progress via progress_cb(pct, text) for splash integration."""
        if self.lang == "en":
            self._batch_ui_done = True
            if progress_cb:
                progress_cb(100, "EN locale")
            return

        en_ui = translations.TRANSLATIONS.get("en", {}).get("ui", {})
        curr_ui = self.languages[self.lang].setdefault("ui", {})
        en_snapshot = self.languages.setdefault("en", {}).setdefault("ui", {})

        missing = {}
        for key, en_val in en_ui.items():
            cached = curr_ui.get(key)
            stored_en = en_snapshot.get(key)
            # Свіжість: нема кешу АБО EN-джерело змінилось (snapshot).
            # `cached == en_val` ЗНЯТО: тотожні ключі (class_lt="LT", bind,
            # btn_ok="OK", "[BATTLE]", h1 з "\") мають переклад == джерело,
            # тому ця умова ставила їх у чергу ЩОСТАРТУ і отруювала чанк
            # для Google (фейл чанку = весь UI англійською). Сід-EN-fallback
            # від _ensure_ui_keys ловиться через відсутність snapshot.
            needs_retranslate = (cached is None or stored_en != en_val or
                                 (en_val.startswith("Delete") and isinstance(cached, str) and cached.startswith("Delete")))
            if needs_retranslate:
                missing[key] = en_val

        if not missing:
            self._batch_ui_done = True
            if progress_cb:
                progress_cb(100, f"{self.lang.upper()} UI already translated")
            print(f"[SERVICE] Batch translate: {len(en_ui)} keys → {self.lang}, all cached")
            return

        total = len(missing)
        print(f"[SERVICE] Batch translate: {total} keys → {self.lang}")
        if progress_cb:
            progress_cb(0, f"Translating UI ({total} items)...")

        from ui_translator import translate_batch
        translated = translate_batch(missing, self.lang, progress_cb)

        if not translated:
            # Hard fail (нема мережі / Google відмовив чанк). Раніше тут
            # _batch_ui_done лишався False і t_ui повертав англійську для ВСІХ
            # ключів, навіть закешованих українських — весь UI «став
            # англійським» на флаковому Google. Тепер віддаємо кеш одразу;
            # неперекладені нові ключі підхопить наступний успішний батч.
            print(f"[SERVICE] Batch translate FAILED: 0 keys returned")
            print(f"[SERVICE] Serving cached translations; new keys stay English until next successful batch")
            self._batch_ui_done = True
            return

        for key, val in translated.items():
            en_src = en_ui.get(key, "")
            if val and val.strip() and val.strip() != en_src.strip():
                curr_ui[key] = val
                en_snapshot[key] = en_src
            else:
                print(f"[SERVICE] skipped English passthrough: {key} = {val}")
        self.save_locales()
        self._batch_ui_done = True

        if progress_cb:
            progress_cb(100, f"{self.lang.upper()} UI ready")
        print(f"[SERVICE] Batch translate OK — {len(translated)} keys → {self.lang}")

    def t_ui(self, key, default=None):
        """Get UI translation. Returns EN until batch_translate_ui completes."""
        if default is None:
            default = str(key)
        en_val = translations.TRANSLATIONS.get("en", {}).get("ui", {}).get(key, key)
        # Deterministic per-language overrides (08.11.2026): checked before the
        # Google/cache path so fixed strings never depend on machine output.
        # Only languages listed in translations.UI_OVERRIDES are affected;
        # any other language falls through to the standard translation module.
        ov = translations.UI_OVERRIDES.get(self.lang, {}).get(key)
        if ov:
            return ov
        if self._batch_ui_done:
            val = self.languages.get(self.lang, {}).get("ui", {}).get(key)
            stored_en = self.languages.get("en", {}).get("ui", {}).get(key)
            # Кеш чинний лише для ПОТОЧНОГО EN-джерела: якщо джерело змінилось
            # (snapshot розійшовся), старий переклад не можна віддавати вічно,
            # коли батч Google падає («TACTIC карти від» після зміни тексту).
            # stored_en is None — старий формат кешу без snapshot: віддаємо як є.
            if val and val != en_val and (stored_en is None or stored_en == en_val):
                return val
        return en_val if en_val != key else default
        
    def t_tank(self, tank_id, default_name):
        """Get tank name translation (future use)"""
        return self.languages.get(self.lang, {}).get("tanks", {}).get(tank_id, default_name)

    def t_map(self, eng):
        """Main function for map name translation and formatting."""
        lmaps = self.languages.get(self.lang, {}).get("maps", {})

        if hasattr(self.app, 'custom_names') and eng in self.app.custom_names:
            return self.app.custom_names[eng]

        # Always check extractor_names for consistent naming with game client (both TACTIC and MAPS modes)
        if hasattr(self.app, 'extractor_names') and self.app.extractor_names:
            # For TACTIC mode, eng is English name like "Karelia"
            # For MAPS mode, eng is internal key like "01_karelia"
            lookup_key = eng
            
            # If eng is not directly in extractor_names, try to find internal key via TECH_MAPS_STAGING
            if eng not in self.app.extractor_names:
                # Build reverse mapping from English to internal key
                if not hasattr(self, '_eng_to_internal'):
                    self._eng_to_internal = {}
                    for internal, english in config.TECH_MAPS_STAGING.items():
                        self._eng_to_internal[english] = internal
                lookup_key = self._eng_to_internal.get(eng, eng)
            
            ext = self.app.extractor_names.get(lookup_key)
            if ext and ext != eng:
                # ext is localized name from map_dictionary.json
                return ext

        if eng in lmaps:
            return lmaps[eng]

        if eng in config.TECH_MAPS_STAGING:
            en = config.TECH_MAPS_STAGING[eng]
            if en in lmaps:
                return lmaps[en]
            return en

        for k, v in lmaps.items():
            if k.lower() == eng.lower():
                return v
                
        for sep in [" - ", "-"]:
            if sep in eng:
                pts = eng.split(sep, 1)
                first = pts[0].strip()
                base = None
                if hasattr(self.app, 'custom_names'):
                    base = self.app.custom_names.get(first)
                if not base:
                    for k, v in lmaps.items():
                        if k.lower() == first.lower():
                            base = v
                            break
                if not base and first in config.TECH_MAPS_STAGING:
                    en = config.TECH_MAPS_STAGING[first]
                    base = lmaps.get(en, en)
                if base:
                    second = pts[1].strip()
                    if second.lower() == "assault": second = self.t_ui("assault", "Assault")
                    elif second.lower() == "encounter": second = self.t_ui("encounter", "Encounter")
                    elif second.lower() == "region": second = self.t_ui("region", "Region")
                    return f"{base} ({second})"
        
        for tech_name, en_name in sorted(config.TECH_MAPS_STAGING.items(), key=lambda x: len(x[0]), reverse=True):
            if eng.startswith(tech_name):
                return lmaps.get(en_name, en_name)

        return eng