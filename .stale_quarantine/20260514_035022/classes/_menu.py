#!/usr/bin/env python3
from __future__ import annotations
from ._exception_recording import recordException
from ._fallbacks import EMPTY_STRING, warnRuntime


class Menu:
    """Application menu bar.

    Each menu item is registered as a Phase with group='menu' on the app's
    StartupCoordinator (if present). Clicking an item fires the phase's
    onClick handler, then onSelect, then the action callback — giving the
    lifecycle system full observability over every menu interaction.
    """

    def __init__(self, app):
        self.app = app
        self.menus = {}
        self.actions = {}
        self.phases = {}       # key -> Phase
        self.modelGroups = []
        self._modelChoiceActions = {}
        try:
            from PySide6.QtWidgets import QMenuBar
            self.bar = QMenuBar(getattr(app, 'mainWindow', None))
        except Exception as e:
            recordException('classes/_menu.py:init-bar', e)
            from ._fallbacks import FallbackObject
            self.bar = FallbackObject()
            return
        self._build()

    # ------------------------------------------------------------------
    # Public helpers
    # ------------------------------------------------------------------

    def refreshModelChoiceChecks(self):
        try:
            app = self.app
            for providerKey, actions in list(getattr(self, '_modelChoiceActions', {}) or {}).items():
                current = EMPTY_STRING
                try:
                    current = str(getattr(app, 'activeModelChoice', lambda _p: EMPTY_STRING)(providerKey) or EMPTY_STRING).strip()
                except Exception:
                    current = EMPTY_STRING
                for api, action in list(actions or []):
                    try:
                        action.setCheckable(True)
                        action.setChecked(str(api or EMPTY_STRING).strip() == current)
                    except Exception:
                        pass
        except Exception as e:
            recordException('classes/_menu.py:refreshModelChoiceChecks', e)


    def addAction(self, menu, key: str, text: str, callback=None, shortcut=None,
                  onClick=None, onSelect=None):
        """Add a Qt action and register a lifecycle Phase for it.

        onClick(phase, action)  — fires before the callback
        onSelect(phase, action) — fires after the callback completes
        """
        action = None
        try:
            from PySide6.QtGui import QAction
            action = QAction(str(text or key), self.bar)
            if shortcut is not None:
                action.setShortcut(shortcut)
            menu.addAction(action)
        except Exception as e:
            recordException('classes/_menu.py:addAction', e)
            from ._fallbacks import FallbackObject
            action = FallbackObject()

        self.actions[key] = action

        phase = self._registerMenuPhase(key, text, callback,
                                        onClick=onClick, onSelect=onSelect)
        if phase is not None:
            self.phases[key] = phase

        # Wire the Qt signal through the phase dispatch path
        try:
            action.triggered.connect(
                _make_phase_trigger(phase, callback, action)
            )
        except Exception as e:
            recordException('classes/_menu.py:connect', e)

        return action

    def disable(self, key):
        try:
            self.actions[key].setEnabled(False)
        except Exception:
            pass

    def enable(self, key):
        try:
            self.actions[key].setEnabled(True)
        except Exception:
            pass

    def toHTML(self):
        return '<ul></ul>'

    # ------------------------------------------------------------------
    # Phase registration
    # ------------------------------------------------------------------

    def _registerMenuPhase(self, key: str, label: str, callback,
                           onClick=None, onSelect=None):
        """Register key as a Phase(group='menu') on the app's coordinator."""
        try:
            from ._phase import Phase
            phase = Phase(
                key=f'menu-action-{key}',
                callback=callback,
                label=str(label or key),
                group='menu',
                groups=['menu'],
                canRunHeadless=False,
                includesQT=True,
                required=False,
                ttl_seconds=30.0,
                timeout_seconds=30.0,
                onClick=onClick,
                onSelect=onSelect,
            )
            coordinator = getattr(self.app, 'startupCoordinator', None)
            if coordinator is not None and hasattr(coordinator, 'phaseDefinitions'):
                phaseKey = phase.key
                if phaseKey in coordinator.phaseIndexByKey:
                    coordinator.phaseDefinitions[coordinator.phaseIndexByKey[phaseKey]] = phase
                else:
                    coordinator.phaseIndexByKey[phaseKey] = len(coordinator.phaseDefinitions)
                    coordinator.phaseDefinitions.append(phase)
            return phase
        except Exception as e:
            recordException('classes/_menu.py:_registerMenuPhase', e)
            return None

    # ------------------------------------------------------------------
    # Internal build
    # ------------------------------------------------------------------

    def _addMenu(self, title: str, key: str):
        try:
            m = self.bar.addMenu(title)
            self.menus[key] = m
            return m
        except Exception as e:
            recordException('classes/_menu.py:_addMenu', e)
            from ._fallbacks import FallbackObject
            obj = FallbackObject()
            self.menus[key] = obj
            return obj

    def _build(self):
        self._azureDeploymentCache: list = []
        self._azureDeploymentFetched: bool = False
        self._ollamaModelCache: list = []
        self._ollamaModelFetched: bool = False
        for builder in (
            self._buildFileMenu,
            self._buildViewMenu,
            self._buildProvidersMenu,
            self._buildSettingsMenu,
            self._buildHelpMenu,
        ):
            try:
                builder()
            except Exception as e:
                warnRuntime(f'Menu.{builder.__name__}', e)
        # Kick off remote model fetches in the background immediately
        self._startAzureDeploymentFetch()
        self._startOllamaModelFetch()

    def _buildFileMenu(self):
        app = self.app
        m = self._addMenu('&File', 'file')
        self.addAction(m, 'new_prompt', '&New Prompt\tCtrl+N',
                       callback=lambda: _call(app, 'clearAndFocus'),
                       shortcut='Ctrl+N',
                       onClick=_log_click('new_prompt'),
                       onSelect=_log_select('new_prompt'))
        m.addSeparator()
        self.addAction(m, 'save_screenshot', 'Save &Screenshot',
                       callback=lambda: _call(app, 'saveCutiePieScreenshot'),
                       onClick=_log_click('save_screenshot'),
                       onSelect=_log_select('save_screenshot'))
        m.addSeparator()
        self.addAction(m, 'quit', '&Quit\tCtrl+Q',
                       callback=lambda: _call(app, 'quit'),
                       shortcut='Ctrl+Q',
                       onClick=_log_click('quit'),
                       onSelect=_log_select('quit'))

    def _buildViewMenu(self):
        app = self.app
        m = self._addMenu('&View', 'view')
        self.addAction(m, 'theme', '&Theme…',
                       callback=lambda: _call(app, 'openTheme'),
                       onClick=_log_click('theme'),
                       onSelect=_log_select('theme'))
        m.addSeparator()
        providers = list(getattr(app, 'providerMenuItems', lambda: [])() or [])
        for providerKey, label, enumValue in providers:
            action_key = f'show_col_{providerKey}'
            self.addAction(m, action_key, f'Show {label} Column',
                           callback=_make_toggle_callback(app, enumValue),
                           onClick=_log_click(action_key),
                           onSelect=_log_select(action_key))
            try:
                self.actions[action_key].setCheckable(True)
            except Exception:
                pass
            model = _modelByEnum(app, enumValue)
            if model is not None:
                try:
                    model.columnVisibleAction = self.actions[action_key]
                    model.visibleAction = self.actions[action_key]
                    model.showAction = self.actions[action_key]
                except Exception:
                    pass
        if providers:
            m.addSeparator()
        self.addAction(m, 'reset_layout', 'Reset &Layout',
                       callback=lambda: _call(app, 'resetSplit'),
                       onClick=_log_click('reset_layout'),
                       onSelect=_log_select('reset_layout'))

    def _buildProvidersMenu(self):
        app = self.app
        m = self._addMenu('&Providers', 'providers')
        providers = list(getattr(app, 'providerMenuItems', lambda: [])() or [])
        for providerKey, label, enumValue in providers:
            try:
                sub = m.addMenu(label)
            except Exception:
                continue
            self.menus[f'provider_{providerKey}'] = sub

            enable_key = f'enable_{providerKey}'
            disable_key = f'disable_{providerKey}'
            self.addAction(sub, enable_key, 'Enable',
                           callback=_make_set_enabled_callback(app, enumValue, True),
                           onClick=_log_click(enable_key),
                           onSelect=_log_select(enable_key))
            self.addAction(sub, disable_key, 'Disable',
                           callback=_make_set_enabled_callback(app, enumValue, False),
                           onClick=_log_click(disable_key),
                           onSelect=_log_select(disable_key))
            try:
                self.actions[enable_key].setCheckable(True)
                self.actions[disable_key].setCheckable(True)
            except Exception:
                pass
            sub.addSeparator()

            try:
                model_sub = sub.addMenu('Select Model')
            except Exception:
                model_sub = None
            if model_sub is not None:
                if str(providerKey).lower() in ('azure', 'azureopenai', 'azure_openai'):
                    self._buildAzureModelSubMenu(model_sub)
                elif str(providerKey).lower() == 'ollama':
                    self._buildOllamaModelSubMenu(model_sub)
                else:
                    self._buildModelSubMenu(model_sub, providerKey)
            sub.addSeparator()

            apikeys_key = f'apikeys_{providerKey}'
            self.addAction(sub, apikeys_key, 'API Keys…',
                           callback=_make_open_apikeys_callback(app, providerKey),
                           onClick=_log_click(apikeys_key),
                           onSelect=_log_select(apikeys_key))

            model = _modelByEnum(app, enumValue)
            if model is not None:
                try:
                    model.enableAction = self.actions[enable_key]
                    model.disableAction = self.actions[disable_key]
                    model.disabledAction = self.actions[disable_key]
                except Exception:
                    pass

            self.modelGroups.append((providerKey, enumValue))

    def _buildModelSubMenu(self, parent_menu, providerKey: str):
        app = self.app
        try:
            from classes._db import Db
            rows = list(Db.dbLoadModelsAsTuples(providerKey) or [])
        except Exception:
            rows = []
        for label, api, _isDefault in rows:
            display = str(label or api or EMPTY_STRING).strip() or str(api or EMPTY_STRING).strip()
            if not display:
                continue
            key = f'model_{providerKey}_{api}'
            self.addAction(parent_menu, key, display,
                           callback=_make_set_model_callback(app, providerKey, api),
                           onClick=_log_click(key),
                           onSelect=_log_select(key))
            try:
                action = self.actions[key]
                action.setCheckable(True)
                current = str(getattr(app, 'activeModelChoice', lambda _p: EMPTY_STRING)(providerKey) or EMPTY_STRING).strip()
                action.setChecked(str(api or EMPTY_STRING).strip() == current)
                self._modelChoiceActions.setdefault(str(providerKey).lower(), []).append((str(api or EMPTY_STRING).strip(), action))
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Azure deployment fetch — runs once at startup, cached for menu use
    # ------------------------------------------------------------------

    def _startAzureDeploymentFetch(self):
        """Kick off a background fetch of Azure deployments. Called once at build time."""
        try:
            fetcher = AzureDeploymentFetcher(self.app)
            fetcher.connectFetched(self._onAzureDeploymentsCached)
            fetcher.connectError(self._onAzureDeploymentsFetchFailed)
            fetcher.start()  # phase-owned-worker-ok: fetcher.start internally creates/registers a Phase-owned Process
            self._azureFetcher = fetcher
        except Exception as e:
            recordException('classes/_menu.py:_startAzureDeploymentFetch', e)

    def _onAzureDeploymentsCached(self, rows):
        """Store fetched deployments and repopulate the submenu if it exists."""
        self._azureDeploymentCache = list(rows or [])
        self._azureDeploymentFetched = True
        try:
            setattr(self.app, 'azureDeploymentCache', list(self._azureDeploymentCache))
            setattr(self.app, 'azureDeploymentFetched', True)
            setattr(self.app, 'azureDeploymentFetchError', EMPTY_STRING)
        except Exception:
            pass
        import sys
        _names = ','.join(str((row or {}).get('name', '') or '') for row in self._azureDeploymentCache)
        print(f'[TRACE:azure-deployments] cached count={len(self._azureDeploymentCache)} names={_names}', file=sys.stderr, flush=True)
        menu = getattr(self, '_azureModelMenu', None)
        if menu is not None:
            self._populateAzureModelSubMenu(menu)
        try:
            getattr(self.app, 'refreshChatModelAvailability', lambda: None)()
            getattr(self.app, 'refreshModelMenuChecks', lambda: None)()
        except Exception:
            pass

    def _onAzureDeploymentsFetchFailed(self, msg):
        self._azureDeploymentFetched = True
        try:
            setattr(self.app, 'azureDeploymentCache', [])
            setattr(self.app, 'azureDeploymentFetched', True)
            setattr(self.app, 'azureDeploymentFetchError', str(msg or EMPTY_STRING))
        except Exception:
            pass
        import sys
        print(f'[WARN:azure-deployments] fetch failed: {msg}', file=sys.stderr, flush=True)
        menu = getattr(self, '_azureModelMenu', None)
        if menu is not None:
            try:
                menu.clear()
                from PySide6.QtGui import QAction as _QA
                err = _QA(f'Could not load deployments: {msg}', menu)
                err.setEnabled(False)
                menu.addAction(err)
            except Exception:
                pass

    def _buildAzureModelSubMenu(self, parent_menu):
        self._azureModelMenu = parent_menu
        # Wire aboutToShow so the menu always reflects the latest cache
        try:
            parent_menu.aboutToShow.connect(lambda: self._populateAzureModelSubMenu(parent_menu))
        except Exception as e:
            recordException('classes/_menu.py:_buildAzureModelSubMenu', e)

    def _populateAzureModelSubMenu(self, menu):
        """Fill the submenu instantly from cache. Never blocks."""
        try:
            menu.clear()
            from PySide6.QtGui import QAction as _QA
            app = self.app

            if not self._azureDeploymentFetched:
                placeholder = _QA('Loading deployments…', menu)
                placeholder.setEnabled(False)
                menu.addAction(placeholder)
                return

            rows = list(self._azureDeploymentCache or [])
            if not rows:
                empty = _QA('(no deployments found)', menu)
                empty.setEnabled(False)
                menu.addAction(empty)
                # Offer a retry
                retry = _QA('↺ Retry', menu)
                retry.triggered.connect(self._retryAzureDeploymentFetch)
                menu.addAction(retry)
                return

            current = EMPTY_STRING
            try:
                settings = getattr(app, 'settings', None)
                if settings is not None:
                    current = str(settings.get('azure_openai_deployment', EMPTY_STRING) or settings.get('azure_deployment_name', EMPTY_STRING) or settings.get('azure_model_choice', EMPTY_STRING) or EMPTY_STRING).strip()
            except Exception:
                pass

            for row in rows:
                name = str(row.get('name', '') or '').strip()
                model_id = str(row.get('model', '') or name).strip()
                if not name:
                    continue
                label = f'{name}  [{model_id}]' if model_id and model_id != name else name
                key = f'azure_deploy_{name}'
                action = self.addAction(menu, key, label,
                                        callback=_make_save_azure_deployment_callback(app, name),
                                        onClick=_log_click(key),
                                        onSelect=_log_select(key))
                try:
                    action.setCheckable(True)
                    action.setChecked(name == current)
                    self._modelChoiceActions.setdefault('azure', []).append((name, action))
                except Exception:
                    pass

            menu.addSeparator()
            refresh = _QA('↺ Refresh', menu)
            refresh.triggered.connect(self._retryAzureDeploymentFetch)
            menu.addAction(refresh)
        except Exception as e:
            recordException('classes/_menu.py:_populateAzureModelSubMenu', e)

    def _retryAzureDeploymentFetch(self):
        self._azureDeploymentFetched = False
        self._azureDeploymentCache = []
        try:
            setattr(self.app, 'azureDeploymentCache', [])
            setattr(self.app, 'azureDeploymentFetched', False)
            setattr(self.app, 'azureDeploymentFetchError', EMPTY_STRING)
        except Exception:
            pass
        self._startAzureDeploymentFetch()

    # ------------------------------------------------------------------
    # Ollama model fetch — runs once at startup, cached for menu use
    # ------------------------------------------------------------------

    def _startOllamaModelFetch(self):
        try:
            fetcher = OllamaModelFetcher(self.app)
            fetcher.connectFetched(self._onOllamaModelsCached)
            fetcher.connectError(self._onOllamaModelsFetchFailed)
            fetcher.start()  # phase-owned-worker-ok: fetcher.start internally creates/registers a Phase-owned Process
            self._ollamaFetcher = fetcher
        except Exception as e:
            recordException('classes/_menu.py:_startOllamaModelFetch', e)

    def _onOllamaModelsCached(self, models):
        self._ollamaModelCache = list(models or [])
        self._ollamaModelFetched = True
        import sys
        print(f'[TRACE:ollama-models] cached count={len(self._ollamaModelCache)}', file=sys.stderr, flush=True)
        menu = getattr(self, '_ollamaModelMenu', None)
        if menu is not None:
            self._populateOllamaModelSubMenu(menu)

    def _onOllamaModelsFetchFailed(self, msg):
        self._ollamaModelFetched = True
        import sys
        print(f'[WARN:ollama-models] fetch failed: {msg}', file=sys.stderr, flush=True)
        menu = getattr(self, '_ollamaModelMenu', None)
        if menu is not None:
            try:
                menu.clear()
                from PySide6.QtGui import QAction as _QA
                err = _QA(f'Could not reach Ollama: {msg}', menu)
                err.setEnabled(False)
                menu.addAction(err)
                retry = _QA('↺ Retry', menu)
                retry.triggered.connect(self._retryOllamaModelFetch)
                menu.addAction(retry)
            except Exception:
                pass

    def _buildOllamaModelSubMenu(self, parent_menu):
        self._ollamaModelMenu = parent_menu
        try:
            parent_menu.aboutToShow.connect(lambda: self._populateOllamaModelSubMenu(parent_menu))
        except Exception as e:
            recordException('classes/_menu.py:_buildOllamaModelSubMenu', e)

    def _populateOllamaModelSubMenu(self, menu):
        try:
            menu.clear()
            from PySide6.QtGui import QAction as _QA
            app = self.app

            if not self._ollamaModelFetched:
                placeholder = _QA('Loading models…', menu)
                placeholder.setEnabled(False)
                menu.addAction(placeholder)
                return

            models = list(self._ollamaModelCache or [])
            if not models:
                empty = _QA('(no models found — is Ollama running?)', menu)
                empty.setEnabled(False)
                menu.addAction(empty)
                retry = _QA('↺ Retry', menu)
                retry.triggered.connect(self._retryOllamaModelFetch)
                menu.addAction(retry)
                return

            current = EMPTY_STRING
            try:
                settings = getattr(app, 'settings', None)
                if settings is not None:
                    current = str(settings.get('ollama_model_choice', EMPTY_STRING) or EMPTY_STRING).strip()
            except Exception:
                pass

            for name in models:
                key = f'ollama_model_{name}'
                action = self.addAction(menu, key, name,
                                        callback=_make_set_ollama_model_callback(app, name),
                                        onClick=_log_click(key),
                                        onSelect=_log_select(key))
                try:
                    action.setCheckable(True)
                    action.setChecked(name == current)
                    self._modelChoiceActions.setdefault('azure', []).append((name, action))
                except Exception:
                    pass

            menu.addSeparator()
            refresh = _QA('↺ Refresh', menu)
            refresh.triggered.connect(self._retryOllamaModelFetch)
            menu.addAction(refresh)
        except Exception as e:
            recordException('classes/_menu.py:_populateOllamaModelSubMenu', e)

    def _retryOllamaModelFetch(self):
        self._ollamaModelFetched = False
        self._ollamaModelCache = []
        self._startOllamaModelFetch()

    def _buildSettingsMenu(self):
        app = self.app
        m = self._addMenu('&Settings', 'settings')
        self.addAction(m, 'preferences', '&Preferences…\tCtrl+,',
                       callback=lambda: _call(app, 'openSettings'),
                       shortcut='Ctrl+,',
                       onClick=_log_click('preferences'),
                       onSelect=_log_select('preferences'))
        self.addAction(m, 'users', '&Users…',
                       callback=lambda: _call(app, 'openUsers'),
                       onClick=_log_click('users'),
                       onSelect=_log_select('users'))
        self.addAction(m, 'database', '&Database…',
                       callback=lambda: _call(app, 'openConnectionSettings'),
                       onClick=_log_click('database'),
                       onSelect=_log_select('database'))
        m.addSeparator()
        self.addAction(m, 'prompt_macros', 'Prompt &Macros…',
                       callback=lambda: _call(app, 'openPromptMacros'),
                       onClick=_log_click('prompt_macros'),
                       onSelect=_log_select('prompt_macros'))
        self.addAction(m, 'updates', 'Check for &Updates',
                       callback=lambda: _call(app, 'openUpdates'),
                       onClick=_log_click('updates'),
                       onSelect=_log_select('updates'))

    def _buildHelpMenu(self):
        app = self.app
        m = self._addMenu('&Help', 'help')
        self.addAction(m, 'help_center', '&Help Center\tF1',
                       callback=lambda: _call(app, 'showHelpCenter'),
                       onClick=_log_click('help_center'),
                       onSelect=_log_select('help_center'))
        self.addAction(m, 'api_docs', 'Developer &Reference',
                       callback=lambda: _call(app, 'showApiDocumentation'),
                       onClick=_log_click('api_docs'),
                       onSelect=_log_select('api_docs'))
        m.addSeparator()
        self.addAction(m, 'about', '&About CutiePie',
                       callback=lambda: _call(app, '_showAbout'),
                       onClick=_log_click('about'),
                       onSelect=_log_select('about'))


# ------------------------------------------------------------------
# Phase trigger — fires onClick, callback, then onSelect
# ------------------------------------------------------------------

def _make_phase_trigger(phase, callback, action):
    """Return a zero-arg callable that dispatches through the phase's hooks."""
    def _trigger(_checked=False):
        try:
            if phase is not None:
                onClick = getattr(phase, 'onClick', None)
                if callable(onClick):
                    try:
                        onClick(phase, action)
                    except Exception as e:
                        warnRuntime('Menu.phase.onClick', e)
        except Exception:
            pass
        try:
            if callable(callback):
                callback()
        except Exception as e:
            warnRuntime('Menu.phase.callback', e)
        try:
            if phase is not None:
                onSelect = getattr(phase, 'onSelect', None)
                if callable(onSelect):
                    try:
                        onSelect(phase, action)
                    except Exception as e:
                        warnRuntime('Menu.phase.onSelect', e)
        except Exception:
            pass
    return _trigger


# ------------------------------------------------------------------
# Default onClick / onSelect factories (lifecycle trace logging)
# ------------------------------------------------------------------

def _log_click(key: str):
    def _handler(phase, action):
        try:
            import sys
            label = getattr(phase, 'label', key)
            print(f'[TRACE:menu-click] key={key!r} label={label!r}', flush=True, file=sys.stderr)
        except Exception:
            pass
    return _handler


def _log_select(key: str):
    def _handler(phase, action):
        try:
            import sys
            label = getattr(phase, 'label', key)
            print(f'[TRACE:menu-select] key={key!r} label={label!r}', flush=True, file=sys.stderr)
        except Exception:
            pass
    return _handler


# ------------------------------------------------------------------
# Action callback helpers
# ------------------------------------------------------------------

def _call(app, method_name, *args, **kwargs):
    fn = getattr(app, method_name, None)
    if callable(fn):
        try:
            fn(*args, **kwargs)
        except Exception as e:
            warnRuntime(f'Menu._call.{method_name}', e)


def _modelByEnum(app, enumValue: int):
    try:
        models = list(getattr(app, 'models', None) or [])
        for m in models:
            if int(getattr(m, 'enumValue', getattr(m, 'enum_value', -1)) or -1) == int(enumValue):
                return m
        idx = int(enumValue) - 1
        if 0 <= idx < len(models):
            return models[idx]
    except Exception:
        pass
    return None


def _make_toggle_callback(app, enumValue: int):
    def _cb():
        try:
            model = _modelByEnum(app, enumValue)
            if model is not None:
                currently_visible = bool(getattr(model, 'isColumnVisible', lambda: True)())
                _call(app, 'setModelColumnVisible', int(enumValue), not currently_visible)
        except Exception as e:
            warnRuntime('Menu.toggle_column', e)
    return _cb


def _make_set_enabled_callback(app, enumValue: int, enabled: bool):
    def _cb():
        try:
            model = _modelByEnum(app, enumValue)
            if model is None:
                return
            fn = getattr(model, 'setConfiguredEnabled', None)
            if callable(fn):
                fn(enabled)
            if enabled:
                fn2 = getattr(model, 'setTemporaryDisabled', None)
                if callable(fn2):
                    fn2(False)
            fn_refresh = getattr(model, 'refreshDisabledState', None)
            if callable(fn_refresh):
                fn_refresh()
            _call(app, 'refreshModelMenuChecks')
        except Exception as e:
            warnRuntime('Menu.set_enabled', e)
    return _cb


def _make_set_model_callback(app, providerKey: str, api: str):
    def _cb():
        fn = getattr(app, 'setProviderModel', None)
        if callable(fn):
            try:
                fn(providerKey, api)
            except Exception as e:
                warnRuntime('Menu.set_model', e)
    return _cb


def _make_open_apikeys_callback(app, providerKey: str):
    def _cb():
        fn = getattr(app, 'openSettings', None)
        if callable(fn):
            try:
                fn(section='api_keys', provider=providerKey)
            except Exception as e:
                warnRuntime('Menu.open_apikeys', e)
    return _cb


def _make_save_azure_deployment_callback(app, deployment_name: str):
    def _cb():
        try:
            settings = getattr(app, 'settings', None)
            if settings is not None:
                settings.set('azure_openai_deployment', deployment_name)
                settings.set('azure_deployment_name', deployment_name)
                settings.set('azure_model_choice', deployment_name)
            fn = getattr(app, 'setProviderModel', None)
            if callable(fn):
                fn('azure', deployment_name)
            try:
                getattr(app, 'refreshChatModelAvailability', lambda: None)()
                getattr(app, 'refreshModelMenuChecks', lambda: None)()
            except Exception:
                pass
        except Exception as e:
            warnRuntime('Menu.save_azure_deployment', e)
    return _cb





def _startPhaseOwnedWorker(app, *, phase_key: str, process_name: str, target, ttl: float, on_done, on_error, poll_ms: int = 200):
    """Start runtime work as Phase -> register -> start(process), then poll without blocking Qt.

    This is the required path for Azure/Ollama discovery and GUI chat work.
    It keeps every worker visible to lifecycle/process telemetry while avoiding
    Phase.run()/join() on the UI thread.
    """
    try:
        from ._process import Process
        from ._phase import Phase
    except Exception as error:
        recordException('classes/_menu.py:_startPhaseOwnedWorker.import', error)
        try:
            on_error(f'{type(error).__name__}: {error}')
        except Exception:
            pass
        return None

    proc = Process(target=target, name=str(process_name or phase_key or 'phase-worker'), ttl=float(ttl or 30.0), phaseKey=str(phase_key or process_name or 'phase-worker'))
    phase = Phase(key=str(phase_key or process_name or 'phase-worker'), processes=[proc], group='runtime-discovery', ttl_seconds=float(ttl or 30.0), timeout_seconds=float(ttl or 30.0))
    started_by_lifecycle = False
    lc = None
    try:
        lc = getattr(app, 'lifecycleController', None) or getattr(app, '_lifecycleController', None)
    except Exception:
        lc = None
    try:
        if lc is not None and hasattr(lc, 'startRegisteredProcessPhase'):
            lc.startRegisteredProcessPhase(phase)
            started_by_lifecycle = True
        elif lc is not None and hasattr(lc, 'registerExistingPhase'):
            lc.registerExistingPhase(phase)
    except Exception as error:
        recordException('classes/_menu.py:_startPhaseOwnedWorker.lifecycle', error)
        try:
            print(f'[WARN:phase-worker] lifecycle registration failed phase={phase.key} {type(error).__name__}: {error}', flush=True)
        except Exception:
            pass

    if not started_by_lifecycle:
        # Last-resort fallback for non-app tests: still mark phase-start in progress so Process.spawn
        # cannot recurse through lifecycle routing. GUI builds should always take the lifecycle path.
        try:
            from ._process import Process as _Process
            previous = bool(getattr(_Process, '_phaseStartInProgress', False))
            _Process._phaseStartInProgress = True
            try:
                proc.start()
                pid = getattr(proc, 'pid', None)  # pid-ok: captured immediately for lifecycle/debug surfaces
                if pid:
                    print(f'[TRACE:phase-worker] fallback process started phase={phase.key} pid={pid}', flush=True)
            finally:
                _Process._phaseStartInProgress = previous
        except Exception as error:
            recordException('classes/_menu.py:_startPhaseOwnedWorker.start', error)
            try:
                on_error(f'{type(error).__name__}: {error}')
            except Exception:
                pass
            return proc

    try:
        print(f'[TRACE:phase-worker] phase={phase.key} process={proc.name} pid={getattr(proc, "processPid", None) or getattr(proc, "pid", None) or "pending"} ttl={float(ttl or 30.0):.1f}s', flush=True)
    except Exception:
        pass

    try:
        from PySide6.QtCore import QTimer as _QTimer
    except Exception:
        _QTimer = None
    import time as _time
    started = _time.monotonic()

    def _poll():
        try:
            status, value = proc.pollResult()
            if status == 'ok' and value is not None:
                try:
                    on_done(value)
                except Exception as error:
                    recordException('classes/_menu.py:_startPhaseOwnedWorker.on_done', error)
                return
            if status == 'error':
                try:
                    on_error(str(value or 'process error'))
                except Exception as error:
                    recordException('classes/_menu.py:_startPhaseOwnedWorker.on_error', error)
                return
            elapsed = _time.monotonic() - started
            if proc.isAlive():
                if float(ttl or 0) and elapsed >= float(ttl or 0):
                    try:
                        proc.kill(f'ttl_expired after timeout={float(ttl or 0):.1f}s')
                    except Exception:
                        pass
                    try:
                        on_error(f'timed out after {float(ttl or 0):.1f}s pid={getattr(proc, "processPid", None) or getattr(proc, "pid", None) or "unknown"}')
                    except Exception:
                        pass
                    return
                if _QTimer is not None:
                    _QTimer.singleShot(int(poll_ms), _poll)
                return
            try:
                on_error('process ended without result')
            except Exception:
                pass
        except Exception as error:
            recordException('classes/_menu.py:_startPhaseOwnedWorker.poll', error)
            try:
                on_error(f'{type(error).__name__}: {error}')
            except Exception:
                pass

    if _QTimer is not None:
        _QTimer.singleShot(int(poll_ms), _poll)
    else:
        # CLI/non-Qt test path: bounded wait, still through Process/Phase start.
        deadline = _time.monotonic() + float(ttl or 30.0)
        while _time.monotonic() < deadline:
            status, value = proc.pollResult()
            if status == 'ok' and value is not None:
                on_done(value); break
            if status == 'error':
                on_error(str(value or 'process error')); break
            if not proc.isAlive():
                on_error('process ended without result'); break
            _time.sleep(max(0.02, float(poll_ms or 200) / 1000.0))
        else:
            try:
                proc.kill(f'ttl_expired after timeout={float(ttl or 0):.1f}s')
            except Exception:
                pass
            on_error(f'timed out after {float(ttl or 0):.1f}s')
    return proc


_AZURE_KEY_ALIASES = (
    'azure_openai_key', 'azure_openai_key1', 'azure_openai_api_key',
    'azure_api_key', 'azureKey1', 'azureOpenAiApiKey',
)
_AZURE_ENDPOINT_ALIASES = (
    'azure_openai_endpoint', 'azure_endpoint', 'azureOpenAiEndpoint',
)


def _load_provider_settings(app) -> dict:
    """Return merged runtime settings from app.settings + config.ini + environment."""
    values = {}
    try:
        from classes._config import Config
        ini = Config.loadIniConfig(forceReload=True)
        values.update(dict((ini.get('settings') or {}) or {}))
    except Exception as e:
        recordException('classes/_menu.py:_load_provider_settings.ini', e)
    try:
        settings = getattr(app, 'settings', None)
        if settings is not None:
            for key in ('openai_api_key','gemini_api_key','anthropic_api_key','azure_openai_endpoint','azure_openai_api_key','azure_openai_key','azure_openai_key1','azure_openai_key2','azure_openai_deployment','azure_deployment_name','azure_model_choice','azure_subscription_id','azure_resource_group','azure_account_name','azure_tenant_id','azure_client_id','azure_client_secret','azure_access_token'):
                v = str(settings.get(key, EMPTY_STRING) or EMPTY_STRING).strip()
                if v:
                    values[key] = v
    except Exception as e:
        recordException('classes/_menu.py:_load_provider_settings.app', e)
    import os
    env_map = {'AZURE_OPENAI_ENDPOINT':'azure_openai_endpoint','AZURE_OPENAI_KEY':'azure_openai_api_key','AZURE_OPENAI_KEY1':'azure_openai_key1','AZURE_OPENAI_KEY2':'azure_openai_key2','AZURE_SUBSCRIPTION_ID':'azure_subscription_id','AZURE_RESOURCE_GROUP':'azure_resource_group','AZURE_OPENAI_ACCOUNT_NAME':'azure_account_name','AZURE_TENANT_ID':'azure_tenant_id','AZURE_CLIENT_ID':'azure_client_id','AZURE_CLIENT_SECRET':'azure_client_secret','AZURE_ACCESS_TOKEN':'azure_access_token'}
    for env_name, key in env_map.items():
        v = str(os.environ.get(env_name, EMPTY_STRING) or EMPTY_STRING).strip()
        if v and not values.get(key):
            values[key] = v
    if values.get('azure_openai_api_key') and not values.get('azure_openai_key'):
        values['azure_openai_key'] = values.get('azure_openai_api_key')
    if values.get('azure_openai_deployment') and not values.get('azure_deployment_name'):
        values['azure_deployment_name'] = values.get('azure_openai_deployment')
    return values


def _load_azure_credentials(app):
    values = _load_provider_settings(app)
    return str(values.get('azure_openai_endpoint', EMPTY_STRING) or EMPTY_STRING).strip(), str(values.get('azure_openai_api_key', EMPTY_STRING) or values.get('azure_openai_key', EMPTY_STRING) or values.get('azure_openai_key1', EMPTY_STRING) or EMPTY_STRING).strip()


def _azure_fetch_worker(values: dict) -> dict:
    trace = []
    try:
        import urllib.request as _ur, json as _j
        values = dict(values or {})
        def _mask(v):
            v = str(v or '')
            return f'{v[:4]}...{v[-4:]}' if len(v) > 10 else ('<present>' if v else '<missing>')
        trace.append('[TRACE:azure-deployments] worker-enter endpoint=%s sub=%s rg=%s account=%s key=%s tenant=%s client=%s' % (values.get('azure_openai_endpoint') or '<missing>', _mask(values.get('azure_subscription_id')), values.get('azure_resource_group') or '<missing>', values.get('azure_account_name') or '<missing>', _mask(values.get('azure_openai_api_key') or values.get('azure_openai_key1')), _mask(values.get('azure_tenant_id')), _mask(values.get('azure_client_id'))))
        try:
            from classes.models.azure import AzureOpenAIModelCore
            core = AzureOpenAIModelCore(values, trace=lambda msg: trace.append(str(msg)))
            rows = list(core.discoverDeployments() or [])
            if rows:
                trace.append(f'[TRACE:azure-deployments] arm-discovery ok count={len(rows)}')
                return {'ok': True, 'rows': _azure_normalize_rows(rows), 'trace': trace, 'error': None}
        except Exception as core_error:
            trace.append(f'[WARN:azure-deployments] arm-discovery failed {type(core_error).__name__}: {core_error}')
        endpoint = str(values.get('azure_openai_endpoint', '') or '').rstrip('/')
        api_key = str(values.get('azure_openai_api_key', '') or values.get('azure_openai_key', '') or values.get('azure_openai_key1', '') or '')
        if not api_key:
            return {'ok': False, 'rows': [], 'trace': trace, 'error': 'Azure API key not found — check Settings > API Keys'}
        if not endpoint:
            return {'ok': False, 'rows': [], 'trace': trace, 'error': 'Azure endpoint not configured — check Settings > API Keys'}
        url = f'{endpoint}/openai/deployments?api-version=2023-03-15-preview'
        trace.append(f'[TRACE:azure-deployments] data-plane url={url}')
        req = _ur.Request(url, headers={'api-key': api_key, 'Content-Type': 'application/json'})
        with _ur.urlopen(req, timeout=15) as resp:
            data = _j.loads(resp.read().decode('utf-8'))
        rows = _azure_parse_deployment_rows(data)
        trace.append(f'[TRACE:azure-deployments] data-plane ok count={len(rows)}')
        return {'ok': True, 'rows': rows, 'trace': trace, 'error': None}
    except Exception as e:
        trace.append(f'[WARN:azure-deployments] worker-error {type(e).__name__}: {e}')
        return {'ok': False, 'rows': [], 'trace': trace, 'error': str(e)}


def _azure_normalize_rows(rows: list) -> list:
    normalized = []
    for item in list(rows or []):
        if not isinstance(item, dict):
            continue
        name = str(item.get('name') or item.get('api_string') or item.get('id') or '').strip()
        if not name:
            continue
        model_id = str(item.get('model') or item.get('model_name') or item.get('display_name') or name).strip()
        status = str(item.get('status') or item.get('provisioningState') or '').strip()
        normalized.append({'name': name, 'model': model_id, 'status': status, 'raw': item})
    return normalized


class AzureDeploymentFetcher:
    def __init__(self, app, parent=None):
        self._app = app
        self._onFetched = None
        self._onError = None
        self._proc = None
        self._phase = None

    def connectFetched(self, cb): self._onFetched = cb
    def connectError(self, cb): self._onError = cb

    def start(self):
        values = _load_provider_settings(self._app)
        endpoint = str(values.get('azure_openai_endpoint', EMPTY_STRING) or EMPTY_STRING).strip()
        api_key = str(values.get('azure_openai_api_key', EMPTY_STRING) or values.get('azure_openai_key', EMPTY_STRING) or values.get('azure_openai_key1', EMPTY_STRING) or EMPTY_STRING).strip()
        import sys, functools as _functools
        has_arm = int(bool(values.get('azure_subscription_id') and values.get('azure_resource_group') and values.get('azure_account_name')))
        phase_key = f'azure-deployment-discovery-{int(__import__("time").time()*1000)}'
        print(f'[TRACE:azure-deployments] fetch-start mode=phase-owned endpoint={endpoint or "<missing>"} has_key={int(bool(api_key))} has_arm={has_arm} phase={phase_key}', file=sys.stderr, flush=True)
        fetcher_ref = self
        def _done(value):
            try:
                for line in list((value or {}).get('trace', []) or []):
                    print(str(line), file=sys.stderr, flush=True)
            except Exception:
                pass
            if isinstance(value, dict) and value.get('ok') and fetcher_ref._onFetched:
                fetcher_ref._onFetched(_azure_normalize_rows(value.get('rows', [])))
            elif fetcher_ref._onError:
                fetcher_ref._onError(str((value or {}).get('error', 'fetch failed')))
        def _err(message):
            if fetcher_ref._onError:
                fetcher_ref._onError(str(message or 'Azure fetch failed'))
        self._proc = _startPhaseOwnedWorker(
            self._app,
            phase_key=phase_key,
            process_name='azure-deployment-discovery',
            target=_functools.partial(_azure_fetch_worker, dict(values or {})),
            ttl=25.0,
            on_done=_done,
            on_error=_err,
            poll_ms=200,
        )


def _azure_parse_deployment_rows(data: dict) -> list:
    candidates = (
        data.get('value') or data.get('data') or data.get('deployments') or []
    )
    rows = []
    for item in (candidates or []):
        if not isinstance(item, dict):
            continue
        name = str(item.get('id') or item.get('name') or '').strip()
        if not name:
            continue
        model_id = str(
            (item.get('model') if isinstance(item.get('model'), str) else None)
            or (item.get('model', {}) or {}).get('name', '')
            or ''
        ).strip()
        status = str(item.get('status') or item.get('provisioningState') or '').strip()
        rows.append({'name': name, 'model': model_id, 'status': status})
    return rows


def _make_set_ollama_model_callback(app, model_name: str):
    def _cb():
        try:
            settings = getattr(app, 'settings', None)
            if settings is not None:
                settings.set('ollama_model_choice', model_name)
            fn = getattr(app, 'setProviderModel', None)
            if callable(fn):
                fn('ollama', model_name)
        except Exception as e:
            warnRuntime('Menu.set_ollama_model', e)
    return _cb


def _ollama_fetch_worker(host: str) -> dict:
    """Top-level picklable worker for Ollama model discovery/start/list."""
    trace = []
    try:
        from classes.models.ollama import OllamaRuntime
        runtime = OllamaRuntime({'ollama_host': host}, trace=lambda msg: trace.append(str(msg)))
        info = runtime.discover()
        models = [str((row or {}).get('api_string') or (row or {}).get('display_name') or '') for row in list(info.get('models', []) or []) if str((row or {}).get('api_string') or (row or {}).get('display_name') or '').strip()]
        trace.append(f'[TRACE:ollama-models] worker-ok host={info.get("host")} exePath={info.get("exePath") or "<not-found>"} count={len(models)}')
        return {'ok': True, 'models': models, 'host': info.get('host'), 'exePath': info.get('exePath'), 'trace': trace, 'error': None}
    except Exception as e:
        trace.append(f'[WARN:ollama-models] worker-error {type(e).__name__}: {e}')
        return {'ok': False, 'models': [], 'trace': trace, 'error': str(e)}


class OllamaModelFetcher:
    def __init__(self, app, parent=None):
        self._app = app
        self._onFetched = None
        self._onError = None
        self._proc = None

    def connectFetched(self, cb): self._onFetched = cb
    def connectError(self, cb): self._onError = cb

    def start(self):
        host = EMPTY_STRING
        try:
            settings = getattr(self._app, 'settings', None)
            if settings is not None:
                host = str(settings.get('ollama_host', EMPTY_STRING) or EMPTY_STRING).strip()
        except Exception:
            pass
        if not host:
            import os as _os
            host = str(_os.environ.get('OLLAMA_HOST', 'http://127.0.0.1:11434') or 'http://127.0.0.1:11434').strip()
        import sys, functools as _functools, time as _time
        phase_key = f'ollama-model-discovery-{int(_time.time()*1000)}'
        print(f'[TRACE:ollama-models] fetch-start mode=phase-owned host={host} phase={phase_key}', file=sys.stderr, flush=True)
        fetcher_ref = self
        def _done(value):
            try:
                for line in list((value or {}).get('trace', []) or []):
                    print(str(line), file=sys.stderr, flush=True)
            except Exception:
                pass
            if isinstance(value, dict) and value.get('ok') and fetcher_ref._onFetched:
                try:
                    settings = getattr(fetcher_ref._app, 'settings', None)
                    if settings is not None:
                        if value.get('host'):
                            settings.set('ollama_host', str(value.get('host') or ''))
                        if value.get('exePath'):
                            settings.set('ollama_executable', str(value.get('exePath') or ''))
                except Exception:
                    pass
                fetcher_ref._onFetched(value.get('models', []))
            elif fetcher_ref._onError:
                fetcher_ref._onError(str((value or {}).get('error', 'fetch failed')))
        def _err(message):
            if fetcher_ref._onError:
                fetcher_ref._onError(str(message or 'Ollama fetch failed'))
        self._proc = _startPhaseOwnedWorker(
            self._app,
            phase_key=phase_key,
            process_name='ollama-model-discovery',
            target=_functools.partial(_ollama_fetch_worker, host),
            ttl=10.0,
            on_done=_done,
            on_error=_err,
            poll_ms=200,
        )
