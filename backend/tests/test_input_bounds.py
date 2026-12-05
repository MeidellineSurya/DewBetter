"""The input audit as a test (DECISION_LOG.md D-059): every text and list a request can send
has a maximum size, and every JSON body refuses fields it doesn't know.

It reads the API's own OpenAPI description, so a new endpoint is checked without being listed
here. Anything allowed through on purpose is named below, with the reason.
"""

from app.main import create_app

# Bounded another way: the body size limit and the route's own size check (D-058).
EXEMPT = {("POST", "/scans", "image")}
FIXED_FORMATS = {"uuid", "date", "time", "date-time", "email", "binary"}


def _resolve(schema: dict, schemas: dict) -> dict:
    if "anyOf" in schema:
        schema = next((s for s in schema["anyOf"] if s.get("type") != "null"), schema)
    if "$ref" in schema:
        return schemas[schema["$ref"].split("/")[-1]]
    return schema


def _unbounded(schema: dict, schemas: dict, name: str, seen: set[str]) -> list[str]:
    """The fields under a schema with no maximum size."""
    schema = _resolve(schema, schemas)
    if schema.get("title") in seen:
        return []
    seen = seen | {schema.get("title", "")}
    problems = []
    kind = schema.get("type")
    if kind == "string" and not (
        "maxLength" in schema
        or "enum" in schema
        or "const" in schema  # a fixed value, like a frequency's "kind"
        or schema.get("format") in FIXED_FORMATS
    ):
        problems.append(name)
    if kind == "array":
        if "maxItems" not in schema:
            problems.append(name)
        problems += _unbounded(schema.get("items", {}), schemas, f"{name}[]", seen)
    if kind == "object" or "properties" in schema:
        for field, prop in schema.get("properties", {}).items():
            problems += _unbounded(prop, schemas, f"{name}.{field}" if name else field, seen)
    for variant in schema.get("oneOf", []):
        problems += _unbounded(variant, schemas, name, seen)
    return problems


def _open_objects(schema: dict, schemas: dict, name: str, seen: set[str]) -> list[str]:
    """The objects under a schema that would accept unknown fields."""
    schema = _resolve(schema, schemas)
    title = schema.get("title", "")
    if title in seen:
        return []
    seen = seen | {title}
    found = []
    if "properties" in schema and schema.get("additionalProperties") is not False:
        found.append(title or name)
    for prop in schema.get("properties", {}).values():
        found += _open_objects(prop, schemas, name, seen)
    if schema.get("type") == "array":
        found += _open_objects(schema.get("items", {}), schemas, name, seen)
    for variant in schema.get("oneOf", []):
        found += _open_objects(variant, schemas, name, seen)
    return found


def _requests():
    spec = create_app().openapi()
    schemas = spec["components"]["schemas"]
    for path, methods in spec["paths"].items():
        for method, operation in methods.items():
            yield method.upper(), path, operation, schemas


def test_every_text_and_list_a_request_sends_has_a_maximum() -> None:
    problems = []
    for method, path, operation, schemas in _requests():
        for parameter in operation.get("parameters", []):
            for field in _unbounded(parameter["schema"], schemas, parameter["name"], set()):
                problems.append((method, path, field))
        for content in operation.get("requestBody", {}).get("content", {}).values():
            for field in _unbounded(content["schema"], schemas, "", set()):
                if (method, path, field) not in EXEMPT:
                    problems.append((method, path, field))
    assert problems == []


def test_every_json_body_refuses_unknown_fields() -> None:
    problems = []
    for method, path, operation, schemas in _requests():
        body = operation.get("requestBody", {}).get("content", {}).get("application/json")
        if body:
            problems += [
                (method, path, name) for name in _open_objects(body["schema"], schemas, path, set())
            ]
    assert problems == []
