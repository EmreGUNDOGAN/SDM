"""Resolve an Add destination once; never delete or truncate an existing file in the UI."""
from dataclasses import replace
from pathlib import Path
import os
from download_destination import resolve_conflict
from utils import download_folder_for,extract_filename_from_url
from ui.destination_dialog import DestinationDialog


def resolve(link,command):
    name=command.file_name or extract_filename_from_url(command.url)
    folder=Path(command.folder).expanduser().absolute()
    if folder==Path(link.adapter.settings['download_dir']).expanduser().absolute():
        folder=download_folder_for(name,link.adapter.settings)
    path=folder/name
    key=os.path.normcase(str(path.resolve()))
    for adapter in link.adapters():
        for view in adapter.snapshot():
            if os.path.normcase(str((Path(view.folder)/view.file_name).resolve()))==key:
                link.refresh()
                link.window.open_details(view.download_id)
                return None
    if not path.exists() and not path.is_symlink():return command
    choice=DestinationDialog.ask(path,link.window)
    target=resolve_conflict(path,choice)
    if target is None:return None
    return replace(command,folder=str(target.parent),file_name=target.name,overwrite=choice=='overwrite')
