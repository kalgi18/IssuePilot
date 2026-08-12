"""AST-aware semantic chunking via Tree-sitter (with text fallback)."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from issuepilot.indexing.hashing import hash_text
from issuepilot.indexing.languages import detect_language

logger = logging.getLogger(__name__)

# Node types treated as semantic units per language.
_SYMBOL_NODE_TYPES: dict[str, set[str]] = {
    "python": {
        "function_definition",
        "class_definition",
        "async_function_definition",
    },
    "javascript": {
        "function_declaration",
        "class_declaration",
        "method_definition",
        "export_statement",
    },
    "typescript": {
        "function_declaration",
        "class_declaration",
        "method_definition",
        "interface_declaration",
        "type_alias_declaration",
        "export_statement",
    },
    "tsx": {
        "function_declaration",
        "class_declaration",
        "method_definition",
        "interface_declaration",
        "type_alias_declaration",
        "export_statement",
    },
    "go": {"function_declaration", "method_declaration", "type_declaration"},
    "rust": {"function_item", "impl_item", "struct_item", "enum_item", "trait_item"},
    "java": {
        "class_declaration",
        "method_declaration",
        "interface_declaration",
        "enum_declaration",
    },
}

_PARSER_MODULES: dict[str, str] = {
    "python": "tree_sitter_python",
    "javascript": "tree_sitter_javascript",
    "typescript": "tree_sitter_typescript",
    "tsx": "tree_sitter_typescript",
    "go": "tree_sitter_go",
    "rust": "tree_sitter_rust",
    "java": "tree_sitter_java",
}


@dataclass
class CodeChunkData:
    file_path: str
    language: str | None
    symbol: str | None
    symbol_type: str | None
    start_line: int
    end_line: int
    parent_symbol: str | None
    imports: list[str] = field(default_factory=list)
    exports: list[str] = field(default_factory=list)
    content: str = ""
    content_hash: str = ""


def _load_language(lang: str):
    try:
        from tree_sitter import Language
    except ImportError:
        return None

    mod_name = _PARSER_MODULES.get(lang)
    if not mod_name:
        return None
    try:
        mod = __import__(mod_name)
    except ImportError:
        return None

    # tree-sitter 0.23+ language packages expose `.language()`
    if lang == "tsx" and hasattr(mod, "language_tsx"):
        return Language(mod.language_tsx())
    if lang == "typescript" and hasattr(mod, "language_typescript"):
        return Language(mod.language_typescript())
    if hasattr(mod, "language"):
        return Language(mod.language())
    return None


def _node_name(node, source: bytes) -> str | None:
    # Prefer identifier / name child.
    for child in node.children:
        if child.type in {"identifier", "type_identifier", "property_identifier", "name"}:
            return source[child.start_byte : child.end_byte].decode("utf-8", errors="ignore")
    # Fallback: first line snippet
    text = source[node.start_byte : node.end_byte].decode("utf-8", errors="ignore")
    first = text.strip().splitlines()[0] if text.strip() else None
    return (first[:120] if first else None)


def _extract_python_imports(root, source: bytes) -> list[str]:
    imports: list[str] = []
    stack = [root]
    while stack:
        node = stack.pop()
        if node.type in {"import_statement", "import_from_statement"}:
            imports.append(
                source[node.start_byte : node.end_byte].decode("utf-8", errors="ignore").strip()
            )
        stack.extend(node.children)
    return imports


def _byte_to_line(line_starts: list[int], byte_offset: int) -> int:
    # Binary search line starts; lines are 1-indexed.
    lo, hi = 0, len(line_starts) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if line_starts[mid] <= byte_offset:
            lo = mid + 1
        else:
            hi = mid - 1
    return max(1, hi + 1)


def _line_starts(source: bytes) -> list[int]:
    starts = [0]
    for i, b in enumerate(source):
        if b == 0x0A:  # \n
            starts.append(i + 1)
    return starts


def chunk_with_tree_sitter(
    *,
    relative_path: str,
    source_text: str,
    language: str,
) -> list[CodeChunkData] | None:
    try:
        from tree_sitter import Parser
    except ImportError:
        return None

    lang_obj = _load_language(language)
    if lang_obj is None:
        return None

    source = source_text.encode("utf-8")
    parser = Parser(lang_obj)
    tree = parser.parse(source)
    root = tree.root_node
    line_starts = _line_starts(source)
    symbol_types = _SYMBOL_NODE_TYPES.get(language, set())
    imports = _extract_python_imports(root, source) if language == "python" else []

    chunks: list[CodeChunkData] = []
    stack: list[tuple[Any, str | None]] = [(root, None)]
    while stack:
        node, parent = stack.pop()
        if node.type in symbol_types:
            name = _node_name(node, source)
            start_line = _byte_to_line(line_starts, node.start_byte)
            end_line = _byte_to_line(line_starts, max(node.start_byte, node.end_byte - 1))
            content = source[node.start_byte : node.end_byte].decode("utf-8", errors="ignore")
            chunks.append(
                CodeChunkData(
                    file_path=relative_path,
                    language=language,
                    symbol=name,
                    symbol_type=node.type,
                    start_line=start_line,
                    end_line=end_line,
                    parent_symbol=parent,
                    imports=imports if parent is None else [],
                    content=content,
                    content_hash=hash_text(content),
                )
            )
            next_parent = name or parent
            for child in reversed(node.children):
                stack.append((child, next_parent))
        else:
            for child in reversed(node.children):
                stack.append((child, parent))

    if not chunks:
        # Module-level chunk when no symbols found.
        chunks.append(
            _module_chunk(relative_path, source_text, language, imports)
        )
    else:
        # Also keep a module overview chunk for top-level imports/context (short).
        if imports:
            overview = "\n".join(imports)
            chunks.insert(
                0,
                CodeChunkData(
                    file_path=relative_path,
                    language=language,
                    symbol=None,
                    symbol_type="module_imports",
                    start_line=1,
                    end_line=max(1, overview.count("\n") + 1),
                    parent_symbol=None,
                    imports=imports,
                    content=overview,
                    content_hash=hash_text(overview),
                ),
            )
    return chunks


def _module_chunk(
    relative_path: str,
    source_text: str,
    language: str | None,
    imports: list[str] | None = None,
) -> CodeChunkData:
    lines = source_text.splitlines() or [""]
    return CodeChunkData(
        file_path=relative_path,
        language=language,
        symbol=None,
        symbol_type="module",
        start_line=1,
        end_line=len(lines),
        parent_symbol=None,
        imports=imports or [],
        content=source_text,
        content_hash=hash_text(source_text),
    )


def chunk_text_fallback(
    *,
    relative_path: str,
    source_text: str,
    language: str | None,
    max_lines: int = 120,
) -> list[CodeChunkData]:
    lines = source_text.splitlines()
    if not lines:
        return [_module_chunk(relative_path, source_text, language)]
    chunks: list[CodeChunkData] = []
    for i in range(0, len(lines), max_lines):
        part = lines[i : i + max_lines]
        content = "\n".join(part)
        start = i + 1
        end = i + len(part)
        chunks.append(
            CodeChunkData(
                file_path=relative_path,
                language=language,
                symbol=None,
                symbol_type="text_window",
                start_line=start,
                end_line=end,
                parent_symbol=None,
                content=content,
                content_hash=hash_text(content),
            )
        )
    return chunks


def chunk_file(*, relative_path: str, absolute_path: Path) -> list[CodeChunkData]:
    try:
        source_text = absolute_path.read_text(encoding="utf-8", errors="ignore")
    except OSError as exc:
        logger.warning("Failed to read %s: %s", relative_path, exc)
        return []

    language = detect_language(absolute_path)
    if language and language in _SYMBOL_NODE_TYPES:
        chunks = chunk_with_tree_sitter(
            relative_path=relative_path,
            source_text=source_text,
            language=language,
        )
        if chunks is not None:
            return chunks
    return chunk_text_fallback(
        relative_path=relative_path,
        source_text=source_text,
        language=language,
    )
