from hns.schemas.ai import parse

IDS = {101, 102, 103, 104, 105}


def test_parse_golden_lines():
    text = """101 openai:cur:-1 anthropic:con:+1 sw:openai>anthropic:considering why:decline-
102 openai:cur:-1 anthropic:non:+2 lock:contract why:coding+
103 openai/gpt-4:frm:-1 google/gemini-2.5-pro:cur:+1 sw:openai>google:completed
104 openai:unk:-2 why:politics
999 openai:cur:+1
105 banana:cur:+1 openai:cur:+5 bogus
"""
    recs, rep = parse(text, IDS)
    assert set(recs) == {101, 102, 103, 104, 105}
    assert recs[101]["m"] == [{"p": "openai", "mod": None, "rel": "current", "sent": -1},
                              {"p": "anthropic", "mod": None, "rel": "considering_using", "sent": 1}]
    assert recs[101]["sw"] == [{"from": "openai", "to": "anthropic", "st": "considering"}]
    assert recs[101]["asp"] == [{"a": "quality_decline", "pol": "-"}]
    assert recs[102]["lock"] == "enterprise_contract"
    assert recs[103]["m"][0]["mod"] == "gpt-4" and recs[103]["m"][1]["mod"] == "gemini-2.5-pro"
    # politics is count-only: sentiment zeroed, no other aspects
    assert recs[104]["m"][0]["sent"] == 0 and recs[104]["asp"] == [{"a": "politics", "pol": "-"}]
    assert recs[105]["m"] == [{"p": "openai", "mod": None, "rel": "current", "sent": 2}]  # clamped
    assert rep["bad_cid"] == 1 and rep["unknown_tokens"] == 2
