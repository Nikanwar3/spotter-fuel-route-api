class RouteServiceError(Exception):
    """Base class for errors raised by the routing/fuel-optimization pipeline.

    Views catch this and turn it into a 4xx/5xx JSON response via `status_code`.
    """

    status_code = 400

    def __init__(self, message, status_code=None):
        super().__init__(message)
        self.message = message
        if status_code is not None:
            self.status_code = status_code


class GeocodingError(RouteServiceError):
    pass


class RoutingError(RouteServiceError):
    pass


class InfeasibleFuelPlanError(RouteServiceError):
    status_code = 422
