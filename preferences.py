"""Validated settings backups, excluding all credentials and download history."""
import json
from pathlib import Path
from capture_policy import BYPASS_KEYS, normalize_domain
from utils import DEFAULT_SETTINGS, normalize_download_settings
from theme_catalog import LEGACY_THEMES, migrate_settings
from theme_catalog import DESIGNS, COLOR_MODES, HUD_TEXT_SIZES


def validate_settings(data):
    if not isinstance(data,dict):raise ValueError('Ayar dosyası geçersiz.')
    if 'theme' in data and (type(data['theme']) is not str or data['theme'] not in LEGACY_THEMES):
        raise ValueError('Geçersiz tema.')
    result={}
    for key,value in data.items():
        if key not in DEFAULT_SETTINGS:continue
        if key=='capture_paused_until':
            import math
            if type(value) not in (int,float) or not math.isfinite(value) or value < -1:raise ValueError('Geçersiz yakalama süresi.')
            result[key]=value
            continue
        default=DEFAULT_SETTINGS[key]
        if type(value) is not type(default):raise ValueError(f'Geçersiz ayar: {key}')
        result[key]=value
    if 'browser_bypass' in result and result['browser_bypass'] not in BYPASS_KEYS:
        raise ValueError('Geçersiz tarayıcı kısayolu.')
    if 'excluded_sites' in result:
        result['excluded_sites']=sorted(set(normalize_domain(d) for d in result['excluded_sites']))
    for key in ('capture_extensions','excluded_extensions','monitored_extensions','visible_columns','yorunge_visible_columns'):
        if key in result and any(not isinstance(v,str) or len(v)>80 for v in result[key]):raise ValueError('Geçersiz liste.')
    for key,minimum,maximum in [('default_connections',1,32),('max_simultaneous_downloads',1,10),('speed_limit_kbs',0,1000000),('torrent_upload_kbs',0,1000000)]:
        if key in result and not minimum<=result[key]<=maximum:raise ValueError(f'Geçersiz ayar: {key}')
    if 'design' in result and result['design'] not in DESIGNS:raise ValueError('Geçersiz tasarım.')
    if 'color_mode' in result and result['color_mode'] not in COLOR_MODES:raise ValueError('Geçersiz renk modu.')
    if 'language' in result and result['language'] not in ('tr','en'):raise ValueError('Geçersiz dil.')
    if 'hud_text_size' in result and result['hud_text_size'] not in HUD_TEXT_SIZES:raise ValueError('Geçersiz HUD yazı boyutu.')
    if 'hud_position' in result and result['hud_position'] and (len(result['hud_position'])!=2 or any(type(value) is not int or abs(value)>32768 for value in result['hud_position'])):raise ValueError('Geçersiz HUD konumu.')
    if 'done_position' in result and result['done_position'] and (len(result['done_position'])!=2 or any(type(value) is not int or abs(value)>32768 for value in result['done_position'])):raise ValueError('Geçersiz pencere konumu.')
    if 'queues' in result:
        from queue_rules import validate_queues
        validate_queues(result['queues'])
    if 'relax_limit_kbs' in result and not 1<=result['relax_limit_kbs']<=1000000:raise ValueError('Rahatlat modu hızı geçersiz.')
    if any(key in data for key in ('theme','design','color_mode')):
        result = migrate_settings(dict(result,**({'theme':data['theme']} if 'theme' in data else {})))
    return normalize_download_settings(result)


def export_settings(path,settings):
    data={k:v for k,v in normalize_download_settings(migrate_settings(settings)).items() if k in DEFAULT_SETTINGS}
    data['capture_paused_until']=0
    Path(path).write_text(json.dumps({'format':'sdm-settings-v1','settings':data},ensure_ascii=False,indent=2),encoding='utf-8')


def import_settings(path):
    if Path(path).stat().st_size>1024*1024:raise ValueError('Ayar yedeği çok büyük.')
    data=json.loads(Path(path).read_text(encoding='utf-8'))
    if data.get('format')!='sdm-settings-v1':raise ValueError('Bu dosya bir SDM ayar yedeği değil.')
    return validate_settings(data['settings'])
