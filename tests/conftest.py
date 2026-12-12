"""
conftest.py - shared test setup.

Adds the project folder to the import path. If a third-party library is not installed
(for example on a bare machine), a tiny stand-in is registered so the pure-Python logic
can still be tested. In CI everything is installed, so nothing is stubbed and the
full-graph tests in test_graph.py run too.
"""
import importlib
import os
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

STUBBED: list[str] = []


def _installed(name: str) -> bool:
    try:
        importlib.import_module(name)
        return True
    except ImportError:
        return False


def _stub(name: str, **attrs) -> None:
    module = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(module, key, value)
    sys.modules[name] = module
    STUBBED.append(name)


if not _installed("dotenv"):
    _stub("dotenv", load_dotenv=lambda *a, **k: False)

if not _installed("pydantic"):
    class _BaseModel:
        pass

    _stub("pydantic", BaseModel=_BaseModel, Field=lambda *a, **k: None)

if not _installed("langchain_openai"):
    class _ChatOpenAI:
        pass

    _stub("langchain_openai", ChatOpenAI=_ChatOpenAI)

if not _installed("ddgs"):
    _stub("ddgs", DDGS=object)

if not _installed("trafilatura"):
    _stub("trafilatura", fetch_url=lambda url: None, extract=lambda *a, **k: None)

if not _installed("langgraph"):
    class _Send:
        def __init__(self, node, arg):
            self.node, self.arg = node, arg

    _stub("langgraph")
    _stub("langgraph.types", Send=_Send, interrupt=lambda payload: None, Command=object)

# tests that need the REAL libraries check this variable and skip themselves
os.environ["STUBBED_LIBS"] = ",".join(STUBBED)