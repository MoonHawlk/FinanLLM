"""PII redaction applied to every text that leaves the process towards an LLM (spec S1).

Patterns run from most to least specific (CNPJ, CPF, e-mail, card, phone, long digit runs) so the
specific marker wins. Dates (``dd/mm``) and times (``hh:mm``) never match: the phone pattern needs
at least 9 digits, the others 11 or more digits or a run of 6+ contiguous digits.

Known limits: person names are NOT redacted (the statement line type and merchant are needed
to classify); free-text addresses, 4-5 digit numbers and non-Brazilian identifiers are left as is.
Redaction is best-effort data minimisation, not anonymisation.
"""

import re

_D = r"(?<!\d)"  # not preceded by a digit
_E = r"(?!\d)"  # not followed by a digit

_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(_D + r"\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}" + _E), "[CNPJ]"),
    (re.compile(_D + r"\d{3}[. ]?\d{3}[. ]?\d{3}[- ]?\d{2}" + _E), "[CPF]"),
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "[EMAIL]"),
    (re.compile(_D + r"\d{4}[ -]\d{4}[ -]\d{4}[ -]\d{4}" + _E), "[CARTAO]"),
    # With area code (optional +55 / 55), or a bare 9-digit mobile number (9 + 4 + 4).
    (
        re.compile(
            _D + r"(?:(?:\+?55[\s-]?)?\(?\d{2}\)?[\s-]?9?\d{4}[\s-]?\d{4}|9\d{4}[\s-]?\d{4})" + _E
        ),
        "[TELEFONE]",
    ),
    (re.compile(r"\d{6,}"), "[NUM]"),
)


def redact(text: str) -> str:
    for pattern, marker in _RULES:
        text = pattern.sub(marker, text)
    return text
