from fastapi import FastAPI


def register_handlers(app: FastAPI):
    from .contract_errors import install_contract_error_handlers
    install_contract_error_handlers(app)
