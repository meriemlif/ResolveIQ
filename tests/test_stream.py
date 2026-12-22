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


def test_pipeline_reused_only_for_same_release_and_session(monkeypatch):
    from ml import predict

    loads = []

    def load(path):
        loads.append(path)
        return object()

    monkeypatch.setattr(predict.PipelineModel, "load", load)
    spark = object()
    try:
        first = predict._pipeline(spark, "4", b"meta4")
        assert predict._pipeline(spark, "4", b"meta4") is first
        second = predict._pipeline(spark, "6", b"meta6")
        assert second is not first
        assert predict._pipeline(object(), "6", b"meta6") is not second
        assert len(loads) == 3
    finally:
        predict._pipeline.cache_clear()
