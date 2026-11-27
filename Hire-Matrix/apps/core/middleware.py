from .audit import set_current_ip, client_ip_from_request


class RequestContextMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        set_current_ip(client_ip_from_request(request))
        return self.get_response(request)
