"""Hostile repository scan for execution surfaces prohibited by project policy."""

import ast
import re
import sys

import pytest

from tb.core.config import repo_root

# Exact reviewed exception: Ollama generation parameters, never a product path.
_REVIEWED_LINES = {
    "src/tb/agents/providers/http.py": {'        payload["options"] = {'},
    # This literal rejects unsafe skill names; it is a denylist, not a callable surface.
    "scripts/install-skills.ps1": {
        "$Forbidden = 'derivatives|futures|margin|earn|loan|staking|options|meme|p2p|"
        "backtesting-trading-strategies'"
    },
}
# Owner direction D-0066 (AGENTS.md section 1): the Spot order endpoint may appear in exactly
# one reviewed adapter, as one exact literal. Every other forbidden surface still applies there.
_SPOT_ORDER_ADAPTER = "src/tb/execution/binance_spot.py"
_SPOT_ORDER_LITERAL = 'ORDER_PATH = "/api/v3/order"'
_FORBIDDEN = re.compile(
    r"\bfutures\b|\bperpetuals?\b|\bmargin\b|\boptions?\b|\bearn\b|\bloans?\b|"
    r"\bstaking\b|\bleverage\b|short[_ -]?sell|"
    r"position[_ -]?side\s*[:=]\s*[\"']?short|"
    r"\b[fdse]api\b|withdraw|simple_?earn|\blending\b|flexible_?product|"
    r"/api/v3/(?:order|orderList|sor/order)|order/oco|newOrder",
    re.IGNORECASE,
)


def _constant_string(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _constant_string(node.left), _constant_string(node.right)
        if left is not None and right is not None:
            return left + right
    return None


def test_runtime_source_contains_no_forbidden_product_endpoints() -> None:
    root = repo_root()
    violations: list[str] = []
    for folder in ("src", "config", "scripts"):
        for path in sorted((root / folder).rglob("*")):
            if path.suffix.lower() not in {".py", ".yaml", ".yml", ".ps1"}:
                continue
            relative = path.relative_to(root).as_posix()
            content = "\n".join(
                (
                    line.replace('"options"', '"generation_parameters"')
                    if path.suffix == ".py"
                    else ""
                )
                if line in _REVIEWED_LINES.get(relative, set())
                else 'ORDER_PATH = "reviewed-spot-order-endpoint"'
                if relative == _SPOT_ORDER_ADAPTER and line == _SPOT_ORDER_LITERAL
                else line
                for line in path.read_text(encoding="utf-8-sig").splitlines()
            )
            surfaces = [content]
            if path.suffix.lower() == ".py":
                tree = ast.parse(content)
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        modules = [alias.name for alias in node.names]
                    elif isinstance(node, ast.ImportFrom):
                        modules = [node.module or ""]
                    else:
                        modules = []
                    if any(m.split(".")[0].lower() in {"ccxt", "binance"} for m in modules):
                        violations.append(f"{relative}: exchange SDK import")
                    value = _constant_string(node)
                    if value is not None:
                        surfaces.append(value)
            if any(_FORBIDDEN.search(surface) for surface in surfaces):
                violations.append(f"{relative}: prohibited product/order surface")
    assert violations == [], "Forbidden execution surface found:\n" + "\n".join(violations)


@pytest.mark.parametrize("suffix", [".py", ".yaml", ".ps1"])
@pytest.mark.parametrize("surface", ["DAPI", "SAPI", "simpleEarn", "/api/v3/order", "newOrder"])
def test_scanner_checks_all_runtime_formats(tmp_path, monkeypatch, suffix, surface):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / ("planted" + suffix)).write_text(f'URL = "{surface}"\n')
    monkeypatch.setattr(sys.modules[__name__], "repo_root", lambda: tmp_path)
    with pytest.raises(AssertionError):
        test_runtime_source_contains_no_forbidden_product_endpoints()


def test_spot_order_exception_is_one_exact_line_in_one_file() -> None:
    root = repo_root()
    adapter = root / _SPOT_ORDER_ADAPTER
    lines = adapter.read_text(encoding="utf-8").splitlines()
    assert lines.count(_SPOT_ORDER_LITERAL) == 1
    # The endpoint literal is not repeated elsewhere in the adapter or anywhere else in src.
    assert sum("/api/v3/order" in line for line in lines) == 1
    others = [
        p.relative_to(root).as_posix()
        for p in (root / "src").rglob("*.py")
        if p != adapter and "/api/v3/order" in p.read_text(encoding="utf-8")
    ]
    assert others == []


def test_spot_order_exception_does_not_cover_other_files(tmp_path, monkeypatch):
    (tmp_path / "src" / "tb").mkdir(parents=True)
    (tmp_path / "src" / "tb" / "elsewhere.py").write_text(_SPOT_ORDER_LITERAL + "\n")
    monkeypatch.setattr(sys.modules[__name__], "repo_root", lambda: tmp_path)
    with pytest.raises(AssertionError):
        test_runtime_source_contains_no_forbidden_product_endpoints()


@pytest.mark.parametrize(
    "planted",
    ['ORDER_PATH = "/api/v3/orderList"', 'URL = "/sapi/v1/capital/withdraw/apply"', "x = 'margin'"],
)
def test_adapter_still_scanned_for_everything_else(tmp_path, monkeypatch, planted):
    adapter = tmp_path / _SPOT_ORDER_ADAPTER
    adapter.parent.mkdir(parents=True)
    adapter.write_text(_SPOT_ORDER_LITERAL + "\n" + planted + "\n")
    monkeypatch.setattr(sys.modules[__name__], "repo_root", lambda: tmp_path)
    with pytest.raises(AssertionError):
        test_runtime_source_contains_no_forbidden_product_endpoints()
