from os import getenv
from typing import Any, Literal

import httpx
from agents import function_tool
from typing_extensions import TypedDict

Kind = Literal["Element", "Relationship"]
QueryValue = str | int | bool | list[str] | None
AttributeOperator = Literal["=", "!=", "<", "<=", ">", ">=", "contains", "in", "is_empty", "is_not_empty"]
AttributeValue = str | int | float | bool
AttributeFilter = TypedDict(
    "AttributeFilter",
    {"attribute": str, "operator": AttributeOperator, "value": AttributeValue | list[AttributeValue] | None},
)


def error_message(response: httpx.Response) -> str:
    """The "error" text of an EAXEE error response, or a short fallback."""
    try:
        message = response.json().get("error")
    except (ValueError, AttributeError):
        message = None
    return str(message) if message else "no details"


async def request_records(
    endpoint: str, *, body: dict[str, Any] | None = None, **filters: QueryValue
) -> dict[str, Any] | list[Any]:
    ids = filters.pop("ids", None)
    if isinstance(ids, list):
        if not ids or any(not record_id.strip() or "," in record_id for record_id in ids):
            return {"error": "ids must contain one or more nonempty individual IDs without commas."}
        filters["ids"] = ",".join(record_id.strip() for record_id in ids)

    limit = filters.get("limit")
    if type(limit) is int and limit < 1:
        return {"error": "limit must be a positive integer."}

    params = {key: value for key, value in filters.items() if value is not None}
    try:
        base_url = httpx.URL(getenv("EAXEE_API_BASE_URL", "").strip())
        if (
            base_url.scheme not in {"http", "https"}
            or not base_url.host
            or base_url.userinfo
            or base_url.query
            or base_url.fragment
        ):
            return {"error": "Set EAXEE_API_BASE_URL to an HTTP or HTTPS base URL without credentials, a query, or a fragment."}

        headers = {"Accept": "application/json"}
        token = getenv("EAXEE_API_TOKEN", "").strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        async with httpx.AsyncClient(base_url=base_url, headers=headers, timeout=15.0) as client:
            if body is None:
                response = await client.get(f"rest/ai/{endpoint}", params=params)
            else:
                response = await client.post(f"rest/ai/{endpoint}", json=body)
        response.raise_for_status()
    except httpx.InvalidURL:
        return {"error": "EAXEE_API_BASE_URL is invalid."}
    except httpx.HTTPStatusError as error:
        # EAXEE explains a rejected request, e.g. which concept ids or labels are valid. Pass that on.
        return {"error": f"EAXEE {endpoint} returned HTTP {error.response.status_code}: {error_message(error.response)}"}
    except httpx.TimeoutException:
        return {"error": f"EAXEE {endpoint} timed out."}
    except httpx.RequestError:
        return {"error": f"Could not reach EAXEE {endpoint}."}

    try:
        payload = response.json()
    except ValueError:
        return {"error": f"EAXEE {endpoint} returned invalid JSON."}

    if body is not None:
        if isinstance(payload, (dict, list)):
            return payload
        return {"error": f"EAXEE {endpoint} expected a JSON object or array."}

    if (
        not isinstance(payload, dict)
        or type(payload.get("total")) is not int
        or not isinstance(payload.get("items"), list)
        or payload["total"] < len(payload["items"])
        or any(not isinstance(item, dict) for item in payload["items"])
    ):
        return {"error": f"EAXEE {endpoint} expected total and an items array of records."}

    return payload

@function_tool
async def list_concepts(
    ids: list[str] | None = None,
    name: str | None = None,
    kind: Kind | None = None,
    include_attributes: bool = False,
    include_connections: bool = False,
) -> dict[str, Any]:
    """Find EAXEE metamodel types, their meanings, valid connections, or attribute definitions.

    Args:
        ids: Exact concept IDs. Any listed ID may match.
        name: Case-insensitive partial concept name.
        kind: Element or Relationship.
        include_attributes: Return attribute definitions, formats, and allowed values.
        include_connections: Return allowed connections, including usedBetween for relationship types.
    """
    return await request_records(
        "concepts", ids=ids, name=name, kind=kind,
        includeAttributes=include_attributes, includeConnections=include_connections,
    )

@function_tool
async def list_objects(
    ids: list[str] | None = None,
    name: str | None = None,
    kind: Kind | None = None,
    concept_id: str | None = None,
    architecture_id: str | None = None,
    include_attributes: bool = False,
    include_connections: bool = False,
    limit: int | None = None,
) -> dict[str, Any]:
    """Find concrete EAXEE objects by ID, name, concept, kind, or architecture.

    Without kind or concept_id, both elements and relationships are listed.
    Relationship records include from and to references.

    Args:
        ids: Exact object IDs. Any listed ID may match.
        name: Case-insensitive partial object name. Exact matches appear first.
        kind: Element or Relationship.
        concept_id: Exact concept ID, usually resolved with list_concepts.
        architecture_id: Exact architecture ID, usually resolved with list_architectures.
        include_attributes: Return filled-in attribute values.
        include_connections: Return the objects linked to each matching object.
        limit: Maximum records to return. Omit for the EAXEE default.
    """
    return await request_records(
        "objects", ids=ids, name=name, kind=kind,
        conceptId=concept_id, architectureId=architecture_id,
        includeAttributes=include_attributes, includeConnections=include_connections, limit=limit,
    )

@function_tool
async def list_architectures(
    name: str | None = None,
) -> dict[str, Any]:
    """Find architecture names and IDs to answer architecture questions or scope an object query.

    Args:
        name: Case-insensitive partial architecture name.
    """
    return await request_records("architectures", name=name)


@function_tool
async def query_objects(
    concept_id: str,
    filters: list[AttributeFilter],
    architecture_id: str | None = None,
    attributes: list[str] | None = None,
) -> dict[str, Any] | list[Any]:
    """Find objects of a concept by filtering stored attribute values on the EAXEE server.

    Args:
        concept_id: Exact concept ID. Resolve it with list_concepts if needed.
        filters: Attribute comparisons. Use exact attribute names and YYYY-MM-DD for dates.
            Supply a list of values for in, and null for is_empty or is_not_empty.
        architecture_id: Optional exact architecture ID to scope the search.
        attributes: Names of extra attributes to include in the result, when needed.
    """
    if not concept_id.strip() or not filters:
        return {"error": "Provide a concept ID and at least one attribute filter."}

    comparisons = []
    for condition in filters:
        attribute, operator, value = condition["attribute"], condition["operator"], condition["value"]
        if not attribute.strip():
            return {"error": "Each filter needs an attribute name."}
        if operator in {"is_empty", "is_not_empty"}:
            comparisons.append({"attribute": attribute, "operator": operator})
        elif value is None or (operator == "in" and (not isinstance(value, list) or not value)):
            return {"error": f"Provide a value for {operator}, or a nonempty list for in."}
        else:
            comparisons.append({"attribute": attribute, "operator": operator, "value": value})

    body = {"conceptId": concept_id, "filters": comparisons}
    if architecture_id is not None:
        body["architectureId"] = architecture_id
    if attributes is not None:
        body["attributes"] = attributes
    return await request_records("objects/query", body=body)
