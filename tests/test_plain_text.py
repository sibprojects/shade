"""Copy gives plain text: what the answer shows, without Markdown marks."""

import pytest

from shade.ui.plain_text import markdown_to_plain

pytestmark = pytest.mark.usefixtures("qapp")


def test_bold_italic_and_inline_code():
    md = "Use **Redis** for *cache*, __not__ _files_, and `SETEX key 60 v`. ~~old~~"
    assert markdown_to_plain(md) == "Use Redis for cache, not files, and SETEX key 60 v. old"


def test_snake_case_and_spaced_math_stay():
    md = "Call my_func_name with 2 * 3 * 4"
    assert markdown_to_plain(md) == md


def test_headings_quotes_rules_and_paragraphs():
    md = "## Answer\n\n> Short version\n\n---\n\nFirst line\nsame paragraph\n\nTotal\n===\n\nDone"
    assert markdown_to_plain(md) == "Answer\n\nShort version\n\nFirst line same paragraph\n\nTotal\n\nDone"


def test_heading_ending_with_hash_keeps_it():
    assert markdown_to_plain("## Learn C#") == "Learn C#"


def test_lists_get_dashes_numbers_nesting_and_checkboxes():
    md = "* one\n+ two\n  - nested **bold**\n\n1. first\n2. second\n\n- [x] done\n- [ ] todo"
    assert markdown_to_plain(md) == (
        "- one\n\n- two\n  - nested bold\n\n1. first\n2. second\n\n- [x] done\n- [ ] todo")


def test_code_blocks_keep_their_text_as_is():
    md = "Example:\n\n```python\nx = a * b  # **not bold**\n\n    print(x)\n```\n\nThat's it."
    assert markdown_to_plain(md) == "Example:\n\nx = a * b  # **not bold**\n\n    print(x)\n\nThat's it."


def test_indented_and_quoted_code():
    assert markdown_to_plain("Code:\n\n    x = __init__\n    * item") == "Code:\n\nx = __init__\n* item"
    assert markdown_to_plain("> ```py\n> x = a*b*c\n> ```") == "x = a*b*c"


def test_longer_fence_keeps_inner_fences():
    md = "````md\n```py\nx=1\n```\n````\n\n**b**"
    assert markdown_to_plain(md) == "```py\nx=1\n```\n\nb"


def test_links_and_images():
    md = "See [docs](https://x.io/a) or <https://y.io> ![logo](https://x.io/l.png)"
    assert markdown_to_plain(md) == "See docs (https://x.io/a) or https://y.io"


def test_tables_become_tab_separated_rows():
    md = "Costs:\n\n| Name | Cost |\n|---|:---:|\n| **A** | 1 |\n| a \\| b | `x\\|y` |\n\nEnd"
    assert markdown_to_plain(md) == "Costs:\n\nName\tCost\nA\t1\na | b\tx|y\n\nEnd"


def test_escapes_and_backslashes_in_code():
    assert markdown_to_plain(r"5 \* 3 and \_x\_, `grep \* file`") == r"5 * 3 and _x_, grep \* file"


def test_extra_blank_lines_are_squeezed():
    assert markdown_to_plain("a\n\n\n\n## b\n\n") == "a\n\nb"


# ---- deep review regressions ----------------------------------------------


def test_separate_code_blocks_stay_separate():
    md = "```py\na = 1\n```\n\n```sh\nls\n```"
    assert markdown_to_plain(md) == "a = 1\n\nls"
    md = "Text\n\n    code\n\n```\nfenced\n```"
    assert markdown_to_plain(md) == "Text\n\ncode\n\nfenced"


def test_angle_brackets_are_text_not_html():
    assert markdown_to_plain("Use <T> generics in List<String> ok") == "Use <T> generics in List<String> ok"


def test_link_url_once_for_formatted_link_text():
    assert markdown_to_plain("[**bold** docs](https://x.io) next") == "bold docs (https://x.io) next"


def test_email_autolink_is_not_repeated():
    assert markdown_to_plain("Mail <a@b.com>") == "Mail a@b.com"


def test_list_item_paragraphs_stay_in_the_item():
    assert markdown_to_plain("1. a\n\n   b\n2. c\n\nAfter") == "1. a\n   b\n2. c\n\nAfter"


def test_nbsp_becomes_a_space():
    assert markdown_to_plain("x&nbsp;y") == "x y"


def test_blank_lines_at_the_end_of_code_are_dropped():
    assert markdown_to_plain("```py\nx=1\n\n\n```") == "x=1"
    assert markdown_to_plain("```py\nx=1\n\n\n```\n\nEnd") == "x=1\n\nEnd"


def test_nothing_visible_gives_empty_text():
    assert markdown_to_plain("```py\n") == ""
    assert markdown_to_plain("![img](x.png)") == ""


# ---- simplify round: one code-block grouping for screen and copy ------------


def test_code_blocks_split_by_a_rule_stay_apart():
    assert markdown_to_plain("```py\na\n```\n\n---\n\n```py\nb\n```") == "a\n\nb"


def test_table_row_with_empty_cells_is_kept():
    assert markdown_to_plain("| a | b |\n|---|---|\n|  |  |\n\nafter") == "a\tb\n\t\n\nafter"


def test_bare_www_link_is_not_repeated():
    assert markdown_to_plain("See www.example.com now") == "See www.example.com now"


def test_list_paragraph_lines_up_with_its_item_text():
    assert markdown_to_plain("- a\n  - b\n\n    more b") == "- a\n  - b\n    more b"
