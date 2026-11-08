"""B3 yt-dlp postprocessors; callers attach after existing audio/remux processors.

No network or settings IO occurs while building this chain. SponsorBlock is
opt-in and marks/removes only the sponsor category. Native chapters can be
embedded independently. The caller retains ownership of cancellation/transport.
"""


def validate_settings(settings):
    if settings.get('sponsorblock_mode', 'off') not in ('off', 'mark', 'cut'):
        raise ValueError('Geçersiz SponsorBlock ayarı.')
    if type(settings.get('embed_chapters', True)) is not bool:
        raise ValueError('Geçersiz video bölümü ayarı.')


def postprocessors(settings):
    """Return fresh YoutubeDL postprocessor definitions, in native CLI order.

    Extend the download option's postprocessors list once, after format-specific
    processors and before constructing YoutubeDL. Do not attach to metadata-only
    probes or partial time-range downloads (their chapter timeline differs).
    """
    validate_settings(settings)
    mode = settings.get('sponsorblock_mode', 'off')
    processors = []
    if mode != 'off':
        processors.extend([
            {'key': 'SponsorBlock', 'categories': ['sponsor'], 'when': 'after_filter'},
            {'key': 'ModifyChapters',
             'remove_sponsor_segments': ['sponsor'] if mode == 'cut' else []},
        ])
    if settings.get('embed_chapters', True):
        # Chapter titles only: never embed the source URL/info JSON/credentials.
        processors.append({'key': 'FFmpegMetadata', 'add_metadata': False,
                           'add_chapters': True, 'add_infojson': False})
    return processors
