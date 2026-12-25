from django.contrib.sessions.middleware import SessionMiddleware as DjangoSessionMiddleware


class SessionMiddleware(DjangoSessionMiddleware):
    def process_response(self, request, response):
        # A pending popup poll must never replace the fresh session cookie issued by login.
        if getattr(request, 'digimail_session_readonly', False):
            return response
        return super().process_response(request, response)
