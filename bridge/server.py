"""server.py - the HTTP server that the first-start page and the console share."""
import socket
import sys
from http.server import ThreadingHTTPServer

LOCAL_HOSTS = ("localhost", "127.0.0.1", "[::1]")          # the only names the pages can be reached by


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], ConnectionError):       # a page that was closed is not an error
            super().handle_error(request, client_address)

    def shutdown_request(self, request):
        """Closed first by this side, right after an answer, a connection loses the answer on its way from WSL to Windows: the other
        side, which has the length of the answer, is given the time to close first."""
        try:
            request.settimeout(0.5)
            while request.recv(4096):
                pass
        except OSError:
            pass
        super().shutdown_request(request)


class VsockServer(Server):
    """macOS: the engine is a virtual machine without a network. The app brings each connection to localhost here, through a
    channel (vsock) that only the computer it runs on can reach."""
    address_family = getattr(socket, "AF_VSOCK", None)
    allow_reuse_address = False

    def server_bind(self):
        self.socket.bind(self.server_address)
        self.server_name, self.server_port = "localhost", self.server_address[1]

    def get_request(self):
        connection, address = self.socket.accept()
        return connection, (str(address[0]), address[1])


def make_server(host, port, handler):
    if host == "vsock":
        handler.disable_nagle_algorithm = False              # not TCP
        return VsockServer((socket.VMADDR_CID_ANY, port), handler)
    return Server((host, port), handler)
