class BusinessError(Exception):
    """A rule was broken. The message is written for the business owner."""
    def __init__(self, message: str, code: str = "rule", status: int = 400):
        super().__init__(message)
        self.message, self.code, self.status = message, code, status
