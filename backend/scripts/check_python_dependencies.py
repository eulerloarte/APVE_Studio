"""Enforce the public interfaces of Python bounded contexts."""

import grimp


def private_module_imports() -> list[tuple[str, str]]:
    graph = grimp.build_graph("apve")
    private_imports: list[tuple[str, str]] = []
    for importer in sorted(graph.modules):
        importer_parts = importer.split(".")
        if importer_parts[:2] != ["apve", "modules"] or len(importer_parts) < 3:
            continue
        context = importer_parts[2]
        for imported in sorted(graph.find_modules_directly_imported_by(importer)):
            target = imported.split(".")
            if target[:2] != ["apve", "modules"] or len(target) < 3 or target[2] == context:
                continue
            if target[3:] != ["public"]:
                private_imports.append((importer, imported))
    return private_imports


if __name__ == "__main__":
    violations = private_module_imports()
    for source, target in violations:
        print(f"{source} imports {target} across a module boundary. Use public.py.")
    raise SystemExit(bool(violations))
