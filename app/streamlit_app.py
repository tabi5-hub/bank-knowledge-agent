"""Chat UI. Run: uv run streamlit run app/streamlit_app.py

Retrieval and answering live in northwind_agent.pipeline. This file only displays them.
"""

import time

import streamlit as st

from northwind_agent import bootstrap, demo, pipeline
from northwind_agent.access import LEVELS
from northwind_agent.answer import UNKNOWN
from northwind_agent.config import Settings

# (button label, question)
EXAMPLES = {
    "public": [
        ("Deposit penalty", "What is the early withdrawal penalty on a 24-month fixed deposit?"),
        (
            "Credit score (blocked: staff only)",
            "What is the minimum credit score for a personal loan?",
        ),
        ("Car leasing (not offered)", "Does Northwind offer car leasing?"),
    ],
    "staff": [
        (
            "Credit score (blocked for public)",
            "What is the minimum credit score for a personal loan?",
        ),
        ("Goodwill limit", "How much goodwill can frontline staff offer for a complaint?"),
    ],
    "compliance": [
        ("Sanctions threshold", "What is the sanctions fuzzy match threshold?"),
        ("Structuring alert", "What cash deposit pattern triggers a structuring alert?"),
    ],
}

HOW_IT_WORKS = """
1. Documents your role may not read are filtered out **before** the search.
2. Search combines meaning (dense vectors) and exact words (BM25).
3. A reranker keeps the best 5 chunks.
4. The LLM answers from those chunks only, with citations that are checked.

Each question is answered on its own: follow-ups do not see earlier messages.
History is kept separately for each role.

The role picker is a **demo control, not a login**.
"""


def ask(question: str, role: str, audit: bool) -> dict:
    entry = {"question": question, "audit": audit, "result": None, "error": None}
    settings = None
    try:
        settings = Settings()
        llm = pipeline.build_llm(settings)
        entry["result"] = pipeline.ask_question(question, role, audit, settings, llm)
    except Exception as error:  # keep the chat alive; the visitor never sees the exception text
        reference = demo.new_reference()
        demo.log_error(settings, error, reference, role, audit)
        entry["error"] = demo.friendly_error(error, reference)
    return entry


@st.cache_resource(show_spinner="Building the search index. This happens once per start...")
def build_index() -> bool:
    return bootstrap.ensure_index(Settings())


@st.cache_resource
def daily_counter() -> demo.DailyCounter:
    """One counter for every visitor of this process."""
    return demo.DailyCounter()


def show_sources(result: pipeline.Result) -> None:
    if not result.hits:
        return
    cited = {hit.title for hit in result.answer.sources}
    label = "Sources" if cited else "Searched, but not used"
    with st.expander(f"{label} ({len(result.hits)} chunks)"):
        for hit in result.hits:
            marks = " · **document cited**" if hit.title in cited else ""
            if hit.superseded_by:
                marks += f" · :orange[superseded by {hit.superseded_by}]"
            st.markdown(f"**{hit.title}** · `{hit.source}` · access: `{hit.access_level}`{marks}")
            st.code(hit.text, language=None, wrap_lines=True, height=200)


def show_reply(entry: dict) -> None:
    with st.chat_message("assistant"):
        if entry["audit"]:
            st.caption("Audit mode: superseded documents were included.")
        if entry["error"]:
            st.error(entry["error"], icon=":material/error:")
            return
        result = entry["result"]
        if result.answer.rejected_reply is not None:
            st.warning(
                f"{UNKNOWN}. The model's reply was withheld because it failed the citation check.",
                icon=":material/block:",
            )
        elif result.answer.text == UNKNOWN:
            st.info(
                f"{UNKNOWN}. The documents available to this role do not answer that.",
                icon=":material/help:",
            )
        else:
            st.markdown(result.answer.text)
            titles = dict.fromkeys(hit.title for hit in result.answer.sources)
            st.caption("Citations: " + "; ".join(titles))
        show_sources(result)


def show_question(question: str) -> None:
    with st.chat_message("user"):
        st.markdown(question)


st.set_page_config(
    page_title="Northwind Bank Knowledge Agent", page_icon=":material/account_balance:"
)

with st.sidebar:
    role = st.radio("Role", LEVELS)
    audit = st.toggle("Include superseded (audit)")
    st.subheader("How it works")
    st.markdown(HOW_IT_WORKS)

demo.export_secrets(st.secrets)
demo_settings = demo.DemoSettings()
if demo_settings.mode:
    st.warning(demo.BANNER, title=demo.BANNER_TITLE, icon=":material/info:")

st.title("Northwind Bank Knowledge Agent")
st.caption("A fictional bank. All documents are invented.")

if demo_settings.mode:
    # A public host starts without an index. The first visitor waits while it is built.
    try:
        build_index()
    except Exception as error:
        reference = demo.new_reference()
        demo.log_error(None, error, reference, "-", False)
        st.error(demo.friendly_error(error, reference), icon=":material/error:")
        st.stop()

st.markdown(f"**Example questions for `{role}`**")
clicked = None
for column, (label, question) in zip(st.columns(len(EXAMPLES[role])), EXAMPLES[role], strict=True):
    if column.button(label, help=question, key=f"{role}-{label}", width="stretch"):
        clicked = question
if role == "public":
    st.caption(
        "A blocked question and an unanswerable one look the same on purpose: "
        "the agent does not reveal that restricted documents exist."
    )

# One history per role, so switching role never leaves restricted text on screen.
history = st.session_state.setdefault("history", {level: [] for level in LEVELS})[role]
for entry in history:
    show_question(entry["question"])
    show_reply(entry)

question = st.chat_input(f"Ask as {role}") or clicked
if question:
    usage = st.session_state.setdefault("usage", demo.Usage())
    notice = demo.admit(usage, daily_counter(), demo_settings, time.monotonic())
    if notice:
        # The question is neither shown nor kept, so no unanswered question stays in the chat.
        # The model is not called.
        st.info(notice, icon=":material/hourglass_top:")
    else:
        show_question(question)
        with st.spinner("Searching and answering..."):
            entry = ask(question, role, audit)
        history.append(entry)
        show_reply(entry)
