"""Copy gives plain text: Markdown marks are dropped, the words and code stay."""

from shade.plain_text import markdown_to_plain


def test_bold_italic_and_inline_code():
    md = "Use **Redis** for *cache*, __not__ _files_, and `SETEX key 60 v`. ~~old~~"
    assert markdown_to_plain(md) == "Use Redis for cache, not files, and SETEX key 60 v. old"


def test_snake_case_and_math_stay():
    md = "Call my_func_name with a*b*c and 2 * 3"
    assert markdown_to_plain(md) == md


def test_headings_quotes_and_rules():
    md = "## Answer\n\n> Short version\n\n---\n\nDone"
    assert markdown_to_plain(md) == "Answer\n\nShort version\n\nDone"


def test_lists_keep_a_simple_dash_and_numbers():
    md = "* one\n+ two\n  - nested **bold**\n1. first\n2. second"
    assert markdown_to_plain(md) == "- one\n- two\n  - nested bold\n1. first\n2. second"


def test_code_blocks_keep_their_text_as_is():
    md = "Example:\n\n```python\nx = a * b  # **not bold**\nprint(x)\n```\n\nThat's it."
    assert markdown_to_plain(md) == "Example:\n\nx = a * b  # **not bold**\nprint(x)\n\nThat's it."


def test_links_and_images():
    md = "See [docs](https://x.io/a) or <https://y.io> ![logo](https://x.io/l.png)"
    assert markdown_to_plain(md) == "See docs (https://x.io/a) or https://y.io logo"


def test_tables_become_tab_separated_rows():
    md = "| Name | Cost |\n|---|:---:|\n| **A** | 1 |\n| B | 2 |"
    assert markdown_to_plain(md) == "Name\tCost\nA\t1\nB\t2"


def test_escaped_marks_stay_as_characters():
    assert markdown_to_plain(r"5 \* 3 and \_x\_") == "5 * 3 and _x_"


def test_extra_blank_lines_are_squeezed():
    assert markdown_to_plain("a\n\n\n\n## b\n\n") == "a\n\nb"
