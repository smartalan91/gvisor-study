"""No host port published; runs only on a Docker internal test network."""
import json
import socketserver


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(3)
        message = self.rfile.readline(4096).decode().strip()
        print(json.dumps({"received": message}), flush=True)
        self.wfile.write((message + "\n").encode())


class Server(socketserver.TCPServer):
    allow_reuse_address = True


with Server(("0.0.0.0", 8765), Handler) as server:
    print(json.dumps({"ready": True}), flush=True)
    server.serve_forever()
