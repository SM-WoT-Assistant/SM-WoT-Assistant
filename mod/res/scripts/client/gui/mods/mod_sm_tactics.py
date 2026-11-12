# -*- coding: utf-8 -*-
"""SM WoT Tactics - tactical scheme on the in-game minimap.

Architecture follows the open-source community reference
wotstat/wotstat-positions (Minimap Overlay):

- a Scaleform View (ViewSettings + app.loadView on the battle app) hosts
  the AS3 side (SmTacticsOverlay.swf);
- lifecycle comes from ComponentEvent.COMPONENT_REGISTERED for
  BATTLE_VIEW_ALIASES.MINIMAP - no monkeypatch hooks;
- the AS3 layer attaches INSIDE minimap.entriesContainer, so all drawing
  is in minimap-local pixels and coordinates stay normalized 0..1 (the
  exact format of the desktop app's scheme data) - no screen rect, no
  root anchoring, no z-stack handling.

Data flow (user spec09.10.2026 - schemes are self-sufficient): when the
minimap appears (battle start) the mod resolves the battle map from
arena.arenaType.geometryName and shows exactly one of: 1) the starred
scheme (user's explicit choice); 2) the base scheme (is_base) for THIS
map; 3) a warning that the map has no scheme. Tactic-section schemes are
never shown. selected_scheme.json is NOT read.

Client constraints (live-verified): Python 2.7 (pyc magic 62211);
ModsSettingsAPI is an optional soft-dep; Alt visibility modes use
InputHandler (isAltDown - proven by pruszko and yaya mods).
"""
import os
import sys
import json
import logging
import traceback
import base64

import BigWorld
from gui import InputHandler
from gui.Scaleform.framework import ScopeTemplates, ViewSettings
from gui.Scaleform.framework.entities.View import View
from gui.Scaleform.genConsts.BATTLE_VIEW_ALIASES import BATTLE_VIEW_ALIASES
from gui.app_loader.settings import APP_NAME_SPACE
from gui.Scaleform.framework.managers.loaders import SFViewLoadParams
from gui.shared import events, EVENT_BUS_SCOPE, g_eventBus
from gui.shared.personality import ServicesLocator
from frameworks.wulf import WindowLayer

LOG = logging.getLogger('sm_tactics')
TAG = '[SM Tactics]'

VIEW_ALIAS = 'SM_TACTICS_OVERLAY_VIEW'
SWF_NAME = 'SmTacticsOverlay.swf'
LINKAGE = 'sm.wo-tactics'
# the program's full scheme store# the program's full scheme store (same folder) - read directly so the mod
# works without the app running (07.10.2026)
SAVED_SCHEMES_FILE = os.path.join(
    os.environ.get('APPDATA', ''), 'SM WoT Assistant', 'saved_schemes.json')

# Pre-battle preview: the mod resolves the map PNG itself from the desktop
# app's bundle (extracted_maps/ - see _find_extracted_maps) and pushes it
# over the py->AS3 bridge; no staging files, works without the app running.
APP_BASE_POINTER = os.path.join(
    os.environ.get('APPDATA', ''), 'SM WoT Assistant', 'app_base_path.txt')
PREVIEW_B64_CHUNK = 64 * 1024  # bridge frame size (bytes of the b64 stream)

try:
    # Same import the client itself uses (Avatar.pyc: `from constants import
    # ARENA_PERIOD` at module load). Values from scripts/common/constants.py:699
    # (extracted from scripts.pkg 09.11.2026): IDLE=0 WAITING=1 PREBATTLE=2
    # BATTLE=3 AFTERBATTLE=4. Without it the preview has no reliable
    # battle-start signal - the feature disables itself instead of guessing.
    from constants import ARENA_PERIOD
    _BATTLE_PERIOD = int(ARENA_PERIOD.BATTLE)
except Exception:
    ARENA_PERIOD = None
    _BATTLE_PERIOD = None

DEBUG = False  # calibration closed 05.10.2026: frame is on the grid +/-1px
               # (lattice V16/H17 vs frame 16/17); init/scheme/attach logs stay

MODE_ALWAYS = 0
MODE_SHOW_ON_ALT = 1
MODE_HIDE_ON_ALT = 2
MODE_LABELS = ['Always', 'Show on Alt', 'Hide on Alt']

_g = {
    'view': None,
    'should_register': False,
    'elements': None,
    'scheme_name': None,
    'mode': MODE_ALWAYS,
    'elemScale': 130,  # ModsSettingsAPI slider, percent
    'schemeOpacity': 70,  # ModsSettingsAPI slider, percent (transparency)
    'previewEnabled': True,  # ModsSettingsAPI checkbox (pre-battle preview)
    'previewSize': 60,  # ModsSettingsAPI slider, percent of screen side
    'preview_shown': False,  # preview currently visible (poll bookkeeping)
    'preview_gen': 0,  # period-poll generation (stale ticks self-cancel)
    'preview_send_gen': 0,  # chunk-transfer generation (stale sends cancel)
    'maps_dir': None,  # cached extracted_maps dir (preview image source)
    'alt': False,
    'listeners': False,
    'keys': None,
}


class SmTacticsOverlay(View):
    """Python side of the overlay view; as_* methods forward to the SWF."""

    def _populate(self):
        super(SmTacticsOverlay, self)._populate()
        _push_warn_if_ready()  # battle HUD is ready -> flush pending toast
        _g['view'] = self
        LOG.info('%s view populated (scheme=%r, elements=%s)', TAG,
                 _g['scheme_name'],
                 len(_g['elements']) if _g['elements'] else 0)
        if _g['should_register'] and not _g.get('resolving'):
            self.register_and_push()

    def _destroy(self):
        if _g.get('view') is self:
            _g['view'] = None
        LOG.info('%s view destroyed', TAG)
        super(SmTacticsOverlay, self)._destroy()

    def register_and_push(self):
        elements = _g['elements']
        if not elements:
            LOG.info('%s no scheme - layer not registered', TAG)
            return
        try:
            self.as_setDebug(DEBUG)
            self.as_register()
            status = self.as_setElements(json.dumps(elements))
            self.as_setUserScale(_g['elemScale'] / 100.0)
            self.as_setAlpha(_g['schemeOpacity'] / 100.0)
            LOG.info('%s setElements=%s', TAG, status)
            # Visibility BEFORE diagnostics: a failing debug call must never
            # abort the layer becoming visible (02.10.2026 lesson).
            _apply_visibility()
            self._maybe_show_preview()
            LOG.info('%s attach=%r ping=%r', TAG,
                     self.flashObject.as_attachInfo(),
                     self.flashObject.as_ping())
            LOG.info('%s render-info %s', TAG,
                     self.flashObject.as_getDebugInfo())

            def _recheck():
                v = _g.get('view')
                if v is None:
                    return
                try:
                    LOG.info('%s render-info(+5s) %s', TAG,
                             v.flashObject.as_getDebugInfo())
                except Exception:
                    pass

            BigWorld.callback(5.0, _recheck)
        except Exception:
            LOG.error('%s push failed:\n%s', TAG, traceback.format_exc())

    def as_register(self):
        self.flashObject.as_register()

    def as_unregister(self):
        self.flashObject.as_unregister()

    def as_setElements(self, payload):
        # Returns a status string from the SWF ("ok n=N" / "parseErr: ...")
        # so the python log can see exactly what happened (JSON in the client
        # stopped working after the 2.4.0.2 update - the SWF now parses the
        # payload with its own reader).
        return self.flashObject.as_setElements(payload)

    def as_setVisible(self, on):
        self.flashObject.as_setVisible(bool(on))

    def as_setDebug(self, on):
        self.flashObject.as_setDebug(bool(on))

    def as_setUserScale(self, v):
        self.flashObject.as_setUserScale(v)

    def as_setAlpha(self, v):
        self.flashObject.as_setAlpha(v)

    def as_showWarning(self, text):
        # View base class does NOT auto-forward unknown as_* attributes to
        # flashObject (AttributeError 'SmTacticsOverlay' object has no
        # attribute 'as_showWarning' in game.log 12.10.2026) - every as_*
        # callable from python needs an explicit wrapper like this one.
        self.flashObject.as_showWarning(str(text))

    def as_hideWarning(self):
        self.flashObject.as_hideWarning()

    # Pre-battle preview bridge. View base does NOT auto-forward unknown
    # as_* attributes to flashObject (as_showWarning lesson, 12.10.2026) -
    # every callable needs an explicit wrapper like these.
    def as_previewChunk(self, b64):
        self.flashObject.as_previewChunk(str(b64))

    def as_previewShow(self, scalePct):
        self.flashObject.as_previewShow(int(scalePct))

    def as_previewHide(self):
        self.flashObject.as_previewHide()

    def as_previewStatus(self):
        return str(self.flashObject.as_previewStatus())

    def _log_preview_status(self):
        """1s after preview shown: where AS3 actually put the sprite
        (host class, visibility, position) - makes an in-game test
        conclusive even when the picture is not visible."""
        try:
            LOG.info('%s preview status: %s', TAG, self.as_previewStatus())
        except Exception:
            LOG.warning('%s preview status failed:\n%s', TAG,
                        traceback.format_exc())

    def _maybe_show_preview(self):
        """Pre-battle map preview: resolve this battle's map PNG from the
        app's extracted_maps (mod-side, no staging files) and push it over
        the py->AS3 bridge (chunked base64), centered with the scheme.

        Runs only when: settings enabled, ARENA_PERIOD is known, a PNG
        resolves for THIS battle's geometry and the battle has not started.
        Payload dedup (png,size,geom) + _g['preview_shown'] - a repeated
        register_and_push re-shows without re-transferring."""
        try:
            if not _g.get('previewEnabled', True):
                return
            if _BATTLE_PERIOD is None:
                LOG.info('%s preview: ARENA_PERIOD unavailable -> off', TAG)
                return
            try:
                avatar = BigWorld.player()
            except Exception:
                avatar = None
            arena = getattr(avatar, 'arena', None) if avatar is not None else None
            period = getattr(arena, 'period', None) if arena is not None else None
            if period is not None and int(period) >= _BATTLE_PERIOD:
                return  # battle already running - never show into the battle
            geom, _via = _battle_geometry()
            gameplay = _battle_gameplay()
            png = _preview_png_path(geom, gameplay)
            if not png:
                LOG.info('%s preview: no png geom=%r gameplay=%r -> skip',
                         TAG, geom, gameplay)
                return
            LOG.info('%s preview: geom=%r gameplay=%r png=%s',
                     TAG, geom, gameplay, png)
            size = os.path.getsize(png)
            payload = (png, size, geom)
            with open(png, 'rb') as fh:
                data = fh.read()
            if (getattr(self, '_pv_payload', None) == payload
                    and _g.get('preview_shown')):
                self.as_previewShow(int(_g.get('previewSize', 60)))
                BigWorld.callback(1.0, self._log_preview_status)
                return
            b64 = base64.b64encode(data)
            # frame0 = DECIMAL frame count + '|' + data... - AS3 reads the
            # header with parseInt(..., 10), so a b64-wrapped count ("Nw==")
            # yields NaN and the transfer dies silently (12.11.2026).
            # '|' exists ONLY in the header (base64 alphabet has none), so the
            # AS3 side treats any piece containing '|' as a fresh transfer.
            # n must count pieces of `full` (header included) but the header
            # length depends on n itself -> iterate to the fixpoint (n only
            # grows; header grows <=2 digits while capacity jumps one chunk).
            n = (len(b64) + PREVIEW_B64_CHUNK - 1) // PREVIEW_B64_CHUNK
            while True:
                full = str(n) + '|' + b64
                pieces = (len(full) + PREVIEW_B64_CHUNK - 1) // PREVIEW_B64_CHUNK
                if pieces == n:
                    break
                n = pieces
            self._pv_payload = payload
            self._pv_full = full
            self._pv_idx = 0
            _g['preview_send_gen'] = _g.get('preview_send_gen', 0) + 1
            gen = _g['preview_send_gen']

            def _send(gen=gen):
                if _g.get('preview_send_gen') != gen or _g.get('view') is not self:
                    return
                idx = self._pv_idx
                piece = full[idx * PREVIEW_B64_CHUNK:(idx + 1) * PREVIEW_B64_CHUNK]
                if not piece:
                    return
                try:
                    self.as_previewChunk(piece)
                except Exception:
                    LOG.warning('%s preview chunk failed:\n%s', TAG,
                                traceback.format_exc())
                    return
                self._pv_idx = idx + 1
                if (idx + 1) * PREVIEW_B64_CHUNK < len(full):
                    BigWorld.callback(0.02, _send)
                else:
                    self._pv_full = None
                    try:
                        self.as_previewShow(int(_g.get('previewSize', 60)))
                        _g['preview_shown'] = True
                        _preview_poll_start()
                        LOG.info('%s preview shown png=%s size=%d geom=%r',
                                 TAG, png, size, geom)
                        BigWorld.callback(1.0, self._log_preview_status)
                    except Exception:
                        LOG.warning('%s preview show failed:\n%s', TAG,
                                    traceback.format_exc())

            _send()
        except Exception:
            LOG.warning('%s preview failed:\n%s', TAG, traceback.format_exc())


# ---------------- view framework setup (wotstat pattern) ----------------

def on_app_initialized(event):
    if event.ns != APP_NAME_SPACE.SF_BATTLE:
        return
    LOG.info('%s battle app initialized - loading overlay view', TAG)

    def _load():
        try:
            app = ServicesLocator.appLoader.getApp(event.ns)
            if not app:
                LOG.error('%s battle app not found', TAG)
                return
            app.loadView(SFViewLoadParams(VIEW_ALIAS))
        except Exception:
            LOG.error('%s loadView failed:\n%s', TAG, traceback.format_exc())

    BigWorld.callback(0, _load)


def on_component_registered(event):
    if event.alias != BATTLE_VIEW_ALIASES.MINIMAP:
        return
    # battle start moment: the minimap has just appeared (user spec): the
    # mod must pin the map of THIS battle and pick star -> base -> warn
    _g['should_register'] = True
    _start_battle_resolution()


def on_component_unregistered(event):
    if event.alias != BATTLE_VIEW_ALIASES.MINIMAP:
        return
    _g['should_register'] = False
    _preview_hide()
    view = _g['view']
    if view is not None:
        try:
            view.as_unregister()
        except Exception:
            LOG.warning('%s unregister failed:\n%s', TAG, traceback.format_exc())


def _entities_factory():
    """Scaleform entities factory.

    Client < 2.4.1 (e.g. 2.4.0.2): gui.Scaleform.framework.g_entitiesFactories.
    Client 2.4.1.0: that module attribute was REMOVED (0 occurrences in
    scripts.pkg) - importing it raises ImportError at module import and the
    whole mod dies before init(), so the ModsSettingsAPI menu entry never
    appears. The new access path is dependency.instance(IGuiLoader)
    (helpers.dependency + skeletons.gui.impl.IGuiLoader) -> .entitiesFactory
    (GuiLoader.entitiesFactory property). Same shim as the MIT OpenWG
    openwg_scaleform.get_entities_factory, consumed today by XVM on 2.4.1.0.
    """
    try:
        from gui.Scaleform.framework import g_entitiesFactories
        return g_entitiesFactories
    except ImportError:
        from helpers import dependency
        from skeletons.gui.impl import IGuiLoader
        return dependency.instance(IGuiLoader).entitiesFactory


def _setup_view_framework():
    factory = _entities_factory()
    factory.addSettings(ViewSettings(
        VIEW_ALIAS, SmTacticsOverlay, SWF_NAME,
        WindowLayer.WINDOW, None, ScopeTemplates.GLOBAL_SCOPE))
    g_eventBus.addListener(events.AppLifeCycleEvent.INITIALIZED,
                           on_app_initialized, EVENT_BUS_SCOPE.GLOBAL)
    g_eventBus.addListener(events.ComponentEvent.COMPONENT_REGISTERED,
                           on_component_registered, EVENT_BUS_SCOPE.GLOBAL)
    g_eventBus.addListener(events.ComponentEvent.COMPONENT_UNREGISTERED,
                           on_component_unregistered, EVENT_BUS_SCOPE.GLOBAL)
    _g['listeners'] = True
    LOG.info('%s view registered (alias=%s, swf=%s)', TAG, VIEW_ALIAS, SWF_NAME)


# ---------------- battle resolution (star -> base -> warn) ----------------


def _battle_geometry():
    """Current battle map id; None while the avatar/arena is not ready
    (the avatar usually appears after the minimap registers - retries).
    Access pattern (Avatar.pyc disasm07.10 + live geo 08.10):
    arena.arenaType.geometryName, fallback avatar.geometryName."""
    try:
        avatar = BigWorld.player()
    except Exception:
        avatar = None
    if avatar is None:
        return None, 'player=None'
    g = None
    via = None
    try:
        arena = getattr(avatar, 'arena', None)
        if arena is None:
            from gui.battle_control import avatar_getter
            arena = avatar_getter.getArena(avatar)
        if arena is not None:
            at_obj = getattr(arena, 'arenaType', None)
            if at_obj is None and hasattr(arena, 'getArenaType'):
                try:
                    at_obj = arena.getArenaType()
                except Exception:
                    at_obj = None
            if at_obj is None:
                at_obj = getattr(arena, 'arenaInfo', None)
            if at_obj is not None:
                g = getattr(at_obj, 'geometryName', None)
                if g:
                    via = 'arena.arenaType'
    except Exception:
        via = 'exc'
    if not g:
        try:
            g = getattr(avatar, 'geometryName', None)
            if g:
                via = 'avatar'
        except Exception:
            pass
    return (str(g) if g else None), via


def _map_matches(map_id, geom):
    """'06_ensk' vs 'ensk', full-id geometry vs full map_id (both forms
    seen live08.10)."""
    if not map_id or not geom:
        return False
    return (map_id == geom or map_id.endswith('_' + geom)
            or geom.endswith('_' + map_id))


def _find_extracted_maps():
    """Directory with the app's map PNGs (extracted_maps/), or None.

    Resolution chain (cached after first success):
    1. app_base_path.txt pointer (written by the app at startup - covers
       portable installs and running from source);
    2. HKCU App Paths registry key SM WoT Assistant*.exe (default value =
       full EXE path) -> dirname -> _internal/extracted_maps;
    3. %LOCALAPPDATA%/SM WoT Assistant/_internal/extracted_maps (NSIS
       default InstallDir)."""
    cached = _g.get('maps_dir')
    if cached is not None:
        return cached
    candidates = []
    # 1) pointer file written by the desktop app at startup
    try:
        if os.path.isfile(APP_BASE_POINTER):
            with open(APP_BASE_POINTER, 'r') as fh:
                base = fh.read().strip()
            if base:
                candidates.append(os.path.join(base, 'extracted_maps'))
    except Exception:
        pass
    # 2) registry App Paths (HKCU, no admin needed)
    try:
        import _winreg
        key_path = (r'Software\Microsoft\Windows\CurrentVersion'
                    r'\App Paths')
        with _winreg.OpenKey(_winreg.HKEY_CURRENT_USER, key_path) as root:
            i = 0
            while True:
                try:
                    name = _winreg.EnumKey(root, i)
                except OSError:
                    break
                i += 1
                if not name.lower().startswith('sm wot assistant'):
                    continue
                try:
                    with _winreg.OpenKey(root, name) as sub:
                        exe, _ = _winreg.QueryValueEx(sub, '')
                except OSError:
                    continue
                if exe:
                    candidates.append(os.path.join(
                        os.path.dirname(str(exe).strip('"')),
                        '_internal', 'extracted_maps'))
    except Exception:
        pass
    # 3) NSIS default install dir
    try:
        candidates.append(os.path.join(
            os.environ.get('LOCALAPPDATA', ''),
            'SM WoT Assistant', '_internal', 'extracted_maps'))
    except Exception:
        pass
    for d in candidates:
        try:
            if d and os.path.isdir(d):
                _g['maps_dir'] = d
                LOG.info('%s preview maps dir: %s', TAG, d)
                return d
        except Exception:
            continue
    LOG.warning('%s preview: extracted_maps dir not found', TAG)
    return None


def _battle_gameplay():
    """arena.arenaType.gameplayName for THIS battle ('ctf', 'comp7', ...);
    None when unavailable (the preview then falls back to the geometry
    check). Same access pattern as _battle_geometry (proven live 08.10);
    _ArenaTypeSkeleton carries gameplayName (arena_visitor.getGamePlayName)
    and ARENA_GAMEPLAY_NAMES contains 'comp7' (scripts/common/constants.py)."""
    try:
        avatar = BigWorld.player()
    except Exception:
        return None
    arena = getattr(avatar, 'arena', None) if avatar is not None else None
    if arena is None:
        return None
    at_obj = getattr(arena, 'arenaType', None)
    if at_obj is None:
        return None
    gp = getattr(at_obj, 'gameplayName', None)
    return str(gp) if gp else None


def _preview_png_path(geom, gameplay):
    """Existing extracted_maps PNG for this battle, or None (no preview).

    Mirrors map_renderer.map_png_candidates (single source of truth for
    the editor and the mod): comp7 battles prefer {geom}_comp7.png;
    _comp7_nb geometries probe stripped variants too. Short geometry
    forms ('ensk' vs '06_ensk', both seen live 08.10) fall back to a
    directory suffix scan."""
    base_dir = _find_extracted_maps()
    if not base_dir or not geom:
        return None
    is_comp7 = (gameplay == 'comp7') or ('comp7' in str(geom))
    paths = []
    if is_comp7:
        paths.append(os.path.join(base_dir, '%s_comp7.png' % geom))
    paths.append(os.path.join(base_dir, '%s.png' % geom))
    if geom.endswith('_comp7_nb'):
        stripped = geom[:-len('_comp7_nb')]
        paths.append(os.path.join(base_dir, '%s_comp7.png' % stripped))
        paths.append(os.path.join(base_dir, '%s.png' % stripped))
    for p in paths:
        if os.path.isfile(p):
            return p
    # short-form geometry fallback: '*_{geom}.png' in the directory
    try:
        suffix = '_%s.png' % geom
        suffix_c7 = '_%s_comp7.png' % geom
        plain = None
        for name in os.listdir(base_dir):
            if not name.endswith('.png'):
                continue
            if is_comp7 and name.endswith(suffix_c7):
                return os.path.join(base_dir, name)
            if plain is None and name.endswith(suffix):
                plain = os.path.join(base_dir, name)
        if plain:
            return plain
    except Exception:
        pass
    return None


def _pick_scheme(geom):
    """The scheme shown on the minimap (user spec09.10.2026):
starred FOR THIS MAP -> base (is_base) for this map -> None
(the caller warns). Tactic-section schemes are never shown."""
    all_s = _load_store()
    schemes = [s for s in all_s if s.get('section') != 'tactic']
    # star is PER-MAP too: a scheme must correspond to the battle map
    starred = [s for s in schemes
            if s.get('is_default') and _map_matches(s.get('map_id', ''), geom)]
    if starred:
        return sorted(starred, key=_fresh)[-1], 'star'
    base = [s for s in schemes
            if s.get('is_base') and _map_matches(s.get('map_id', ''), geom)]
    if base:
        return sorted(base, key=_fresh)[-1], 'base'
    # user spec 11.10: a map that HAS schemes must show its OWN freshest
    # scheme (not a warning) - warn only for maps without ANY scheme
    fresh = [x for x in schemes
             if _map_matches(x.get('map_id', ''), geom)]
    if fresh:
        return sorted(fresh, key=_fresh)[-1], 'map-fresh'
    return None, 'none'


def _resolve_attempt(tries_left):
    geom, via = _battle_geometry()
    LOG.info('%s geo: %r via=%s (%d tries left)', TAG, geom, via, tries_left)
    if not geom:
        if tries_left > 0:
            BigWorld.callback(1.0, lambda: _resolve_attempt(tries_left - 1))
        else:
            LOG.info('%s geometry unknown -> warn', TAG)
            _g['resolving'] = False
            _warn_no_scheme_once()
        return
    try:
        pick, how = _pick_scheme(geom)
    except Exception:
        LOG.error('%s pick failed:\n%s', TAG, traceback.format_exc())
        _g['resolving'] = False
        _warn_no_scheme_once()
        return
    _g['resolving'] = False
    if pick is None:
        LOG.info('%s map=%r -> NO SCHEME (warn)', TAG, geom)
        _warn_no_scheme_once()
        return
    _adopt(how, pick)


def _start_battle_resolution():
    _g['warned'] = False
    _g['pending_warn'] = False
    _g['warned_shown'] = False
    _g['resolving'] = True
    # state clear: the PREVIOUS battle's scheme must never leak onto
    # this map (live11.10: stale Mines n=60 pushed on a no-scheme map
    # right after the correct 'NO SCHEME' decision)
    _g['scheme_name'] = None
    _g['elements'] = None
    _preview_hide()
    LOG.info('[SM Tactics] battle state cleared')
    _resolve_attempt(15)


def _adopt(src, pick):
    _g['scheme_name'] = pick.get('scheme_name')
    _g['elements'] = pick.get('elements') or []
    LOG.info('%s fallback -> %s scheme=%r n=%d', TAG, src,
             _g['scheme_name'], len(_g['elements']))
    if _g.get('should_register'):
        view = _g['view']
        if view is not None:
            view.register_and_push()


def _fresh(s):
    return s.get('updated_at') or s.get('saved_at') or ''


def _load_store():
    if not os.path.isfile(SAVED_SCHEMES_FILE):
        return []
    with open(SAVED_SCHEMES_FILE, 'r') as fh:
        db = json.load(fh)
    return [s for s in (db or {}).values()
            if isinstance(s, dict) and not s.get('_separator')
            and (s.get('elements') or [])]


def _warn_no_scheme_once():
    LOG.info('%s WARN-ENTRY warned=%r pend=%r shown=%r', TAG,
             _g.get('warned'), _g.get('pending_warn'),
             _g.get('warned_shown'))
    """Deferred toast: pushed when the battle view is ready.
    A toast fired while the loading screen is up is swallowed by the
    UI (live evidence09.10: resolve at14:55:56, view populated only
    at14:55:58, no toast visible)."""
    if _g.get('warned'):
        return
    _g['warned'] = True
    _g['pending_warn'] = True
    # do NOT push here: at this moment the battle HUD is still loading
    # and the system-messages layer swallows the toast (live09-10.10:
    # push accepted 1s before 'view populated' -> never shown).
    BigWorld.callback(6.0, _push_warn_if_ready)  # safety retry

def _push_warn_if_ready():
    if not _g.get("pending_warn") or _g.get("warned_shown"):
        return
    view = _g.get("view")
    if view is None:
        LOG.info("[SM Tactics] warning deferred: view not ready")
        return
    _g["pending_warn"] = False
    _g["warned_shown"] = True
    LOG.warning("[SM Tactics] NO SCHEME for this battle -> overlay warning")
    try:
        view.as_showWarning("No scheme for this map/mode")
        LOG.info("[SM Tactics] warning shown on overlay")
    except Exception:
        LOG.warning("[SM Tactics] warning failed:\n%s" % traceback.format_exc())


# ---------------- visibility (Alt modes) ----------------

class _KeyState(object):
    """Alt tracking via InputHandler events (isAltDown pattern)."""

    def __init__(self):
        self.alt = False
        InputHandler.g_instance.onKeyDown += self._on_key_down
        InputHandler.g_instance.onKeyUp += self._on_key_up

    def _on_key_down(self, event):
        try:
            self.alt = bool(event.isAltDown())
            _g['alt'] = self.alt
            _apply_visibility()
        except Exception:
            pass

    def _on_key_up(self, event):
        try:
            self.alt = bool(event.isAltDown())
            _g['alt'] = self.alt
            _apply_visibility()
        except Exception:
            pass

    def close(self):
        try:
            InputHandler.g_instance.onKeyDown -= self._on_key_down
            InputHandler.g_instance.onKeyUp -= self._on_key_up
        except Exception:
            pass


def _apply_visibility():
    view = _g['view']
    if view is None:
        return
    mode = _g['mode']
    alt = _g['alt']
    if mode == MODE_SHOW_ON_ALT:
        on = alt
    elif mode == MODE_HIDE_ON_ALT:
        on = not alt
    else:
        on = True
    try:
        view.as_setVisible(on)
    except Exception:
        LOG.warning('%s setVisible failed:\n%s', TAG, traceback.format_exc())


# ---------------- pre-battle preview (hide bookkeeping) ----------------


def _preview_hide():
    """Hide the pre-battle preview and stop its period poll.

    Stale poll ticks self-cancel via preview_gen, so calling this twice or
    from several places is safe."""
    _g['preview_gen'] = _g.get('preview_gen', 0) + 1
    if not _g.get('preview_shown'):
        return
    _g['preview_shown'] = False
    view = _g.get('view')
    if view is not None:
        try:
            view.as_previewHide()
        except Exception:
            LOG.warning('%s preview hide failed:\n%s', TAG,
                        traceback.format_exc())


def _preview_poll_start():
    """1s poll: hide the preview as soon as arena.period reaches BATTLE
    (ARENA_PERIOD.BATTLE - the only reliable battle-start signal)."""
    _g['preview_gen'] = _g.get('preview_gen', 0) + 1
    gen = _g['preview_gen']

    def _tick():
        if _g.get('preview_gen') != gen or not _g.get('preview_shown'):
            return
        try:
            avatar = BigWorld.player()
        except Exception:
            avatar = None
        arena = getattr(avatar, 'arena', None) if avatar is not None else None
        period = getattr(arena, 'period', None) if arena is not None else None
        if period is not None and _BATTLE_PERIOD is not None \
                and int(period) >= _BATTLE_PERIOD:
            LOG.info('%s preview: period=%s -> hide', TAG, period)
            _preview_hide()
            return
        BigWorld.callback(1.0, _tick)

    BigWorld.callback(1.0, _tick)


# ---------------- settings (ModsSettingsAPI soft-dep) ----------------

def _settings_template(templates):
    return {
        'modDisplayName': 'SM WoT Assistant: scheme on minimap',
        'enabled': True,
        'column1': [
            templates.createDropdown(
                'When to show the scheme', 'displayMode', list(MODE_LABELS),
                MODE_ALWAYS,
                tooltip=('{HEADER}Scheme visibility{/HEADER}{BODY}'
                         'Always - the scheme is always drawn on the minimap. '
                         'Show on Alt - appears while Alt is held. '
                         'Hide on Alt - hides while Alt is held.{/BODY}'),
                width=200),
            templates.createSlider(
                'Element size', 'elemScale', 130, 50, 200, 5,
                tooltip=('{HEADER}Scheme element size{/HEADER}{BODY}'
                         'Uniform size factor for all scheme elements'
                         ' on the minimap: 50%..200%, step 5. Positions stay unchanged.{/BODY}'),
                width=200),
            templates.createSlider(
                'Scheme opacity', 'schemeOpacity', 70, 0, 100, 5,
                tooltip=('{HEADER}Scheme opacity{/HEADER}{BODY}'
                         'Opacity of the scheme on the minimap: 100% - fully'
                         ' opaque, 0% - invisible. Default: 70%.{/BODY}'),
                width=200),
            templates.createCheckbox(
                'Show map with scheme before battle', 'previewEnabled', True,
                tooltip=('{HEADER}Pre-battle preview{/HEADER}{BODY}'
                         'Shows the battle map image with the chosen scheme'
                         ' centered on screen once the battle map is'
                         ' detected, until the battle starts.{/BODY}')),
            templates.createSlider(
                'Preview size', 'previewSize', 60, 30, 100, 5,
                tooltip=('{HEADER}Preview size{/HEADER}{BODY}'
                         'Screen side percentage for the pre-battle map'
                         ' preview: 30%..100%, step 5. Default: 60%.{/BODY}'),
                width=200),
        ],
    }


def _on_settings_changed(linkage, new_settings):
    if linkage != LINKAGE:
        return
    try:
        _g['mode'] = int(new_settings.get('displayMode', MODE_ALWAYS))
        _g['elemScale'] = int(new_settings.get('elemScale', 130))
        _g['schemeOpacity'] = int(new_settings.get('schemeOpacity', 70))
        _g['previewEnabled'] = bool(new_settings.get('previewEnabled', True))
        _g['previewSize'] = int(new_settings.get('previewSize', 60))
        if not _g['previewEnabled']:
            _preview_hide()
        _apply_visibility()
        view = _g.get('view')
        if view is not None:
            view.as_setUserScale(_g['elemScale'] / 100.0)   # live apply
            view.as_setAlpha(_g['schemeOpacity'] / 100.0)   # live apply
        LOG.info('%s settings: mode=%d elemScale=%d%% opacity=%d%%', TAG,
                 _g['mode'], _g['elemScale'], _g['schemeOpacity'])
    except Exception:
        LOG.warning('%s settings change:\n%s', TAG, traceback.format_exc())


def _on_settings_button(linkage, var_name, value):
    pass


def _load_settings():
    try:
        from gui.modsSettingsApi import g_modsSettingsApi, templates
    except Exception:
        LOG.info('%s ModsSettingsAPI unavailable - default mode: Always', TAG)
        return
    try:
        template = _settings_template(templates)
        # Always re-register the template (standard ModsSettingsAPI pattern):
        # setModTemplate updates the cached template in the API state file
        # (modDisplayName etc.) and merges saved user settings via
        # compareTemplates. The old if-saved branch never re-registered, so
        # the hangar kept showing the stale first-registration name.
        st = g_modsSettingsApi.setModTemplate(
            LINKAGE, template, _on_settings_changed, _on_settings_button)
        _g['mode'] = int(st.get('displayMode', MODE_ALWAYS))
        _g['elemScale'] = int(st.get('elemScale', 130))
        _g['schemeOpacity'] = int(st.get('schemeOpacity', 70))
        _g['previewEnabled'] = bool(st.get('previewEnabled', True))
        _g['previewSize'] = int(st.get('previewSize', 60))
        LOG.info('%s settings registered (mode=%d elemScale=%d%% opacity=%d%%'
                 ' preview=%r size=%d%%)', TAG,
                 _g['mode'], _g['elemScale'], _g['schemeOpacity'],
                 _g['previewEnabled'], _g['previewSize'])
    except Exception:
        LOG.warning('%s settings registration:\n%s', TAG, traceback.format_exc())


# ---------------- entry points ----------------

def init():
    try:
        LOG.info('%s init (python %s)', TAG, sys.version.split()[0])
        _load_settings()
        _g['keys'] = _KeyState()
        _setup_view_framework()
        LOG.info('%s ready', TAG)
    except Exception:
        LOG.error('%s init failed:\n%s', TAG, traceback.format_exc())


def fini():
    try:
        if _g['listeners']:
            g_eventBus.removeListener(events.AppLifeCycleEvent.INITIALIZED,
                                      on_app_initialized, EVENT_BUS_SCOPE.GLOBAL)
            g_eventBus.removeListener(events.ComponentEvent.COMPONENT_REGISTERED,
                                      on_component_registered, EVENT_BUS_SCOPE.GLOBAL)
            g_eventBus.removeListener(events.ComponentEvent.COMPONENT_UNREGISTERED,
                                      on_component_unregistered, EVENT_BUS_SCOPE.GLOBAL)
            _g['listeners'] = False
        if _g['keys'] is not None:
            _g['keys'].close()
            _g['keys'] = None
        view = _g['view']
        if view is not None:
            try:
                view.as_unregister()
            except Exception:
                pass
            _g['view'] = None
        LOG.info('%s fini', TAG)
    except Exception:
        LOG.error('%s fini failed:\n%s', TAG, traceback.format_exc())
