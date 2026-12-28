"""Local folders the full path reads, kept in the object store too (D25).

A GitHub Actions runner starts empty (D21). The Pixabay photo cache (`assets/photos/`) and the
rendered slides (`output/`) are therefore also stored under `photos/` and `output/`, with the
same relative paths. A file is uploaded when it is made (a photo fetched, a deal or guide
rendered) and downloaded the first time a run on another machine needs it.
`upload_missing` copies what a checkout made before D25. Without a store (no R2 keys) every
method only looks at the local folder.

`made_once` keeps what is slow to make (the site's images, D115) under a key that names what it
was made from, so no machine makes it twice.
"""

from __future__ import annotations

import logging
import os
import shutil
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from fnmatch import fnmatch
from pathlib import Path

from escapadinha.storage.objects import THREADS, ObjectStore, check_key, md5
from escapadinha.storage.s3 import STORE_ERRORS

LOG = logging.getLogger(__name__)


def in_threads[T, R](do: Callable[[T], R], items: Iterable[T]) -> list[R]:
    """`do` on every item, `THREADS` at a time; the results in the items' order. The first error
    is raised. `do` must not touch the database: a connection belongs to one thread."""
    with ThreadPoolExecutor(THREADS) as pool:
        return list(pool.map(do, items))


class Mirror:
    def __init__(self, store: ObjectStore | None, root: Path, prefix: str):
        self.store, self.root, self.prefix = store, root, prefix

    def _key(self, rel: str) -> str:
        return check_key(f"{self.prefix}/{rel}")

    def put(self, path: Path, rel: str | None = None) -> None:
        """Upload one local file (`rel`: its path under the mirror, default: under root)."""
        if self.store is not None:
            rel = rel or path.relative_to(self.root).as_posix()
            self.store.put(self._key(rel), path.read_bytes())

    def keep(self, paths: Iterable[Path]) -> None:
        """`put` for files the next run can make again: a store that refuses one leaves a line in
        the log (stderr), never a run that stops."""
        try:
            for path in paths:
                self.put(path)
        except STORE_ERRORS as exc:
            LOG.warning("%s/%s not stored, the next run makes it again: %s", self.prefix,
                        path.relative_to(self.root).as_posix(), exc)

    def put_tree(self, folder: Path) -> None:
        for path in sorted(folder.rglob("*")):
            if path.is_file():
                self.put(path)

    def keys(self) -> list[str]:
        """Relative paths of every stored file."""
        if self.store is None:
            return []
        return [key[len(self.prefix) + 1:] for key in self.store.list(f"{self.prefix}/")]

    def _download(self, key: str) -> Path:
        path = self.root / key[len(self.prefix) + 1:]
        data = self.store.get(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(f".{path.name}.part")     # never half a file under its real name
        try:
            part.write_bytes(data)
            os.replace(part, path)
        finally:
            part.unlink(missing_ok=True)
        return path

    def file(self, rel: str) -> Path | None:
        """The local file, downloaded first when only the store has it; None when neither has."""
        path = self.root / rel
        if path.is_file():
            return path
        if self.store is None:
            return None
        try:
            return self._download(self._key(rel))
        except KeyError:
            return None

    def _stored(self, rel: str, pattern: str) -> list[str]:
        """Keys of the stored files under folder `rel` whose path inside it matches `pattern`."""
        if self.store is None:
            return []
        prefix = self._key(rel) + "/"
        return [k for k in self.store.list(prefix) if fnmatch(k[len(prefix):], pattern)]

    def names(self, rel: str, pattern: str = "*") -> list[str]:
        """Names of the folder's files matching `pattern`: the local ones, else the stored ones
        (one LIST, nothing downloaded)."""
        path = self.root / rel
        local = sorted(p.name for p in path.glob(pattern) if p.is_file()) if path.is_dir() else []
        if local:
            return local
        return sorted(k.rsplit("/", 1)[1] for k in self._stored(rel, pattern))

    def versions(self, rel: str, pattern: str = "*") -> dict[str, str]:
        """The same names with the MD5 of each file, from the listing: nothing downloaded."""
        path = self.root / rel
        local = [p for p in path.glob(pattern) if p.is_file()] if path.is_dir() else []
        if local or self.store is None:
            return {p.name: md5(p.read_bytes()) for p in local}
        prefix = self._key(rel) + "/"
        return {k[len(prefix):]: tag for k, tag in self.store.versions(prefix).items()
                if fnmatch(k[len(prefix):], pattern)}

    def made_once(self, rel: str, names: list[str], make: Callable[[Path], bool]) -> Path | None:
        """The folder `rel` with the files `names`: this machine's, else the store's, else made
        now by `make(folder)` and stored. `rel` must name everything the files are made from: it
        is never made again. None, and nothing kept, when `make` says False."""
        path = self.root / rel
        if all(self.file(f"{rel}/{name}") for name in names):
            return path
        part = path.with_name(f".{path.name}.part")
        shutil.rmtree(part, ignore_errors=True)
        part.mkdir(parents=True)
        try:
            if not make(part):
                return None
            path.mkdir(exist_ok=True)
            for name in names:
                os.replace(part / name, path / name)
        finally:
            shutil.rmtree(part, ignore_errors=True)
        self.keep(path / name for name in names)
        return path

    def folder(self, rel: str, pattern: str = "*") -> Path | None:
        """The local folder with its files matching `pattern`; those only the store has are
        downloaded first, each once (a local copy is never fetched again). None when neither
        has any."""
        path = self.root / rel
        if path.is_dir() and any(p.is_file() for p in path.glob(pattern)):
            return path
        keys = self._stored(rel, pattern)
        for key in keys:
            if not (self.root / key[len(self.prefix) + 1:]).is_file():
                self._download(key)
        return path if keys or path.is_dir() else None

    def upload_missing(self, files: dict[str, Path]) -> list[str]:
        """Upload the files (relative path -> local file) the store lacks. Returns their keys."""
        if self.store is None or not files:
            return []
        present = set(self.store.list(f"{self.prefix}/"))
        uploaded = []
        for rel, path in sorted(files.items()):
            key = self._key(rel)
            if key not in present:
                self.store.put(key, path.read_bytes())
                uploaded.append(key)
        return uploaded
