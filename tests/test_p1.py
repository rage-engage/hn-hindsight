from hns import guards
from hns.passes.p1_discover import WindowInfo, bucket_share, check_schema, validate_filter
from hns.schemas.p1 import SCHEMA, normalize

WINDOW = """#S 100 | 2025-01-01 | pts 10 | cmts 2 | example.com | Rust 2.0 released
#C 101 ^100 | Compile times are still terrible, tptacek2 was right.
#C 102 ^101 | Rust will replace C++ in 10 years.
#S 200 | 2025-01-01 | pts 50 | cmts 1 | gov.example | Senate passes AI bill
#C 201 ^200 | This regulation will fail.
#S 300 | 2025-01-01 | pts 1 | cmts 0 | self | Ask HN: favourite editor?
"""


def info() -> WindowInfo:
    root = {100: 100, 101: 100, 102: 100, 200: 200, 201: 200, 300: 300}
    return WindowInfo("t", "w0001", "x", 1000, {100, 200, 300}, set(root), root, 3, handles={"tptacek2", "rust"})


def raw() -> dict:
    return {
        "labels": [
            {"id": 100, "b": "A1", "t": "Rust Release"},
            {"id": 200, "b": "C1", "t": "ai-bill"},
            {"id": 999, "b": "A1", "t": "ghost"},
            {"id": 100, "b": "A7", "t": "dup"},
        ],
        "meta_ids": [300, 101],
        "entities": [
            {"n": "rust", "k": "language", "al": ["Rust"], "c": 2, "pos": 1, "neg": 1, "neu": 0, "ev": [101, 102, 555]},
            {"n": "senate ai bill", "k": "political", "al": [], "c": 1, "pos": 0, "neg": 1, "neu": 0, "ev": [201]},
            {"n": "some person", "k": "person", "al": [], "c": 1, "pos": 1, "neg": 0, "neu": 0, "ev": [101]},
            {"n": "ai safety", "k": "concept", "al": [], "c": 1, "pos": 0, "neg": 1, "neu": 0, "ev": [201]},
            {"n": "gdpr", "k": "other", "al": [], "c": 1, "pos": 0, "neg": 1, "neu": 0, "ev": [101]},
        ],
        "newcomers": ["rust"],
        "moments": [{"what": "Rust 2.0 released", "ev": [100]}, {"what": "AI bill passes", "ev": [200]}],
        "predictions": [
            {"cid": 102, "entity": "rust", "claim": "will_replace", "horizon": "10y", "gist": "Rust replaces C++ within ten years"},
            {"cid": 201, "entity": "ai bill", "claim": "will_fail", "horizon": "", "gist": "the bill fails"},
            {"cid": 777, "entity": "x", "claim": "will_fail", "horizon": "", "gist": "bad id"},
        ],
        "retrospectives": [{"cid": 101, "entity": "rust", "kind": "turned_out", "year": 0}],
        "complaints": [{"cid": 101, "entity": "rust", "kind": "complaint", "issue": "compile-times tptacek2", "sev": 5}],
    }


def test_schema_accepts_and_rejects():
    assert check_schema(raw(), SCHEMA) == []
    bad = raw()
    bad["labels"][0]["b"] = "Z9"
    del bad["moments"]
    errs = check_schema(bad, SCHEMA)
    assert any("missing moments" in e for e in errs) and any("not in enum" in e for e in errs)


def test_validate_filter_enforces_rules():
    clean, rep = validate_filter(raw(), info(), WINDOW)
    labels = {x["id"]: x for x in clean["labels"]}
    assert set(labels) == {100, 200}  # bad id dropped, dup dropped, C1 still labeled (count-only)
    assert labels[100]["t"] == "rust-release"
    assert clean["meta_ids"] == [300]
    names = [e["n"] for e in clean["entities"]]
    assert names == ["rust"]  # political kind, person kind, C1-only evidence and political name all dropped
    assert clean["entities"][0]["ev"] == [101, 102]
    assert [m["what"] for m in clean["moments"]] == ["Rust 2.0 released"]
    assert [p["cid"] for p in clean["predictions"]] == [102]
    assert clean["complaints"][0]["sev"] == 3
    assert "tptacek2" not in clean["complaints"][0]["issue"] and "[user]" in clean["complaints"][0]["issue"]
    assert rep["entities_dropped_person"] == 1 and rep["entities_dropped_political"] == 1
    norm = normalize(clean)
    assert norm["entities"][0]["sentiment"]["net"] == 0
    assert norm["predictions"][0]["horizon"] == "10y"


def test_bucket_share_is_deterministic():
    clean, _ = validate_filter(raw(), info(), WINDOW)
    bs = bucket_share(clean["labels"], info())
    assert bs["n_stories"] == {"A1": 1, "C1": 1, "none": 1}
    assert bs["n_comments"] == {"A1": 2, "C1": 1}


def test_guards():
    assert guards.is_political("EU AI Act fines")
    assert guards.is_political("Senate hearing")
    assert not guards.is_political("DMA transfers on the RP2040")
    assert not guards.is_political("dogecoin price")
    assert guards.username_hits("as tptacek2 said", {"tptacek2"}) == ["tptacek2"]
    assert guards.username_hits("rust is great", {"rust"}) == []
