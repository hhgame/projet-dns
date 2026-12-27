from typing import Annotated
from unittest.mock import Mock

import pytest
from fastapi import Depends, FastAPI

from app.auth.dependencies import require_admin
from app.auth.sessions import AdminIdentity


@pytest.fixture
def protected_app():
    """Application indépendante, jamais incluse dans la fabrique de production."""
    app = FastAPI()
    app.state.business = Mock()

    @app.get("/protected")
    def protected(identity: Annotated[AdminIdentity, Depends(require_admin)]):
        app.state.business(identity)
        return {"role": identity.role}

    return app
