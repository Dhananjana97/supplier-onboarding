"""Drop-folder watcher (T28, D-P3a/b/c): polls data/inbox/ about every second and hands each new
`.eml` file to intake once its size is the same on two polls in a row (fully written).

Run: python -m onboarding.presentation.intake.watcher  (the `intake` Compose service)
"""

import logging
import time
from pathlib import Path

from onboarding.application.intake import intake_file
from onboarding.infrastructure.config import get_settings
from onboarding.infrastructure.database.connection import sync_sessionmaker
from onboarding.infrastructure.queue.celery_dispatcher import CeleryDispatcher
from onboarding.infrastructure.storage import LocalStorage

log = logging.getLogger("onboarding.watcher")


class StableFiles:
    """Remembers file sizes between polls; a file is ready when its size did not change."""

    def __init__(self) -> None:
        self._sizes: dict[Path, int] = {}

    def ready(self, folder: Path) -> list[Path]:
        current = {p: p.stat().st_size for p in sorted(folder.glob("*.eml")) if p.is_file()}
        ready = [p for p, size in current.items() if self._sizes.get(p) == size]
        self._sizes = {p: s for p, s in current.items() if p not in ready}
        return ready


def run_once(stable: StableFiles) -> int:
    settings = get_settings()
    settings.inbox_dir.mkdir(parents=True, exist_ok=True)
    count = 0
    for path in stable.ready(settings.inbox_dir):
        try:
            with sync_sessionmaker()() as session:
                result = intake_file(
                    path,
                    session=session,
                    storage=LocalStorage(settings.storage_dir),
                    dispatcher=CeleryDispatcher(),
                    processed_dir=settings.processed_dir,
                    failed_dir=settings.failed_dir,
                )
            log.info("%s → %s (email %s)", path.name, result.outcome, result.email_id)
            count += 1
        except Exception:  # keep watching even if one file fails
            log.exception("intake failed for %s", path.name)
    return count


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    settings = get_settings()
    log.info("watching %s every %.1f s", settings.inbox_dir, settings.watch_interval_seconds)
    stable = StableFiles()
    while True:
        run_once(stable)
        time.sleep(settings.watch_interval_seconds)


if __name__ == "__main__":
    main()
