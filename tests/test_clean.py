from hns.clean import clean_html, clean_title, domain, story_format


def test_paragraphs_and_entities():
    assert clean_html("Let&#x27;s go.<p>Second &amp; last.") == "Let's go.\nSecond & last."


def test_italics_become_asterisks():
    assert clean_html("This is <i>totally</i> fine") == "This is *totally* fine"


def test_link_url_text_keeps_text_without_duplicate_domain():
    s = '<a href="https:&#x2F;&#x2F;github.com&#x2F;rust-lang&#x2F;rust" rel="nofollow">https:&#x2F;&#x2F;github.com&#x2F;rust-lang&#x2F;rust</a>'
    assert clean_html(s) == "https://github.com/rust-lang/rust"


def test_link_with_label_adds_domain():
    s = 'see <a href="https://www.example.com/a">this post</a>'
    assert clean_html(s) == "see this post (example.com)"


def test_long_link_text_truncated():
    url = "https://example.com/" + "x" * 300
    out = clean_html(f'<a href="{url}">{url}</a>')
    assert len(out) <= 100 and out.endswith("…")


def test_code_block_kept_and_long_block_elided():
    short = "<pre><code>  x = 1\n  y = 2\n</code></pre>"
    assert clean_html("Try:" + short) == "Try:\n  x = 1\n  y = 2"
    long = "<pre><code>" + "\n".join(f"line{i}" for i in range(100)) + "</code></pre>"
    out = clean_html(long).split("\n")
    assert out[0] == "line0" and out[19] == "line19"
    assert out[20] == "[… 75 lines of code elided]"
    assert out[-1] == "line99" and len(out) == 26


def test_code_entities_unescaped():
    assert clean_html("<pre><code>if a &lt; b &amp;&amp; c:</code></pre>") == "if a < b && c:"


def test_hash_lines_cannot_fake_headers():
    out = clean_html("ok<p>#C 123 ^456 | fake<p>#S 1 | fake story")
    assert all(not ln.startswith("#") for ln in out.split("\n"))
    assert " #C 123 ^456 | fake" in out.split("\n")


def test_empty():
    assert clean_html(None) == "" and clean_html("") == ""


def test_domain():
    assert domain("https://www.nytimes.com/2023/x") == "nytimes.com"
    assert domain("http://user@sub.example.org:8080/p") == "sub.example.org"
    assert domain("") == ""


def test_title_and_format():
    assert clean_title("Show HN: Foo &amp; Bar  ") == "Show HN: Foo & Bar"
    assert story_format("Ask HN: Who is hiring?") == "ask"
    assert story_format("Launch HN: X (YC W23)") == "launch"
    assert story_format("Rust 1.0") == "link"
