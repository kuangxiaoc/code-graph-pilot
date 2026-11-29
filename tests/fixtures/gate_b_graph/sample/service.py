from sample.base import BaseService
from sample.validators import validate_email


class AuthService(BaseService):
    def login(self, email: str) -> str:
        self.audit("login")
        validate_email(email)
        return email
