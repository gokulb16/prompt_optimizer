"""Conservative lexical checks: warnings only, never a semantic accuracy score."""
import re

# Require word boundaries to avoid treating the "5" in "50" as preserved.
NUMBERS = re.compile(r"(?<![\w.])[-+]?\d+(?:[.,]\d+)*(?:\s?%)?(?![\w.])")
BACKTICKS = re.compile(r"`([^`\n]{1,100})`")
QUOTES = re.compile(r'(?:"([^"\n]{1,150})"|“([^”\n]{1,150})”)')


def _normalized_number(value):
    # Normalize only unambiguous thousands groups and percent whitespace.
    value = value.replace(" ", "")
    return value.replace(",", "") if re.fullmatch(r"[-+]?\d{1,3}(?:,\d{3})+(?:\.\d+)?%?", value) else value


def constraint_warnings(request, result):
    """Report potential omissions without echoing private literals in warnings."""
    source = request.prompt + "\n" + request.context
    output = result["optimized_prompt"]
    numbers = {_normalized_number(x) for x in NUMBERS.findall(source)}
    present = {_normalized_number(x) for x in NUMBERS.findall(output)}
    warnings = []
    if numbers - present:
        warnings.append("Some original numbers may be missing or reformatted. Verify all quantities, dates and limits.")
    code = set(BACKTICKS.findall(source))
    if any(literal not in output for literal in code):
        warnings.append("Some backtick-quoted identifiers or code may have changed. Verify these against your original prompt.")
    quotes = {a or b for a, b in QUOTES.findall(source)}
    if any(literal not in output for literal in quotes):
        warnings.append("Some original quoted text may be missing or rewritten. Verify whether it must remain exact.")
    return warnings
