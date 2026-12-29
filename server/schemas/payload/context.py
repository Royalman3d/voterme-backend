from enum import Enum


class CONTROLLER(Enum):
    """
    Enum for specifying the controller type.
    - poll: Represents the PollController.
    - auth: Represents the AuthController.
    """
    POLL = "poll"
    AUTH = "auth"