"""Extract structured code entities from Tree-sitter syntax trees."""

from hashlib import sha1, sha256

from tree_sitter import Node

from projectmind.code_intelligence.models import CodeEntity, EntityType
from projectmind.code_intelligence.parser import PythonParser


class PythonEntityExtractor:
    """Extract classes, functions, methods, and imports from Python code."""

    def __init__(self) -> None:
        self.parser = PythonParser()

    def extract(
        self,
        source_code: str,
        file_path: str,
    ) -> list[CodeEntity]:
        """Parse Python source code and extract structured entities."""
        tree = self.parser.parse(source_code)
        entities: list[CodeEntity] = []
        source_bytes = source_code.encode("utf-8")

        self._walk(
            node=tree.root_node,
            source_bytes=source_bytes,
            file_path=file_path,
            entities=entities,
            scope=[],
        )

        return entities

    def _walk(
        self,
        node: Node,
        source_bytes: bytes,
        file_path: str,
        entities: list[CodeEntity],
        scope: list[str],
    ) -> None:
        """Walk the syntax tree while tracking enclosing scopes."""
        node_type = node.type

        if node_type in {"class_definition", "function_definition"}:
            name = self._get_node_name(node, source_bytes)

            if name:
                entity_type = (
                    EntityType.CLASS
                    if node_type == "class_definition"
                    else (
                        EntityType.METHOD
                        if self._is_inside_class(scope, entities)
                        else EntityType.FUNCTION
                    )
                )

                qualified_name = ".".join([*scope, name])

                entities.append(
                    self._create_entity(
                        node=node,
                        entity_type=entity_type,
                        name=name,
                        qualified_name=qualified_name,
                        file_path=file_path,
                        source_bytes=source_bytes,
                    )
                )

                next_scope = [*scope, name] if entity_type == EntityType.CLASS else scope

                for child in node.children:
                    self._walk(
                        node=child,
                        source_bytes=source_bytes,
                        file_path=file_path,
                        entities=entities,
                        scope=next_scope,
                    )

                return

        elif node_type in {"import_statement", "import_from_statement"}:
            name = source_bytes[node.start_byte : node.end_byte].decode("utf-8")

            entities.append(
                self._create_entity(
                    node=node,
                    entity_type=EntityType.IMPORT,
                    name=name,
                    qualified_name=name,
                    file_path=file_path,
                    source_bytes=source_bytes,
                )
            )

        for child in node.children:
            self._walk(
                node=child,
                source_bytes=source_bytes,
                file_path=file_path,
                entities=entities,
                scope=scope,
            )

    @staticmethod
    def _is_inside_class(
        scope: list[str],
        entities: list[CodeEntity],
    ) -> bool:
        """Check whether the current scope ends in a class."""
        qualified_scope = ".".join(scope)

        return any(
            entity.type == EntityType.CLASS and entity.qualified_name == qualified_scope
            for entity in entities
        )

    @staticmethod
    def _get_node_name(
        node: Node,
        source_bytes: bytes,
    ) -> str | None:
        """Extract the name field from a Tree-sitter node."""
        name_node = node.child_by_field_name("name")

        if name_node is None:
            return None

        return source_bytes[name_node.start_byte : name_node.end_byte].decode("utf-8")

    @staticmethod
    def _create_entity(
        node: Node,
        entity_type: EntityType,
        name: str,
        qualified_name: str,
        file_path: str,
        source_bytes: bytes,
    ) -> CodeEntity:
        """Create a deterministic entity with a SHA-256 body hash."""

        raw_id = f"{file_path}:{entity_type.value}:{qualified_name}"

        entity_id = sha1(raw_id.encode("utf-8")).hexdigest()[:12]

        body = source_bytes[node.start_byte : node.end_byte]
        body_hash = sha256(body).hexdigest()

        return CodeEntity(
            entity_id=entity_id,
            type=entity_type,
            name=name,
            qualified_name=qualified_name,
            body_hash=body_hash,
            file=file_path,
            line_start=node.start_point[0] + 1,
            line_end=node.end_point[0] + 1,
            language="python",
        )
