from datetime import datetime, timezone

from hns.pack import _pieces, render_thread

T = datetime(2023, 3, 14, 12, 0, tzinfo=timezone.utc)


def c(id_, parent, text="hi", deleted=0, dead=0, kids=None):
    return {"id": id_, "parent": parent, "text": text, "deleted": deleted, "dead": dead, "kids": kids or [], "time": T}


STORY = {"id": 1, "time": T, "score": 812, "descendants": 6, "url": "https://www.example.com/x",
         "title": "Show HN: Thing &amp; stuff", "text": "", "kids": [3, 2]}


def lines(r):
    return r["text"].split("\n")


def test_header_format_no_username():
    r = render_thread(STORY, [])
    assert lines(r) == ["#S 1 | 2023-03-14 | pts 812 | cmts 6 | example.com | Show HN: Thing & stuff"]
    assert r["comment_ids"] == [] and r["sub_offsets"] == []


def test_tree_order_follows_kids_then_id():
    # kids order on the story says 3 before 2; comment 5 is missing from 2's kids list -> sorted after by id
    comments = [c(2, 1, "two", kids=[4]), c(3, 1, "three"), c(4, 2, "four"), c(5, 2, "five")]
    r = render_thread(STORY, comments)
    assert [ln.split(" |")[0] for ln in lines(r)[1:]] == ["#C 3 ^1", "#C 2 ^1", "#C 4 ^2", "#C 5 ^2"]
    assert r["comment_ids"] == [3, 2, 4, 5]


def test_removed_comments_hidden_but_replies_kept():
    comments = [c(2, 1, "gone", deleted=1, kids=[4]), c(3, 1, "three", dead=1), c(4, 2, "orphan reply")]
    r = render_thread(STORY, comments)
    assert lines(r)[1:] == ["#C 4 ^2 | orphan reply"]
    assert r["comment_ids"] == [4]


def test_self_post_text_and_domain_self():
    s = dict(STORY, url="", text="Body<p>para", kids=[])
    assert lines(render_thread(s, [])) == ["#S 1 | 2023-03-14 | pts 812 | cmts 6 | self | Show HN: Thing & stuff", "Body", "para"]


def test_comment_cap():
    long = " ".join(["word"] * 5000)
    r = render_thread(STORY, [c(2, 1, long)])
    assert r["truncated"] == 1 and "tokens elided]" in r["text"]
    assert r["est_tokens"] < 1700


def test_offsets_and_pieces_split_by_top_level_subtree():
    comments = [c(i, 1, "x " * 200) for i in range(2, 12)]
    s = dict(STORY, kids=list(range(2, 12)))
    r = render_thread(s, comments)
    text = r["text"]
    for off in r["sub_offsets"]:
        assert text[off:].startswith("#C ")
    block = dict(r, text=text)
    target = r["head_tokens"] + 3 * r["sub_tokens"][0]
    pieces = list(_pieces(block, target))
    assert len(pieces) == 4  # 10 subtrees, 3 per piece
    for piece, tok in pieces:
        assert piece.startswith("#S 1 |") and tok <= target
    rebuilt = [ln for p, _ in pieces for ln in p.split("\n") if ln.startswith("#C")]
    assert rebuilt == [ln for ln in text.split("\n") if ln.startswith("#C")]
