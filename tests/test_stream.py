"""Renouvellement du processus Spark : décidé avant toute écriture, même quand les lots s'enchaînent."""
import pytest

from spark.jobs import stream


class UntouchedBatch:
    """Tout accès au lot est une erreur : un lot reporté ne doit rien lire ni écrire."""

    def __getattr__(self, name):
        raise AssertionError(f"le lot a été utilisé : {name}")


def guard(monkeypatch, heap: float, container: float = 0.5, elapsed: float = 120):
    monkeypatch.setattr(stream, "heap_share", lambda _spark: heap)
    monkeypatch.setattr(stream, "container_share", lambda: container)
    result = stream.MemoryGuard(None)
    result.checked -= elapsed
    return result


@pytest.mark.parametrize("heap, container", [(0.9, 0.5), (0.1, 0.95)])
def test_batch_is_postponed_before_any_write(monkeypatch, heap, container):
    watch = guard(monkeypatch, heap, container)
    with pytest.raises(stream.RenewalNeeded):
        stream.Processor(None, watch)(UntouchedBatch(), 12)
    assert watch.exceeded and watch.last == {"tas": heap, "conteneur": container}


def test_normal_memory_lets_the_batch_through(monkeypatch):
    watch = guard(monkeypatch, 0.2)
    with pytest.raises(AssertionError, match="persist"):
        stream.Processor(None, watch)(UntouchedBatch(), 12)
    assert not watch.exceeded and watch.last["tas"] == 0.2


def test_memory_is_not_measured_at_every_batch(monkeypatch):
    watch = guard(monkeypatch, 0.9, elapsed=1)
    assert not watch.check() and watch.last == {}
