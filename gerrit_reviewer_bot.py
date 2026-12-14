import sys
import traceback
from datetime import UTC, datetime
from types import TracebackType


def _excepthook(
    exc_type: type[BaseException],
    exc_value: BaseException,
    exc_tb: TracebackType | None,
) -> None:
    print(datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC"), file=sys.stderr)
    traceback.print_exception(exc_type, exc_value, exc_tb)


# Install the timestamping excepthook before any further imports, so that a
# failure while importing the modules below (e.g. a missing dependency after a
# Python upgrade) still gets a timestamp written to the error log.
sys.excepthook = _excepthook

import logging  # noqa: E402
import os  # noqa: E402
import time  # noqa: E402
from pathlib import Path  # noqa: E402

import gerrit_rest  # noqa: E402
from add_reviewer import ReviewerFactory, add_reviewers  # noqa: E402

logger = logging.getLogger("main")

LAST_TIMESTAMP_FILE = Path("last_change_timestamp.txt")

# The Gerrit account the bot uses to add reviewers. Used by the "act once per
# change" guard (T267787): if this account already appears in a change's
# reviewer_updates history, the bot has acted and must not act again — which
# also prevents re-adding reviewers who removed themselves.
BOT_ACCOUNT_ID = 578
BOT_USERNAME = "reviewer-bot"


def read_last_timestamp() -> str | None:
    try:
        return LAST_TIMESTAMP_FILE.read_text().strip()
    except FileNotFoundError:
        return None


def write_last_timestamp(timestamp: str) -> None:
    LAST_TIMESTAMP_FILE.write_text(timestamp)


def current_timestamp() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")


def fetch_rest_changesets(
    g: gerrit_rest.GerritREST, last_timestamp: str
) -> tuple[list[dict], str]:
    next_timestamp = current_timestamp()
    changesets = g.new_changes_since(last_timestamp)
    logger.info(
        "%i changesets to process via REST (since %s)", len(changesets), last_timestamp
    )
    return changesets, next_timestamp


def _bot_already_acted(g: gerrit_rest.GerritREST, changeset: dict) -> bool:
    """Act-once guard (T267787): has the bot already added reviewers here?

    Returns True (skip) if the bot appears in the change's reviewer_updates
    history. On any error querying Gerrit, returns False (do not skip) so a
    transient failure cannot permanently suppress reviewer-adding — the worst
    case is a duplicate add attempt, which Gerrit treats idempotently.
    """
    change_number = changeset.get("_number")
    if change_number is None:
        return False
    try:
        return g.bot_has_acted(change_number, BOT_ACCOUNT_ID, BOT_USERNAME)
    except Exception:
        logger.exception(
            "Could not check reviewer history for %s; proceeding", change_number
        )
        return False


def process_rest_changesets(
    g: gerrit_rest.GerritREST,
    RF: ReviewerFactory,
    changesets: list[dict],
    authoritative: bool,
) -> dict[str, list[str]]:
    results: dict[str, list[str]] = {}
    for changeset in changesets:
        try:
            reviewers = list(RF.get_reviewers_for_changeset(changeset))
            if authoritative:
                if reviewers and not _bot_already_acted(g, changeset):
                    add_reviewers(changeset["id"], reviewers)
            elif reviewers:
                logger.info(
                    "REST track (read-only): would add reviewers for %s: %r",
                    changeset["change_id"],
                    reviewers,
                )
            results[changeset["change_id"]] = reviewers
        except Exception:
            logger.exception("Exception in REST track for changeset %r", changeset)
    return results


def seed_last_timestamp() -> str:
    timestamp = current_timestamp()
    write_last_timestamp(timestamp)
    logger.info("Seeded %s with timestamp %s", LAST_TIMESTAMP_FILE, timestamp)
    return timestamp


def get_last_timestamp(seed_if_missing: bool) -> str | None:
    timestamp = read_last_timestamp()
    if timestamp is None:
        if seed_if_missing:
            return seed_last_timestamp()
        return None
    return timestamp


def _run_rest_track(g: gerrit_rest.GerritREST) -> None:
    RF = ReviewerFactory(logger=logging.getLogger("add_reviewers.rest"))
    last_timestamp = get_last_timestamp(seed_if_missing=True)
    if last_timestamp is None:
        logger.warning("REST track skipped: could not determine last timestamp")
        return
    try:
        changesets, next_timestamp = fetch_rest_changesets(g, last_timestamp)
    except Exception:
        logger.exception("REST track fetch failed")
        return
    process_rest_changesets(g, RF, changesets, authoritative=True)
    write_last_timestamp(next_timestamp)


def main() -> None:
    # Log timestamps in UTC with an explicit 'Z' suffix. Toolforge pods run in
    # UTC, and the excepthook and last_change_timestamp.txt also use UTC, so
    # this keeps every timestamp the bot emits unambiguous and consistent.
    logging.Formatter.converter = time.gmtime
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(name)s %(levelname)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%SZ",
        stream=sys.stdout,
    )

    g = gerrit_rest.GerritREST("https://gerrit.wikimedia.org/r")
    _run_rest_track(g)


if __name__ == "__main__":
    main()
