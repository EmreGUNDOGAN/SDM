"""Legacy settings migration only; old theme renderers are intentionally removed."""
import sys
from types import MappingProxyType

# Retained solely to read existing preferences/backups without destroying keys.
DESIGNS = ('atlas', 'odak', 'pano', 'yorunge')
COLOR_MODES = ('light', 'dark', 'system')
HUD_TEXT_SIZES = MappingProxyType({'normal': 1.0, 'large': 1.2, 'xlarge': 1.4})
LEGACY_THEMES = tuple(f'{family}_{mode}' for family in ('atlas', 'orbit', 'nova')
                      for mode in ('light', 'dark')) + ('light', 'cosmo', 'dark', 'system')


def migrate_settings(settings):
    """Copy settings; explicit new keys win. Never mutate the caller's backup."""
    result = dict(settings)
    old = result.pop('theme', None)
    mode = 'system' if old == 'system' else 'dark' if old in (
        'dark', 'atlas_dark', 'orbit_dark', 'nova_dark') else 'light'
    result['design'] = result.get('design') if result.get('design') in DESIGNS else 'atlas'
    result['color_mode'] = (result.get('color_mode') if result.get('color_mode')
                            in COLOR_MODES else mode)
    return result


def system_color_mode():
    if sys.platform == 'win32':
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                    r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize') as key:
                return 'light' if winreg.QueryValueEx(key, 'AppsUseLightTheme')[0] else 'dark'
        except OSError:
            pass
    return 'light'
