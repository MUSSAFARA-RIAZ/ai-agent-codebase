import logging
from dataclasses import dataclass, field
from os import getenv
from typing import Any, Literal

import httpx
from agents import RunContextWrapper, function_tool
from typing_extensions import TypedDict

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Architecture:
    """An architecture users work in, as find_architecture returns it."""
    id: str
    name: str


@dataclass(frozen=True)
class EaxeeAccess:
    """Whose access the agent reads EAXEE with: the user's signed token, sent as the bearer token to
    /rest/ai. EAXEE takes the user and the repository from the token, so the agent only ever reads
    what that user can read. Passed to every run as its context; the token is never shown to the model.

    architecture: the one the chat is about. When set, every object lookup stays in it, whatever
    architecture the model asks for; without it the model searches all of them and asks which one."""
    token: str = field(repr=False)
    architecture: Architecture | None = None


class EaxeeError(RuntimeError):
    """EAXEE could not be read, for example the metamodel when the agent is built."""


@dataclass(frozen=True)
class DeployedMetamodel:
    """Which metamodel a repository has deployed, and when. Every deployment changes deployed_on,
    so two values are equal only while no deployment happened in between."""
    id: str | None
    name: str | None
    version: str | None
    deployed_on: str | None


Kind =Literal["Element", "Relationship"]
QueryValue = str | int | bool | list[str] | None
AttributeOperator = Literal["=", "!=", "<", "<=", ">", ">=", "contains", "in", "is_empty", "is_not_empty"]
AttributeValue = str | int | float | bool
AttributeFilter = TypedDict(
    "AttributeFilter",
    {"attribute": str, "operator": AttributeOperator, "value": AttributeValue | list[AttributeValue] | None},
)
TraverseStep = TypedDict(
    "TraverseStep",
    {"concept_id": str, "labels": list[str] | None, "repeat": bool},
)


def error_message(response: httpx.Response) -> str:
    """The "error" text of an EAXEE error response, or a short fallback."""
    try:
        message = response.json().get("error")
    except (ValueError, AttributeError):
        message = None
    return str(message) if message else "no details"


async def fetch_json(
    access: EaxeeAccess, endpoint: str, *, params: dict[str, Any] | None = None, body: dict[str, Any] | None = None
) -> Any:
    """GET /rest/ai/{endpoint}, or POST it when there is a body, as the user, and return the JSON.
    Raises EaxeeError with a message the model can act on."""
    try:
        base_url = httpx.URL(getenv("EAXEE_API_BASE_URL", "").strip())
        if (
            base_url.scheme not in {"http", "https"}
            or not base_url.host
            or base_url.userinfo
            or base_url.query
            or base_url.fragment
        ):
            raise EaxeeError("Set EAXEE_API_BASE_URL to an HTTP or HTTPS base URL without credentials, a query, or a fragment.")

        headers = {"Accept": "application/json", "Authorization": f"Bearer {access.token}"}
        async with httpx.AsyncClient(base_url=base_url, headers=headers, timeout=15.0) as client:
            if body is None:
                response = await client.get(f"rest/ai/{endpoint}", params=params)
            else:
                response = await client.post(f"rest/ai/{endpoint}", json=body)
        response.raise_for_status()
    except httpx.InvalidURL:
        raise EaxeeError("EAXEE_API_BASE_URL is invalid.") from None
    except httpx.HTTPStatusError as error:
        # EAXEE explains a rejected request, e.g. which concept ids or labels are valid. Pass that on.
        raise EaxeeError(f"EAXEE {endpoint} returned HTTP {error.response.status_code}: "
                         f"{error_message(error.response)}") from None
    except httpx.TimeoutException:
        raise EaxeeError(f"EAXEE {endpoint} timed out.") from None
    except httpx.RequestError:
        raise EaxeeError(f"Could not reach EAXEE {endpoint}.") from None

    try:
        return response.json()
    except ValueError:
        raise EaxeeError(f"EAXEE {endpoint} returned invalid JSON.") from None


async def request_records(
    access: EaxeeAccess, endpoint: str, *, body: dict[str, Any] | None = None, **filters: QueryValue
) -> dict[str, Any] | list[Any]:
    """What the tools return: EAXEE's records, or {"error": ...} for the model to correct and retry."""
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
        payload = await fetch_json(access, endpoint, params=params, body=body)
    except EaxeeError as error:
        return {"error": str(error)}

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

STANDARD_ATTRIBUTES = {"Name", "Short Name", "ID", "Description", "Type", "Action Required?", "Action Note",
                       "Inbound", "Outbound", "From", "To"}
# Form-only attributes the map leaves out: diagrams, files, colours, and From/To object references.
MAP_SKIPPED_FORMATS = {"bpmn", "file", "object", "color"}


# Prompt budget for the metamodel map. 100k chars is roughly 25k tokens. Raise it if you have room.
MAP_BUDGET = 100_000

# The first line of the map at each level, telling the model what the map leaves out.
MAP_HEADERS = {
    2: "Each concept's id is on its own line below. Connections name the other concept; "
       "look up its id on that concept's line.",
    1: "Each concept's id is on its own line below. Relationship attributes (connections) are left out: "
       "get them with list_concepts include_connections, passing the ids of every concept you need in one call.",
    0: "Only concept names, ids, and layers are listed: get attributes and connections with list_concepts "
       "include_attributes or include_connections, passing the ids of every concept you need in one call.",
}


def own_attributes(concept: dict[str, Any]) -> str:
    """The concept's primary attributes the map lists, with formats and list values: not the standard
    ones, not form-only ones, and not table columns (see tables)."""
    return "; ".join(
        f"{a['name']}: {a['format']}" + (f" [{'|'.join(a['values'])}]" if a.get("values") else "")
        for a in concept.get("attributes", [])
        if a["name"] not in STANDARD_ATTRIBUTES and a.get("groupStyle") != "Tabular"
        and (a.get("format") or "").lower() not in MAP_SKIPPED_FORMATS)


def tables(concept: dict[str, Any]) -> set[str]:
    """The concept's Tabular attribute groups, such as Change History, each as "caption (columns)"."""
    columns: dict[str, list[str]] = {}
    for a in concept.get("attributes", []):
        if a.get("groupStyle") == "Tabular":
            columns.setdefault(a.get("attributeGroup") or "Table", []).append(f"{a['name']}: {a['format']}")
    return {f"{caption} ({'; '.join(names)})" for caption, names in columns.items()}


def render_map(concepts: list[dict[str, Any]], level: int) -> str:
    """level 2: primary attributes with formats and values, tables, and connections with limits.
    level 1: the same primary attributes and tables, no connections. A metamodel with thousands of
             connections still fits, and the model reads connections from list_concepts when it needs them.
    level 0: concept names, ids and layers only.
    A table every concept has, such as Change History, is listed once at the top instead of per concept."""
    lines = [MAP_HEADERS[level]]
    concept_tables = {c["id"]: tables(c) for c in concepts} if level else {}
    shared = set.intersection(*concept_tables.values()) if concept_tables else set()
    if shared:
        lines.append("Every concept, of both kinds, also has these tables: " + "; ".join(sorted(shared)) + ".")

    for concept in concepts:
        if concept.get("kind") != "Element":
            continue
        lines.append(f"{concept['name']} ({concept['id']}, {concept.get('layer')})")
        if level == 0:
            continue

        own = own_attributes(concept)
        if own:
            lines.append(f"  primary attributes: {own}")
        other_tables = concept_tables[concept["id"]] - shared
        if other_tables:
            lines.append("  tables: " + "; ".join(sorted(other_tables)))
        if level == 1:
            continue

        seen = set()
        links = []
        for link in concept.get("connections", []):
            limit = connection_limit(link)
            entry = f"{link['label']} -> {link['otherConcept']}" + (f" (max {limit})" if limit else "")
            if entry not in seen:  # the same label to the same concept is listed once
                seen.add(entry)
                links.append(entry)
        if links:
            lines.append("  relationship attributes: " + "; ".join(links))

    relationships = []
    for concept in concepts:
        if concept.get("kind") != "Relationship":
            continue
        entry = f"{concept['name']} ({concept['id']}): {concept.get('meaning')} / {concept.get('reverseMeaning')}"
        if level:
            own = own_attributes(concept)
            details = [f"primary attributes: {own}"] if own else []
            details += [f"tables: {table}" for table in sorted(concept_tables[concept["id"]] - shared)]
            if details:
                entry += f" [{'; '.join(details)}]"
        relationships.append(entry)
    lines += ["", "Relationship concepts: " + "; ".join(relationships)]
    return "\n".join(lines)


async def deployed_metamodel(access: EaxeeAccess) -> DeployedMetamodel:
    """The repository's deployed metamodel, as EEATool.published_metamodel records it. Compare it with
    the one an agent was built from to know when to build a new one. Raises EaxeeError."""
    payload = await fetch_json(access, "metamodel/deployed")
    if not isinstance(payload, dict):
        raise EaxeeError("EAXEE metamodel/deployed returned no metamodel.")
    return DeployedMetamodel(payload.get("id"), payload.get("name"), payload.get("version"), payload.get("deployedOn"))


async def find_architecture(access: EaxeeAccess, architecture_id: str) -> Architecture | None:
    """The architecture with this id if users can work in it (it exists, is active, and is not the
    system architecture), else None. Raises EaxeeError when EAXEE can't be read."""
    payload = await fetch_json(access, "architectures", params={"ids": architecture_id})
    items = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        raise EaxeeError("EAXEE architectures returned no items.")
    match = next((item for item in items if isinstance(item, dict) and item.get("id") == architecture_id), None)
    return Architecture(architecture_id, str(match.get("name"))) if match else None


def in_chat_architecture(access: EaxeeAccess, architecture_id: str | None) -> str | None:
    """The architecture an object lookup runs in: the chat's when it has one, else the model's choice."""
    return access.architecture.id if access.architecture else architecture_id


async def metamodel_map(access: EaxeeAccess, budget: int = MAP_BUDGET) -> str:
    """The deployed metamodel as compact text for the agent's instructions, at the most detailed
    level that fits the budget. Pages, defaults, and appearance stay in list_concepts."""
    concepts = await request_records(access, "concepts", includeAttributes=True, includeConnections=True)
    if "error" in concepts:
        raise EaxeeError(f"Could not read the metamodel: {concepts['error']}")
    for level in (2, 1, 0):
        text = render_map(concepts["items"], level)
        if len(text) <= budget:
            logger.info("Metamodel map: level %s, %s characters.", level, f"{len(text):,}")
            return text
    raise EaxeeError(f"Metamodel map is {len(text):,} characters even at the smallest level; raise MAP_BUDGET.")


def connection_limit(link: dict[str, Any]) -> str | None:
    """How many objects one object can link to through this connection, or None when unlimited."""
    if link.get("multiplicity") == "Single":
        return "1"
    maximum = link.get("maximum")
    return maximum if maximum and maximum.lower() not in ("unlimited", "n/a") else None


@function_tool
async def list_concepts(
    ctx: RunContextWrapper[EaxeeAccess],
    ids: list[str] | None = None,
    name: str | None = None,
    kind: Kind | None = None,
    include_attributes: bool = False,
    include_connections: bool = False,
) -> dict[str, Any]:
    """Find EAXEE metamodel types and their details: description, appearance, attributes, and connections.

    Args:
        ids: Exact concept IDs. Any listed ID may match.
        name: Case-insensitive partial concept name.
        kind: Element or Relationship.
        include_attributes: Return every primary attribute on the concept's form: format, allowed values,
            default, and where it sits (page number and title, page group, and attribute group with its
            style, Simple or Tabular).
        include_connections: Return the relationship attributes (connections) with the relationship type,
            the concept's side of it (source or target), the pair id both sides of one connection share,
            how many objects each allows (multiplicity, maximum), and where they sit on the form, plus
            usedBetween for relationship types.
    """
    return await request_records(
        ctx.context, "concepts", ids=ids, name=name, kind=kind,
        includeAttributes=include_attributes, includeConnections=include_connections,
    )

@function_tool
async def list_objects(
    ctx: RunContextWrapper[EaxeeAccess],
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
        ctx.context, "objects", ids=ids, name=name, kind=kind,
        conceptId=concept_id, architectureId=in_chat_architecture(ctx.context, architecture_id),
        includeAttributes=include_attributes, includeConnections=include_connections, limit=limit,
    )

@function_tool
async def list_architectures(
    ctx: RunContextWrapper[EaxeeAccess],
    name: str | None = None,
    include_contents: bool = False,
) -> dict[str, Any]:
    """Find architecture names and IDs to answer architecture questions or scope an object query.

    Args:
        name: Case-insensitive partial architecture name.
        include_contents: Return what each architecture holds: per concept, how many objects and a few
            example names, plus how many links. Use it for an overview of what the data is about.
    """
    chat_architecture = ctx.context.architecture
    return await request_records(ctx.context, "architectures", ids=[chat_architecture.id] if chat_architecture else None,
                                 name=name, includeContents=include_contents)


@function_tool
async def query_objects(
    ctx: RunContextWrapper[EaxeeAccess],
    concept_ids: list[str],
    filters: list[AttributeFilter],
    architecture_id: str | None = None,
    attributes: list[str] | None = None,
) -> dict[str, Any] | list[Any]:
    """Find objects of one or more concepts by filtering stored attribute values on the EAXEE server.

    Every concept is searched with the same filters, so put all the concepts that have the attribute in
    one call instead of calling once per concept. Results come back per concept, each with its total
    and items. A concept that lacks a named attribute gets an error entry, and the others are still
    searched.

    Args:
        concept_ids: Exact concept IDs, up to 30.
        filters: Attribute comparisons. Use exact attribute names and YYYY-MM-DD for dates.
            Supply a list of values for in, and null for is_empty or is_not_empty.
        architecture_id: Optional exact architecture ID to scope the search.
        attributes: Names of extra attributes to include in the result, when needed.
    """
    if not concept_ids or any(not concept_id.strip() for concept_id in concept_ids) or not filters:
        return {"error": "Provide one or more concept IDs and at least one attribute filter."}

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

    body = {"conceptIds": [concept_id.strip() for concept_id in concept_ids], "filters": comparisons}
    architecture_id = in_chat_architecture(ctx.context, architecture_id)
    if architecture_id is not None:
        body["architectureId"] = architecture_id
    if attributes is not None:
        body["attributes"] = attributes
    return await request_records(ctx.context, "objects/query", body=body)


@function_tool
async def traverse_objects(
    ctx: RunContextWrapper[EaxeeAccess],
    start_ids: list[str],
    steps: list[TraverseStep],
    limit: int | None = None,
) -> dict[str, Any] | list[Any]:
    """Follow a planned path of connections from some objects in one call, on the EAXEE server.

    Each step moves to one concept through the given connection labels, read from the previous
    step's side, as list_concepts include_connections shows them. Returns the objects reached at the
    last step nearest first, each with `hops` (links from the start) and the paths that lead to it, so a
    chain comes back in order. `byHops` lists the names at each distance; two names at the same
    distance are where a chain splits. When a step finds nothing, `stoppedAt` names it and lists
    `linksFound`, the links the objects reached so far actually have, to replan from. A wrong concept or label is rejected with the
    valid ones listed.

    Args:
        start_ids: Exact IDs of the objects to start from, all in one architecture.
        steps: Up to 6 steps in order. Each has concept_id, labels (the connection labels to follow;
            null follows every connection to that concept), and repeat. Repeat true keeps following
            the same labels until nothing new turns up. Set it to true on every step that goes from a
            concept to the same concept, such as Process to Process, so the whole chain is returned;
            false returns only the direct neighbours. A repeat step needs labels that connect
            the concept to itself.
        limit: Maximum objects to return. Omit for the EAXEE default.
    """
    if not start_ids or not steps:
        return {"error": "Provide at least one start ID and one step."}
    body: dict[str, Any] = {
        "start": start_ids,
        "steps": [
            {key: value for key, value in
             {"conceptId": step["concept_id"], "labels": step["labels"], "repeat": step["repeat"]}.items()
             if value is not None}
            for step in steps
        ],
    }
    if ctx.context.architecture:
        body["architectureId"] = ctx.context.architecture.id
    if limit is not None:
        body["limit"] = limit
    return await request_records(ctx.context, "objects/traverse", body=body)
