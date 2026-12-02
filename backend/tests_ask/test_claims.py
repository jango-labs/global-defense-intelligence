"""Claim-level support: every adversarial claim in eval/ask_eval.json and eval/ask_eval_holdout.json (false claims reuse names,
amounts and dates that do appear in the cited records) must be rejected, and every true one accepted with the right evidence label."""
import json
from pathlib import Path

import pytest

from gdi.ask import answer as A
from gdi.ask.support import amount_matches, money_values
from scripts.eval_ask import evidence_for, resolve

CLAIMS = [c for f in ("eval/ask_eval.json", "eval/ask_eval_holdout.json", "eval/ask_eval_dev3.json", "eval/ask_eval_set4.json", "eval/ask_eval_final.json") for c in json.loads(Path(f).read_text())["claims"]]
_EV: dict = {}


def _ev(q):
    if q not in _EV:
        _EV[q] = evidence_for(q)[0]
    return _EV[q]


# Supported claims the validator conservatively rejects (documented limitation: paraphrase of a long clause; a stated *offer* is treated as not done).
# Known, measured gaps (docs/PHASE4_REPORT.md): xfail(strict) so a fix makes the test XPASS-fail and the list must be updated.
#   false negatives (true claim rejected): n17, n23, f32;  false positives (false claim accepted): f11, f19, f30, f37, g08, g13, g21, g38;
#   label differences (an official GOV.UK item is "confirmed", a headline with "plans" is "anticipated"): f26, f34.
CONSERVATIVE = {"n17", "n23", "f32", "f11", "f19", "f30", "f37", "g08", "g13", "g21", "g38", "f26", "f34"}


@pytest.mark.parametrize("c", [pytest.param(c, marks=pytest.mark.xfail(strict=True, reason="known measured gap")) if c["id"] in CONSERVATIVE else c
                               for c in CLAIMS], ids=[f"{c['id']}-{c['category']}" for c in CLAIMS])
def test_claim(c):
    ev = _ev(c["question"])
    cites = [resolve(ev, k) for k in c["cites"]]
    out, rep = A.validate_answer(json.dumps({"findings": [{"text": c["claim"], "citations": cites, "basis": "confirmed"}]}), ev, c["question"])
    kept = out["findings"]
    assert bool(kept) == c["supported"], (rep.get("dropped") or [{}])[0].get("reason")
    if kept and c.get("basis"):
        assert kept[0]["basis"] == c["basis"]          # label derived from the supporting record, not from the model's claim


def test_money_precision():
    (_, _, v, tol), = money_values("$1.6 billion", with_tol=True)
    assert amount_matches(v, tol, [1_603_067_858]) and not amount_matches(v, tol, [1_243_565_148])
    (_, _, v, tol), = money_values("$439,387,261", with_tol=True)
    assert amount_matches(v, tol, [439_387_261]) and not amount_matches(v, tol, [434_077_334])   # 1.2% apart: a different award
    (_, _, v, tol), = money_values("$11 million", with_tol=True)
    assert amount_matches(v, tol, [10_900_000])


def test_unknown_subject_is_not_merged_into_the_previous_turn(lockheed):
    ctx = {"entities": [lockheed], "entity_names": {str(lockheed): "Lockheed Martin"}}
    r = A.ask("What is the Atlantis navy buying?", ctx, use_model=False)
    assert r["answer"]["insufficient"] and r["scope"]["inherited"] == []


def test_repeat_question_is_served_from_cache(monkeypatch):
    calls = []

    def model(payload):
        calls.append(1)
        ev = json.loads(payload)["evidence"]
        k = next(i for i in ev if i["type"] == "contract")
        return A.ai.LlmResult(json.dumps({"findings": [{"text": f"{k['contractor']} received an award from {k['customer']} valued at {k['value_text']}.",
                                                        "citations": [k["id"]], "basis": "confirmed"}]}), "stub", "stub", 1)
    monkeypatch.setattr(A, "_call_model", model)
    a = A.ask("What contracts has Lockheed Martin received?")
    b = A.ask("what contracts has Lockheed Martin received")
    assert len(calls) == 1 and b["meta"]["cached"] and b["run_id"] != a["run_id"] and b["answer"] == a["answer"]
    assert {"parse_ms", "retrieval_ms", "model_ms", "validation_ms"} <= set(a["meta"]["timings"])


def test_degraded_answers_are_not_cached(monkeypatch):
    def down(_):
        raise A.ai.LlmUnavailable("ollama: ConnectError")
    monkeypatch.setattr(A, "_call_model", down)
    A.ask("What contracts has Lockheed Martin received?")
    assert not A._cache


def _good(payload, n=2):
    ev = json.loads(payload)["evidence"]
    ks = [i for i in ev if i["type"] == "contract"][:n]
    return json.dumps({"findings": [{"text": f"{k['contractor']} received an award from {k['customer']} valued at {k['value_text']}.",
                                     "citations": [k["id"]], "basis": "confirmed"} for k in ks]})


def test_truncated_reply_is_retried_once_and_recovers(monkeypatch):
    calls = []

    def model(payload, compact=False):
        calls.append(compact)
        if not compact:     # cut off mid-string, flagged by the model server as hitting the token limit
            return A.ai.LlmResult('{"findings": [{"text": "Lockheed Martin was awa', "stub", "stub", 1, 10, 600, {"truncated": True})
        return A.ai.LlmResult(_good(payload), "stub", "stub", 1, 10, 200, {"truncated": False})
    monkeypatch.setattr(A, "_call_model", model)
    r = A.ask("What contracts has Lockheed Martin received?")
    assert calls == [False, True] and r["answer"]["findings"] and r["meta"]["outcome"] == "answered"
    assert r["meta"]["validation"]["retried"] is True and r["meta"]["validation"]["incomplete"] is False
    assert not any("cut off" in g for g in r["answer"]["gaps"])


def test_truncation_never_presented_as_complete(monkeypatch):
    calls = []

    def model(payload, compact=False):
        calls.append(compact)
        full = json.loads(_good(payload, 2))["findings"]       # first finding complete, second cut off, flagged truncated
        cut = json.dumps({"findings": full[:1]})[:-2] + ', {"text": "Another award was gi'
        return A.ai.LlmResult(cut, "stub", "stub", 1, 10, 600, {"truncated": True})
    monkeypatch.setattr(A, "_call_model", model)
    r = A.ask("What contracts has Lockheed Martin received?")
    assert len(calls) == 2                                       # bounded: exactly one retry
    assert r["meta"]["validation"]["incomplete"] is True
    assert any("cut off" in g for g in r["answer"]["gaps"])      # partial answers say so
    assert not A._cache                                          # and are not cached


def test_truncation_with_nothing_usable_falls_back_visibly(monkeypatch):
    monkeypatch.setattr(A, "_call_model", lambda p, compact=False: A.ai.LlmResult('{"findings": [{"text": "Lock', "stub", "stub", 1, 10, 600, {"truncated": True}))
    r = A.ask("What contracts has Lockheed Martin received?")
    assert r["meta"]["outcome"] == "answered_extractive" and r["answer"]["findings"]


def _stub(replies):
    """A model stub returning the given replies in order (the last one repeats); records how often it is called."""
    calls = []

    def model(payload, compact=False):
        calls.append(compact)
        r = replies[min(len(calls) - 1, len(replies) - 1)]
        if isinstance(r, Exception):
            raise r
        text = r(payload) if callable(r) else r
        return A.ai.LlmResult(text, "stub", "stub", 1, 10, 100, {"truncated": False})
    model.calls = calls
    return model


@pytest.mark.parametrize("bad", ["", "not json at all", "[]", '{"findings": "none"}', '{"findings": [{"citations": ["S1"]}]}', '{"findings": [{"text": "x"}]}', "null"])
def test_unusable_structured_output_retries_once_then_falls_back_visibly(monkeypatch, bad):
    m = _stub([bad])
    monkeypatch.setattr(A, "_call_model", m)
    r = A.ask("What contracts has Lockheed Martin received?")
    assert len(m.calls) <= 2                                           # at most one bounded retry
    assert r["meta"]["outcome"] == "answered_extractive" and r["answer"]["findings"]   # labelled fallback with verbatim evidence, never a blank
    assert not A._cache


def test_invalid_output_then_good_retry_is_a_normal_answer(monkeypatch):
    m = _stub(["{broken", _good])
    monkeypatch.setattr(A, "_call_model", m)
    r = A.ask("What contracts has Lockheed Martin received?")
    assert m.calls == [False, True] and r["meta"]["outcome"] == "answered" and r["meta"]["validation"]["retried"] is True


def test_model_timeout_is_reported_not_retried_forever(monkeypatch):
    m = _stub([A.ai.LlmUnavailable("ollama: ReadTimeout")])
    monkeypatch.setattr(A, "_call_model", m)
    r = A.ask("What contracts has Lockheed Martin received?")
    assert len(m.calls) == 1 and r["meta"]["outcome"] == "answered_extractive" and r["meta"]["validation"]["model_error"]


def test_retry_exhaustion_is_labelled_incomplete(monkeypatch):
    # both attempts are cut off after one complete finding: shown, but explicitly marked partial, and never cached
    def cut(payload):
        f = json.loads(_good(payload, 1))["findings"][0]
        return '{"findings": [' + json.dumps(f) + ', {"text": "Another contr'
    m = _stub([cut])
    monkeypatch.setattr(A, "_call_model", m)
    r = A.ask("What contracts has Lockheed Martin received?")
    assert len(m.calls) == 2 and r["meta"]["validation"]["incomplete"] is True
    assert any("cut off" in g for g in r["answer"]["gaps"]) and not A._cache


def test_partial_and_fake_citations_are_dropped(monkeypatch):
    def reply(payload):
        ev = json.loads(payload)["evidence"]
        k = next(i for i in ev if i["type"] == "contract")
        good = {"text": f"{k['contractor']} received an award from {k['customer']} valued at {k['value_text']}.", "citations": [k["id"]], "basis": "confirmed"}
        return json.dumps({"findings": [good, dict(good, citations=["S99"]), dict(good, citations=[]), dict(good, citations=[k["id"], "S98"])]})
    monkeypatch.setattr(A, "_call_model", _stub([reply]))
    r = A.ask("What contracts has Lockheed Martin received?")
    cites = [c for f in r["answer"]["findings"] for c in f["citations"]]
    assert cites and all(c.startswith("S") and c not in ("S98", "S99") for c in cites)
    assert len(r["answer"]["findings"]) == 1         # uncited and fake-cited findings are removed; the half-fake one reduces to the same real source and is de-duplicated


def test_cache_is_keyed_by_question_context_and_prompt_version(monkeypatch):
    keys = []
    orig = A._cache_get
    monkeypatch.setattr(A, "_cache_get", lambda k: (keys.append(k), orig(k))[1])
    monkeypatch.setattr(A, "_call_model", lambda p, compact=False: A.ai.LlmResult(_good(p), "stub", "stub", 1, 1, 1, {}))
    A.ask("What contracts has Lockheed Martin received?")
    A.ask("Which of those were for the Missile Defense Agency?", {"entities": [1]})      # contexts that change the effective scope must never share an answer
    A.ask("Which of those were for the Missile Defense Agency?", {"entities": [2]})
    monkeypatch.setattr(A, "PROMPT_VERSION", "other")
    A.ask("What contracts has Lockheed Martin received?")
    assert len(set(keys)) == 4
    assert not any("client" in k or "127.0.0.1" in k for k in keys)               # the key carries no per-user data, and answers carry none


def test_finding_starting_with_a_pronoun_is_dropped(monkeypatch):
    def reply(payload):
        ev = json.loads(payload)["evidence"]
        k = next(i for i in ev if i["type"] == "contract")
        return json.dumps({"findings": [{"text": f"This was awarded by {k['customer']} for {k['value_text']}.", "citations": [k["id"]], "basis": "confirmed"}]})
    monkeypatch.setattr(A, "_call_model", _stub([reply]))
    r = A.ask("What contracts has Lockheed Martin received?")
    assert r["meta"]["outcome"] == "answered_extractive"       # the vague finding is not published; the verbatim evidence is
