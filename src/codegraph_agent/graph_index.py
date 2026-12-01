from __future__ import annotations

import ast
import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Literal

SCHEMA_VERSION = 2
_GIT_SHA = re.compile(r"^[0-9a-f]{40}$")
_EXCEPTION_SUFFIXES = ("Error", "Exception", "Warning")
_BUILTIN_EXCEPTIONS = {
    "BaseExceptionGroup",
    "ExceptionGroup",
    "GeneratorExit",
    "KeyboardInterrupt",
    "StopAsyncIteration",
    "StopIteration",
    "SystemExit",
}
_IGNORED_DIRS = {
    ".git",
    ".hg",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "node_modules",
    "venv",
}


class GraphSnapshotError(ValueError):
    """Raised when a graph snapshot cannot be built or loaded safely."""


@dataclass(frozen=True)
class GraphNode:
    uid: str
    kind: Literal[
        "module",
        "class",
        "function",
        "method",
        "test",
        "exception",
        "external",
    ]
    name: str
    qualname: str
    module: str
    file: str | None
    lineno: int | None
    end_lineno: int | None
    external: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "uid": self.uid,
            "kind": self.kind,
            "name": self.name,
            "qualname": self.qualname,
            "module": self.module,
            "file": self.file,
            "lineno": self.lineno,
            "end_lineno": self.end_lineno,
            "external": self.external,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> GraphNode:
        return cls(
            uid=str(payload["uid"]),
            kind=payload["kind"],
            name=str(payload["name"]),
            qualname=str(payload["qualname"]),
            module=str(payload["module"]),
            file=str(payload["file"]) if payload.get("file") is not None else None,
            lineno=_optional_int(payload.get("lineno")),
            end_lineno=_optional_int(payload.get("end_lineno")),
            external=bool(payload.get("external", False)),
        )


@dataclass(frozen=True)
class GraphEdge:
    src: str
    rel: Literal[
        "CALLS",
        "DEFINED_IN",
        "IMPORTS",
        "INHERITS",
        "BELONGS_TO",
        "TESTS",
        "RAISES",
        "HANDLES",
    ]
    dst: str
    weight: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "src": self.src,
            "rel": self.rel,
            "dst": self.dst,
            "weight": self.weight,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> GraphEdge:
        return cls(
            src=str(payload["src"]),
            rel=payload["rel"],
            dst=str(payload["dst"]),
            weight=float(payload.get("weight", 1.0)),
        )


@dataclass(frozen=True)
class GraphSnapshot:
    repo_url: str
    base_commit: str
    files: tuple[dict[str, str], ...]
    nodes: tuple[GraphNode, ...]
    edges: tuple[GraphEdge, ...]
    residual_files: tuple[dict[str, str], ...]
    schema_version: int = SCHEMA_VERSION

    @property
    def sha256(self) -> str:
        payload = self._payload()
        encoded = json.dumps(
            payload,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    def to_dict(self) -> dict[str, Any]:
        return {**self._payload(), "snapshot_sha256": self.sha256}

    def _payload(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "repo_url": self.repo_url,
            "base_commit": self.base_commit,
            "files": sorted(self.files, key=lambda item: item["path"]),
            "nodes": [
                node.to_dict()
                for node in sorted(self.nodes, key=lambda item: item.uid)
            ],
            "edges": [
                edge.to_dict()
                for edge in sorted(
                    self.edges,
                    key=lambda item: (item.src, item.rel, item.dst),
                )
            ],
            "residual_files": sorted(
                self.residual_files,
                key=lambda item: item["file"],
            ),
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> GraphSnapshot:
        if payload.get("schema_version") != SCHEMA_VERSION:
            raise GraphSnapshotError("unsupported graph snapshot schema_version")
        snapshot = cls(
            repo_url=str(payload["repo_url"]),
            base_commit=str(payload["base_commit"]),
            files=tuple(dict(item) for item in payload.get("files", [])),
            nodes=tuple(
                GraphNode.from_dict(item) for item in payload.get("nodes", [])
            ),
            edges=tuple(
                GraphEdge.from_dict(item) for item in payload.get("edges", [])
            ),
            residual_files=tuple(
                dict(item) for item in payload.get("residual_files", [])
            ),
        )
        expected = payload.get("snapshot_sha256")
        if expected is not None and expected != snapshot.sha256:
            raise GraphSnapshotError("graph snapshot hash does not match its content")
        return snapshot


@dataclass(frozen=True)
class _Binding:
    module: str
    symbol: str | None


@dataclass(frozen=True)
class _Call:
    caller: str
    class_uid: str | None
    func: ast.expr = field(compare=False, repr=False)


@dataclass(frozen=True)
class _Inheritance:
    child_uid: str
    expression: ast.expr = field(compare=False, repr=False)


@dataclass(frozen=True)
class _Assignment:
    caller: str
    name: str
    value: ast.expr = field(compare=False, repr=False)


@dataclass(frozen=True)
class _Annotation:
    caller: str
    name: str
    annotation: ast.expr = field(compare=False, repr=False)


@dataclass(frozen=True)
class _ExceptionUse:
    owner: str
    name: str
    relation: Literal["RAISES", "HANDLES"]


@dataclass
class _FileFacts:
    module: str
    file: str
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    bindings: dict[str, _Binding]
    calls: list[_Call]
    inheritances: list[_Inheritance]
    assignments: list[_Assignment]
    annotations: list[_Annotation]
    exceptions: list[_ExceptionUse]


def _optional_int(value: Any) -> int | None:
    return int(value) if value is not None else None


def _module_name(relative_path: Path) -> str:
    parts = list(relative_path.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts) if parts else "__root__"


def _resolve_relative_module(
    module: str,
    file_path: str,
    level: int,
    imported_module: str | None,
) -> str:
    if level == 0:
        return imported_module or ""
    parts = module.split(".")
    is_package = file_path.endswith("__init__.py")
    up = level - 1 if is_package else level
    prefix = parts[: max(0, len(parts) - up)]
    tail = imported_module.split(".") if imported_module else []
    return ".".join([*prefix, *tail])


def _dotted_name(expression: ast.expr) -> str | None:
    if isinstance(expression, ast.Name):
        return expression.id
    if isinstance(expression, ast.Attribute):
        parent = _dotted_name(expression.value)
        return f"{parent}.{expression.attr}" if parent else None
    return None


def _is_test_file(file: str) -> bool:
    path = Path(file)
    return (
        path.name.startswith("test_")
        or path.name.endswith("_test.py")
        or "tests" in path.parts
        or "test" in path.parts
    )


def _is_exception_class(expression: ast.expr) -> bool:
    name = _dotted_name(expression)
    return bool(name and name.rsplit(".", 1)[-1].endswith(_EXCEPTION_SUFFIXES))


def _exception_names(expression: ast.expr) -> list[str]:
    if isinstance(expression, ast.Tuple):
        names = []
        for item in expression.elts:
            names.extend(_exception_names(item))
        return names
    if isinstance(expression, ast.Call):
        expression = expression.func
    name = _dotted_name(expression)
    return [name] if name else []


class _Collector(ast.NodeVisitor):
    def __init__(self, module: str, file: str) -> None:
        self.module = module
        self.file = file
        self.is_test_file = _is_test_file(file)
        self.nodes: list[GraphNode] = []
        self.edges: list[GraphEdge] = []
        self.bindings: dict[str, _Binding] = {}
        self.calls: list[_Call] = []
        self.inheritances: list[_Inheritance] = []
        self.assignments: list[_Assignment] = []
        self.annotations: list[_Annotation] = []
        self.exceptions: list[_ExceptionUse] = []
        self._scope: list[tuple[str, str, str]] = []

    def facts(self) -> _FileFacts:
        return _FileFacts(
            module=self.module,
            file=self.file,
            nodes=self.nodes,
            edges=self.edges,
            bindings=self.bindings,
            calls=self.calls,
            inheritances=self.inheritances,
            assignments=self.assignments,
            annotations=self.annotations,
            exceptions=self.exceptions,
        )

    def _qualname(self, name: str) -> str:
        return ".".join([entry[1] for entry in self._scope] + [name])

    def _uid(self, qualname: str) -> str:
        return f"{self.module}:{qualname}"

    def _current_function_uid(self) -> str | None:
        for kind, _, uid in reversed(self._scope):
            if kind == "func":
                return uid
        return None

    def _current_class_uid(self) -> str | None:
        for kind, _, uid in reversed(self._scope):
            if kind == "class":
                return uid
        return None

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        qualname = self._qualname(node.name)
        uid = self._uid(qualname)
        self.nodes.append(
            GraphNode(
                uid=uid,
                kind=(
                    "exception"
                    if any(_is_exception_class(base) for base in node.bases)
                    else "class"
                ),
                name=node.name,
                qualname=qualname,
                module=self.module,
                file=self.file,
                lineno=node.lineno,
                end_lineno=node.end_lineno,
            )
        )
        self.edges.append(GraphEdge(uid, "DEFINED_IN", self.module))
        for base in node.bases:
            self.inheritances.append(_Inheritance(uid, base))
        self._scope.append(("class", node.name, uid))
        self.generic_visit(node)
        self._scope.pop()

    def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        is_method = any(kind == "class" for kind, _, _ in self._scope)
        is_test = self.is_test_file and node.name.startswith("test_")
        qualname = self._qualname(node.name)
        uid = self._uid(qualname)
        self.nodes.append(
            GraphNode(
                uid=uid,
                kind=(
                    "test"
                    if is_test
                    else ("method" if is_method else "function")
                ),
                name=node.name,
                qualname=qualname,
                module=self.module,
                file=self.file,
                lineno=node.lineno,
                end_lineno=node.end_lineno,
            )
        )
        self.edges.append(GraphEdge(uid, "DEFINED_IN", self.module))
        class_uid = self._current_class_uid()
        if class_uid:
            self.edges.append(GraphEdge(uid, "BELONGS_TO", class_uid))

        arguments = [
            *getattr(node.args, "posonlyargs", []),
            *node.args.args,
            *node.args.kwonlyargs,
        ]
        for argument in arguments:
            if argument.annotation is not None:
                self.annotations.append(
                    _Annotation(uid, argument.arg, argument.annotation)
                )

        self._scope.append(("func", node.name, uid))
        self.generic_visit(node)
        self._scope.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function(node)

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            target = alias.name
            self.edges.append(GraphEdge(self.module, "IMPORTS", target))
            local = alias.asname or target.split(".")[0]
            binding_target = target if alias.asname else local
            self.bindings[local] = _Binding(binding_target, None)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        base = _resolve_relative_module(
            self.module,
            self.file,
            node.level,
            node.module,
        )
        if base:
            self.edges.append(GraphEdge(self.module, "IMPORTS", base))
        for alias in node.names:
            local = alias.asname or alias.name
            self.bindings[local] = _Binding(base, alias.name)

    def visit_Call(self, node: ast.Call) -> None:
        caller = self._current_function_uid()
        if caller is not None:
            self.calls.append(
                _Call(
                    caller=caller,
                    class_uid=self._current_class_uid(),
                    func=node.func,
                )
            )
        self.generic_visit(node)

    def visit_Raise(self, node: ast.Raise) -> None:
        owner = self._current_function_uid()
        if owner is not None and node.exc is not None:
            for name in _exception_names(node.exc):
                self.exceptions.append(_ExceptionUse(owner, name, "RAISES"))
        self.generic_visit(node)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        owner = self._current_function_uid()
        if owner is not None and node.type is not None:
            for name in _exception_names(node.type):
                self.exceptions.append(_ExceptionUse(owner, name, "HANDLES"))
        self.generic_visit(node)

    def visit_Assign(self, node: ast.Assign) -> None:
        caller = self._current_function_uid()
        if caller is not None:
            for target in node.targets:
                if isinstance(target, ast.Name):
                    self.assignments.append(_Assignment(caller, target.id, node.value))
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        caller = self._current_function_uid()
        if caller is not None and isinstance(node.target, ast.Name):
            self.annotations.append(
                _Annotation(caller, node.target.id, node.annotation)
            )
            if node.value is not None:
                self.assignments.append(
                    _Assignment(caller, node.target.id, node.value)
                )
        self.generic_visit(node)


def _python_files(root: Path) -> list[Path]:
    files = []
    for directory, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(
            name for name in dirnames if name not in _IGNORED_DIRS
        )
        for filename in sorted(filenames):
            if filename.endswith(".py"):
                files.append(Path(directory) / filename)
    return sorted(files, key=lambda path: path.relative_to(root).as_posix())


def _external_node(uid: str, module: str, name: str) -> GraphNode:
    return GraphNode(
        uid=uid,
        kind="external",
        name=name,
        qualname=name,
        module=module,
        file=None,
        lineno=None,
        end_lineno=None,
        external=True,
    )


def build_graph_snapshot(
    repo_root: str | Path,
    *,
    repo_url: str,
    base_commit: str,
) -> GraphSnapshot:
    root = Path(repo_root).expanduser().resolve()
    if not root.is_dir():
        raise GraphSnapshotError(f"repository root is not a directory: {root}")
    if not _GIT_SHA.fullmatch(base_commit):
        raise GraphSnapshotError(
            "base_commit must be a full 40-character Git SHA"
        )
    if not repo_url.strip():
        raise GraphSnapshotError("repo_url must not be empty")

    files: list[dict[str, str]] = []
    residuals: list[dict[str, str]] = []
    facts: list[_FileFacts] = []
    module_nodes: dict[str, GraphNode] = {}
    for path in _python_files(root):
        relative = path.relative_to(root).as_posix()
        try:
            raw = path.read_bytes()
            source = raw.decode("utf-8")
            tree = ast.parse(source, filename=relative)
        except SyntaxError as exc:
            residuals.append(
                {
                    "file": relative,
                    "error_type": "SyntaxError",
                    "message": (exc.msg or "invalid syntax").splitlines()[0],
                }
            )
            continue
        except (OSError, UnicodeError) as exc:
            residuals.append(
                {
                    "file": relative,
                    "error_type": type(exc).__name__,
                    "message": str(exc).splitlines()[0],
                }
            )
            continue

        module = _module_name(Path(relative))
        files.append(
            {
                "path": relative,
                "sha256": hashlib.sha256(raw).hexdigest(),
            }
        )
        line_count = max(1, len(source.splitlines()))
        module_nodes[module] = GraphNode(
            uid=module,
            kind="module",
            name=module,
            qualname=module,
            module=module,
            file=relative,
            lineno=1,
            end_lineno=line_count,
        )
        collector = _Collector(module, relative)
        collector.visit(tree)
        facts.append(collector.facts())

    nodes: dict[str, GraphNode] = dict(module_nodes)
    edge_records: dict[tuple[str, str, str], float] = {}

    def add_node(node: GraphNode) -> None:
        current = nodes.get(node.uid)
        if current is None or (current.external and not node.external):
            nodes[node.uid] = node

    def add_edge(src: str, rel: str, dst: str, weight: float = 1.0) -> None:
        key = (src, rel, dst)
        edge_records[key] = max(weight, edge_records.get(key, 0.0))

    for item in facts:
        for node in item.nodes:
            add_node(node)
        for edge in item.edges:
            add_edge(edge.src, edge.rel, edge.dst, edge.weight)

    symbol_nodes = {
        (node.module, node.qualname): node
        for node in nodes.values()
        if node.file is not None and ":" in node.uid
    }
    methods_by_class: dict[str, dict[str, str]] = {}
    for edge in edge_records:
        src, rel, dst = edge
        if rel == "BELONGS_TO":
            method = nodes.get(src)
            if method is not None:
                methods_by_class.setdefault(dst, {})[method.name] = src

    parents: dict[str, list[str]] = {}

    def ensure_module(module: str) -> str:
        if module in module_nodes:
            return module
        uid = f"external:module:{module}"
        add_node(_external_node(uid, module, module))
        return uid

    def ensure_symbol(module: str, symbol: str) -> str:
        node = symbol_nodes.get((module, symbol))
        if node is not None:
            return node.uid
        uid = f"external:symbol:{module}:{symbol}"
        add_node(_external_node(uid, module, symbol))
        return uid

    for edge in list(edge_records):
        src, rel, dst = edge
        if rel != "IMPORTS":
            continue
        target = ensure_module(dst)
        if target != dst:
            weight = edge_records[edge]
            edge_records.pop(edge)
            add_edge(src, rel, target, weight)

    def resolve_type_expression(
        expression: ast.expr,
        module: str,
        bindings: dict[str, _Binding],
    ) -> str | None:
        if isinstance(expression, ast.Name):
            local = symbol_nodes.get((module, expression.id))
            if local is not None and local.kind in {"class", "exception"}:
                return local.uid
            binding = bindings.get(expression.id)
            if binding is None:
                return None
            if binding.symbol is not None:
                target = symbol_nodes.get((binding.module, binding.symbol))
                if target is not None and target.kind in {
                    "class",
                    "exception",
                }:
                    return target.uid
            return None
        dotted = _dotted_name(expression)
        if dotted is None:
            return None
        root, _, rest = dotted.partition(".")
        binding = bindings.get(root)
        if binding is None or not rest:
            return None
        target_module = (
            f"{binding.module}.{rest}"
            if binding.symbol is None
            else binding.module
        )
        target = symbol_nodes.get((target_module, rest.rsplit(".", 1)[-1]))
        return (
            target.uid
            if target is not None and target.kind in {"class", "exception"}
            else None
        )

    for item in facts:
        for inheritance in item.inheritances:
            target = resolve_type_expression(
                inheritance.expression,
                item.module,
                item.bindings,
            )
            if target is None:
                dotted = _dotted_name(inheritance.expression) or "Unknown"
                target = ensure_symbol(item.module, dotted)
            add_edge(inheritance.child_uid, "INHERITS", target, 0.8)
            parents.setdefault(inheritance.child_uid, []).append(target)

    local_types: dict[tuple[str, str], str] = {}
    for item in facts:
        for annotation in item.annotations:
            target = resolve_type_expression(
                annotation.annotation,
                item.module,
                item.bindings,
            )
            if target is not None:
                local_types[(annotation.caller, annotation.name)] = target

    for _ in range(5):
        changed = False
        for item in facts:
            for assignment in item.assignments:
                value = assignment.value
                target: str | None = None
                if isinstance(value, ast.Name):
                    target = local_types.get((assignment.caller, value.id))
                elif isinstance(value, ast.Call):
                    target = resolve_type_expression(
                        value.func,
                        item.module,
                        item.bindings,
                    )
                if target is not None:
                    key = (assignment.caller, assignment.name)
                    if local_types.get(key) != target:
                        local_types[key] = target
                        changed = True
        if not changed:
            break

    def ancestors(class_uid: str) -> list[str]:
        result: list[str] = []
        pending = list(parents.get(class_uid, []))
        while pending:
            current = pending.pop(0)
            if current in result:
                continue
            result.append(current)
            pending.extend(parents.get(current, []))
        return result

    def find_method(class_uid: str, name: str) -> str | None:
        for candidate in [class_uid, *ancestors(class_uid)]:
            found = methods_by_class.get(candidate, {}).get(name)
            if found is not None:
                return found
        return None

    def resolve_call(item: _FileFacts, call: _Call) -> str | None:
        expression = call.func
        if isinstance(expression, ast.Name):
            local = symbol_nodes.get((item.module, expression.id))
            if local is not None:
                return local.uid
            binding = item.bindings.get(expression.id)
            if binding is not None and binding.symbol is not None:
                return ensure_symbol(binding.module, binding.symbol)
            return None

        if not isinstance(expression, ast.Attribute):
            return None
        dotted = _dotted_name(expression)
        if dotted is None:
            return None
        parts = dotted.split(".")
        root = parts[0]

        if root == "self" and call.class_uid is not None and len(parts) == 2:
            return find_method(call.class_uid, parts[1])
        if root == "super" and call.class_uid is not None and len(parts) == 2:
            for parent in parents.get(call.class_uid, []):
                found = find_method(parent, parts[1])
                if found is not None:
                    return found

        local_class = symbol_nodes.get((item.module, root))
        if local_class is not None and local_class.kind in {
            "class",
            "exception",
        }:
            return find_method(local_class.uid, parts[-1])

        binding = item.bindings.get(root)
        if binding is not None:
            if binding.symbol is None:
                target_module = ".".join([binding.module, *parts[1:-1]])
                if not target_module:
                    return None
                return ensure_symbol(target_module, parts[-1])
            target = symbol_nodes.get((binding.module, binding.symbol))
            if target is not None and target.kind in {"class", "exception"}:
                return find_method(target.uid, parts[-1])
            return ensure_symbol(
                binding.module,
                ".".join([binding.symbol, *parts[1:]]),
            )

        variable_type = local_types.get((call.caller, root))
        if variable_type is not None:
            return find_method(variable_type, parts[-1])
        return None

    def ensure_exception(
        item: _FileFacts,
        name: str,
    ) -> str | None:
        expression = ast.parse(name, mode="eval").body
        target = resolve_type_expression(
            expression,
            item.module,
            item.bindings,
        )
        if target is not None:
            return target

        leaf = name.rsplit(".", 1)[-1]
        if "." not in name and not (
            leaf.endswith(_EXCEPTION_SUFFIXES)
            or leaf in _BUILTIN_EXCEPTIONS
        ):
            return None
        uid = (
            f"exception:{name}"
            if "." in name
            else f"exception:builtins:{name}"
        )
        add_node(
            GraphNode(
                uid=uid,
                kind="exception",
                name=leaf,
                qualname=name,
                module=name.rpartition(".")[0] or "builtins",
                file=None,
                lineno=None,
                end_lineno=None,
                external=True,
            )
        )
        return uid

    for item in facts:
        for exception in item.exceptions:
            target = ensure_exception(item, exception.name)
            if target is not None:
                weight = 1.0 if exception.relation == "RAISES" else 0.7
                add_edge(exception.owner, exception.relation, target, weight)

    for item in facts:
        for call in item.calls:
            target = resolve_call(item, call)
            if target is not None:
                caller = nodes[call.caller]
                relation = "TESTS" if caller.kind == "test" else "CALLS"
                add_edge(call.caller, relation, target, 1.0)

    dangling = {
        endpoint
        for src, _, dst in edge_records
        for endpoint in (src, dst)
        if endpoint not in nodes
    }
    for endpoint in sorted(dangling):
        module = endpoint.split(":", 1)[0]
        add_node(_external_node(f"external:unknown:{endpoint}", module, endpoint))

    normalized_edges = []
    for (src, rel, dst), weight in sorted(edge_records.items()):
        if src not in nodes or dst not in nodes:
            continue
        normalized_edges.append(GraphEdge(src, rel, dst, weight))

    return GraphSnapshot(
        repo_url=repo_url,
        base_commit=base_commit,
        files=tuple(sorted(files, key=lambda item: item["path"])),
        nodes=tuple(sorted(nodes.values(), key=lambda item: item.uid)),
        edges=tuple(normalized_edges),
        residual_files=tuple(sorted(residuals, key=lambda item: item["file"])),
    )


def write_graph_snapshot(path: str | Path, snapshot: GraphSnapshot) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    temporary.write_text(
        json.dumps(
            snapshot.to_dict(),
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, output)


def load_graph_snapshot(path: str | Path) -> GraphSnapshot:
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise GraphSnapshotError(f"cannot load graph snapshot: {exc}") from exc
    if not isinstance(payload, dict):
        raise GraphSnapshotError("graph snapshot root must be an object")
    return GraphSnapshot.from_dict(payload)
