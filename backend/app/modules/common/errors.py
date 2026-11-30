"""Errors that are safe to show to a caller."""


class AuthenticationFailed(Exception):
    code = "authentication_failed"
    message = "The login details are not valid."


class LoginAlreadyRegistered(Exception):
    code = "login_already_registered"
    message = "An account with that login already exists."


class ResourceNotFound(Exception):
    code = "not_found"
    message = "That record was not found."


class ServiceVersionAlreadyRegistered(Exception):
    code = "service_version_exists"
    message = "That service version is already registered."
