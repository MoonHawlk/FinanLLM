"""The interactive manual (`docs/manual/index.html`) is checked like code.

Conventions the page follows and these tests enforce:

- Required sections are `<section id="...">` elements (ids below are stable deep links).
- Procedure steps are the `<li>` children of `.procedure ol`. A step starts with an imperative
  verb from `VERBS` and has at most 20 words. A `<code>` span counts as one word (a technical
  name, as in ASD-STE100); a `.result` span ("Result: ...") is the expected result and is not
  counted. WARNING/CAUTION/NOTE blocks sit outside the steps.
- Pattern rows are `tr.pattern-row` with an id `pattern-<slug>` and cells `data-col="why"` and
  `data-col="tradeoff"`.
- Recorded demo payloads are `<script type="application/json" id="recorded-...">` objects
  `{method, path, request, status, response}`; the tests replay each request against the API
  on the same data (sample CSV, fake LLM) and require the same answer.
- Architecture panels read `<script type="application/json" id="arch-nodes">`.

Aggregate assertions collect offenders, so content edits never change the test count.
"""

import json
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest
import typer
from fastapi.testclient import TestClient
from pydantic import TypeAdapter

from finanllm.api import create_api
from finanllm.api.schemas import HealthOut, PredictionOut, RedactOut, SummaryOut
from finanllm.bootstrap import build_context, load_initial_data
from finanllm.cli import app as cli_app
from finanllm.config import Settings
from finanllm.presentation.tokens import COLOR_ROLES, SERIES_SLOTS, load_theme

ROOT = Path(__file__).resolve().parents[2]
MANUAL = ROOT / "docs" / "manual" / "index.html"
MERMAID_URL = "https://cdn.jsdelivr.net/npm/mermaid@11.17.2/dist/mermaid.min.js"

REQUIRED_SECTIONS = (
    "system",
    "architecture",
    "patterns",
    "procedures-normal",
    "procedures-integration",
    "procedures-abnormal",
    "checklists",
    "demos",
    "decisions",
    "security",
    "roadmap",
    "improvements",
)
REQUIRED_PATTERNS = (
    "ports-and-adapters",
    "composition-root",
    "repository",
    "strategy",
    "factory",
    "anti-corruption-mapping",
    "registry",
    "presenter",
    "design-tokens",
    "cache-aside",
    "contract-tests",
    "test-double",
    "settings-object",
)
_VERB_LIST = """
    add allow ask build call change check choose clone close complete confirm copy create
    delete disable download edit enable enter expect export find generate give install keep
    leave let load make move open paste pick point press pull push put read rebuild record
    reload remove replace reset restart restore review rotate run save see select send serve
    set start stop tick type unset update use verify wait write
"""
VERBS = frozenset(_VERB_LIST.split())
VOID = frozenset({"area", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source"})


@dataclass
class Node:
    tag: str
    attrs: dict[str, str]
    children: list["Node | str"] = field(default_factory=list)

    def classes(self) -> set[str]:
        return set(self.attrs.get("class", "").split())

    def walk(self) -> "list[Node]":
        found = [self]
        for child in self.children:
            if isinstance(child, Node):
                found.extend(child.walk())
        return found

    def text(self) -> str:
        return "".join(c if isinstance(c, str) else c.text() for c in self.children)


class _TreeBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("#root", {})
        self._stack = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = Node(tag, {k: v or "" for k, v in attrs})
        self._stack[-1].children.append(node)
        if tag not in VOID:
            self._stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._stack[-1].children.append(Node(tag, {k: v or "" for k, v in attrs}))

    def handle_endtag(self, tag: str) -> None:
        if tag in VOID:
            return
        for depth in range(len(self._stack) - 1, 0, -1):
            if self._stack[depth].tag == tag:
                del self._stack[depth:]
                return
        raise AssertionError(f"unmatched </{tag}>")

    def handle_data(self, data: str) -> None:
        self._stack[-1].children.append(data)


@pytest.fixture(scope="module")
def html() -> str:
    return MANUAL.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def doc(html: str) -> Node:
    builder = _TreeBuilder()
    builder.feed(html)
    builder.close()
    return builder.root


@pytest.fixture(scope="module")
def nodes(doc: Node) -> list[Node]:
    return doc.walk()


def _json_script(nodes: list[Node], element_id: str) -> Any:
    (script,) = [n for n in nodes if n.tag == "script" and n.attrs.get("id") == element_id]
    assert script.attrs.get("type") == "application/json"
    return json.loads(script.text())


def _ids(nodes: list[Node]) -> set[str]:
    return {n.attrs["id"] for n in nodes if "id" in n.attrs}


def test_required_sections_exist(nodes: list[Node]) -> None:
    sections = {n.attrs.get("id") for n in nodes if n.tag == "section"}
    assert [s for s in REQUIRED_SECTIONS if s not in sections] == []


def test_ids_are_unique(nodes: list[Node]) -> None:
    ids = [n.attrs["id"] for n in nodes if "id" in n.attrs]
    assert sorted({i for i in ids if ids.count(i) > 1}) == []


def _step_words(li: Node) -> list[str]:
    words: list[str] = []
    for child in li.children:
        if isinstance(child, str):
            words.extend(child.split())
        elif child.tag == "code":
            words.append("<code>")
        elif "result" not in child.classes():
            words.extend(_step_words(child))
    return words


def _procedure_steps(nodes: list[Node]) -> list[Node]:
    steps: list[Node] = []
    for proc in (n for n in nodes if "procedure" in n.classes()):
        for ol in (n for n in proc.walk() if n.tag == "ol"):
            steps.extend(c for c in ol.children if isinstance(c, Node) and c.tag == "li")
    return steps


def test_procedures_have_steps(nodes: list[Node]) -> None:
    assert len(_procedure_steps(nodes)) >= 60


def test_procedure_steps_are_short_imperatives(nodes: list[Node]) -> None:
    offenders = []
    for li in _procedure_steps(nodes):
        words = _step_words(li)
        first = words[0].strip(".,:;").casefold() if words else ""
        if not words or len(words) > 20 or first not in VERBS:
            offenders.append(f"{len(words)} words: {' '.join(words)}")
    assert offenders == []


def test_results_are_labelled(nodes: list[Node]) -> None:
    results = [n for n in nodes if "result" in n.classes()]
    assert results
    assert [r.text() for r in results if not r.text().strip().startswith("Result:")] == []


def test_advisory_blocks_carry_a_text_label(nodes: list[Node]) -> None:
    blocks = [n for n in nodes if n.classes() & {"warning", "caution", "note"} and n.tag == "aside"]
    assert {kind for b in blocks for kind in b.classes() & {"warning", "caution", "note"}} == {
        "warning",
        "caution",
        "note",
    }
    offenders = [
        b.text()[:60]
        for b in blocks
        if not any(b.text().strip().startswith(label) for label in ("WARNING", "CAUTION", "NOTE"))
    ]
    assert offenders == []


def test_advisory_blocks_are_not_inside_steps(nodes: list[Node]) -> None:
    inside = [
        n for li in _procedure_steps(nodes) for n in li.walk()[1:] if n.tag in {"aside", "ol"}
    ]
    assert inside == []


def _internal_links(html: str, nodes: list[Node]) -> set[str]:
    links = {n.attrs["href"][1:] for n in nodes if n.attrs.get("href", "").startswith("#")}
    arch = _json_script(nodes, "arch-nodes")
    links |= {p for node in arch.values() for p in (f"pattern-{s}" for s in node["patterns"])}
    return links - {""}


def test_internal_links_resolve(html: str, nodes: list[Node]) -> None:
    assert sorted(_internal_links(html, nodes) - _ids(nodes)) == []


def test_every_required_pattern_has_why_and_tradeoff(nodes: list[Node]) -> None:
    rows = {n.attrs.get("id", ""): n for n in nodes if "pattern-row" in n.classes()}
    assert [p for p in REQUIRED_PATTERNS if f"pattern-{p}" not in rows] == []
    offenders = []
    for row_id, row in rows.items():
        cells = {c.attrs.get("data-col"): c.text().strip() for c in row.walk() if c.tag == "td"}
        for col in ("where", "problem", "why", "tradeoff"):
            if not cells.get(col):
                offenders.append(f"{row_id}: {col}")
    assert offenders == []


def test_architecture_nodes_are_complete(nodes: list[Node]) -> None:
    arch = _json_script(nodes, "arch-nodes")
    offenders = [
        key
        for key, node in arch.items()
        if not (node["title"] and node["responsibilities"] and node["files"])
    ]
    assert offenders == []
    listed = {n.attrs["data-node"] for n in nodes if "data-node" in n.attrs}
    assert sorted(set(arch) - listed) == []  # every node has a text-fallback entry
    assert sorted(listed - set(arch)) == []


PATH = re.compile(r"(?<![\w/.:-])(?:src/finanllm|tests|docs|data)/[\w./-]*\w")


def test_cited_paths_exist(html: str) -> None:
    cited = set(PATH.findall(html))
    assert len(cited) >= 30
    assert sorted(p for p in cited if not (ROOT / p).exists()) == []


def test_cli_commands_exist(nodes: list[Node]) -> None:
    known = {c.name or c.callback.__name__ for c in cli_app.registered_commands if c.callback}
    used = {
        m.group(1)
        for n in nodes
        if n.tag == "code"
        for m in re.finditer(r"\bfinanllm ([a-z][a-z-]*)", n.text())
    }
    assert used
    assert sorted(used - known) == []


ROOT_FILES = re.compile(
    r"(?<![\w/.-])(pyproject\.toml|Dockerfile|docker-compose\.yml|dashboard\.toml|\.env\.example"
    r"|uv\.lock|README\.md|SECURITY\.md|AGENTS\.md)(?![\w.-])"
)


def test_cited_root_files_exist(html: str) -> None:
    cited = set(ROOT_FILES.findall(html))
    assert {"pyproject.toml", "Dockerfile", "docker-compose.yml"} <= cited
    assert sorted(f for f in cited if not (ROOT / f).is_file()) == []


def test_cli_flags_exist(nodes: list[Node]) -> None:
    group = typer.main.get_command(cli_app)
    flags = {"--help"}
    for command in group.commands.values():  # type: ignore[attr-defined]
        for param in command.params:
            flags.update(o for o in (*param.opts, *param.secondary_opts) if o.startswith("--"))
    used = {
        flag
        for n in nodes
        if n.tag == "code" and re.search(r"\bfinanllm [a-z]", n.text())
        for flag in re.findall(r"(?<!\S)--[a-z][a-z-]*", n.text().rsplit("finanllm ", 1)[1])
    }
    assert used
    assert sorted(used - flags) == []


def test_environment_variables_are_real_settings(html: str) -> None:
    fields = {name.upper() for name in Settings.model_fields}
    used = set(re.findall(r"FINANLLM_([A-Z0-9_]+)", html))
    assert sorted(used - fields) == []


def test_only_the_pinned_mermaid_is_loaded_from_outside(nodes: list[Node]) -> None:
    offenders = []
    for n in nodes:
        url = n.attrs.get("src") or (n.attrs.get("href") if n.tag == "link" else None)
        if not url or not re.match(r"^(https?:)?//", url):
            continue
        if url != MERMAID_URL or not n.attrs.get("integrity", "").startswith("sha384-"):
            offenders.append(url)
    assert offenders == []
    assert any(n.attrs.get("src") == MERMAID_URL for n in nodes)


def test_checklists_are_tickable_and_unique(nodes: list[Node]) -> None:
    lists = [n for n in nodes if "checklist" in n.classes() and n.tag == "ul"]
    names = [c.attrs["data-checklist"] for c in lists]
    assert {"preflight", "expose", "remote-llm", "release"} <= set(names)
    items = [
        i.attrs["data-item"] for c in lists for i in c.walk() if i.attrs.get("type") == "checkbox"
    ]
    assert len(items) == len(set(items)) >= 20


def test_decisions_hold_eight_records(nodes: list[Node]) -> None:
    adrs = [n for n in nodes if "adr" in n.classes() and n.tag == "details"]
    assert [a.attrs["id"] for a in adrs] == [f"adr-{i:04d}" for i in range(1, 9)]
    for adr in adrs:
        headings = {h.text().strip() for h in adr.walk() if h.tag == "h4"}
        assert {"Context", "Decision", "Consequences"} <= headings, adr.attrs["id"]


def test_security_controls_s1_to_s6(nodes: list[Node]) -> None:
    assert {f"security-s{i}" for i in range(1, 7)} <= _ids(nodes)


def _theme_block(html: str, name: str) -> dict[str, str]:
    match = re.search(r'\[data-theme="' + name + r'"\]\s*\{([^}]*)\}', html)
    assert match, name
    return dict(re.findall(r"--([\w-]+):\s*([^;]+);", match.group(1)))


@pytest.mark.parametrize("name", ["light", "dark"])
def test_css_tokens_match_the_theme_files(html: str, name: str) -> None:
    theme = load_theme(name)
    css = _theme_block(html, name)
    roles = [*COLOR_ROLES, *(f"series.{i}" for i in range(1, SERIES_SLOTS + 1))]
    expected = {role.replace("_", "-").replace(".", "-"): theme.color(role) for role in roles}
    assert {k: css.get(k) for k in expected} == expected


# ---------------------------------------------------------------- recorded demo payloads

RESPONSE_TYPES: dict[str, Any] = {
    "health": HealthOut,
    "summary": SummaryOut,
    "classify": TypeAdapter(list[PredictionOut]),
    "redact": RedactOut,
}


@pytest.fixture(scope="module")
def demo_client(tmp_path_factory: pytest.TempPathFactory) -> TestClient:
    settings = Settings(
        csv_path=ROOT / "data" / "sample" / "transactions_sample.csv",
        llm_provider="fake",
        cache_path=tmp_path_factory.mktemp("cache") / "cache.json",
        allowed_hosts=["testserver"],  # TestClient's Host header
    )
    ctx = build_context(settings)
    load_initial_data(ctx)
    return TestClient(create_api(ctx))


@pytest.mark.parametrize("name", sorted(RESPONSE_TYPES))
def test_recorded_payload_matches_the_live_api(
    nodes: list[Node], demo_client: TestClient, name: str
) -> None:
    recorded = _json_script(nodes, f"recorded-{name}")
    validator = RESPONSE_TYPES[name]
    if isinstance(validator, TypeAdapter):
        validator.validate_python(recorded["response"])
    else:
        validator.model_validate(recorded["response"])
    live = demo_client.request(recorded["method"], recorded["path"], json=recorded["request"])
    assert (live.status_code, live.json()) == (recorded["status"], recorded["response"])
