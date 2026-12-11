from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from web.services.queue_leases import claim_outbox_events


@pytest.mark.integration
@pytest.mark.postgres
def test_two_workers_cannot_claim_the_same_outbox_event(
    app,
    outbox_factory,
    db_session,
):
    event = outbox_factory()
    db_session.commit()
    barrier = Barrier(2)

    def claim(worker_id):
        with app.app_context():
            barrier.wait(timeout=5)
            items = claim_outbox_events(worker_id=worker_id, batch_size=1)
            ids = [item.id for item, _token in items]
            from web import db
            db.session.commit()
            return ids

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(claim, ["concurrent-a", "concurrent-b"]))

    claimed_ids = [item_id for result in results for item_id in result]
    assert claimed_ids.count(event.id) == 1


@pytest.mark.integration
@pytest.mark.postgres
def test_two_workers_claim_different_rows_without_duplication(
    app,
    outbox_factory,
    db_session,
):
    first = outbox_factory()
    second = outbox_factory()
    db_session.commit()
    barrier = Barrier(2)

    def claim(worker_id):
        with app.app_context():
            barrier.wait(timeout=5)
            items = claim_outbox_events(worker_id=worker_id, batch_size=1)
            ids = [item.id for item, _token in items]
            from web import db
            db.session.commit()
            return ids

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(claim, ["parallel-a", "parallel-b"]))

    claimed_ids = [item_id for result in results for item_id in result]
    assert sorted(claimed_ids) == sorted([first.id, second.id])
