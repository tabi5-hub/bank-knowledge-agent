import frontmatter

from northwind_agent.attribution import Claim, missing_numbers, split_claims
from northwind_agent.config import DOCS_DIR

CREDIT, MORTGAGE = "Consumer Credit Policy", "Mortgage Underwriting Standard"
# The sentence from the demo screenshot: the 600 to 619 rule is not in the cited document.
MISATTRIBUTED = (
    "Senior underwriter exceptions may approve scores 600–619 (personal loans) or 640–659 "
    f"(mortgages) with mitigating factors [{MORTGAGE}]."
)


def sources():
    names = ("policy-lending-credit", "standard-mortgage-underwriting")
    posts = [frontmatter.load(DOCS_DIR / f"{name}.md") for name in names]
    return [(post["title"], post.content) for post in posts]


def test_splits_at_citations_and_groups_adjacent_ones():
    answer = f"- Minimum is 620 [{CREDIT}].\n- Both apply [{CREDIT}] [{MORTGAGE}].\nTail."
    assert split_claims(answer) == [
        Claim("Minimum is 620", (CREDIT,)),
        Claim("Both apply", (CREDIT, MORTGAGE)),
    ]


def test_number_check_catches_the_misattributed_exception():
    (claim,) = split_claims(MISATTRIBUTED)
    assert missing_numbers(claim, sources()) == ["600", "619"]


def test_number_check_accepts_the_corrected_attribution():
    corrected = (
        f"Exceptions may approve scores 600–619 for personal loans [{CREDIT}]. "
        f"For mortgages the range is 640–659 [{MORTGAGE}]."
    )
    assert [missing_numbers(c, sources()) for c in split_claims(corrected)] == [[], []]


def test_number_formats_match():
    claim = Claim("It costs €10 and the limit is 5000", ("T",))
    assert missing_numbers(claim, [("T", "€10.00 up to €5,000")]) == []
