import sample.missing_client
from sample.service import AuthService


def login_route(email: str) -> str:
    service = AuthService()
    return service.login(email)
