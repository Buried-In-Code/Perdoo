__all__ = ["register"]

from argparse import Namespace, _SubParsersAction
from collections.abc import Sequence
from pathlib import Path, PurePosixPath

from natsort import humansorted, ns
from shortbox import Comic
from shortbox.errors import ArchiveCapabilityError

from perdoo.cli._runner import Outcome, collect_files, run_on_files
from perdoo.cli._utils import add_command, add_rename_arguments, add_target_arguments
from perdoo.console import CONSOLE
from perdoo.formats import IMAGE_EXTENSIONS, standardize_image_suffix
from perdoo.naming import build_file
from perdoo.settings import Settings
from perdoo.utils import is_same_path, remove_directory_entries


def register(subparsers: _SubParsersAction) -> None:
    parser = add_command(
        subparsers=subparsers,
        name="rename",
        summary="Rename and organize comic archives using their metadata.",
        description="Rename and organize comic archives using the configured naming pattern.",
    )
    add_target_arguments(
        parser=parser, target_help="Comic archive or directory of comic archives to rename"
    )
    add_rename_arguments(parser=parser)
    parser.set_defaults(func=run)


def plan_renames(filenames: Sequence[str], image_exts: Sequence[str]) -> dict[str, str]:
    pad = len(str(len(filenames)))
    files = humansorted((x for x in filenames if not x.endswith("/")), alg=ns.NA | ns.G | ns.P)
    renames: dict[str, str] = {}
    for idx, filename in enumerate(
        x for x in files if PurePosixPath(x).suffix.lower() in image_exts
    ):
        suffix = standardize_image_suffix(PurePosixPath(filename).suffix)
        renames[filename] = f"{str(idx).zfill(pad)}{suffix}"
    others = [x for x in files if x not in renames]
    taken = {*renames.values(), *(x for x in others if "/" not in x)}
    for filename in others:
        if "/" not in filename:
            continue
        new_name = PurePosixPath(filename).name
        if new_name in taken:
            CONSOLE.print(
                f"Unable to move '{filename}' to the archive root: '{new_name}' already exists",
                style="logging.level.warning",
            )
            continue
        taken.add(new_name)
        renames[filename] = new_name
    return {old: new for old, new in renames.items() if old != new}


def rename_comic(comic: Comic, image_exts: Sequence[str]) -> bool:
    try:
        renames = plan_renames(filenames=comic.list_filenames(), image_exts=image_exts)
        for filename, new_name in renames.items():
            CONSOLE.print(
                f"Renaming '{comic.file.name}!/{filename}' to '{comic.file.name}!/{new_name}'",
                style="logging.level.info",
            )
        comic.rename_files(renames)
        removed = remove_directory_entries(comic=comic)
    except ArchiveCapabilityError as err:
        CONSOLE.print(
            f"{err}: Consider converting to another format first", style="logging.level.warning"
        )
        return False
    return bool(renames or removed)


def rename_entry(entry: Path, target: Path, settings: Settings) -> Outcome:
    with Comic.open(file=entry) as comic:
        new_file = build_file(
            comic=comic, folder=settings.output.folder, settings=settings.output.naming
        )
        if not new_file:
            CONSOLE.print(f"'{entry.name}' has no recognised metadata, skipping")
            return Outcome.SKIPPED
        new_relative = new_file.relative_to(settings.output.folder.resolve())
        in_place = is_same_path(comic.file, new_file)
        if not in_place and new_file.exists() and not new_file.samefile(comic.file):
            CONSOLE.print(f"'{new_relative}' already exists, skipping")
            return Outcome.SKIPPED
        pages_renamed = rename_comic(comic=comic, image_exts=IMAGE_EXTENSIONS)
    if in_place:
        return Outcome.SUCCESS if pages_renamed else Outcome.UNCHANGED
    new_file.parent.mkdir(parents=True, exist_ok=True)
    old_relative = entry.relative_to(target) if target.is_dir() else entry.name
    CONSOLE.print(f"'{old_relative}' renamed to '{new_relative}'")
    entry.rename(new_file)
    return Outcome.SUCCESS


def delete_empty_folders(root: Path, folder: Path) -> None:
    if folder.is_dir():
        for subfolder in folder.iterdir():
            if subfolder.is_dir():
                delete_empty_folders(root=root, folder=subfolder)
        if not any(folder.iterdir()):
            folder.rmdir()
            relative = folder.relative_to(root)
            CONSOLE.print(f"Deleted empty folder: '{relative}'")


def run(args: Namespace, settings: Settings | None = None) -> None:
    CONSOLE.rule(f"Renaming '{args.target}'", style="title")
    settings = settings or Settings.load().save()

    def handle(entry: Path) -> Outcome:
        return rename_entry(entry=entry, target=args.target, settings=settings)

    run_on_files(files=collect_files(args), action="Renaming", handler=handle)
    if args.clean_empty:
        with CONSOLE.status("Cleaning up empty folders"):
            delete_empty_folders(root=args.target, folder=args.target)
