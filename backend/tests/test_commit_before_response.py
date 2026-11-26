from fastapi.routing import APIRoute
from app.db.session import get_db
from app.main import app


def database_dependencies(dependant):
    for child in dependant.dependencies:
        if child.call is get_db:
            yield child
        yield from database_dependencies(child)


def api_routes(routes):
    # Included routers are wrapped (FastAPI 0.14x); their own routes sit on original_router.
    for route in routes:
        if isinstance(route, APIRoute):
            yield route
        elif hasattr(route, "original_router"):
            yield from api_routes(route.original_router.routes)


def test_every_endpoint_commits_before_responding():
    """A request-scoped get_db commits after the response is sent: clients then saw
    'Session expired' straight after sign-in and could be told 'saved' for lost writes."""
    found = [
        (route.path, dependency.scope)
        for route in api_routes(app.routes)
        for dependency in database_dependencies(route.dependant)
    ]
    assert len(found) > 100
    assert sorted({path for path, scope in found if scope != "function"}) == []
