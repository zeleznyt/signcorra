"""Headless remote JSON/video service. No HTML, JavaScript or desktop UI routes.

This deliberately reuses the established validated persistence/merge/history and
read-only video/cache implementation. It is not a public file server: only catalog
IDs and the existing data API are accepted. Run behind the restricted SSH bridge.
"""
import server


class DataHandler(server.Handler):
    def do_GET(self):
        from remote_gateway import route_allowed
        from urllib.parse import urlsplit
        if not route_allowed('GET',urlsplit(self.path).path):return self.json_response({'error':'Data service only; launch the desktop app for the interface'},404)
        super().do_GET()


if __name__=='__main__':
    server.Handler=DataHandler
    server.main()
