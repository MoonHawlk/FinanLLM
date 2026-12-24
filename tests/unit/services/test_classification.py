import datetime
import json
import logging
from decimal import Decimal

from finanllm.adapters.llm.fake import FakeLLM
from finanllm.domain import Category, Transaction, classifiable_categories, make_transaction_id
from finanllm.errors import LLMError
from finanllm.ports.llm import Prediction
from finanllm.services.classification import (
    ClassificationService,
    PredictionCache,
    normalize_description,
)


class SpyLLM:
    name = "spy"

    def __init__(self, inner=None):
        self.inner = inner or FakeLLM()
        self.calls: list[list[str]] = []

    def classify(self, descriptions, categories):
        self.calls.append(list(descriptions))
        return self.inner.classify(descriptions, categories)


class BrokenLLM:
    name = "broken"

    def __init__(self, exc=None, result=None):
        self.exc, self.result, self.count = exc, result, 0

    def classify(self, descriptions, categories):
        self.count += 1
        if self.exc:
            raise self.exc
        return self.result


def _tx(desc, category=None):
    d = datetime.date(2026, 1, 1)
    amt = Decimal("-10")
    return Transaction(
        id=make_transaction_id(d, amt, desc),
        date=d,
        amount=amt,
        description=desc,
        category=category,
    )


def test_normalize():
    assert (
        normalize_description("Pix - Recebido - 02/08 23:06 86754897461584 EMPRESA")
        == "pix - recebido - empresa"
    )


def test_dedupe_by_normalized_key():
    spy = SpyLLM()
    out = ClassificationService(spy).classify_descriptions(
        ["Mercado X 02/08 10:00", "Mercado X 03/08 11:30"]
    )
    assert len(spy.calls) == 1 and len(spy.calls[0]) == 1
    assert [p.category for p in out] == [Category.MERCADO] * 2


def test_cache_persists_across_instances(tmp_path):
    path = tmp_path / "sub" / "cache.json"
    ClassificationService(SpyLLM(), PredictionCache(path)).classify_descriptions(["Padaria"])
    assert "Padaria".casefold() in json.loads(path.read_text(encoding="utf-8"))
    spy = SpyLLM()
    out = ClassificationService(spy, PredictionCache(path)).classify_descriptions(["Padaria"])
    assert spy.calls == []
    assert out[0].category is Category.ALIMENTACAO


def test_cache_writes_unicode_unescaped(tmp_path):
    path = tmp_path / "c.json"
    ClassificationService(SpyLLM(), PredictionCache(path)).classify_descriptions(["Farmácia"])
    assert "farmácia" in path.read_text(encoding="utf-8")


def test_corrupt_cache_is_empty_and_warns(tmp_path, caplog):
    path = tmp_path / "c.json"
    path.write_text("{not json", encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        cache = PredictionCache(path)
    assert cache.get("x") is None
    assert "unreadable" in caplog.text


def test_llm_error_retries_then_uncategorized():
    llm = BrokenLLM(exc=LLMError("down"))
    out = ClassificationService(llm).classify_descriptions(["a", "b"])
    assert llm.count == 2
    assert all(p.category is Category.UNCATEGORIZED and p.confidence == 0.0 for p in out)
    assert out[0].rationale.startswith("LLM call failed")


def test_provider_exception_text_stays_out_of_the_rationale(caplog) -> None:
    secret = "http://10.0.0.5:11434/api/chat returned 500 req_abc123"
    svc = ClassificationService(BrokenLLM(exc=LLMError(secret)), max_retries=0)
    with caplog.at_level(logging.WARNING):
        out = svc.classify_descriptions(["a"])
    assert secret not in out[0].rationale
    assert "10.0.0.5" not in out[0].rationale
    assert out[0].rationale.startswith("LLM call failed")
    assert secret in caplog.text  # the operator still gets the detail


def test_arbitrary_exception_degrades():
    svc = ClassificationService(BrokenLLM(exc=TimeoutError("slow")), max_retries=0)
    assert svc.classify_descriptions(["a"])[0].category is Category.UNCATEGORIZED


def test_wrong_length_result():
    llm = BrokenLLM(result=[Prediction(category=Category.MERCADO, confidence=0.9)])
    out = ClassificationService(llm).classify_descriptions(["a", "b"])
    assert [p.category for p in out] == [Category.UNCATEGORIZED] * 2


def test_category_outside_allowed_set():
    llm = BrokenLLM(result=[Prediction(category=Category.MERCADO, confidence=0.9)])
    svc = ClassificationService(llm, categories=[Category.SAUDE])
    assert svc.classify_descriptions(["a"])[0].category is Category.UNCATEGORIZED


def test_uncategorized_from_llm_accepted():
    llm = BrokenLLM(result=[Prediction(category=Category.UNCATEGORIZED, confidence=0.3)])
    out = ClassificationService(llm).classify_descriptions(["a"])
    assert llm.count == 1 and out[0].confidence == 0.3


def test_failures_are_not_cached(tmp_path):
    cache = PredictionCache(tmp_path / "c.json")
    ClassificationService(BrokenLLM(exc=LLMError("x")), cache, max_retries=0).classify_descriptions(
        ["a"]
    )
    assert cache.get("a") is None


def test_batching():
    spy = SpyLLM()
    ClassificationService(spy, batch_size=2).classify_descriptions(["a", "b", "c"])
    assert [len(c) for c in spy.calls] == [2, 1]


def test_classify_transactions_preserves_order_and_existing():
    spy = SpyLLM()
    keep = _tx("Mercado", Category.SAUDE)
    txs = [_tx("Padaria"), keep, _tx("Posto Shell")]
    out = ClassificationService(spy).classify_transactions(txs)
    assert [t.id for t in out] == [t.id for t in txs]
    assert out[1] is keep
    assert [t.category for t in out] == [Category.ALIMENTACAO, Category.SAUDE, Category.COMBUSTIVEL]
    assert out[0].confidence == 0.9
    assert spy.calls == [["Padaria", "Posto Shell"]]


def test_llm_exposed_and_default_categories():
    spy = SpyLLM()
    assert ClassificationService(spy).llm is spy
    assert Category.UNCATEGORIZED not in classifiable_categories()


def test_garbage_results_degrade():
    for bad in (None, ["x"], (p for p in [])):
        out = ClassificationService(BrokenLLM(result=bad)).classify_descriptions(["a"])
        assert (out[0].category, out[0].confidence) == (Category.UNCATEGORIZED, 0.0)


class FlakyLLM:
    name = "flaky"

    def __init__(self):
        self.count = 0

    def classify(self, descriptions, categories):
        self.count += 1
        if self.count == 1:
            raise LLMError("once")
        return FakeLLM().classify(descriptions, categories)


def test_fails_once_then_succeeds():
    llm = FlakyLLM()
    out = ClassificationService(llm).classify_descriptions(["Padaria"])
    assert llm.count == 2 and out[0].category is Category.ALIMENTACAO


def test_all_categorized_makes_no_calls():
    spy = SpyLLM()
    txs = [_tx("a", Category.SAUDE)]
    assert ClassificationService(spy).classify_transactions(txs) == txs
    assert spy.calls == []


def test_cache_save_failure_is_not_fatal(tmp_path, caplog):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    svc = ClassificationService(SpyLLM(), PredictionCache(blocker / "c.json"))
    with caplog.at_level(logging.WARNING):
        out = svc.classify_descriptions(["Padaria"])
    assert out[0].category is Category.ALIMENTACAO
    assert "Could not save" in caplog.text


def test_cached_disallowed_category_is_a_miss():
    cache = PredictionCache(None)
    cache.put("padaria", Prediction(category=Category.MERCADO, confidence=0.9))
    spy = SpyLLM()
    svc = ClassificationService(spy, cache, categories=[Category.ALIMENTACAO])
    assert svc.classify_descriptions(["Padaria"])[0].category is Category.ALIMENTACAO
    assert len(spy.calls) == 1


def test_redacted_text_reaches_the_llm_and_keys_the_cache() -> None:
    spy = SpyLLM()
    svc = ClassificationService(spy)
    raw = "Pix - Enviado - 123.456.789-09 joao@x.com"
    svc.classify_descriptions([raw])
    assert spy.calls == [["Pix - Enviado - [CPF] [EMAIL]"]]
    # same original again is a cache hit: no second LLM call
    svc.classify_descriptions([raw])
    assert len(spy.calls) == 1
    assert svc.is_cached(raw)


def test_disk_cache_holds_no_raw_pii(tmp_path) -> None:
    path = tmp_path / "c.json"
    svc = ClassificationService(SpyLLM(), PredictionCache(path))
    svc.classify_descriptions(["Pix - Enviado - 123.456.789-09 joao.silva@gmail.com"])
    text = path.read_text(encoding="utf-8")
    assert "123.456.789-09" not in text
    assert "joao.silva" not in text
    assert "[cpf]" in text


def test_descriptions_differing_only_in_pii_make_one_llm_item() -> None:
    spy = SpyLLM()
    svc = ClassificationService(spy)
    out = svc.classify_descriptions(
        ["Pix - Enviado - 123.456.789-09", "Pix - Enviado - 987.654.321-00"]
    )
    assert spy.calls == [["Pix - Enviado - [CPF]"]]
    assert out[0] == out[1]


def test_redaction_can_be_disabled() -> None:
    spy = SpyLLM()
    raw = "Pix - Enviado - 123.456.789-09"
    ClassificationService(spy, redact_pii=False).classify_descriptions([raw])
    assert spy.calls == [[raw]]


def test_prepare_for_llm_matches_what_the_llm_receives() -> None:
    raw = "Pix - CPF 123.456.789-09"
    spy = SpyLLM()
    svc = ClassificationService(spy)
    svc.classify_descriptions([raw])
    assert spy.calls == [[svc.prepare_for_llm(raw)]]
    assert "[CPF]" in svc.prepare_for_llm(raw)


def test_prepare_for_llm_is_raw_when_redaction_is_off() -> None:
    raw = "Pix - CPF 123.456.789-09"
    svc = ClassificationService(SpyLLM(), redact_pii=False)
    assert svc.prepare_for_llm(raw) == raw


def test_is_cached_after_first_classification() -> None:
    svc = ClassificationService(SpyLLM())
    assert not svc.is_cached("Padaria Central")
    svc.classify_descriptions(["Padaria Central"])
    assert svc.is_cached("Padaria Central 12/03")  # same normalized key


def test_cache_put_and_save_are_safe_across_threads(tmp_path) -> None:
    import sys
    import threading

    previous = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)  # switch threads often, so the race shows up reliably

    path = tmp_path / "c.json"
    cache = PredictionCache(path)
    pred = Prediction(category=Category.MERCADO, confidence=0.9)
    for i in range(3000):
        cache.put(f"seed {i}", pred)
    errors: list[BaseException] = []

    def writer(prefix: str) -> None:
        try:
            for i in range(20_000):  # bounded, so each save stays cheap
                cache.put(f"{prefix} {i}", pred)
        except BaseException as exc:  # collected: thread exceptions do not fail pytest
            errors.append(exc)

    def saver() -> None:
        try:
            for _ in range(200):
                cache.save()
                if not any(t.is_alive() for t in writers):
                    break
        except BaseException as exc:
            errors.append(exc)

    writers = [threading.Thread(target=writer, args=(f"w{n}",)) for n in range(2)]
    savers = [threading.Thread(target=saver) for _ in range(2)]
    for t in writers + savers:
        t.start()
    try:
        for t in writers + savers:
            t.join(timeout=60)
    finally:
        sys.setswitchinterval(previous)
    assert errors == []
    cache.save()
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert len(saved) == 3000 + 2 * 20_000
    assert all(cache.get(key) is not None for key in saved)
    assert list(tmp_path.glob("*.tmp")) == []


def test_failed_save_leaves_no_temp_file(tmp_path, monkeypatch) -> None:
    import os

    path = tmp_path / "c.json"
    cache = PredictionCache(path)
    cache.put("k", Prediction(category=Category.MERCADO, confidence=0.9))

    def broken_replace(src, dst):
        raise OSError("locked")

    monkeypatch.setattr(os, "replace", broken_replace)
    cache.save()
    assert list(tmp_path.iterdir()) == []


def test_call_with_only_cache_hits_does_not_rewrite_the_cache(tmp_path) -> None:
    path = tmp_path / "c.json"
    svc = ClassificationService(SpyLLM(), PredictionCache(path))
    svc.classify_descriptions(["Padaria"])
    assert path.exists()
    path.unlink()
    svc.classify_descriptions(["Padaria", "Padaria 12/03"])
    assert not path.exists()


def test_cache_save_is_a_no_op_without_new_entries(tmp_path) -> None:
    path = tmp_path / "c.json"
    cache = PredictionCache(path)
    cache.put("k", Prediction(category=Category.MERCADO, confidence=0.9))
    cache.save()
    path.unlink()
    cache.save()
    assert not path.exists()
    cache.put("j", Prediction(category=Category.MERCADO, confidence=0.9))
    cache.save()
    assert set(json.loads(path.read_text(encoding="utf-8"))) == {"k", "j"}


def test_failed_save_is_retried_on_the_next_save(tmp_path, monkeypatch) -> None:
    import os

    path = tmp_path / "c.json"
    cache = PredictionCache(path)
    cache.put("k", Prediction(category=Category.MERCADO, confidence=0.9))
    real_replace = os.replace

    def broken_replace(src, dst):
        raise OSError("locked")

    monkeypatch.setattr(os, "replace", broken_replace)
    cache.save()
    monkeypatch.setattr(os, "replace", real_replace)
    cache.save()
    assert set(json.loads(path.read_text(encoding="utf-8"))) == {"k"}
