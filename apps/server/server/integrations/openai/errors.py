class ModelError(Exception):
    """User-safe message. Never include screenshots, credentials or upstream bodies."""

    def __init__(self, message, *, code="MODEL_ERROR"):
        super().__init__(message)
        self.code = code
