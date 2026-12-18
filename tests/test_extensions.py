import tarfile
import zipfile
from io import BytesIO
from pathlib import Path

import pytest
from shortbox import Comic
from shortbox.metadata import ComicInfo

from perdoo.cli._runner import Outcome
from perdoo.cli.rename import plan_renames, rename_comic, rename_entry
from perdoo.naming import build_file
from perdoo.settings import Settings


@pytest.fixture(autouse=True)
def _isolated_xdg(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("CONFIG", "DATA", "STATE", "CACHE"):
        monkeypatch.setenv(f"XDG_{name}_HOME", str(tmp_path / "xdg" / name.lower()))


def _cbz(folder: Path, names: list[str]) -> Path:
    file = folder / "comic.cbz"
    with zipfile.ZipFile(file, "w") as archive:
        for name in names:
            archive.writestr(name, b"data")
    return file


def test_rename_standardizes_page_extensions(tmp_path: Path) -> None:
    file = _cbz(tmp_path, ["a.png", "b.PNG", "c.jpg", "d.JPEG", "ComicInfo.xml"])

    with Comic.open(file=file) as comic:
        renamed = rename_comic(comic=comic, image_exts=(".png", ".jpg", ".jpeg"))
    with Comic.open(file=file) as comic:
        names = comic.list_filenames()

    assert renamed
    assert names == ["0.png", "1.png", "2.jpg", "3.jpg", "ComicInfo.xml"]


def test_rename_swaps_pages_in_a_single_bulk_rename(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = tmp_path / "comic.cbz"
    with zipfile.ZipFile(file, "w") as archive:
        archive.writestr("0.png", b"zero")
        archive.writestr("a.png", b"alpha")
    calls: list[dict[str, str]] = []
    original = Comic.rename_files

    def spy(self: Comic, renames: dict[str, str], override: bool = False) -> None:
        calls.append(dict(renames))
        original(self, renames, override=override)

    monkeypatch.setattr(Comic, "rename_files", spy)
    monkeypatch.setattr(
        Comic, "rename_file", lambda *_, **__: pytest.fail("rename_file must not be used")
    )
    with Comic.open(file=file) as comic:
        rename_comic(comic=comic, image_exts=(".png", ".jpg", ".jpeg"))
    assert calls == [{"a.png": "0.png", "0.png": "1.png"}]
    with zipfile.ZipFile(file) as archive:
        assert {name: archive.read(name) for name in archive.namelist()} == {
            "0.png": b"alpha",
            "1.png": b"zero",
        }


def test_rename_moves_everything_into_the_archive_root(tmp_path: Path) -> None:
    file = tmp_path / "comic.cbz"
    with zipfile.ZipFile(file, "w") as archive:
        archive.writestr("internal/", b"")
        archive.writestr("internal/image.jpg", b"data")
        archive.writestr("internal/deeper/other.png", b"data")
        archive.writestr("cover.jpg", b"data")
        archive.writestr("internal/ComicInfo.xml", b"<ComicInfo/>")
    with Comic.open(file=file) as comic:
        renamed = rename_comic(comic=comic, image_exts=(".png", ".jpg", ".jpeg"))

    assert renamed
    with zipfile.ZipFile(file) as archive:
        assert sorted(archive.namelist()) == ["0.jpg", "1.png", "2.jpg", "ComicInfo.xml"]


def test_rename_removes_leftover_directory_entries(tmp_path: Path) -> None:
    file = tmp_path / "comic.cbz"
    with zipfile.ZipFile(file, "w") as archive:
        archive.writestr("internal/", b"")
        archive.writestr("0.jpg", b"data")
    with Comic.open(file=file) as comic:
        renamed = rename_comic(comic=comic, image_exts=(".png", ".jpg", ".jpeg"))
    assert renamed
    with zipfile.ZipFile(file) as archive:
        assert archive.namelist() == ["0.jpg"]


def test_rename_moves_tar_contents_into_the_archive_root(tmp_path: Path) -> None:
    file = tmp_path / "comic.cbt"
    with tarfile.open(file, "w") as archive:
        for name in ("internal/image.jpg", "internal/ComicInfo.xml", "cover.jpg"):
            info = tarfile.TarInfo(name)
            info.size = 4
            archive.addfile(info, BytesIO(b"data"))
    with Comic.open(file=file) as comic:
        renamed = rename_comic(comic=comic, image_exts=(".png", ".jpg", ".jpeg"))

    assert renamed
    with tarfile.open(file) as archive:
        assert sorted(archive.getnames()) == ["0.jpg", "1.jpg", "ComicInfo.xml"]


def test_rename_leaves_a_nested_file_alone_when_its_root_name_is_taken(tmp_path: Path) -> None:
    file = _cbz(tmp_path, ["ComicInfo.xml", "extra/ComicInfo.xml", "a.png"])
    with Comic.open(file=file) as comic:
        rename_comic(comic=comic, image_exts=(".png", ".jpg", ".jpeg"))
        names = comic.list_filenames()

    assert names == ["0.png", "ComicInfo.xml", "extra/ComicInfo.xml"]


def test_plan_renames_only_lists_files_that_change() -> None:
    renames = plan_renames(
        filenames=["0.png", "1.jpeg", "notes/readme.txt", "notes/"],
        image_exts=(".png", ".jpg", ".jpeg"),
    )

    assert renames == {"1.jpeg": "1.jpg", "notes/readme.txt": "readme.txt"}


def _tagged_cbz(file: Path) -> Path:
    with zipfile.ZipFile(file, "w") as archive:
        archive.writestr("a.PNG", b"data")
        archive.writestr("b.JPEG", b"data")
    with Comic.open(file=file) as comic:
        comic.set_metadata(ComicInfo(series="Test Series", number="1", title="T", year=2020))
    return file


def test_rename_entry_standardizes_archive_and_page_extensions(tmp_path: Path) -> None:
    library = tmp_path / "library"
    library.mkdir()
    file = _tagged_cbz(tmp_path / "Some Comic.CBZ")
    settings = Settings()
    settings.output.folder = library

    outcome = rename_entry(entry=file, target=tmp_path, settings=settings)

    new_file = library / "Test-Series" / "Test-Series_#001.cbz"
    assert outcome is Outcome.SUCCESS
    assert new_file.exists()
    assert not file.exists()
    with Comic.open(file=new_file) as comic:
        assert comic.list_filenames() == ["0.png", "1.jpg", "ComicInfo.xml"]


def test_rename_entry_fixes_a_case_only_difference_in_place(tmp_path: Path) -> None:
    library = tmp_path / "library"
    folder = library / "Test-Series"
    folder.mkdir(parents=True)
    file = _tagged_cbz(folder / "Test-Series_#001.CBZ")
    settings = Settings()
    settings.output.folder = library

    outcome = rename_entry(entry=file, target=library, settings=settings)

    assert outcome is Outcome.SUCCESS
    assert [x.name for x in folder.iterdir()] == ["Test-Series_#001.cbz"]


def test_build_file_keeps_a_lowercase_extension_next_to_an_existing_file(tmp_path: Path) -> None:
    library = tmp_path / "library"
    folder = library / "Test-Series"
    folder.mkdir(parents=True)
    file = _tagged_cbz(folder / "Test-Series_#001.CBZ")

    with Comic.open(file=file) as comic:
        new_file = build_file(comic=comic, folder=library, settings=Settings().output.naming)

    assert new_file is not None
    assert new_file.name == "Test-Series_#001.cbz"
